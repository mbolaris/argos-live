"""Privacy-preserving summaries of local evaluation and practice runs."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import time

MAX_FILE = 24 * 1024 * 1024
MAX_RUNS = 20
STALE_AFTER = 10 * 60
LIVE_STALE_AFTER = 120
MAX_RECORDS = 10000


def _read(path: Path):
    try:
        if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
            return None
        with path.open('r', encoding='utf-8') as stream:
            return json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError, RecursionError):
        return None


def _iso(value, fallback):
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, timezone.utc).isoformat().replace('+00:00', 'Z')
        except (OverflowError, OSError, ValueError):
            pass
    if isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')
        except ValueError:
            pass
    return datetime.fromtimestamp(fallback, timezone.utc).isoformat().replace('+00:00', 'Z')


def _model(value):
    if isinstance(value, list):
        value = ', '.join(str(x).removeprefix('ollama/') for x in value[:5])
    if not isinstance(value, str):
        return 'Unknown'
    value = value.removeprefix('ollama/')
    value = re.sub(r'[^\w., +:/@-]', '', value, flags=re.UNICODE).strip()
    return value[:120] or 'Unknown'


def _records(data):
    rows = data.get('records', []) if isinstance(data, dict) else []
    return rows[:MAX_RECORDS] if isinstance(rows, list) else []


def _row(path, data, title, model=None, expected=None, timestamp=None, explicit=None):
    records = _records(data)
    completed = len(records)
    total = expected if isinstance(expected, int) and 0 <= expected <= MAX_RECORDS else completed
    failures = sum(1 for item in records if isinstance(item, dict) and (
        item.get('status') in ('failed', 'error', 'interrupted') or
        (isinstance(item.get('returncode'), int) and item.get('returncode') != 0) or
        item.get('error') is not None
    ))
    now = time.time()
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = now
    updated = _iso(timestamp, mtime)
    sort_time = mtime
    if isinstance(timestamp, (int, float)):
        sort_time = timestamp
    elif isinstance(timestamp, str):
        try:
            parsed = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            sort_time = parsed.timestamp()
        except (ValueError, OverflowError, OSError):
            pass
    state = explicit
    if state in ('running', 'in_progress'):
        try:
            age = now - path.stat().st_mtime
        except OSError:
            age = (LIVE_STALE_AFTER if title.startswith('Model comparison') else STALE_AFTER) + 1
        stale_after = LIVE_STALE_AFTER if title.startswith('Model comparison') else STALE_AFTER
        state = 'stale' if age > stale_after else 'running'
    elif state == 'complete':
        pass
    elif state in ('incomplete', 'interrupted', 'stopped', 'failed'):
        state = 'incomplete'
    elif total and completed >= total:
        # Completion describes whether the suite finished; failures remain in issues.
        state = 'complete'
    elif completed:
        state = 'incomplete'
    else:
        state = 'incomplete'
    if state == 'stale':
        state = 'stale'
    return {
        'id': str((data or {}).get('run_id') or (data or {}).get('id') or
                  f'{path.parent.name}-{path.stem}')[:120],
        'title': title[:80], 'model': _model(model), 'status': state,
        'completed': min(completed, MAX_RECORDS), 'total': total,
        'updated': updated, 'issues': failures,
        '_sort': sort_time,
    }


def _title(path, data):
    suite = data.get('suite') or data.get('suite_id') if isinstance(data, dict) else None
    if isinstance(suite, str):
        suite = suite.split('/', 1)[0].removeprefix('argos-')
        return suite.replace('-', ' ').title()
    name = path.stem
    for prefix in ('broad-50-', 'challenge-v1-model-comparison-', 'standard-'):
        if name.startswith(prefix):
            name = prefix.rstrip('-')
            break
    return re.sub(r'[-_]+', ' ', name).strip().title()[:80] or 'Evaluation'


def _jsonl_rows(path):
    """Read complete JSONL records only, with an input-size and row bound."""
    try:
        if path.is_symlink() or path.stat().st_size > MAX_FILE:
            return []
        rows = []
        with path.open('rb') as stream:
            for line in stream:
                if not line.endswith(b'\n'):
                    break
                try:
                    item = json.loads(line)
                except (ValueError, UnicodeError):
                    continue
                rows.append(item.get('receipt', item) if isinstance(item, dict) else {})
                if len(rows) >= MAX_RECORDS:
                    break
        return rows
    except OSError:
        return []


def _find(root: Path, patterns):
    found = []
    try:
        if not root.is_dir() or root.is_symlink():
            return found
        for pattern in patterns:
            for path in root.glob(pattern):
                if len(found) >= 500:
                    return found
                if path.is_file() and not path.is_symlink():
                    found.append(path)
    except OSError:
        pass
    return found


def _collect_log(path):
    if path.suffix == '.jsonl' and path.with_suffix('.json').is_file():
        # A finalized standard result supersedes its same-index progress stream.
        return None
    data = _read(path)
    if not isinstance(data, dict):
        # Standard suite runs are one file per model, with JSONL progress logs.
        if path.suffix == '.jsonl':
            records = _jsonl_rows(path)
            if not records:
                return None
            data = {'records': records, 'run_id': path.parent.name + '-' + path.stem}
            return _row(path, data, 'Standard', model='Unknown', expected=70,
                        explicit='complete' if len(records) >= 70 else None)
        return None
    if not any(key in data for key in ('records', 'items', 'expected_records')):
        return None
    records = data.get('records')
    if not isinstance(records, list) and isinstance(data.get('items'), list):
        records = data['items']
        data = dict(data, records=records)
    models = data.get('models')
    model = data.get('model') or data.get('model_override') or models
    expected = data.get('expected_records')
    if not isinstance(expected, int):
        # The comparison runners use one record per model per ten-case suite.
        if isinstance(records, list) and path.name.startswith('challenge-v1-model-comparison-'):
            expected = len(models) * 10 if isinstance(models, list) else len(records)
        elif isinstance(records, list) and data.get('suite_id') == 'field-math/1':
            expected = len(models) * 6 if isinstance(models, list) else 0
        elif path.parent.name.startswith('standard-'):
            expected = 70
        elif isinstance(records, list):
            expected = len(records)
    status = data.get('status') or data.get('state')
    if status not in ('running', 'complete', 'incomplete', 'interrupted', 'stopped', 'failed'):
        status = None
    return _row(path, data, _title(path, data), model=model, expected=expected,
                timestamp=data.get('updated') or data.get('completed') or data.get('run_at_utc') or data.get('created'),
                explicit=status)


def snapshot(archive_root='/mnt/argos-archive', models_root='/mnt/argos-models'):
    """Return newest local run summaries without exposing prompts or model answers."""
    archive = Path(archive_root)
    models = Path(models_root)
    rows = []
    patterns = [
        'logs/*.json', 'logs/practice/*.json', 'logs/standard-*/*.json',
        'logs/standard-*/*.jsonl', 'logs/*/standard-*/*.json',
    ]
    for root in (archive, models):
        for path in _find(root, patterns):
            row = _collect_log(path)
            if row:
                rows.append(row)
    # Candidate-suite status files carry explicit live/stale state and aggregate steps.
    for path in _find(models / 'logs', ['*.status.json', 'live-eval/*.status.json']):
        data = _read(path)
        if not isinstance(data, dict) or data.get('schema_version') != 1:
            continue
        steps = data.get('steps', [])
        steps = steps[:100] if isinstance(steps, list) else []
        current = data.get('current')
        completed = sum(1 for step in steps if isinstance(step, dict) and 'finished' in step)
        suites = data.get('suites', [])
        models_list = data.get('models', [])
        model_count = len(models_list) if isinstance(models_list, list) else 0
        # Mirror the queue's known fan-out. If a future suite is unknown, don't
        # manufacture a total from the current progress count.
        planned = {'standard': 1, 'practical': 1, 'worked': 1,
                   'hard-math': model_count, 'refusal': model_count,
                   'field-math': 1, 'challenge': 1, 'broad-50': 1,
                   'practice': 6}
        known = isinstance(suites, list) and all(suite in planned for suite in suites)
        total = sum(planned[suite] for suite in suites) if known else 0
        if known and any(suite in suites for suite in ('field-math', 'challenge', 'broad-50')):
            total += 1  # memory index step
        state = data.get('state')
        explicit = state if state in ('running', 'complete', 'stopped') else None
        current_label = current.get('label') if isinstance(current, dict) else None
        title = 'Model comparison' + (f' · {current_label}' if isinstance(current_label, str) else '')
        row = _row(path, {'run_id': data.get('run_id'), 'records': steps},
                   title, data.get('models'), total,
                   path.stat().st_mtime, explicit)
        # issue count is only a count of failed suite steps; never return their error text.
        row['issues'] = sum(1 for step in steps if isinstance(step, dict) and
                            (step.get('returncode') not in (None, 0) or 'error' in step))
        rows.append(row)
    rows.sort(key=lambda row: row.pop('_sort', 0), reverse=True)
    result = []
    for row in rows[:MAX_RUNS]:
        result.append({key: row[key] for key in
                       ('id', 'title', 'model', 'status', 'completed', 'total', 'updated', 'issues')})
    return {'runs': result}
