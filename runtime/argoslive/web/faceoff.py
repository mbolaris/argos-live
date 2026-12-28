"""Face-off: two local models answer one question and the owner picks blind.

Until the vote, nothing sent to the page says which model wrote which answer:
not the names, the speed, or an error. An answer is sent only when it is
complete, because watching it appear would show how fast its model is. Questions and answers stay in memory;
only the result of each vote is saved.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import tempfile
import threading
import time

from argoslive import evaluation_context, storage, workload
from argoslive.ollama import Cancelled, Client, OllamaError

SAVED = '.local/state/argos-live/face-off.json'
PICKS = ('a', 'b', 'tie')
QUESTION_LIMIT = 2000
KEPT = 1000
# The least room to think and answer. Some models always think.
ANSWER_TOKENS = 4096
RECENT = 10
COMPLETE = ('done', 'cut', 'empty')
SYSTEM = 'Answer in plain text without Markdown, in at most 150 words.'


class Refused(ValueError):
    """A plain reason the owner can act on."""


def choices(home):
    """The chat server's configured models, with what each needs to run as it does in chat."""
    try:
        config = json.loads(storage.safe_local(Path(home) / '.openclaw/openclaw.json').read_bytes())
        rows = config['models']['providers']['ollama']['models']
    except (OSError, ValueError, KeyError, TypeError):
        return {}
    from argoslive.web import tuneup  # It imports Refused from here.
    try:
        chat = tuneup.models(config)
    except (KeyError, TypeError, AttributeError, ValueError):
        chat = {}
    found = {}
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and isinstance(row.get('id'), str) and 0 < len(row['id']) <= 200:
            params = row.get('params') if isinstance(row.get('params'), dict) else {}
            context = params.get('num_ctx') or row.get('contextWindow')
            found[row['id']] = dict(context=context if type(context) is int and context > 0 else 32768,
                                    think=True if row.get('reasoning') is True else None,
                                    room=max(ANSWER_TOKENS, chat[row['id']]['now']['room'] if row['id'] in chat else 0))
    return found


def results(home):
    try:
        rows = json.loads(storage.safe_local(Path(home) / SAVED).read_bytes())['rounds']
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [row for row in rows if isinstance(row, dict) and row.get('pick') in PICKS and
            all(isinstance(row.get(side), str) for side in ('a', 'b'))] if isinstance(rows, list) else []


def scores(rows):
    table = {}
    for row in rows:
        for side in ('a', 'b'):
            line = table.setdefault(row[side], dict(model=row[side], won=0, lost=0, tied=0))
            line['tied' if row['pick'] == 'tie' else 'won' if row['pick'] == side else 'lost'] += 1
    return sorted(table.values(), key=lambda line: (-line['won'], line['lost'], line['model']))


def matches(rows):
    """Each pair of models on its own. A score mixed over different opponents says little."""
    table = {}
    for row in rows:
        first, second = sorted((row['a'], row['b']))
        line = table.setdefault((first, second), dict(models=[first, second], won=[0, 0], tied=0, last=None))
        if row['pick'] == 'tie':
            line['tied'] += 1
        else:
            line['won'][line['models'].index(row[row['pick']])] += 1
        line['last'] = row['when'] if isinstance(row.get('when'), str) else line['last']
    return sorted(table.values(), key=lambda line: (-sum(line['won']) - line['tied'], line['models']))


def recent(rows):
    """The newest votes first. Questions are never saved, so there is none to show."""
    return [dict(models=[row['a'], row['b']], winner=None if row['pick'] == 'tie' else row[row['pick']],
                 when=row['when'] if isinstance(row.get('when'), str) else None) for row in rows[:-RECENT - 1:-1]]


def history(home):
    rows = results(home)
    return dict(scores=scores(rows), matches=matches(rows), recent=recent(rows))


