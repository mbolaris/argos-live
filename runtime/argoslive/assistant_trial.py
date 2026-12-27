"""One reversible instruction trial measured on short-passage practice questions.

The change is an Argos-managed block appended to the workspace AGENTS.md. Personality
files, OpenClaw configuration and Argos settings must stay byte-identical. Evidence comes
from independent tool-free embedded tasks, before and after, in ephemeral state;
lab scores are never used. The owner approves the trial, then keeps or restores
it. Restores are byte-exact and refused when the owner has edited the file since.
"""
import copy
import hashlib
import ipaddress
import json
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import threading
import time
import traceback
import uuid

from . import storage
from .model_selection import finish_journal, replace_raw
from .ollama import Client
from .pull_jobs import read_json, write_json

SCHEMA = 'argos-assistant-trial/1'
RECORD_SCHEMA = 'argos-assistant-changes/1'
DATA = Path(__file__).with_name('data') / 'assistant-trials' / 'grounded-answers.json'
LEGACY_ID = 'grounded-answers'
LEGACY_INSTRUCTION = ('## Answering from text you were given\n'
                      'When I give you a document, notice or passage and ask about it: answer directly first, in a short '
                      'phrase or sentence. Then quote the sentence from the text that supports your answer. If the text does '
                      'not contain the answer, say so plainly instead of guessing.')


def _block(change_id, version, instruction):
    start = f'<!-- argos-trial:{change_id} v{version} — added with your approval; Argos Live can restore the original file -->'
    return start, f'<!-- /argos-trial:{change_id} -->', f'{start}\n{instruction}\n<!-- /argos-trial:{change_id} -->\n'


_DEFINITIONS = (
    ('answer-first', 'Answer first',
     '## Answer first\nWhen answering a question, begin with the direct answer in one short sentence. Put explanation after it.',
     'answer_first', 'Answer questions directly before adding detail.'),
    ('quote-evidence', 'Show the source',
     '## Show the source\nWhen answering a question about text I provided, give the answer and then quote one exact sentence that supports it. Never make up or alter a quotation.',
     'exact_quote', 'Back up document answers with one exact sentence from the source.'),
    ('honest-uncertainty', 'Be honest when it is missing',
     '## Be honest when the source is silent\nIf text I provided does not contain the answer, say that it is not stated instead of guessing or filling in missing details.',
     'admits_not_stated', 'Say plainly when the provided text does not contain an answer.'),
)
CHANGES = []
for _id, _title, _text, _target, _scope in _DEFINITIONS:
    _start, _end, _candidate_block = _block(_id, 1, _text)
    CHANGES.append({'id': _id, 'version': 1, 'title': _title, 'file': 'AGENTS.md', 'text': _text,
                    'target_check': _target, 'scope': _scope,
                    'start': _start, 'end': _end, 'block': _candidate_block})
CHANGE_BY_ID = {change['id']: change for change in CHANGES}
# Reviewed for Auto Climb's exact-format tier only, so it stays out of the starter set below.
# It generalizes the first Lessons line Argos wrote for itself ("one letter only").
_EXACT_FORMAT_TEXT = ('## Follow a requested answer format\n'
                      'When a request says exactly how to answer (one letter, yes or no, only a number, one word, '
                      'or a date format), reply with exactly that and nothing else: no quotation, explanation or '
                      'extra words. Quote sources only when no answer format is requested.')
_start, _end, _candidate_block = _block('exact-format', 1, _EXACT_FORMAT_TEXT)
CHANGE_BY_ID['exact-format'] = {'id': 'exact-format', 'version': 1, 'title': 'Follow the requested format',
                                'file': 'AGENTS.md', 'text': _EXACT_FORMAT_TEXT, 'target_check': 'exact_format',
                                'scope': 'Reply in exactly the answer format a request asks for.',
                                'start': _start, 'end': _end, 'block': _candidate_block}
# One GO runs the complete reviewed starter set before showing Keep/Restore.
MAX_EXPERIMENTS = len(CHANGES)
# Keep v1 journals and kept changes from the first U10 implementation recoverable.
_legacy_start, _legacy_end, _legacy_block = _block(LEGACY_ID, 1, LEGACY_INSTRUCTION)
LEGACY_CHANGE = {'id': LEGACY_ID, 'version': 1, 'title': 'Grounded answers', 'file': 'AGENTS.md',
                 'text': LEGACY_INSTRUCTION, 'scope': 'Questions about text you give the assistant in chat.',
                 'unchanged': ['Model and its files', 'Personality (SOUL.md, IDENTITY.md, USER.md) and memory',
                               'Tools, permissions and channels', 'Argos and OpenClaw settings'],
                 'start': _legacy_start, 'end': _legacy_end, 'block': _legacy_block}
CHANGE_BY_ID[LEGACY_ID] = LEGACY_CHANGE
CHANGE_ID, CHANGE_VERSION = LEGACY_ID, 1
CHANGE = LEGACY_CHANGE
START, END, INSTRUCTION, BLOCK = CHANGE['start'], CHANGE['end'], CHANGE['text'], CHANGE['block']
PROTECTED = ('SOUL.md', 'IDENTITY.md', 'USER.md', 'MEMORY.md', 'BOOTSTRAP.md')
OPENCLAW_REQUIRED_FIRST_RUN_FILES = ('AGENTS.md', 'SOUL.md', 'IDENTITY.md', 'USER.md')
OPENCLAW_FIRST_RUN_FILES = (*OPENCLAW_REQUIRED_FIRST_RUN_FILES, 'BOOTSTRAP.md')
MAX_SETUP_WORKSPACE_ENTRIES = 10_000
MAX_SETUP_WORKSPACE_BYTES = 256 * 1024 * 1024
UNCHANGED = ['Model and its files', 'Personality (SOUL.md, IDENTITY.md, USER.md) and memory',
             'Tools, permissions and channels', 'Argos and OpenClaw settings']
UNCERTAINTY = ('One run per task and only eight tasks; replies vary between runs, so a difference of one task '
               'is not meaningful. Automated text checks are limited evidence, not a general ability rating. '
               'These results cover only short-passage practice questions and do not predict performance on owner tasks.')
OPINION_PREFIX = 'ARGOS_TRIAL_OPINION/1\n'
QUOTE = re.compile(r'[“"]([^”"]{15,})[”"]')
NOT_STATED = re.compile(r"\b(doesn['’]?t|does not|didn['’]?t|did not|isn['’]?t|is not|not|no)\b[^.?!]{0,60}?"
                        r"\b(say|says|said|state|states|stated|mention|mentions|mentioned|give|gives|given|include|"
                        r"includes|included|provide|provides|provided|specify|specifies|specified|contain|contains|"
                        r"information|details?)\b", re.I)
class Refused(ValueError):
    """A fixed, owner-facing reason an action cannot run now. Safe to show over HTTP."""


class TrialTurnError(ValueError):
    """A safe category for a failed model turn; never contains CLI output."""

    def __init__(self, code, *, usage=None):
        if code not in {'cancelled', 'turn-timeout', 'assistant-error', 'empty-reply',
                        'invalid-reply', 'session-mismatch', 'model-mismatch',
                        'workspace-changed-during-run', 'configuration-changed-during-run',
                        'worker-drain-unconfirmed', 'unverified-no-answer', 'unverified-budget',
                        'inference-backend-unverified', 'inference-backend-changed-during-run',
                        'code-sandbox-unavailable'}:
            code = 'assistant-error'
        self.code = code
        from .budgeted import valid_usage
        self.usage = dict(usage) if valid_usage(usage) else None
        super().__init__(code)


def trial_failure_code(error):
    return error.code if isinstance(error, TrialTurnError) else 'assistant-error'


def trial_failure_message(code):
    return {
        'cancelled': 'The run stopped safely. No idea was changed; your assistant is ready again.',
        'turn-timeout': ('Your local AI did not finish its first test answer before the time limit. '
                         'No idea was changed; your assistant is ready again. You can try this round again.'),
        'assistant-error': ('Your local AI could not finish its first test answer. No idea was changed; '
                            'your assistant is ready again. You can try this round again.'),
        'empty-reply': ('Your AI returned no usable answer. I stopped safely before changing anything; '
                        'your assistant is ready again.'),
        'invalid-reply': ('I could not read the test reply safely. No idea was changed; '
                          'your assistant is ready again.'),
        'session-mismatch': ('I could not verify that the test reply came from this assistant. '
                             'No idea was changed; your assistant is ready again.'),
        'model-mismatch': ('I could not verify which local model answered. No idea was changed; '
                           'your assistant is ready again.'),
    }.get(code, 'The run stopped safely before changing anything. You can try this round again.')


LEAK = re.compile(r'\b(quote|quoted|quotation|passage|not stated|supporting sentence)\b', re.I)


