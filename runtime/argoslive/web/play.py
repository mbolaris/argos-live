"""The 30 public practice puzzles, arranged for a person to play.

The puzzles, hashed answers and model results come from the block the Test
results page already uses, so there is one copy. This adds plain wording and
answer choices. No answer is stored here: a page can only check a guess.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import tempfile
import threading

from argoslive import storage

SOURCE = Path(__file__).with_name('static') / 'tests.js'
WORDING = Path(__file__).resolve().parent.parent / 'data/play-puzzles.json'
if not WORDING.is_file():  # The phone site overlays this package beside its own copies.
    WORDING = Path(__file__).with_name('play-puzzles.json')
SAVED = '.local/state/argos-live/play.json'
MARK = 'const HARDER_PRACTICE_DATA = '
_LOCK = threading.Lock()


def _source():
    text = SOURCE.read_text(encoding='utf-8')
    return json.JSONDecoder().raw_decode(text, text.index(MARK) + len(MARK))[0]


def _plain(text, labels):
    """Say what the prompt says without its field names and formula asides."""
    text = re.sub(r' \((?=[^()]*[\[|])[^()]*\)', '', text)
    for key in sorted(labels, key=len, reverse=True):
        if '_' in key:
            text = re.sub(rf'\b{key}\b', '“' + labels[key].rstrip('?').lower() + '”', text)
    text = re.sub(r'"([a-z]+(?:_[a-z]+)*)"', lambda m: '“' + m[1].replace('_', ' ') + '”', text)
    # Only where they are answers: one puzzle has a mechanic true a wheel.
    text = re.sub(r'\b(is|to|:) true\b', r'\1 yes', text)
    text = re.sub(r'(is|to|:) false\b', r'\1 no', text)
    text = re.sub(r'\bn([1-4])\b', r'night \1', text)
    for old, new in (('<=', '≤'), ('>=', '≥'), ('->', '→'), ('[4, 5)', '4 to 5')):
        text = text.replace(old, new)
    return text


def _puzzle(task, words, models):
    labels = {key: value['label'] for key, value in words['fields'].items()}
    body, _, asked = task['prompt'].partition('\nReturn ONLY')
    hints = dict(re.findall(r'- "(\w+)": \w[^(\n]*\(([^\n]*)\)', asked))
    text, docs, guesses = [], [], []
    for line in filter(None, (part.strip() for part in body.splitlines())):
        doc = re.match(r'\[(DOC-\d+)\] ([^|]+) \| (.+)', line)
        guess = re.match(r'- Guess (\w+): exact (\d), misplaced (\d)', line)
        if doc:
            docs.append(dict(id=doc[1], when=doc[2].strip(), text=doc[3]))
        elif guess:
            guesses.append(dict(guess=guess[1], right=int(guess[2]), near=int(guess[3])))
        elif re.match(r'(\d+\.|-) ', line):
            text.append(dict(rule=True, text=_plain(re.sub(r'^(\d+\.|-) ', '', line), labels)))
        elif not re.fullmatch(r'(Constraints|Clues):', line):
            text.append(dict(rule=False, text=_plain(line, labels)))
    if 'intro' in words:
        text = [dict(rule=False, text=line) for line in words['intro']] + [row for row in text if row['rule']]
    fields = []
    for key, value in words['fields'].items():
        kind = task['response_fields'][key]
        fields.append(dict(key=key, type=kind, label=value['label'], unit=value.get('unit', ''),
                           options=value.get('options') or words.get('options') if kind != 'str_set' else None,
                           hint=value.get('hint', '') or (hints.get(key, '') if kind == 'str' else '')))
    scores = [dict(name=m['short_label'], right=task['results'][m['id']]['fields_passed'],
                   missed=task['results'][m['id']]['missed_fields']) for m in models]
    return dict(id=task['task_id'], title=words['title'], hook=words['hook'], kind=words['kind'],
                category=task['category'], text=text, docs=docs, guesses=guesses,
                symbols=words.get('symbols'), fields=fields, expected=task['expected_sha256'],
                models=scores, beat_all=task['outcome'] == 'shared_miss')


def puzzles():
    data = _source()
    words = json.loads(WORDING.read_text(encoding='utf-8'))
    return [_puzzle(task, words[task['task_id']], data['models']) for task in data['tasks']]


def _clean(progress, known):
    """Keep only well-formed records of known puzzles."""
    result = {}
    for key, row in progress.items() if isinstance(progress, dict) else ():
        if key not in known or not isinstance(row, dict):
            continue
        tries, solved = row.get('tries'), row.get('solved')
        if type(tries) is not int or not 0 <= tries <= 9999:
            continue
        if solved is not None:
            try:
                datetime.fromisoformat(str(solved).replace('Z', '+00:00'))
            except ValueError:
                continue
        result[key] = dict(tries=tries, solved=solved, first=row.get('first') is True, hint=row.get('hint') is True)
    return result


def progress(home):
    try:
        raw = storage.safe_local(Path(home) / SAVED).read_bytes()
        value = json.loads(raw)
    except (OSError, ValueError):
        return {}
    return _clean(value, {task['task_id'] for task in _source()['tasks']})


def record(home, task, *, solved, hint):
    """Count one try. A solved puzzle stays solved, and later tries do not change it."""
    if task not in {row['task_id'] for row in _source()['tasks']} or type(solved) is not bool or type(hint) is not bool:
        raise ValueError('Unknown puzzle result')
    with _LOCK:
        saved = progress(home)
        row = saved.get(task) or dict(tries=0, solved=None, first=False, hint=False)
        if not row['solved']:
            row = dict(tries=min(row['tries'] + 1, 9999), hint=row['hint'] or hint, first=solved and row['tries'] == 0,
                       solved=datetime.now(timezone.utc).isoformat() if solved else None)
            saved[task] = row
            path = storage.safe_local(Path(home) / SAVED)
            path.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix='.play-')
            try:
                with os.fdopen(descriptor, 'w', encoding='utf-8') as stream:
                    json.dump(saved, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(temporary, path)
            finally:
                Path(temporary).unlink(missing_ok=True)
    return saved


def snapshot(home):
    return dict(puzzles=puzzles(), progress=progress(home))