class FaceOff:
    def __init__(self, home, *, client=None, clock=time.monotonic, flip=lambda: secrets.randbelow(2) == 1,
                 busy=lambda: False):
        self.home, self.clock, self.flip, self.busy = Path(home), clock, flip, busy
        # A large model can take minutes to load from a slow drive.
        self.client = client or Client(timeout=300)
        self.lock = threading.Lock()
        self.round = self.worker = self.cancel = None

    def installed(self):
        try:
            sizes = {row['name']: row.get('size') for row in self.client.list().get('models') or []}
        except (OllamaError, OSError, ValueError, KeyError, TypeError):
            return None
        return {tag: {**row, 'size': sizes[tag]} for tag, row in choices(self.home).items() if tag in sizes}

    def snapshot(self):
        with self.lock:
            current = self._public()
        models = self.installed() if current is None or current['phase'] in ('voted', 'failed') else None
        value = dict(round=current, **history(self.home))
        if models is not None:
            chat, test = evaluation_context.chat_model(self.home), None
            try:
                state = json.loads(storage.safe_local(self.home / '.config/argos-live/state.json').read_bytes())
                test = state.get('model')
            except (OSError, ValueError, AttributeError):
                pass
            suggested = list(dict.fromkeys(tag for tag in (chat, test, *models) if tag in models))[:2]
            value.update(models=[dict(tag=tag, size=row['size']) for tag, row in models.items()], suggested=suggested)
        elif current is None:
            value['offline'] = True
        return value

    def _public(self):
        """The round as the page may see it. Caller holds the lock."""
        if self.round is None:
            return None
        shown = {key: self.round[key] for key in ('id', 'question', 'phase')}
        shown['answers'] = [dict(text=row['text'] if row['state'] in COMPLETE else '', state=row['state'])
                            for row in self.round['answers']]
        if self.round['phase'] == 'answering':
            shown['elapsed'] = round(self.clock() - self.round['started'], 1)
        if self.round['phase'] == 'failed':
            shown['problem'] = self.round['problem']
        if self.round['phase'] == 'voted':
            shown['pick'] = self.round['pick']
            for public, row in zip(shown['answers'], self.round['answers']):
                public.update(model=row['model'], seconds=row['seconds'], tokens=row['tokens'], rate=row['rate'])
        return shown

    def start(self, question, models):
        if not isinstance(question, str) or not question.strip() or len(question) > QUESTION_LIMIT:
            raise Refused('Type a question of up to 2,000 characters.')
        if (not isinstance(models, list) or len(models) != 2 or not all(isinstance(tag, str) for tag in models)
                or models[0] == models[1]):
            raise Refused('Pick two different models.')
        available = self.installed()
        if available is None:
            raise Refused('The model server is not answering. Start the assistant in Settings, then try again.')
        if any(tag not in available for tag in models):
            raise Refused('One of those models is not installed any more. Pick another.')
        with self.lock:
            if self.worker is not None and self.worker.is_alive():
                raise Refused('The last round is still finishing. Try again in a moment.')
            self._require_no_test()
            order = list(reversed(models)) if self.flip() else list(models)
            # Both get the same room: as much as the roomier of the two has in chat.
            room = max(available[tag]['room'] for tag in models)
            self.cancel = threading.Event()
            self.round = dict(id=secrets.token_hex(8), question=question.strip(), phase='answering',
                              started=self.clock(), answers=[
                dict(model=tag, text='', state='waiting', seconds=None, tokens=None, rate=None,
                     **{**available[tag], 'room': room})
                for tag in order])
            self.worker = threading.Thread(target=self._run, args=(self.round, self.cancel), daemon=True,
                                           name='argos-face-off')
            self.worker.start()
            return self._public()

    def _require_no_test(self):
        if workload.held(self.home):
            raise Refused('A test is running, and Face-off would disturb it. Try again when it finishes.')
        if self.busy():
            raise Refused('A tune-up is running, and Face-off would disturb it. Try again when it finishes.')

    def _run(self, current, cancel):
        try:
            for row in current['answers']:
                self._require_no_test()
                self._answer(current['question'], row, cancel)
        except Exception as error:  # The page must never wait on a round that has died.
            with self.lock:
                current.update(phase='failed', problem=str(error) if isinstance(error, Refused) else
                               'You stopped this round.' if isinstance(error, Cancelled) or cancel.is_set() else
                               'One of the models could not answer, so this round does not count.')
        else:
            with self.lock:
                current['phase'] = 'ready'

    def _answer(self, question, row, cancel):
        def heard(event):
            message = event.get('message')
            text = message.get('content') if isinstance(message, dict) else None
            with self.lock:
                row['state'] = 'writing' if row['text'] or text else 'thinking'
                row['text'] += text or ''
        with self.lock:
            row['state'] = 'thinking'
        started = self.clock()
        reply = self.client.chat(row['model'], [{'role': 'user', 'content': question}], system=SYSTEM,
                                 think=row['think'], keep_alive='2m', callback=heard, cancel=cancel,
                                 options={'num_ctx': row['context'], 'num_predict': row['room']})
        final = reply['final']
        tokens, spent = final.get('eval_count'), final.get('eval_duration')
        with self.lock:
            row.update(text=reply['text'].strip(), seconds=round(self.clock() - started, 1),
                       tokens=tokens if type(tokens) is int else None,
                       rate=round(tokens / spent * 1e9, 1) if type(tokens) is int and type(spent) is int and spent > 0 else None)
            row['state'] = 'done' if final.get('done_reason') != 'length' else 'cut' if row['text'] else 'empty'

    def vote(self, round_id, pick):
        with self.lock:
            if pick not in PICKS or self.round is None or self.round['id'] != round_id or self.round['phase'] != 'ready':
                raise Refused('That round is not waiting for a vote.')
            a, b = (row['model'] for row in self.round['answers'])
            self._save(dict(a=a, b=b, pick=pick, when=datetime.now(timezone.utc).isoformat(timespec='seconds')))
            self.round.update(phase='voted', pick=pick)
            return self._public()

    def _save(self, row):
        path = storage.safe_local(self.home / SAVED)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        text = json.dumps({'rounds': [*results(self.home), row][-KEPT:]}, indent=1)
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix='.face-off-')
        try:
            with os.fdopen(handle, 'w', encoding='utf-8') as stream:
                stream.write(text)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def stop(self):
        with self.lock:
            if self.cancel is not None:
                self.cancel.set()
            return self._public()