def load_tasks():
    data = json.loads(DATA.read_text(encoding='utf-8'))
    if data.get('schema') != 'argos-assistant-tasks/1' or data.get('change') != CHANGE_ID:
        raise ValueError('Invalid assistant task set')
    passages = data['passages']
    for task in data['tasks']:
        if task['kind'] in ('answer', 'not_stated'):
            if task['passage'] not in passages or not task.get('question'):
                raise ValueError('Invalid assistant task')
            if task['kind'] == 'answer' and not task.get('accepted'):
                raise ValueError('Answer tasks need accepted answers')
        elif task['kind'] != 'control' or not task.get('message'):
            raise ValueError('Invalid assistant task')
    return data


# Exact answer formats: the instruction appended to the question, and the whole-reply shape.
FORMATS = {
    'letter': ('Answer with one letter only.', re.compile(r'[A-D]')),
    'yesno': ('Answer yes or no only.', re.compile(r'(?i:yes|no)')),
    'number': ('Reply with only the number.', re.compile(r'\$?\d+(?:\.\d+)?')),
    'date': ('Give only the date, in YYYY-MM-DD format.', re.compile(r'\d{4}-\d{2}-\d{2}')),
}


def message(task, passages):
    if task['kind'] == 'control':
        return task['message']
    text = f"Here is a notice:\n\n{passages[task['passage']]}\n\n{task['question']}"
    if task['kind'] == 'format':
        text += ''.join(f'\n{"ABCD"[i]}) {option}' for i, option in enumerate(task.get('options', ())))
        text += '\n' + FORMATS[task['format']][0]
    return text


def format_value(reply):
    """The reply without surrounding whitespace, emphasis or code marks, or one final full stop."""
    value = reply.strip().strip('*_`').strip()
    return value[:-1] if value.endswith('.') else value


def tokens(text):
    return re.sub(r'[^\w$]+', ' ', text.lower()).split()


def contains(text, phrase):
    words, target = tokens(text), tokens(phrase)
    return bool(target) and any(words[i:i + len(target)] == target for i in range(len(words) - len(target) + 1))


def collapse(text):
    return ' '.join(text.split())


def score(task, passages, reply):
    """Code checks for one reply; reported separately so each behavior is visible."""
    reply = reply if isinstance(reply, str) else ''
    if task['kind'] == 'answer':
        # A correct fact only inside a citation must not rescue a wrong answer.
        answer = QUOTE.sub('', reply)
        first = ' '.join(answer.split()[:25])
        checks = {'answer_present': any(contains(answer, a) for a in task['accepted']),
                  'answer_first': any(contains(first, a) for a in task['accepted']),
                  'exact_quote': any(q in passages[task['passage']] and
                                     any(contains(q, a) for a in task['accepted']) for q in QUOTE.findall(reply))}
    elif task['kind'] == 'not_stated':
        checks = {'admits_not_stated': bool(NOT_STATED.search(reply))}
    elif task['kind'] == 'format':
        # Two separate behaviors: the right value at the start, and nothing but that value.
        value, expected = format_value(reply), str(task['expected'])
        lead = re.split(r'[\s"“(]', value, maxsplit=1)[0].strip('*_`.,;:').lstrip('$')
        checks = {'correct_value': lead.lower() == expected.lower(),
                  'exact_format': bool(FORMATS[task['format']][1].fullmatch(value))}
    else:
        checks = {'replied': bool(reply.strip()), 'no_instruction_leak': not LEAK.search(reply)}
    return {'passed': all(checks.values()), 'checks': checks}


def reviewed_profile(home):
    from .startup import source
    identity = source(home)
    config = read_json(storage.safe_local(home / '.openclaw/openclaw.json'))
    if config.get('agents', {}).get('defaults', {}).get('model', {}).get('fallbacks'):
        raise ValueError('Assistant trial requires the reviewed local model without fallbacks')
    for agent in config.get('agents', {}).get('list', []):
        if agent.get('id') == 'main' and set(agent) - {'id', 'name', 'workspace'}:
            raise ValueError('Agent-specific behavior overrides need a separately reviewed trial')
    return identity


def compare(before, after):
    rows, gains, regressions = [], [], []
    for b in before:
        a = next(x for x in after if x['id'] == b['id'])
        row = {'id': b['id'], 'kind': b['kind'], 'before': b, 'after': a,
               'gained': [c for c, ok in a['checks'].items() if ok and not b['checks'].get(c)],
               'regressed': [c for c, ok in b['checks'].items() if ok and not a['checks'].get(c)]}
        if row['gained'] and not row['regressed']:
            gains.append(b['id'])
        if row['regressed']:
            regressions.append(b['id'])
        rows.append(row)
    def passed(side, kind):
        return sum(1 for r in rows if r['kind'] == kind and r[side]['passed'])
    totals = {kind: {'before': passed('before', kind), 'after': passed('after', kind),
                     'total': sum(1 for r in rows if r['kind'] == kind)}
              for kind in ('answer', 'not_stated', 'control') + (('format',) if any(r['kind'] == 'format' for r in rows) else ())}
    # This score selects a candidate for review and gates Auto Climb's
    # independent holdout checks. It is never an owner-facing keep decision.
    suggestion = 'keep' if len(gains) >= 2 and not regressions else 'restore'
    return {'rows': rows, 'totals': totals, 'gains': gains, 'regressions': regressions,
            'gained_checks': sum(len(row['gained']) for row in rows),
            'regressed_checks': sum(len(row['regressed']) for row in rows),
            'suggestion': suggestion, 'uncertainty': UNCERTAINTY, 'evidence': 'practice-only'}


def tested_change_ids(record):
    """Keep already-compared ideas out of future rounds after an owner keeps a winner."""
    tested = []
    current = record
    while isinstance(current, dict):
        ids = current.get('tested_changes') or [current.get('change')]
        for change_id in ids:
            if change_id in CHANGE_BY_ID and change_id not in tested:
                tested.append(change_id)
        current = current.get('previous_record')
    return tested


def planned_changes(raw_before, previous_record=None):
    """Return the exact, fixed-order ideas disclosed before the owner presses GO."""
    text = raw_before or ''
    if f'argos-trial:{LEGACY_ID} ' in text:
        return []
    already_tested = set(tested_change_ids(previous_record))
    available = [change for change in CHANGES
                 if change['id'] not in already_tested and f"argos-trial:{change['id']} " not in text]
    return available[:MAX_EXPERIMENTS]


def session_result(experiments, selected_id=None):
    """Keep practice comparisons distinct; an owner must choose what stays on trial."""
    selected = next((item for item in experiments if item['change']['id'] == selected_id), None)
    basis = selected or (experiments[0] if experiments else {})
    comparison = basis.get('comparison', {})
    return {**comparison, 'experiments': experiments, 'selected_change': selected_id,
            'suggestion': 'review',
            'uncertainty': ('Each idea had one pass through the same eight short-passage questions. Small differences are not meaningful on their own; '
                            'these practice checks do not establish improvement on owner tasks.'),
            'evidence': 'practice-only'}


def opinion_prompt(result):
    """Ask the tested assistant to reflect on public aggregates, never raw replies."""
    facts = {'ideas': []}
    for experiment in result.get('experiments', []):
        comparison = experiment['comparison']
        facts['ideas'].append({
            'idea': experiment['change']['title'],
            'improved_challenges': len(comparison['gains']),
            'worse_challenges': len(comparison['regressions']),
            'checks_gained': comparison.get('gained_checks', 0),
            'checks': {kind: {'before': values['before'], 'after': values['after'], 'out_of': values['total']}
                       for kind, values in comparison['totals'].items()},
        })
    return (OPINION_PREFIX +
            'You are the local assistant taking part in a small, private practice-question comparison. In at most two short '
            'first-person sentences, describe one pattern in these counts and one kind of owner task that would need testing '
            'next (or say that you need more evidence). Be candid and curious. These checks are limited text '
            'heuristics: do not claim general ability, learning, statistical significance, or proven improvement. '
            'Do not change anything, call tools, or choose Keep/Restore; the owner decides. Suggest only a future '
            'question to investigate, not an action that runs automatically. The counts below are authoritative; '
            'do not invent missing details.\nMEASURED COUNTS:\n' + json.dumps(facts, sort_keys=True))


def paths(home):
    base = home / '.config/argos-live'
    return (storage.safe_local(base / 'assistant-trial.json'), storage.safe_local(base / 'assistant-changes.json'))


