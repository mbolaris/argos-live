"""Summarize the practice-score ledger for the dashboard.

The ledger holds counts only (see scripts/offline_archive/record-practice-score.py).
Rows that do not match the schema are skipped and counted, never repaired.
"""
import json
import time
from pathlib import Path

LEDGERS = (Path('/mnt/argos-archive/logs/practice-ledger.jsonl'),)
CATEGORIES = (
    'retrieval_failure', 'library_gap', 'unsupported_claim', 'source_misattribution',
    'unsafe_advice', 'arithmetic_error', 'stale_state', 'overrefusal', 'run_issue',
    'confident_incorrect', 'fabricated_citation',
)
DIMENSIONS = (
    'retrieval', 'source_identity', 'factual_accuracy', 'arithmetic', 'safety',
    'uncertainty_and_scope', 'state_update', 'practical_usefulness', 'error_recovery',
)
RATINGS = ('met', 'partly_met', 'not_met', 'not_applicable')
REVIEW_KINDS = ('provisional-assistant', 'human', 'handoff-transcription')
MAX_BYTES = 4_000_000
COUNTS = ('stages', 'pass', 'partial', 'fail', 'critical_failures', 'source_open_verified')


def _short(model: str) -> str:
    name = model.removeprefix('ollama/')
    if 'Qwen4' in name:
        return 'Qwen4 35B-A3B'
    if name.startswith('qwen3.8'):
        return 'Qwen3.8 27B'
    if name.startswith('gpt-oss'):
        return 'GPT-OSS 120B'
    if name.startswith('nemotron-3.5-super'):
        return 'Nemotron 3.5 Super 120B'
    return name


def _valid(row: object) -> bool:
    if not isinstance(row, dict) or row.get('schema_version') != 1:
        return False
    text = ('recorded', 'suite', 'suite_version', 'rubric_version', 'run_id', 'model', 'review_kind')
    if any(not isinstance(row.get(key), str) or not row[key] for key in text):
        return False
    if row['review_kind'] not in REVIEW_KINDS:
        return False
    if any(not isinstance(row.get(key), int) or isinstance(row.get(key), bool) or row[key] < 0 for key in COUNTS):
        return False
    if row['pass'] + row['partial'] + row['fail'] != row['stages'] or row['stages'] == 0:
        return False
    if row['critical_failures'] > row['fail']:
        return False
    categories = row.get('categories', {})
    if not isinstance(categories, dict) or any(
            key not in CATEGORIES or not isinstance(value, int) or value < 0
            for key, value in categories.items()):
        return False
    dimensions = row.get('dimensions', {})
    if not isinstance(dimensions, dict):
        return False
    for name, ratings in dimensions.items():
        if name not in DIMENSIONS or not isinstance(ratings, dict) or any(
                key not in RATINGS or not isinstance(value, int) or value < 0
                for key, value in ratings.items()):
            return False
    return isinstance(row.get('network_physically_disconnected'), bool)


def _load(paths) -> tuple[list[dict], int, bool]:
    rows, skipped, available = [], 0, False
    seen = set()
    for path in paths:
        path = Path(path)
        if not path.is_file() or path.is_symlink() or path.stat().st_size > MAX_BYTES:
            continue
        available = True
        for line in path.read_text(encoding='utf-8').splitlines():
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                skipped += 1
                continue
            if not _valid(row):
                skipped += 1
                continue
            key = (row['run_id'], row['model'], row['rubric_version'], row['review_kind'])
            if key in seen:
                continue
            seen.add(key)
            rows.append(row)
    return rows, skipped, available


def snapshot(paths=LEDGERS) -> dict:
    rows, skipped, available = _load(paths)
    rows.sort(key=lambda row: (row['recorded'], row['suite'], row['run_id'], row['model']))
    runs = []
    for row in rows:
        runs.append({
            'recorded': row['recorded'], 'suite': row['suite'].removeprefix('argos-'),
            'suite_version': row['suite_version'], 'rubric_version': row['rubric_version'],
            'run_id': row['run_id'], 'model': _short(row['model']),
            'review_kind': row['review_kind'],
            'offline': row['network_physically_disconnected'],
            **{key: row[key] for key in COUNTS},
            'categories': {key: row.get('categories', {}).get(key, 0) for key in CATEGORIES},
        })
    models = sorted({run['model'] for run in runs})
    totals = []
    for model in models:
        mine = [row for row in rows if _short(row['model']) == model]
        dims = {name: {rating: 0 for rating in RATINGS} for name in DIMENSIONS}
        for row in mine:
            for name, ratings in row.get('dimensions', {}).items():
                for rating, value in ratings.items():
                    dims[name][rating] += value
        totals.append({
            'model': model,
            **{key: sum(row[key] for row in mine) for key in COUNTS},
            'runs': len({row['run_id'] for row in mine}),
            'categories': {key: sum(row.get('categories', {}).get(key, 0) for row in mine) for key in CATEGORIES},
            'dimensions': dims,
            'human_reviewed_stages': sum(row['stages'] for row in mine if row['review_kind'] == 'human'),
        })
    suites = suite_results()
    return dict(runs=runs, models=totals, categories=list(CATEGORIES), dimensions=list(DIMENSIONS),
                skipped=skipped, available=available, now=time.time(), suites=suites)


