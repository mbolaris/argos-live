"""Tune-up: change one setting on a model and see whether a short test gets better.

Both sides answer the same public questions one at a time and a program marks
them. The verdict compares question by question, and says so when the difference
is no bigger than luck. Answers are never saved, only which were right.
"""
from datetime import datetime, timezone
import json
from math import comb
from pathlib import Path
import secrets
import threading
import time

from argoslive import ability, evaluation_context, harder_practice, instruction_changes, storage, workload
from argoslive.model_selection import replace_raw
from argoslive.ollama import Cancelled, Client, OllamaError
from argoslive.pull_jobs import write_json
from argoslive.web import play, tuneup_puzzles
from argoslive.web.faceoff import Refused

SAVED = '.local/state/argos-live/tune-up.json'
CONFIG = '.openclaw/openclaw.json'
TEST = 'tune-up/2'
KEPT_RUNS = 200
# Medium questions separate small models. The puzzles trip up large ones that answer without thinking.
MEDIUM = ('calc-03', 'logic-03', 'format-03', 'record-03')
PUZZLES = ('ex-ar-02', 'ex-rp-03', 'ex-rp-07', 'ex-md-01')
# These leave large models room to improve. Each is a kind, a level and a number. Choose levels by difficulty and
# use fresh numbers: picking the very questions a model missed would make any change look like an improvement.
HARD = (('product', 5, 1), ('crew', 2, 1), ('tour', 2, 1), ('machine', 4, 1), ('load', 4, 1), ('paths', 3, 1),
        ('machine', 4, 2), ('load', 4, 2), ('paths', 3, 2), ('crew', 3, 1), ('tour', 3, 1), ('tour', 3, 2))
TOTAL = len(MEDIUM) + len(PUZZLES) + len(HARD)
# Each dial: the setting's name in the assistant's own file, and the choices offered.
DIALS = {'thinking': ('think', (True, False)),
         'room': ('maxTokens', (1024, 2048, 4096, 8192, 16384)),
         'variety': ('temperature', (0, 0.3, 0.7, 1))}
# A gap this lopsided turns up by luck less than one time in ten.
LUCK = 0.1
# The fewest misses a change could fix, breaking nothing, and still beat luck.
MISSES_NEEDED = 5


def questions():
    medium = {item['id']: item for item in ability.load('challenge-hard')['items']}
    puzzles = {task['task_id']: task for task in play._source()['tasks']}
    return ([dict(id=key, prompt=medium[key]['prompt'], right=lambda text, item=medium[key]: ability.score(item, text)['score'] == 1)
             for key in MEDIUM] +
            [dict(id=key, prompt=puzzles[key]['prompt'],
                  right=lambda text, task=puzzles[key]: harder_practice.score_task_reply(task, text)['exact_pass'])
             for key in PUZZLES] +
            [dict(id=row['id'], prompt=row['prompt'], right=lambda text, row=row: tuneup_puzzles.right(row['answer'], text))
             for row in (tuneup_puzzles.make(*key) for key in HARD)])


def models(config):
    """Every configured chat model with its present settings and the settings it can change."""
    found = {}
    providers, agents = config['models']['providers'], config['agents']
    for row in providers['ollama']['models']:
        tag = row['id']
        params = {**(row.get('params') or {}), **(agents['defaults'].get('params') or {}),
                  **((agents['defaults'].get('models') or {}).get('ollama/' + tag, {}).get('params') or {})}
        think = params.get('think', params.get('thinking'))
        room = params.get('maxTokens', params.get('num_predict', row.get('maxTokens')))
        now = dict(room=room if type(room) is int and room > 0 else 4096,
                   # None: nothing is set, so the model uses its own default.
                   variety=params['temperature'] if type(params.get('temperature')) in (int, float) else None)
        if row.get('reasoning') is True:
            now['thinking'] = think not in (False, 'off', 'none', 'disabled')
        context = params.get('num_ctx', row.get('contextWindow'))
        found[tag] = dict(now=now, context=context if type(context) is int and context > 0 else 32768)
    return found


