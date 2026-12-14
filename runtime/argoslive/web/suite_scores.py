"""Read-only, privacy-limited projection of archived model suite scores."""
import json
from pathlib import Path

LEDGER = Path('/mnt/argos-archive/logs/suite-ledger.jsonl')
MAX_BYTES = 4_000_000
HARNESS = {'lab-11436-embedded', 'archive-11435-gateway', 'archive-11435-direct', 'lab-11436-direct'}
REVIEWS = {'provisional-assistant', 'human', 'handoff-transcription'}
COUNT_FIELDS = ('attempts', 'pass', 'partial', 'fail', 'critical', 'timeout_or_run_failure')


def _valid(row):
    if not isinstance(row, dict) or row.get('schema_version') != 1:
        return False
    text_fields = ('run_id', 'suite', 'model', 'recorded')
    if any(not isinstance(row.get(key), str) or not 0 < len(row[key]) <= 120 for key in text_fields):
        return False
    for key in ('suite_version', 'rubric_version'):
        value = row.get(key)
        if value is not None and (not isinstance(value, str) or not 0 < len(value) <= 120):
            return False
    if row.get('harness') not in HARNESS or row.get('review_kind') not in REVIEWS:
        return False
    values = [row.get(key) for key in COUNT_FIELDS]
    if not all(isinstance(value, int) and not isinstance(value, bool) and value >= 0 for value in values):
        return False
    attempts, passed, partial, failed, critical, incomplete = values
    if attempts == 0 or passed + partial + failed + incomplete != attempts or critical > failed:
        return False
    return isinstance(row.get('network_physically_disconnected'), bool)


def _model_name(value):
    name = value.removeprefix('ollama/')
    if name.startswith('qwen4-unbound:35b-a3b'):
        return 'Qwen4 Unbound 35B-A3B'
    if name.startswith('qwen4:35b-a3b'):
        return 'Qwen4 35B-A3B'
    if name.startswith('qwen3.8'):
        return 'Qwen3.8 27B'
    if name.startswith('gpt-oss'):
        return 'GPT-OSS 120B'
    if name.startswith('nemotron-3.5-super'):
        return 'Nemotron 3.5 Super 120B'
    return name[:120]


def snapshot(path=LEDGER):
    """Return only reviewed score counts and comparison metadata, never answers."""
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
        return {'schema': 'argos-suite-scores/1', 'available': False, 'rows': [], 'skipped': 0}
    rows, skipped = [], 0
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
        rows.append({
            'run_id': row['run_id'], 'suite': row['suite'],
            'suite_version': row.get('suite_version') or 'not recorded',
            'rubric_version': row.get('rubric_version') or 'not recorded',
            'harness': row['harness'], 'recorded': row['recorded'],
            'model': _model_name(row['model']), 'review_kind': row['review_kind'],
            'offline': row['network_physically_disconnected'],
            **{key: row[key] for key in COUNT_FIELDS},
        })
    rows.sort(key=lambda item: (item['suite'], item['harness'], item['recorded'], item['model']))
    return {'schema': 'argos-suite-scores/1', 'available': True, 'rows': rows, 'skipped': skipped}