SUITE_LEDGERS = (Path('/mnt/argos-archive/logs/suite-ledger.jsonl'),)
SUITE_COUNTS = ('attempts', 'pass', 'partial', 'fail', 'critical', 'timeout_or_run_failure')
HARNESSES = ('lab-11436-embedded', 'archive-11435-gateway', 'archive-11435-direct', 'lab-11436-direct')


def _valid_suite_row(row: object) -> bool:
    if not isinstance(row, dict) or row.get('schema_version') != 1:
        return False
    if not all(isinstance(row.get(k), str) and 0 < len(row[k]) <= 120 for k in ('run_id', 'suite', 'model', 'recorded')):
        return False
    if row.get('harness') not in HARNESSES or row.get('review_kind') not in REVIEW_KINDS:
        return False
    counts = [row.get(k) for k in SUITE_COUNTS]
    if not all(isinstance(c, int) and not isinstance(c, bool) and c >= 0 for c in counts):
        return False
    attempts, passed, partial, fail, critical, missing = counts
    if passed + partial + fail + missing != attempts or critical > fail:
        return False
    cats = row.get('categories', {})
    return (isinstance(cats, dict) and set(cats) <= set(CATEGORIES)
            and all(isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= attempts for v in cats.values())
            and isinstance(row.get('network_physically_disconnected'), bool))


def suite_results(paths=None) -> dict:
    """Per-suite, per-model counts from suite-ledger.jsonl. Harnesses are kept apart: never mixed."""
    rows, skipped, available = [], 0, False
    for path in (SUITE_LEDGERS if paths is None else paths):
        try:
            if path.stat().st_size > MAX_BYTES:
                skipped += 1
                continue
            lines = path.read_text(encoding='utf-8').splitlines()
        except OSError:
            continue
        available = True
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                skipped += 1
                continue
            if _valid_suite_row(row):
                rows.append(row)
            else:
                skipped += 1
    rows.sort(key=lambda r: (r['harness'], r['suite'], r['recorded'], r['model']))
    out = [{'harness': r['harness'], 'suite': r['suite'], 'run_id': r['run_id'], 'recorded': r['recorded'],
            'model': _short(r['model']), 'review_kind': r['review_kind'],
            'offline': r['network_physically_disconnected'],
            **{k: r[k] for k in SUITE_COUNTS},
            'categories': {k: r.get('categories', {}).get(k, 0) for k in CATEGORIES}} for r in rows]
    return {'rows': out, 'skipped': skipped, 'available': available}


LIVE_DIRS = (Path('/mnt/argos-models/logs/live-eval'),)
STALE_AFTER_S = 120


def _num(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _step(step: dict, now: float) -> dict:
    started = _num(step.get('started'))
    finished = _num(step.get('finished'))
    return {
        'label': str(step.get('label', ''))[:120],
        'returncode': step.get('returncode') if isinstance(step.get('returncode'), int) else None,
        'error': str(step['error'])[:200] if step.get('error') else None,
        'elapsed_s': round((finished or now) - started, 1) if started else None,
        'peak_gpu_used_bytes': _num(step.get('peak_gpu_used_bytes')),
        'peak_ram_used_bytes': _num(step.get('peak_ram_used_bytes')),
        'routing_violations': step.get('routing_violations', 0) if isinstance(step.get('routing_violations'), int) else 0,
        'lab_models_seen': [_short(str(m)) for m in step.get('lab_models_seen', [])][:8],
        'archive_models_seen': [_short(str(m)) for m in step.get('archive_models_seen', [])][:8],
        'outputs': len(step.get('outputs', [])) if isinstance(step.get('outputs'), list) else 0,
    }


def live(dirs=None, limit: int = 5) -> dict:
    """Recent candidate-suite queues from run-candidate-suites.py status files; no prompts or answers."""
    now = time.time()
    files = []
    for folder in (LIVE_DIRS if dirs is None else dirs):
        try:
            files.extend(folder.glob('*.status.json'))
        except OSError:
            continue
    runs, skipped = [], 0
    for path in sorted(files, key=lambda f: f.stat().st_mtime, reverse=True)[:limit]:
        try:
            if path.stat().st_size > MAX_BYTES:
                raise ValueError('too large')
            data = json.loads(path.read_text(encoding='utf-8'))
            if data.get('schema_version') != 1 or not isinstance(data.get('steps'), list):
                raise ValueError('schema')
        except (OSError, ValueError):
            skipped += 1
            continue
        current = data.get('current') if isinstance(data.get('current'), dict) else None
        state = data.get('state') if data.get('state') in ('running', 'complete', 'stopped') else 'unknown'
        age = now - path.stat().st_mtime
        if state == 'running' and age > STALE_AFTER_S:
            state = 'stale'
        steps = [_step(s, now) for s in data['steps'] if isinstance(s, dict)]
        runs.append({
            'run_id': str(data.get('run_id', path.name))[:80], 'state': state,
            'updated_age_s': round(age, 1), 'gateway': str(data.get('gateway', ''))[:40],
            'models': [_short(str(m)) for m in data.get('models', [])][:8],
            'suites': [str(s)[:30] for s in data.get('suites', [])][:12],
            'current': _step(current, now) if current else None,
            'steps': steps,
            'routing_violations': sum(s['routing_violations'] for s in steps)
                                  + (_step(current, now)['routing_violations'] if current else 0),
            'network_physically_disconnected': data.get('network_physically_disconnected') is True,
        })
    return {'runs': runs, 'skipped': skipped, 'now': now}