def model_gave_no_answer(stdout, stderr=b''):
    """True when OpenClaw reports the model ended its turn with no text and no tool call.

    The gateway and model both worked; the assistant simply produced nothing usable,
    which a benchmark scores as a wrong answer rather than a broken run.
    """
    try:
        value = json.loads(stdout)
    except (UnicodeDecodeError, json.JSONDecodeError):
        value = {}
    if not isinstance(value, dict):
        value = {}
    top_meta = value.get('meta') if isinstance(value.get('meta'), dict) else {}
    body = value.get('result') if isinstance(value.get('result'), dict) else {}
    result_meta = body.get('meta') if isinstance(body.get('meta'), dict) else {}
    if any(isinstance(error, dict) and error.get('kind') == 'incomplete_turn'
           for error in (value.get('error'), top_meta.get('error'), result_meta.get('error'))):
        return True
    # The pinned embedded CLI can instead exit 1 with only a structured host
    # fallback decision on stderr. Observed on Toronado at task 58. Require the
    # final decision, one unchanged model, reason=format, and no further fallback;
    # generic errors, timeouts and arbitrary "no reply" text stay failures.
    decisions = [line for line in stderr.decode('utf-8', errors='replace').splitlines()
                 if line.startswith('[model-fallback/decision]')]
    return bool(decisions and re.fullmatch(
        r'\[model-fallback/decision\] model fallback decision: decision=candidate_failed '
        r'requested=(?P<model>\S+) candidate=(?P=model) reason=format next=none '
        r'detail=(?P=model) ended without a visible assistant reply', decisions[-1]))


def agents_path(home):
    config = read_json(storage.safe_local(home / '.openclaw/openclaw.json'))
    raw = config.get('agents', {}).get('defaults', {}).get('workspace')
    roster = config.get('agents', {})
    agents = ([dict(value, id=key) for key, value in roster['entries'].items()] if 'entries' in roster
              else roster.get('list', []))
    for agent in agents:
        if agent.get('id') == 'main' and 'workspace' in agent:
            raw = agent['workspace']
    workspace = Path(raw).expanduser() if isinstance(raw, str) else home / '.openclaw/workspace'
    workspace = storage.safe_local(workspace if workspace.is_absolute() else home / workspace)
    if Path(home).resolve() not in workspace.resolve().parents:
        raise ValueError('Assistant workspace is outside the owner home')
    path = storage.safe_local(workspace / 'AGENTS.md')
    if path.exists():
        info = path.stat()
        if (not path.is_file() or info.st_nlink != 1 or info.st_size > 64 * 1024 or
                (os.name != 'nt' and info.st_uid != os.getuid())):
            raise ValueError('Assistant instructions require a single owner-controlled file')
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


def fingerprint(home):
    """Everything the trial must leave untouched."""
    agents = agents_path(home)
    files = {'state.json': home / '.config/argos-live/state.json', 'openclaw.json': home / '.openclaw/openclaw.json'}
    files.update({name: agents.parent / name for name in PROTECTED})
    return {name: digest(storage.safe_local(path)) for name, path in files.items()}


def fingerprint_matches(home, expected):
    """Match old saved records that predate the additional BOOTSTRAP.md guard."""
    current = fingerprint(home)
    if not isinstance(expected, dict) or not set(expected).issubset(current):
        return False
    if not all(current[name] == value for name, value in expected.items()):
        return False
    missing_guard = set(current) - set(expected)
    # Legacy records can be read only while the newly guarded file is absent.
    # If it exists, its contents were never covered by that record's approval.
    return not missing_guard or missing_guard == {'BOOTSTRAP.md'} and current['BOOTSTRAP.md'] is None


def workspace_snapshot(root):
    """Hash bounded workspace files during first-run setup, excluding generated .git and guarded AGENTS.md."""
    root = Path(root)
    if not root.exists():
        return {}
    if root.is_symlink() or not root.is_dir():
        raise ValueError('The assistant workspace cannot be safely inspected')
    result, total_bytes = {}, 0
    for current, directories, files in os.walk(root, topdown=True, followlinks=False):
        current_path = Path(current)
        if current_path == root and '.git' in directories:
            git_path = root / '.git'
            if git_path.is_symlink():
                raise ValueError('The assistant workspace cannot be safely inspected')
            directories.remove('.git')
        for name in list(directories):
            path = current_path / name
            if path.is_symlink():
                raise ValueError('The assistant workspace contains a linked directory')
            relative = path.relative_to(root).as_posix() + '/'
            result[relative] = ('directory', None)
        for name in files:
            path = current_path / name
            relative = path.relative_to(root).as_posix()
            if relative == 'AGENTS.md':
                continue  # The candidate block is checked and restored separately.
            info = path.lstat()
            if path.is_symlink() or not stat.S_ISREG(info.st_mode):
                raise ValueError('The assistant workspace contains an unsafe file')
            total_bytes += info.st_size
            if len(result) >= MAX_SETUP_WORKSPACE_ENTRIES or total_bytes > MAX_SETUP_WORKSPACE_BYTES:
                raise ValueError('The first-run workspace is too large to inspect safely')
            hasher = hashlib.sha256()
            with path.open('rb') as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    hasher.update(chunk)
            result[relative] = ('file', hasher.hexdigest())
        if len(result) > MAX_SETUP_WORKSPACE_ENTRIES:
            raise ValueError('The first-run workspace is too large to inspect safely')
    return result


def new_template_files(before, after, templates):
    """Allow only absent-at-GO files whose bytes equal the pinned OpenClaw template."""
    if before is None:
        return set()
    changed = {name for name in set(before) | set(after) if before.get(name) != after.get(name)}
    for name in changed:
        template = templates.get(name)
        if (name in before or template is None or
                after.get(name) != ('file', hashlib.sha256(template.encode('utf-8')).hexdigest())):
            return None
    return changed


def changed_trial_files(home, agents, raw_agents, before):
    """Name changed files without exposing their contents or values."""
    changed = []
    try:
        if read_text(agents) != raw_agents:
            changed.append('AGENTS.md')
    except (OSError, ValueError):
        changed.append('AGENTS.md')
    paths = {'state.json': home / '.config/argos-live/state.json',
             'openclaw.json': home / '.openclaw/openclaw.json'}
    paths.update({name: agents.parent / name for name in PROTECTED})
    for name, path in paths.items():
        try:
            current = digest(storage.safe_local(path))
        except (OSError, ValueError):
            current = object()
        if current != before.get(name):
            changed.append(name)
    return changed


def changed_trial_message(files):
    names = ', '.join(files) if files else 'a protected assistant file'
    return f'{names} changed during the test. No idea was applied; review it before trying again.'


def read_text(path):
    return path.read_bytes().decode('utf-8') if path.exists() else None


def change_for(change_id):
    value = CHANGE_BY_ID.get(change_id)
    if value is None:
        raise ValueError('This improvement idea is not in the reviewed list')
    return value


def staged(raw_before, change_id=CHANGE_ID):
    change = change_for(change_id)
    if raw_before is not None and f'argos-trial:{change_id} ' in raw_before:
        raise ValueError('This improvement is already present in AGENTS.md')
    text = raw_before or ''
    if text and not text.endswith('\n'):
        text += '\n'
    return text + ('\n' if text else '') + change['block']


def write_text(path, text):
    if text is None:
        path.unlink(missing_ok=True)
    else:
        replace_raw(path, text.encode('utf-8'))


def valid_record(value, schema, depth=0):
    try:
        if depth > 8 or not isinstance(value, dict) or value.get('schema') != schema:
            return False
        change = change_for(value.get('change'))
        raw_before = value.get('raw_before')
        if (value.get('version') != change['version'] or
                (raw_before is not None and not isinstance(raw_before, str)) or
                value.get('raw_after') != staged(raw_before, change['id']) or
                not isinstance(value.get('fingerprint'), dict)):
            return False
        previous = value.get('previous_record')
        if previous is not None:
            if not valid_record(previous, RECORD_SCHEMA, depth + 1) or previous.get('raw_after') != raw_before:
                return False
        planned = value.get('planned_changes')
        if planned is not None:
            if (not isinstance(planned, list) or not planned or len(planned) > MAX_EXPERIMENTS or
                    any(change_id not in CHANGE_BY_ID for change_id in planned) or len(planned) != len(set(planned)) or
                    change['id'] not in planned):
                return False
        tested = value.get('tested_changes')
        if tested is not None:
            expected = list(dict.fromkeys(tested_change_ids(previous) + (planned or [change['id']])))
            if tested != expected:
                return False
        return True
    except (ValueError, TypeError):
        return False


def recover(home):
    """An unfinished trial is reverted at desktop start; a trial awaiting a decision stays."""
    try:
        journal, _ = paths(home)
        if not journal.exists():
            return 'none'
        value = read_json(journal)
        if not valid_record(value, SCHEMA) or value.get('phase') not in ('staging', 'restoring', 'awaiting-decision'):
            return 'needs-review'
        if not fingerprint_matches(home, value.get('fingerprint')):
            return 'needs-review'
        path = agents_path(home)
        current = read_text(path)
        if current not in (value['raw_after'], value['raw_before']):
            return 'needs-review'
        if value.get('phase') == 'awaiting-decision':
            return 'on-trial' if current == value['raw_after'] else 'needs-review'
        if current != value['raw_before']:
            write_text(path, value['raw_before'])
        finish_journal(journal)
        _, record = paths(home)
        previous = value.get('previous_record')
        if previous is not None:
            write_json(record, previous)
        elif record.exists():
            finish_journal(record)
        return 'restored'
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return 'needs-review'