def verdict(before, after):
    """Compare two runs question by question. Only questions that changed say anything."""
    was, now = ({row['id']: row for row in run['items']} for run in (before, after))
    gained = [key for key in was if now[key]['right'] and not was[key]['right']]
    lost = [key for key in was if was[key]['right'] and not now[key]['right']]
    changed, larger = len(gained) + len(lost), max(len(gained), len(lost))
    luck = min(1, 2 * sum(comb(changed, k) for k in range(larger, changed + 1)) / 2 ** changed) if changed else 1
    seconds = [sum(row['seconds'] for row in run['items']) for run in (before, after)]
    return dict(call='close' if luck > LUCK else 'better' if len(gained) > len(lost) else 'worse',
                gained=len(gained), lost=len(lost), before=sum(row['right'] for row in before['items']),
                after=sum(row['right'] for row in after['items']), total=len(was),
                full=sum(not row['right'] for row in before['items']) < MISSES_NEEDED,
                seconds=[round(value) for value in seconds],
                cut=[sum(bool(row.get('cut')) for row in run['items']) for run in (before, after)],
                speed=round(seconds[0] / seconds[1], 2) if min(seconds) > 0 else None)


class TuneUp:
    def __init__(self, home, *, client=None, clock=time.monotonic, busy=lambda: False):
        self.home, self.clock, self.busy = Path(home), clock, busy
        self.client = client or Client(timeout=300)
        self.lock = threading.Lock()
        self.job = self.worker = self.cancel = None
        self.began = 0

    # Reading

    def config(self):
        return json.loads(storage.safe_local(self.home / CONFIG).read_bytes())

    def saved(self):
        try:
            value = json.loads(storage.safe_local(self.home / SAVED).read_bytes())
            return dict(runs=list(value['runs']), kept=list(value['kept']))
        except (OSError, ValueError, KeyError, TypeError):
            return dict(runs=[], kept=[])

    def installed(self):
        try:
            rows = {row['name']: row for row in self.client.list().get('models') or []}
            return {tag: {**value, 'digest': rows[tag].get('digest'), 'size': rows[tag].get('size')}
                    for tag, value in models(self.config()).items() if tag in rows}
        except (OllamaError, OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def snapshot(self):
        with self.lock:
            job = self._public()
        available = self.installed()
        value = dict(job=job, questions=TOTAL, dials={key: list(row[1]) for key, row in DIALS.items()},
                     kept=self._undoable())
        if available is None:
            return {**value, 'offline': True, 'models': []}
        runs = self.saved()['runs']
        for tag, row in available.items():
            past = [run for run in runs if run['model'] == tag and run['digest'] == row['digest'] and run['test'] == TEST]
            row['seconds'] = round(sum(item['seconds'] for item in past[-1]['items'])) if past else None
            same = self._reuse(tag, row)
            row['right'] = sum(item['right'] for item in same['items']) if same else None
            row['past'] = self._past(row, past, same)
        value['models'] = [dict(tag=tag, now=row['now'], context=row['context'], size=row['size'], seconds=row['seconds'], right=row['right'], past=row['past'],
                                full=row['right'] is not None and value['questions'] - row['right'] < MISSES_NEEDED) for tag, row in available.items()]
        value['chat'], value['tested'] = evaluation_context.chat_model(self.home), self._tested()
        return value

    @staticmethod
    def _past(row, runs, same):
        """Newest first: each setup this model was tested with, and how it compares with the present one.

        `dial` is set only when that one setting is all that differs. A verdict needs a test of the present setup.
        """
        found, seen = [], set()
        for run in reversed(runs):
            settings, key = run['settings'], json.dumps([run['settings'], run.get('context')], sort_keys=True)
            if key in seen:
                continue
            seen.add(key)
            differs = [dial for dial in DIALS if settings.get(dial) != row['now'].get(dial)]
            same_context = run.get('context') == row['context']
            alone = differs[0] if len(differs) == 1 and same_context else None
            found.append(dict(settings=settings, context=run.get('context'), when=run.get('when'),
                              right=sum(item['right'] for item in run['items']), total=len(run['items']),
                              cut=sum(bool(item.get('cut')) for item in run['items']),
                              seconds=round(sum(item['seconds'] for item in run['items'])),
                              present=not differs and same_context, differs=differs, dial=alone,
                              verdict=verdict(same, run) if alone and same else None))
        return found

    def _tested(self):
        try:
            primary = self.config()['agents']['defaults']['model']
            return (primary if isinstance(primary, str) else primary['primary']).removeprefix('ollama/')
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def _public(self):
        if self.job is None:
            return None
        value = json.loads(json.dumps(self.job))
        if value['phase'] == 'testing':
            value['elapsed'] = round(self.clock() - self.began)
        return value

    # Testing

    def start(self, model, dial, choice):
        available = self.installed()
        if available is None:
            raise Refused('The model server is not answering. Start the assistant in Settings, then try again.')
        if not isinstance(model, str) or model not in available:
            raise Refused('That model is not installed any more. Pick another.')
        row = available[model]
        if not isinstance(dial, str) or dial not in DIALS or dial not in row['now'] or not any(
                choice == option and type(choice) is type(option) for option in DIALS[dial][1]):
            raise Refused('That model does not have that setting.')
        if dial == 'room' and choice > row['context']:
            raise Refused('That is more than this model can hold at once. Pick a smaller value.')
        if choice == row['now'][dial]:
            raise Refused('That is how the model is set already. Pick a different value.')
        with self.lock:
            if self.worker is not None and self.worker.is_alive():
                raise Refused('A tune-up is already running, or still stopping. Try again in a moment.')
            self._require_quiet()
            self.cancel = threading.Event()
            self.began = self.clock()
            self.job = dict(id=secrets.token_hex(8), model=model, dial=dial, was=row['now'][dial], now=choice,
                            phase='testing', side='before', reused=False, total=TOTAL,
                            before=[], after=[], spent=dict(before=0, after=0), verdict=None, kept=False, problem=None)
            self.worker = threading.Thread(target=self._run, args=(self.job, row, self.cancel), daemon=True,
                                           name='argos-tune-up')
            self.worker.start()
            return self._public()

    def _require_quiet(self):
        if workload.held(self.home):
            raise Refused('A test is running, and a tune-up would disturb it. Try again when it finishes.')
        if self.busy():
            raise Refused('A face-off is still answering. Try again when it finishes.')

    def _run(self, job, row, cancel):
        try:
            asked = questions()
            before = self._reuse(job['model'], row)
            if before is None:
                before = self._side(job, 'before', row, row['now'], asked, cancel)
            else:
                with self.lock:
                    job.update(reused=True, before=[item['right'] for item in before['items']])
            after = self._side(job, 'after', row, {**row['now'], job['dial']: job['now']}, asked, cancel)
            result = verdict(before, after)
        except Exception as error:  # The page must never wait on a tune-up that has died.
            with self.lock:
                job.update(phase='failed', problem=str(error) if isinstance(error, Refused) else
                           'You stopped this tune-up. Nothing was changed.' if isinstance(error, Cancelled) or cancel.is_set()
                           else 'The model stopped answering, so there is no verdict. Nothing was changed.')
        else:
            with self.lock:
                job.update(phase='done', verdict=result)

    def _reuse(self, model, row):
        """The same model with the same settings answers the same way, so do not ask twice."""
        for run in reversed(self.saved()['runs']):
            if (run.get('test') == TEST and run.get('model') == model and row['digest'] and run.get('digest') == row['digest']
                    and run.get('settings') == row['now'] and run.get('context') == row['context']):
                return run
        return None

    def _side(self, job, side, row, settings, asked, cancel):
        with self.lock:
            job['side'] = side
        options = {'num_ctx': row['context'], 'num_predict': settings['room'], 'seed': 1}
        if settings['variety'] is not None:
            options['temperature'] = settings['variety']
        items, began = [], self.clock()
        for question in asked:
            self._require_quiet()
            reply = self.client.chat(job['model'], [{'role': 'user', 'content': question['prompt']}],
                                     think=settings.get('thinking'), keep_alive='5m', cancel=cancel,
                                     options=options)
            spent = reply['final'].get('eval_duration')
            items.append(dict(id=question['id'], right=bool(question['right'](reply['text'])),
                              seconds=round(spent / 1e9, 2) if type(spent) is int else 0,
                              cut=reply['final'].get('done_reason') == 'length'))
            with self.lock:
                job[side].append(items[-1]['right'])
                job['spent'][side] = round(self.clock() - began, 1)  # The page works out the time left from this.
        run = dict(test=TEST, model=job['model'], digest=row['digest'], context=row['context'], settings=settings,
                   when=datetime.now(timezone.utc).isoformat(timespec='seconds'), items=items)
        with self.lock:
            saved = self.saved()
            saved['runs'] = [*saved['runs'], run][-KEPT_RUNS:]
            self._save(saved)
        return run

    def _save(self, value):
        path = storage.safe_local(self.home / SAVED)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_json(path, value)

    def stop(self):
        with self.lock:
            if self.cancel is not None:
                self.cancel.set()
            return self._public()

    # Keeping

    def keep(self, job_id):
        with self.lock:
            job = self.job
            if job is None or job['id'] != job_id or job['phase'] != 'done' or job['kept']:
                raise Refused('There is no finished tune-up waiting to be kept.')
            missing = self._write(job['model'], job['dial'], job['was'], job['now'], 'kept')
            saved = self.saved()
            saved['kept'] = [*saved['kept'], dict(model=job['model'], dial=job['dial'], was=job['was'], now=job['now'],
                                                  added=missing, when=datetime.now(timezone.utc).isoformat(timespec='seconds'))][-50:]
            self._save(saved)
            job['kept'] = True
            return self._public()

    def _undoable(self):
        kept = self.saved()['kept']
        return {key: kept[-1][key] for key in ('model', 'dial', 'was', 'now')} if kept else None

    def undo(self):
        with self.lock:
            saved = self.saved()
            if not saved['kept']:
                raise Refused('There is no kept change to undo.')
            last = saved['kept'].pop()
            self._write(last['model'], last['dial'], last['now'], last['was'], 'undid', remove=last['added'])
            self._save(saved)
            if self.job is not None and self.job['phase'] == 'done':
                self.job = None  # Its numbers stay in the saved runs. The page goes back to choosing.
            return self._public()

    def _write(self, model, dial, expected, value, did, *, remove=None):
        """Change one value in the assistant's settings, and tell the change journal it was meant.

        Returns the outermost part that was absent before, so that undo can take exactly that out again.
        """
        self._require_quiet()
        path = storage.safe_local(self.home / CONFIG)
        raw = path.read_bytes()
        config, key = json.loads(raw), DIALS[dial][0]
        if model not in models(config) or models(config)[model]['now'].get(dial) != expected:
            raise Refused('This setting was changed somewhere else since the tune-up, so nothing was changed now.')
        agents = config['agents']
        main = agents['entries'].get('main', {}) if 'entries' in agents else next(
            (row for row in agents.get('list', []) if row.get('id') == 'main'), {})
        if key in (main.get('params') or {}) or key in ((main.get('models') or {}).get('ollama/' + model, {}).get('params') or {}):
            raise Refused('This setting is fixed elsewhere in the assistant’s settings, so Tune-up cannot change it.')
        home = agents['defaults']
        absent, params = None, home
        for part in ('models', 'ollama/' + model, 'params'):
            if absent is None and part not in params:
                absent = part
            params = params.setdefault(part, {})
        if absent is None and key not in params:
            absent = key
        params[key] = value
        if remove is not None:
            # Take out what keeping added, and any holder that leaves empty, but nothing set since.
            del params[key]
            holders = [(home, 'models'), (home['models'], 'ollama/' + model), (home['models']['ollama/' + model], 'params')]
            parts = [part for _holder, part in holders]
            for holder, part in reversed(holders[parts.index(remove):] if remove in parts else []):
                if holder[part]:
                    break
                del holder[part]
        if models(config)[model]['now'][dial] != value:
            raise Refused('This setting is fixed elsewhere in the assistant’s settings, so Tune-up cannot change it.')
        evaluation_context.parameters(params)
        replace_raw(path, (json.dumps(config, indent=2, ensure_ascii=False) + '\n').encode())
        try:
            instruction_changes.acknowledge_configuration(
                self.home, f'Owner {did} a Tune-up change to {key} for {model}')
        except BaseException as error:
            replace_raw(path, raw)
            if isinstance(error, (workload.Busy, instruction_changes.Refused)):
                raise Refused('An improvement campaign has a change open. Finish or recover it first, then try again.') from None
            raise
        return absent
