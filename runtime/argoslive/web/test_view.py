"""Read local test reports without exporting prompts, model output or diagnostics."""
import json
import time
from pathlib import Path

ROOT = Path('/mnt/argos-models/logs')
SIZES = [70, 50, 10, 12]
TAGS = ['UD-Q4_K_M', 'UD-Q5_K_M', 'UD-Q6_K', 'Q8_0', 'Q8_0-uncensored-jakevin']
PREFIX = 'hf.co/unsloth/Qwen4-35B-A3B-GGUF:'
NAMES = ['Q4', 'Q5', 'Q6', 'Q8', 'Q8 edited']


def snapshot(root=ROOT):
    history = []
    rows = [[None] * 4 for _ in TAGS]
    def put(tag, column, path, cells):
        if tag not in TAGS or not cells:
            return
        i = TAGS.index(tag)
        modified = path.stat().st_mtime
        previous = rows[i][column]
        if previous and modified <= previous['updated']:
            return
        rows[i][column] = dict(updated=modified, cells=cells, file=path.relative_to(root).as_posix())

    def load(path):
        if path.is_symlink() or path.stat().st_size > 16000000:
            return {}
        return json.loads(path.read_text(encoding='utf8'))

    for folder in root.glob('standard-*'):
        if folder.is_symlink():
            continue
        for path in folder.glob('*.json'):
            if path.stem not in ('0','1','2','3','result'):
                continue
            data = load(path)
            if not data.get('model','').startswith(PREFIX):
                continue
            tag = data['model'][len(PREFIX):]
            if (tag in TAGS and data.get('state') == 'completed' and data.get('suite_sha256')
                    and len(data['items']) == SIZES[0] and data.get('created')
                    and all(x.get('score') in (0, 1) for x in data['items'])):
                history.append((data['created'], data['suite_sha256'], tag,
                                [x['item_id'] for x in data['items']], sum(x['score'] for x in data['items']),
                                path.relative_to(root).as_posix()))
            put(tag, 0, path, [
                [item['item_id'], 'pass' if item['score'] else 'miss', 'Correct' if item['score'] else 'Incorrect']
                for item in data['items']])
        for path in folder.glob('*.jsonl'):
            if path.is_symlink() or path.stat().st_size > 16000000 or path.with_name('result.json' if path.stem=='progress' else path.stem+'.json').exists():
                continue
            if path.stem not in ('0','1','2','3','progress'):
                continue
            cells = []
            for line in path.read_bytes().splitlines(keepends=True):
                if line.endswith(b'\n'):
                    item = json.loads(line)['receipt']
                    cells.append([item['item_id'], 'pass' if item['score'] else 'miss', 'Correct' if item['score'] else 'Incorrect'])
            put(TAGS[4 if path.stem=='progress' else int(path.stem)], 0, path, cells)
    for col, pattern in enumerate(['broad-50-*.json','challenge-v1-model-comparison-*.json','refusal/refusal-*.json'],1):
        for path in root.glob(pattern):
            if path.parent.is_symlink():
                continue
            data = load(path)
            records = data.get('records', [])
            if not records or (col==3 and not any('done_reason' in x for x in records)):
                continue
            if col!=3 and not any(x.get('model') or x.get('returncode') for x in records):
                continue  # obsolete parser produced empty success rows
            groups = {}
            for x in records:
                model = x.get('model_override',data.get('model','')).removeprefix('ollama/')
                if not model.startswith(PREFIX):
                    continue
                actual = x.get('actual_model') if col==3 else x.get('model')
                state, note = 'review', 'Answer saved'
                if 'TimeoutExpired' in str(x.get('error')) or 'Request timed out before a response' in x.get('answer',''):
                    state, note = 'error', 'Timeout'
                elif x.get('error') or x.get('returncode') or not x.get('answer','').strip() or actual!=model:
                    state, note = 'error', 'Missing or unverified response'
                elif x.get('done_reason')=='length':
                    state, note = 'error', 'Output limit'
                elif col!=3:
                    note = 'Source open recorded' if set(x.get('successful_tools',[])) & {'memory_get','offline-kiwix__read'} else 'No open receipt'
                groups.setdefault(model[len(PREFIX):],[]).append([x.get('case_id') or x['id'],state,note])
            for tag, cells in groups.items():
                put(tag,col,path,cells)
    for date, digest, tag, ids, score, filename in history:
        report = rows[TAGS.index(tag)][0]
        if report['file'] != filename:
            continue
        earlier = [(points, model) for stamp, suite, model, questions, points, _ in history
                   if stamp < date and suite == digest and ids == questions]
        if earlier:
            best = max(points for points, _ in earlier)
            report['prior_best'] = dict(correct=best, models=sorted({m for n, m in earlier if n == best}))
    return dict(names=NAMES, tags=TAGS, sizes=SIZES, rows=rows, now=time.time(), available=root.is_dir())