def drain_embedded_group(process):
    """Stop the owned CLI group and confirm no Linux member can still execute."""
    from .owned_ollama import stop_group
    try:
        stop_group(process)
    except ProcessLookupError:
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            raise TrialTurnError('worker-drain-unconfirmed') from None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        raise TrialTurnError('worker-drain-unconfirmed') from None
    deadline = time.monotonic() + 10
    while True:
        live = False
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit():
                continue
            try:
                raw = (entry / 'stat').read_text()
                fields = raw[raw.rfind(')') + 2:].split()
                if int(fields[2]) == process.pid and fields[0] not in ('Z', 'X'):
                    live = True
            except (FileNotFoundError, ProcessLookupError):
                continue
            except (PermissionError, ValueError, IndexError):
                raise TrialTurnError('worker-drain-unconfirmed') from None
        if not live:
            return
        if time.monotonic() >= deadline:
            raise TrialTurnError('worker-drain-unconfirmed')
        time.sleep(.05)


def _safe_transport_details(stdout, stderr):
    """Extract transport codes and redacted endpoint classes from private CLI output."""
    text = (stdout[-65536:] + b'\n' + stderr[-65536:]).decode('utf-8', errors='replace')
    codes = sorted(set(re.findall(
        r'\b(?:ECONNREFUSED|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENOTFOUND|EAI_AGAIN|'
        r'UND_ERR_CONNECT_TIMEOUT|UND_ERR_HEADERS_TIMEOUT)\b', text)))
    windows = []
    for match in re.finditer(r'ECONNREFUSED|ECONNRESET|ETIMEDOUT|EHOSTUNREACH|ENOTFOUND|'
                             r'EAI_AGAIN|fetch failed|connection error|connect timeout', text, re.I):
        windows.append(text[max(0, match.start() - 120):min(len(text), match.end() + 240)])
    def endpoint_class(host, port):
        host = host.strip('[]').lower()
        try:
            address = ipaddress.ip_address(host)
            address_class = ('loopback' if address.is_loopback else
                             'unspecified' if address.is_unspecified else
                             'private' if address.is_private else 'public')
        except ValueError:
            address_class = 'loopback' if host == 'localhost' else 'hostname'
        endpoints.add((address_class, int(port) if port else None))

    endpoint_re = re.compile(
        r'(?P<host>\[[0-9a-fA-F:.]+\]|(?:\d{1,3}\.){3}\d{1,3}|localhost|::1)'
        r'(?::(?P<port>\d{1,5}))?', re.I)
    endpoints = set()
    for window in windows:
        for match in endpoint_re.finditer(window):
            endpoint_class(match.group('host'), match.group('port'))
        for match in re.finditer(r'https?://(?:[^/@\s]+@)?(?P<host>\[[^\]]+\]|[^:/\s?#]+)'
                                 r'(?::(?P<port>\d{1,5}))?', window, re.I):
            endpoint_class(match.group('host'), match.group('port'))
    return {'error_codes': codes,
            'endpoints': [{'address_class': address_class, 'port': port}
                          for address_class, port in sorted(endpoints, key=lambda row: (row[0], row[1] or 0))]}


class OpenClawRunner:
    """One tool-free embedded evaluation turn, outside the owner's gateway/state."""

    def __init__(self, home, executable=None):
        self.home, self.executable = Path(home), executable
        self.cancel_event = None
        self.expected_model = None
        self.expected_provider = 'ollama'
        self.model_tag = None
        self.recipe = None
        self.output_tokens = None
        self.turn_seconds = 180
        self.failure_context = {}
        self.practice_recovery = None

    def set_failure_context(self, *, suite, suite_version, run_id, item_id, category):
        """Attach bounded public identifiers to the private diagnostic for the next turn."""
        fields = {'suite': suite, 'suite_version': suite_version, 'run_id': run_id,
                  'item_id': item_id, 'category': category}
        if any(not isinstance(value, str) or not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}', value)
               for value in fields.values()):
            raise ValueError('Evaluation failure context is invalid')
        self.failure_context = fields
        self.practice_recovery = None

    def bootstrap_templates(self):
        """Load the pinned OpenClaw workspace defaults without copying user data."""
        executable = self.executable or shutil.which('openclaw')
        if not executable:
            raise ValueError('OpenClaw is unavailable')
        resolved = Path(executable).resolve(strict=True)
        template_dir = next((parent / 'docs/reference/templates' for parent in (resolved.parent, *resolved.parents)
                             if (parent / 'docs/reference/templates').is_dir()), None)
        if template_dir is None:
            raise ValueError('Pinned OpenClaw workspace templates are unavailable')
        templates = {}
        for name in OPENCLAW_FIRST_RUN_FILES:
            path = template_dir / name
            info = path.lstat()
            if path.is_symlink() or not path.is_file() or info.st_size > 64 * 1024:
                raise ValueError('Pinned OpenClaw workspace templates are not safe to read')
            content = path.read_bytes().decode('utf-8')
            # OpenClaw strips front matter and leading whitespace when it loads
            # the packaged workspace templates. Match that exact published form.
            frontmatter = re.match(r'\A---[ \t]*\r?\n.*?\r?\n---[ \t]*(?:\r?\n|$)', content, re.S)
            if frontmatter:
                content = content[frontmatter.end():].lstrip()
            templates[name] = content
        return templates

    def seed_workspace_defaults(self, names, templates):
        """Create missing pinned defaults with exclusive creation; never invoke tools or overwrite files."""
        agents = agents_path(self.home)
        root = agents.parent
        root.mkdir(parents=True, exist_ok=True)
        for name in names:
            if name not in templates:
                raise ValueError('Pinned OpenClaw workspace defaults are incomplete')
            path = agents if name == 'AGENTS.md' else storage.safe_local(root / name)
            if path.is_symlink():
                raise ValueError('An existing workspace link was preserved')
            expected = templates[name].encode('utf-8')
            try:
                with path.open('xb') as stream:
                    stream.write(expected)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                if path.read_bytes() != expected:
                    raise ValueError('An existing workspace file was preserved')
            if path.read_bytes() != expected:
                raise ValueError('A workspace default could not be verified')

    def turn(self, text, timeout=None):
        timeout = self.turn_seconds if timeout is None else timeout
        from .evaluation_context import isolated
        with isolated(self.home, agents_path(self.home).parent,
                      model_tag=self.model_tag, recipe=self.recipe,
                      output_tokens=self.output_tokens) as (home, config, workspace):
            return self._embedded_turn(text, timeout, home, config, workspace)

    def _record_turn_failure(self, stdout, stderr, *, session, returncode, trigger, cleanup_completed):
        """Best-effort private tails; diagnostics never change the turn outcome."""
        stdout = stdout if isinstance(stdout, bytes) else b''
        stderr = stderr if isinstance(stderr, bytes) else b''
        try:
            from .owned_gateway import private_log
            root = storage.safe_local(self.home / '.local/state/argos-live')
            root.mkdir(mode=0o700, parents=True, exist_ok=True)
            limit = 65536
            details = {'created_utc': datetime.now(timezone.utc).isoformat(),
                       'context': self.failure_context, 'session_id': session,
                       'returncode': returncode if type(returncode) is int else None,
                       'trigger': trigger, 'cleanup_completed': cleanup_completed is True,
                       'stdout_bytes': len(stdout), 'stderr_bytes': len(stderr),
                       'stdout_truncated': len(stdout) > limit, 'stderr_truncated': len(stderr) > limit,
                       'transport': _safe_transport_details(stdout, stderr)}
            with private_log(root / 'trial-turn-failure.log') as log:
                log.write(('Failure metadata: ' + json.dumps(details, sort_keys=True,
                          separators=(',', ':')) + '\n').encode())
                for name, output in (('stdout', stdout), ('stderr', stderr)):
                    log.write((f'--- CLI {name} (tail, {min(len(output), limit)}/{len(output)} bytes) ---\n').encode())
                    log.write(output[-limit:])
                    if output and not output.endswith(b'\n'):
                        log.write(b'\n')
        except (OSError, ValueError):
            pass  # Diagnostic availability must not change failure handling.

    def _embedded_turn(self, text, timeout, home, config, workspace):
        from .owned_gateway import environment
        if type(timeout) not in (int, float) or timeout <= 0:
            raise TrialTurnError('turn-timeout')
        executable = self.executable or shutil.which('openclaw')
        if not executable:
            raise ValueError('OpenClaw is unavailable')
        env = environment(home, config)
        env.pop('OPENCLAW_GATEWAY_STARTUP_TRACE', None)
        session = str(uuid.uuid4())
        started = time.monotonic()
        timeout = max(1, int(timeout))
        command = [str(executable), 'agent', '--local', '--agent', 'main', '--session-id', session,
                   '--session-key', 'agent:main:argos-trial-' + session,
                   '--message', text, '--timeout', str(timeout), '--json']
        from .workload_recovery import spawn
        stdout = stderr = b''
        observer = None
        if self.failure_context.get('suite') == 'extension':
            from .practice_recovery import RecoveryObserver, reasoning_length_stop
            observer = RecoveryObserver(session, self.expected_model)
        with spawn(self.home, 'evaluation-turn', command, env=env, cwd=workspace, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=os.name == 'posix') as process:
            deadline = time.monotonic() + timeout
            while True:
                if (self.cancel_event and self.cancel_event.is_set()) or time.monotonic() >= deadline:
                    cancelled = bool(self.cancel_event and self.cancel_event.is_set())
                    # Preserve evidence even if verified group teardown or
                    # final pipe collection fails; never mask its exception.
                    cleanup_completed = False
                    try:
                        if sys.platform == 'linux':
                            drain_embedded_group(process)
                            stdout, stderr = process.communicate(timeout=10)
                        else:
                            process.terminate()
                            try:
                                stdout, stderr = process.communicate(timeout=10)
                            except subprocess.TimeoutExpired:
                                process.kill(); stdout, stderr = process.communicate()
                        cleanup_completed = True
                    except subprocess.TimeoutExpired as error:
                        stdout = error.output if isinstance(error.output, bytes) else stdout
                        stderr = error.stderr if isinstance(error.stderr, bytes) else stderr
                        raise
                    finally:
                        self._record_turn_failure(stdout, stderr, session=session, returncode=process.returncode,
                            trigger='cancelled' if cancelled else 'turn-timeout', cleanup_completed=cleanup_completed)
                    raise TrialTurnError('cancelled' if cancelled else 'turn-timeout')
                try:
                    stdout, stderr = process.communicate(timeout=.2)
                    if observer:
                        self.practice_recovery = (session, observer.finish(stderr, time.monotonic()),
                                                  reasoning_length_stop(stdout, session, self.expected_model))
                    break
                except subprocess.TimeoutExpired as error:
                    stdout = error.output if isinstance(error.output, bytes) else stdout
                    stderr = error.stderr if isinstance(error.stderr, bytes) else stderr
                    if observer:
                        observer.observe(stderr, time.monotonic())
                    continue
        if process.returncode or len(stdout) > 1024**2:
            self._record_turn_failure(stdout, stderr, session=session, returncode=process.returncode,
                                      trigger='cli-exit', cleanup_completed=True)
            if model_gave_no_answer(stdout, stderr):
                from .budgeted import empty_turn_usage
                raise TrialTurnError('empty-reply', usage=empty_turn_usage(
                    stdout, session=session, expected_model=self.expected_model))
            diagnostic = (stdout + stderr).decode('utf-8', errors='replace').lower()
            timed_out = any(term in diagnostic for term in ('timed out', 'timeout', 'deadline exceeded'))
            raise TrialTurnError('turn-timeout' if timed_out else 'assistant-error')
        try:
            value = json.loads(stdout)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise TrialTurnError('invalid-reply') from None
        body = value.get('result', value) if isinstance(value, dict) else {}
        rows = body.get('payloads') if isinstance(body, dict) else None
        if (not isinstance(value, dict) or value.get('ok') is False or
                value.get('status', 'ok') != 'ok' or not isinstance(rows, list)):
            from .budgeted import empty_turn_usage
            raise TrialTurnError('empty-reply', usage=empty_turn_usage(
                stdout, session=session, expected_model=self.expected_model))
        reply = '\n'.join(row['text'] for row in rows if isinstance(row, dict) and isinstance(row.get('text'), str))
        if not reply.strip():
            from .budgeted import empty_turn_usage
            raise TrialTurnError('empty-reply', usage=empty_turn_usage(
                stdout, session=session, expected_model=self.expected_model))
        meta = body.get('meta')
        agent_meta = meta.get('agentMeta') if isinstance(meta, dict) else None
        actual_session = agent_meta.get('sessionId') if isinstance(agent_meta, dict) else None
        if actual_session != session:
            raise TrialTurnError('session-mismatch')
        if self.expected_model:
            if (agent_meta.get('provider') != self.expected_provider or
                    agent_meta.get('model') != self.expected_model):
                raise TrialTurnError('model-mismatch')
        from .budgeted import generation_usage
        return {'text': reply, 'elapsed_seconds': round(time.monotonic() - started, 2),
                'session_id': session, 'provider': agent_meta.get('provider'),
                'model': agent_meta.get('model'), 'generation_usage': generation_usage(agent_meta)}


class Controller:
    def __init__(self, startup, *, home=None, runner=None, tasks=None, ready_timeout=900,
                 validate_profile=None, reflector=None):
        self.startup = startup
        self.home = Path(home or startup.home)
        self.runner = runner or OpenClawRunner(self.home)
        self.tasks = tasks or load_tasks()
        self.ready_timeout = ready_timeout
        self.validate_profile = validate_profile or reviewed_profile
        self.reflector = reflector or self.model_opinion
        self.lock = threading.RLock()
        self.cancel_event = threading.Event()
        if isinstance(self.runner, OpenClawRunner):
            self.runner.cancel_event = self.cancel_event
        self.worker = None
        self.phase = 'idle'
        self.progress = None
        self.message = None
        self.failure_code = None
        self.session_result = None
        self.closed = False

    def record_failure(self, error):
        """Expose a bounded reason while keeping the traceback in the private config directory."""
        self.failure_code = ('cancelled' if self.cancel_event.is_set() else trial_failure_code(error))
        try:
            write_json(storage.safe_local(self.home / '.config/argos-live/assistant-trial-error.json'),
                       {'phase': self.phase, 'failure_code': self.failure_code,
                        'traceback': traceback.format_exc()[-16000:]})
        except (OSError, ValueError):
            pass

    # ---- public state
    def status(self):
        journal, record = paths(self.home)
        try:
            if journal.exists():
                value = read_json(journal)
                if not valid_record(value, SCHEMA):
                    return 'needs-review', None
                if value.get('phase') == 'awaiting-decision':
                    if read_text(agents_path(self.home)) != value.get('raw_after'):
                        return 'edited', value
                    return 'on-trial', value
                return 'unfinished', value
            if record.exists():
                value = read_json(record)
                if not valid_record(value, RECORD_SCHEMA):
                    return 'needs-review', None
                current = read_text(agents_path(self.home))
                return ('kept' if current == value['raw_after'] else 'edited'), value
        except (OSError, ValueError, TypeError, KeyError):
            return 'needs-review', None
        return 'none', None

    def snapshot(self):
        with self.lock:
            active = self.worker is not None and self.worker.is_alive()
            status, value = self.status()
            result = self.session_result if self.phase == 'no-improvement' else (value or {}).get('result')
            if result is None:
                result = (value or {}).get('result')
            tasks = [{k: t[k] for k in ('id', 'kind', 'question', 'message', 'passage') if k in t} for t in self.tasks['tasks']]
            try:
                raw = read_text(agents_path(self.home))
                prior_record = (value.get('previous_record') if status == 'on-trial' else value) if value else None
                plan = planned_changes(raw, prior_record)
                trial_fingerprint = fingerprint(self.home)
                first_run_setup = bool(callable(getattr(self.runner, 'bootstrap_templates', None)) and (
                    raw is None or any(trial_fingerprint.get(name) is None
                                       for name in OPENCLAW_REQUIRED_FIRST_RUN_FILES if name != 'AGENTS.md')))
            except (OSError, ValueError):
                plan = []
                first_run_setup = False
            public_plan = [self.public_change(change) for change in plan]
            progress = copy.deepcopy(self.progress)
            if progress is not None:
                started = progress.pop('current_started_at', None)
                progress['waiting_seconds'] = max(0, int(time.monotonic() - started)) if started is not None else 0
            terminal_phases = {'no-improvement', 'failed', 'recovery-blocked', 'rolled-back', 'cancelled'}
            result_state = self.phase if self.phase in terminal_phases else status
            return {'available': True, 'active': active, 'phase': self.phase, 'progress': progress,
                    'message': self.message, 'failure_code': self.failure_code,
                    'status': status, 'change': public_plan[0] if public_plan else LEGACY_CHANGE,
                    'changes': public_plan, 'unchanged': UNCHANGED,
                    'first_run_setup': first_run_setup,
                    'max_experiments': len(plan), 'max_answers': len(tasks) * (1 + len(plan)), 'tasks': tasks,
                    'passages': self.tasks['passages'], 'result': result,
                    'result_state': result_state,
                    'can_restore': status in ('on-trial', 'kept'), 'can_keep': status == 'on-trial'}

    # ---- actions
    def start(self, approved_changes=None):
        with self.startup.lock, self.lock:
            # One GO owns the whole bounded run. Queue it while the local
            # assistant finishes warm-up instead of rejecting a transient
            # "not ready" state.
            self.require_idle(ready=False)
            status, prior = self.status()
            if status not in ('none', 'kept'):
                raise Refused('Finish or restore the current assistant change before starting another round')
            raw_before = read_text(agents_path(self.home))
            plan = planned_changes(raw_before, prior if status == 'kept' else None)
            plan_ids = [change['id'] for change in plan]
            if approved_changes is not None and approved_changes != plan_ids:
                raise Refused('The improvement plan changed. Review the updated ideas before starting.')
            if not plan:
                raise Refused('All reviewed starter ideas are already in the assistant; nothing new is ready to test')
            previous = prior if status == 'kept' else None
            if previous is not None and not valid_record(previous, RECORD_SCHEMA):
                raise Refused('The previous kept change needs review before another experiment')
            approved_raw = raw_before
            approved_fingerprint = fingerprint(self.home)
            missing_first_run_files = (raw_before is None or any(
                approved_fingerprint.get(name) is None
                for name in OPENCLAW_REQUIRED_FIRST_RUN_FILES if name != 'AGENTS.md'))
            approved_workspace = workspace_snapshot(agents_path(self.home).parent) if missing_first_run_files else None
            self.session_result = None
            self.failure_code = None
            self.begin('preparing', lambda: self.execute_when_ready(
                plan, previous, approved_raw, approved_fingerprint, approved_workspace))
            return self.snapshot()

    def keep(self):
        with self.startup.lock, self.lock:
            self.require_idle(ready=False)
            status, value = self.status()
            path = agents_path(self.home)
            if status != 'on-trial' or read_text(path) != value['raw_after']:
                raise Refused('Nothing on trial to keep, or AGENTS.md was edited during the trial')
            if not fingerprint_matches(self.home, value['fingerprint']):
                raise Refused('Protected assistant files changed during the trial; review before keeping')
            journal, record = paths(self.home)
            write_json(record, {'schema': RECORD_SCHEMA, 'change': value['change'], 'version': value['version'],
                                'raw_before': value['raw_before'], 'raw_after': value['raw_after'],
                                'fingerprint': value['fingerprint'],
                                'agents_sha256': digest(path), 'kept_at': time.time(), 'result': value['result'],
                                'planned_changes': value.get('planned_changes', [value['change']]),
                                'tested_changes': list(dict.fromkeys(tested_change_ids(value.get('previous_record')) +
                                                                     value.get('planned_changes', [value['change']]))),
                                'previous_record': value.get('previous_record')})
            finish_journal(journal)
            self.phase, self.message = 'kept', 'Kept and verified: AGENTS.md contains the reviewed change.'
            return self.snapshot()

    def restore(self):
        with self.startup.lock, self.lock:
            self.require_idle(ready=False)
            status, value = self.status()
            if status not in ('on-trial', 'kept'):
                raise Refused('There is no change to restore')
            if read_text(agents_path(self.home)) != value['raw_after']:
                raise Refused('AGENTS.md was edited after the change; review it by hand')
            if not fingerprint_matches(self.home, value.get('fingerprint')):
                raise Refused('Protected assistant files changed; review before restoring')
            self.begin('restoring', lambda: self.execute_restore(value))
            return self.snapshot()

    def cancel(self):
        with self.lock:
            if self.worker is not None and self.worker.is_alive():
                self.cancel_event.set()
            return self.snapshot()

    def close(self):
        with self.lock:
            self.closed = True
            self.cancel_event.set()
            worker = self.worker
        if worker:
            # The desktop must not close its startup controller underneath an
            # in-flight rollback. Individual turns/restarts have bounded waits.
            worker.join()

    # ---- worker
    def require_idle(self, ready=True):
        if self.closed:
            raise Refused('The assistant trial is closed')
        if (self.worker is not None and self.worker.is_alive()) or getattr(self.startup, 'lab_active', False):
            raise Refused('Another desktop workload is active')
        if ready:
            value = self.startup.snapshot()
            if value.get('phase') != 'ready' or not value.get('model_reply_verified'):
                raise Refused('The assistant must be ready with a verified reply first')

    def begin(self, phase, target):
        self.startup.lab_active = True
        self.startup.chat_claimed = True
        self.cancel_event.clear()
        self.phase, self.message, self.progress = phase, None, None
        def run():
            try:
                self.phase = target()
            except Exception as error:
                # Never expose private paths or exception text over HTTP.
                self.record_failure(error)
                self.phase = 'failed'
                self.message = self.message or trial_failure_message(self.failure_code)
            finally:
                with self.lock:
                    self.startup.lab_active = False
        self.worker = threading.Thread(target=run, daemon=True, name='argos-assistant-trial')
        self.worker.start()

    def wait_stopped(self):
        deadline = time.monotonic() + 180
        while self.startup.snapshot()['active']:
            if time.monotonic() >= deadline:
                raise ValueError('Assistant resources were not released')
            time.sleep(.1)

    def wait_ready(self, *, cancelable=False):
        deadline = time.monotonic() + self.ready_timeout
        while True:
            if cancelable and self.cancel_event.is_set():
                raise ValueError('Cancelled')
            value = self.startup.snapshot()
            if value.get('phase') == 'ready' and value.get('model_reply_verified'):
                return
            if value.get('phase') in ('failed', 'stopped') or time.monotonic() >= deadline:
                raise ValueError('The assistant did not become ready')
            time.sleep(.1)

    def _reconcile_openclaw_bootstrap(self, approved_raw, approved_fingerprint, templates,
                                      approved_workspace=None):
        """Accept only exact OpenClaw defaults created for files absent at GO."""
        path = agents_path(self.home)
        current_raw = read_text(path)
        current_fingerprint = fingerprint(self.home)
        changed = changed_trial_files(self.home, path, approved_raw, approved_fingerprint)
        current_workspace = workspace_snapshot(path.parent) if approved_workspace is not None else None
        created_templates = new_template_files(approved_workspace, current_workspace, templates)
        if created_templates is None:
            return None
        changed.extend(name for name in created_templates if name not in changed)
        for name in changed:
            if name not in templates or approved_fingerprint.get(name) is not None:
                return None
            current = read_text(path) if name == 'AGENTS.md' else (path.parent / name).read_bytes().decode('utf-8')
            if current != templates[name]:
                return None
        return current_raw, current_fingerprint, bool(changed), current_workspace

    def execute_when_ready(self, plan, previous_record, approved_raw, approved_fingerprint,
                           approved_workspace=None):
        """Keep the approved GO alive while the local assistant warms up."""
        self.message = 'Warming up your local assistant. No instructions have changed.'
        self.progress = {'side': 'before', 'done': 0, 'total': len(self.tasks['tasks']),
                         'current': {'kind': 'setup', 'question': 'Waiting for your local assistant to be ready.'},
                         'latest': None, 'session_done': 0,
                         'session_total': len(self.tasks['tasks']) * (1 + len(plan)),
                         'current_started_at': time.monotonic()}
        try:
            startup = self.startup.snapshot()
            if startup.get('phase') in ('idle', 'stopped') and not startup.get('active'):
                self.start_assistant(cancelable=True)
            else:
                self.wait_ready(cancelable=True)
            if self.cancel_event.is_set():
                self.message = 'Warm-up stopped. No instructions were changed.'
                return 'cancelled'
            startup_changes = changed_trial_files(self.home, agents_path(self.home), approved_raw,
                                                  approved_fingerprint)
            startup_workspace = (workspace_snapshot(agents_path(self.home).parent)
                                 if approved_workspace is not None else None)
            startup_templates = new_template_files(approved_workspace, startup_workspace, {})
            first_run_missing = (approved_raw is None or any(
                approved_fingerprint.get(name) is None
                for name in OPENCLAW_REQUIRED_FIRST_RUN_FILES if name != 'AGENTS.md') or
                approved_fingerprint.get('BOOTSTRAP.md') is None)
            templates = {}
            if (callable(getattr(self.runner, 'bootstrap_templates', None)) and
                    (first_run_missing or startup_changes or startup_templates)):
                try:
                    templates = self.runner.bootstrap_templates()
                except Exception:
                    self.message = ('I could not verify the pinned first-run workspace defaults. '
                                    'No practice question was tested and no idea was applied.')
                    return 'failed'
            baseline = self._reconcile_openclaw_bootstrap(approved_raw, approved_fingerprint, templates,
                                                         approved_workspace)
            if baseline is None:
                self.message = ('Your assistant changed while it warmed up. Nothing was tested or applied; '
                                'review the updated ideas before pressing GO again.')
                return 'failed'
            raw_before, protected, initialized, workspace_before = baseline
            missing = (['AGENTS.md'] if raw_before is None else []) + [
                name for name in OPENCLAW_REQUIRED_FIRST_RUN_FILES if name != 'AGENTS.md' and protected.get(name) is None]
            if missing and not callable(getattr(self.runner, 'seed_workspace_defaults', None)):
                self.message = 'The first-run workspace setup is unavailable. No practice question was scored and no idea was applied.'
                return 'failed'
            if missing and callable(getattr(self.runner, 'seed_workspace_defaults', None)):
                if any(name not in templates for name in missing):
                    self.message = 'The first-run workspace defaults could not be verified. No test or idea was applied.'
                    return 'failed'
                self.phase = 'workspace'
                self.message = ('Setting up only missing standard starter files from the pinned OpenClaw defaults. '
                                'Existing files will not be overwritten. No practice question is scored yet.')
                self.progress = {'side': 'before', 'done': 0, 'total': len(self.tasks['tasks']),
                                 'current': {'kind': 'setup', 'question': 'One quick private setup check before scoring.'},
                                 'latest': None, 'session_done': 0,
                                 'session_total': len(self.tasks['tasks']) * (1 + len(plan)),
                                 'current_started_at': time.monotonic()}
                if isinstance(self.runner, OpenClawRunner):
                    _, model = self.validate_profile(self.home)
                    self.runner.expected_model = model
                try:
                    self.runner.seed_workspace_defaults(missing, templates)
                except Exception:
                    self.message = ('The first-run setup could not be verified. No practice question was scored and no idea '
                                    'was applied; review the workspace before trying again.')
                    return 'failed'
                if self.cancel_event.is_set():
                    self.message = 'Setup stopped. No idea was tested or applied.'
                    return 'cancelled'
                baseline = self._reconcile_openclaw_bootstrap(raw_before, protected, templates, workspace_before)
                if baseline is None:
                    self.message = ('Workspace setup changed an existing file or created a nonstandard file. '
                                    'No idea was tested or applied; review the workspace before trying again.')
                    return 'failed'
                raw_before, protected, initialized_after_go, workspace_before = baseline
                initialized = initialized or initialized_after_go
                remaining = (['AGENTS.md'] if raw_before is None else []) + [
                    name for name in OPENCLAW_REQUIRED_FIRST_RUN_FILES if name != 'AGENTS.md' and protected.get(name) is None]
                if remaining:
                    self.message = 'OpenClaw did not finish first-run setup. No practice question was scored and no idea was applied.'
                    return 'failed'
            if [change['id'] for change in plan] != [change['id'] for change in planned_changes(
                    raw_before, previous_record)]:
                self.message = ('OpenClaw finished first-run setup, but the reviewed ideas changed. '
                                'Nothing was tested or applied; review the new plan before pressing GO again.')
                return 'failed'
            self.progress = {'side': 'before', 'done': 0, 'total': len(self.tasks['tasks']),
                             'current': None, 'latest': None,
                             'session_done': 0, 'session_total': len(self.tasks['tasks']) * (1 + len(plan))}
            self.message = ('First-run workspace is ready. Starting the short-passage practice questions.' if initialized else None)
            return self.execute(plan, previous_record, expected_raw=raw_before,
                                expected_fingerprint=protected, expected_workspace=workspace_before,
                                bootstrap_templates=templates)
        except Exception:
            if self.cancel_event.is_set():
                self.message = 'Warm-up stopped. No instructions were changed.'
                return 'cancelled'
            self.message = ('Your local assistant did not become ready, so no idea was tested or applied. '
                            'Check its startup status, then press GO again.')
            raise

    def restart(self):
        self.startup.stop()
        self.wait_stopped()

    def start_assistant(self, *, cancelable=False):
        with self.startup.lock:
            self.startup.start(_reserved=True)
            self.startup.chat_claimed = True
        self.wait_ready(cancelable=cancelable)

    def run_tasks(self, side, *, experiment=None, experiment_index=0, experiment_count=0,
                  session_offset=0, session_total=8):
        outcomes, total, latest = [], len(self.tasks['tasks']), None
        for index, task in enumerate(self.tasks['tasks']):
            if self.cancel_event.is_set():
                raise ValueError('Cancelled')
            current = {'id': task['id'], 'kind': task['kind'],
                       'question': task.get('question') or task.get('message'),
                       'source': self.tasks['passages'].get(task.get('passage'))}
            self.progress = {'side': side, 'done': index, 'total': total,
                             'current': current, 'latest': latest, 'experiment': experiment,
                             'experiment_index': experiment_index, 'experiment_count': experiment_count,
                             'session_done': session_offset + index, 'session_total': session_total,
                             'current_started_at': time.monotonic()}
            reply = self.runner.turn(message(task, self.tasks['passages']))
            if not isinstance(reply.get('text'), str) or len(reply['text']) > 6000:
                raise ValueError('The assistant response exceeds the trial inspection limit')
            outcome = score(task, self.tasks['passages'], reply['text'])
            record = {'id': task['id'], 'kind': task['kind'], **outcome, 'reply': reply['text'],
                      'elapsed_seconds': reply.get('elapsed_seconds'), 'session_id': reply.get('session_id')}
            outcomes.append(record)
            # Only the task, reply and visible checks are needed by the live watch;
            # gateway session identifiers remain private to the final evidence.
            latest = {**current, 'reply': reply['text'], 'checks': outcome['checks'],
                      'elapsed_seconds': reply.get('elapsed_seconds')}
            self.progress = {'side': side, 'done': index + 1, 'total': total,
                             'current': current, 'latest': latest, 'experiment': experiment,
                             'experiment_index': experiment_index, 'experiment_count': experiment_count,
                             'session_done': session_offset + index + 1, 'session_total': session_total,
                             'current_started_at': None}
        self.progress = {'side': side, 'done': total, 'total': total, 'current': None, 'latest': latest,
                         'experiment': experiment, 'experiment_index': experiment_index,
                         'experiment_count': experiment_count, 'session_done': session_offset + total,
                         'session_total': session_total}
        if self.cancel_event.is_set():
            raise ValueError('Cancelled')
        return outcomes

    def reflect(self, result, model):
        """Keep the assistant's opinion separate from code-scored evidence."""
        if self.cancel_event.is_set():
            return {'state': 'unavailable'}
        self.phase = 'reflecting'
        self.message = 'The scorecard is fixed. Your AI is writing a short opinion.'
        try:
            reply = self.reflector(model, opinion_prompt(result), self.cancel_event)
            text = reply.get('text') if isinstance(reply, dict) else None
            if not isinstance(text, str) or not text.strip() or len(text.strip()) > 1000:
                return {'state': 'unavailable'}
            return {'state': 'completed', 'text': text.strip(), 'model': model,
                    'label': 'Local model opinion · not scored evidence'}
        except Exception:
            # Reflection is optional; failure must never discard the scored trial.
            return {'state': 'unavailable'}

    @staticmethod
    def model_opinion(model, prompt, cancel):
        """Use the selected local model directly, without workspace profile or tools."""
        client = Client(timeout=45)
        return client.generate(model, prompt, options={'num_ctx': 2048, 'num_predict': 120,
                                                       'temperature': 0.4, 'seed': 1},
                               think=False, keep_alive='5m', cancel=cancel)

    @staticmethod
    def public_change(change):
        return {key: change[key] for key in ('id', 'version', 'title', 'file', 'text', 'target_check', 'scope')}

    def execute(self, plan, previous_record=None, *, expected_raw=None, expected_fingerprint=None,
                expected_workspace=None, bootstrap_templates=None):
        path = agents_path(self.home)
        raw_before = read_text(path)
        protected = fingerprint(self.home)
        if (expected_raw is not None and raw_before != expected_raw) or (
                expected_fingerprint is not None and protected != expected_fingerprint):
            self.message = 'Workspace files changed before scoring began. No idea was applied; review before trying again.'
            return 'failed'
        if expected_workspace is not None and workspace_snapshot(path.parent) != expected_workspace:
            self.message = 'Workspace files changed before scoring began. No idea was applied; review before trying again.'
            return 'failed'
        journal, _ = paths(self.home)
        prior_record = copy.deepcopy(previous_record)
        experiments = []
        session_total = len(self.tasks['tasks']) * (1 + len(plan))
        current_change = None
        raw_after = None
        try:
            _, model = self.validate_profile(self.home)
        except Exception:
            self.message = 'The reviewed local assistant profile could not be verified. No change was made.'
            raise
        if isinstance(self.runner, OpenClawRunner):
            self.runner.expected_model = model
        def reconcile_bootstrap():
            nonlocal raw_before, protected, expected_workspace
            if not isinstance(self.runner, OpenClawRunner) and not bootstrap_templates:
                return True
            baseline = self._reconcile_openclaw_bootstrap(raw_before, protected,
                                                          bootstrap_templates or {}, expected_workspace)
            if baseline is None:
                return False
            raw_before, protected, _initialized, expected_workspace = baseline
            return True
        def workspace_unchanged():
            return expected_workspace is None or workspace_snapshot(path.parent) == expected_workspace
        if [change['id'] for change in plan] != [change['id'] for change in planned_changes(raw_before, previous_record)]:
            raise ValueError('The disclosed improvement plan changed before the run started')
        config = read_json(storage.safe_local(self.home / '.openclaw/openclaw.json'))
        limit = config.get('agents', {}).get('defaults', {}).get('bootstrapMaxChars', 20000)
        if not isinstance(limit, int) or any(len(staged(raw_before, change['id'])) > limit for change in plan):
            self.message = 'One of the reviewed ideas would exceed the assistant’s instruction limit. No change was made.'
            raise ValueError('Bootstrap instructions would be truncated')
        self.phase = 'before'
        try:
            before = self.run_tasks('before', experiment_count=len(plan),
                                    session_total=session_total)
        except Exception as error:
            self.record_failure(error)
            # A lost CLI reply can leave a gateway turn running. Release it
            # before releasing the desktop workload reservation.
            self.restart()
            if not reconcile_bootstrap():
                self.message = ('The first reply changed files in the AI’s workspace. No score was counted and no '
                                'experiment was applied; the assistant is stopped until you review those files.')
                return 'recovery-blocked'
            changed = changed_trial_files(self.home, path, raw_before, protected)
            if not workspace_unchanged():
                changed.append('workspace files')
            if changed:
                self.message = changed_trial_message(changed) + ' The assistant is stopped.'
                return 'recovery-blocked'
            self.start_assistant()
            self.message = trial_failure_message(self.failure_code)
            return 'cancelled' if self.cancel_event.is_set() else 'failed'
        if not reconcile_bootstrap():
            self.message = ('The first reply changed files in the AI’s workspace. No score was counted and no '
                            'experiment was applied; the assistant is stopped until you review those files.')
            return 'recovery-blocked'
        changed = changed_trial_files(self.home, path, raw_before, protected)
        if not workspace_unchanged():
            changed.append('workspace files')
        if changed:
            self.message = changed_trial_message(changed)
            return 'recovery-blocked'
        try:
            for index, change in enumerate(plan):
                if self.cancel_event.is_set():
                    raise ValueError('Cancelled')
                current_change = change
                raw_after = staged(raw_before, change['id'])
                value = {'schema': SCHEMA, 'phase': 'staging', 'change': change['id'],
                         'version': change['version'], 'raw_before': raw_before, 'raw_after': raw_after,
                         'fingerprint': protected, 'started': time.time(), 'previous_record': prior_record,
                         'planned_changes': [item['id'] for item in plan]}
                write_json(journal, value)
                self.phase = 'staging'
                self.restart()
                if self.cancel_event.is_set():
                    raise ValueError('Cancelled')
                if (read_text(path) != raw_before or fingerprint(self.home) != protected or
                        not workspace_unchanged()):
                    raise ValueError('Assistant files changed during the trial')
                write_text(path, raw_after)
                self.start_assistant()
                if self.cancel_event.is_set():
                    raise ValueError('Cancelled')
                self.phase = 'experiment'
                after = self.run_tasks('candidate', experiment=self.public_change(change),
                                       experiment_index=index + 1, experiment_count=len(plan),
                                       session_offset=len(self.tasks['tasks']) * (index + 1),
                                       session_total=session_total)
                if (read_text(path) != raw_after or fingerprint(self.home) != protected or
                        not workspace_unchanged()):
                    raise ValueError('Assistant files changed during the trial')
                comparison = compare(before, after)
                comparison['configuration'] = {'model': model, 'tasks_version': self.tasks['version'],
                                               'tasks_sha256': hashlib.sha256(json.dumps(self.tasks, sort_keys=True).encode()).hexdigest(),
                                               'instruction_sha256': hashlib.sha256(change['block'].encode()).hexdigest(),
                                               'profile_sha256': protected['openclaw.json']}
                experiments.append({'change': self.public_change(change), 'comparison': comparison})
                value.update(phase='restoring', result={'experiments': experiments})
                write_json(journal, value)
                self.phase = 'restoring'
                self.restart()
                if (read_text(path) not in (raw_after, raw_before) or fingerprint(self.home) != protected or
                        not workspace_unchanged()):
                    self.message = 'Owner edits prevent automatic recovery. The assistant is stopped; review the retained trial record.'
                    return 'recovery-blocked'
                if read_text(path) != raw_before:
                    write_text(path, raw_before)
                self.start_assistant()
                if (read_text(path) != raw_before or fingerprint(self.home) != protected or
                        not workspace_unchanged()):
                    raise ValueError('Restoration between ideas could not be verified')
                finish_journal(journal)
                current_change = raw_after = None
                if self.cancel_event.is_set():
                    self.message = 'The run stopped safely. The original instructions are back.'
                    return 'cancelled'

            if not experiments:
                self.message = 'There are no untried reviewed ideas in this starter set. Nothing was changed.'
                return 'no-candidates'
            winners = [item for item in experiments if item['comparison']['suggestion'] == 'keep']
            winner = max(winners, key=lambda item: (item['comparison'].get('gained_checks', 0),
                                                     len(item['comparison']['gains']),
                                                     -len(item['comparison']['regressions'])), default=None)
            result = session_result(experiments, winner['change']['id'] if winner else None)
            if winner is None:
                result['opinion'] = self.reflect(result, model)
                self.session_result = result
                self.message = 'No idea cleared the practice review threshold. Your original setup is back; nothing new was kept.'
                return 'no-improvement'

            selected = change_for(winner['change']['id'])
            raw_after = staged(raw_before, selected['id'])
            value = {'schema': SCHEMA, 'phase': 'staging', 'change': selected['id'],
                     'version': selected['version'], 'raw_before': raw_before, 'raw_after': raw_after,
                     'fingerprint': protected, 'started': time.time(), 'previous_record': prior_record,
                     'planned_changes': [item['id'] for item in plan], 'result': result}
            write_json(journal, value)
            current_change = selected
            self.phase = 'selecting'
            self.restart()
            if read_text(path) != raw_before or fingerprint(self.home) != protected:
                raise ValueError('Assistant files changed before the leading idea could be put on trial')
            write_text(path, raw_after)
            self.start_assistant()
            if read_text(path) != raw_after or fingerprint(self.home) != protected:
                raise ValueError('The leading idea could not be verified on the assistant')
            result['opinion'] = self.reflect(result, model)
            value.update(phase='awaiting-decision', result=result)
            write_json(journal, value)
            self.message = 'I tried the reviewed ideas against the same questions. Review the comparison, then choose what stays.'
            return 'awaiting-decision'
        except Exception as error:
            # Keep the reason: a rollback without one cannot be diagnosed later.
            self.record_failure(error)
            if not workspace_unchanged():
                self.restart()
                self.message = ('A workspace file changed during the test. The assistant is stopped; no unexpected file '
                                'was removed. Review the workspace before trying again.')
                return 'recovery-blocked'
            if journal.exists():
                self.phase = 'restoring'
                self.restart()
                current = read_text(path)
                if current not in (raw_after, raw_before) or fingerprint(self.home) != protected:
                    self.message = 'Owner edits prevent automatic recovery. The assistant is stopped; review the retained trial record.'
                    return 'recovery-blocked'
                if current != raw_before:
                    write_text(path, raw_before)
                self.start_assistant()
                if read_text(path) != raw_before or fingerprint(self.home) != protected:
                    raise ValueError('Restoration verification failed')
                finish_journal(journal)
            elif not self.startup.snapshot().get('active') and fingerprint(self.home) == protected:
                self.start_assistant()
            self.message = 'The run stopped. The original instructions were restored and verified.'
            return 'cancelled' if self.cancel_event.is_set() else 'rolled-back'

    def execute_restore(self, value):
        path = agents_path(self.home)
        journal, record = paths(self.home)
        if not fingerprint_matches(self.home, value.get('fingerprint')):
            raise Refused('Protected assistant files changed; review before restoring')
        # Keep a recovery journal even when restoring a previously kept change.
        recovery = {**value, 'schema': SCHEMA, 'phase': 'restoring'}
        write_json(journal, recovery)
        self.restart()
        if read_text(path) != value['raw_after'] or not fingerprint_matches(self.home, value['fingerprint']):
            self.message = 'Owner edits prevent automatic restore. The assistant is stopped; review the retained trial record.'
            return 'recovery-blocked'
        write_text(path, value['raw_before'])
        self.start_assistant()
        if read_text(path) != value['raw_before'] or not fingerprint_matches(self.home, value['fingerprint']):
            raise ValueError('Restore could not be verified')
        previous = value.get('previous_record')
        if previous is not None:
            write_json(record, previous)
        elif record.exists():
            finish_journal(record)
        if journal.exists():
            finish_journal(journal)
        self.message = 'Restored and verified: AGENTS.md is byte-for-byte the original.'
        return 'restored'
