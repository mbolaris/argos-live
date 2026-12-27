"""Score history: how each test's saved scores moved, and what changed between runs.

Reads saved runs only. It runs no model and changes nothing.

Rules it keeps:

* One line never mixes models, tests, test versions or different sets of
  questions. Anything that does not belong is counted under ``left_out``.
* A stretch is a row of consecutive runs with the same setup. Two stretches are
  compared only when each has at least two runs.
* When several things changed at once, the newest earlier setup that differs in
  exactly one of them is offered as the closest comparison, using all its runs.
* A change is reported as what differed between two runs. It is never reported
  as the cause of a score.
"""
import copy
import hashlib
import json

from .results import Store

SCHEMA = 'argos-score-history/1'
RUNS_FOR_COMPARISON = 2
MAX_POINTS = 200
PREFIXES = (('assistant', 'argos-openclaw-ability/'), ('model-only', 'ability/'), ('model-only', 'documents/'))
PARAM_LAYERS = ('default_params', 'model_params', 'agent_model_params', 'agent_params')
LIMITATIONS = (
    'Read from saved runs only; nothing was run. A change shows what differed between runs, not what caused a '
    'score. Hardware and software versions are not compared. Scores include practice and held-out questions.')


def _startable(path, test, version):
    """Whether the app can run this whole test again and get a run that joins this line."""
    from .shakedown import lap, packs
    if path != 'assistant' or packs.is_pack_suite(test) or test not in lap.supported_forms():
        return False
    try:
        return lap.form_version(test) == 'ability/' + test + '/' + version
    except (OSError, ValueError, KeyError):
        return False


def _seconds(run):
    value = run.get('elapsed_seconds')
    return round(value) if type(value) in (int, float) and value > 0 else None


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def _dict(value):
    return value if isinstance(value, dict) else {}


def _test_of(suite_version):
    """Return (path, test name, version) for a known kind of saved run."""
    for path, prefix in PREFIXES:
        if isinstance(suite_version, str) and suite_version.startswith(prefix):
            name, _, version = suite_version[len(prefix):].rpartition('/')
            if name and version:
                return path, ('documents-' + name if prefix == 'documents/' else name), version
    return None


def _setup(run):
    """Split a run's settings into the few an owner tunes and a digest of everything else."""
    settings = copy.deepcopy(_dict(run.get('settings')))
    generation = _dict(settings.get('configured_generation'))
    metadata = _dict(_dict(settings.get('model')).get('metadata'))
    known = {'answer_limit': metadata.pop('maxTokens', None), 'context': metadata.pop('contextTokens', None),
             'thinking': _dict(generation.get('defaults')).pop('thinkingDefault', None), 'temperature': None}
    metadata.pop('contextWindow', None)
    _dict(generation.get('provider_model_params')).pop('num_ctx', None)
    for layer in PARAM_LAYERS:
        params = _dict(generation.get(layer))
        for key, name in (('maxTokens', 'answer_limit'), ('think', 'thinking'), ('temperature', 'temperature')):
            if key in params:
                known[name] = params.pop(key)
    if known['context'] is None:
        known['context'] = settings.pop('context', None)
    if isinstance(known['thinking'], str):
        known['thinking'] = known['thinking'] != 'off'
    known = {key: value if isinstance(value, (bool, int, float)) else None for key, value in known.items()}
    agents = _dict(run.get('prompt_fingerprint')).get('workspace_agents_sha256')
    return {**known, 'instructions': agents[:8] if isinstance(agents, str) else None,
            'model_build': _digest(run.get('manifest_digest'))[:8],
            'other': _digest([settings, run.get('recipe')])[:8]}


def _changes(before, after):
    return [{'setting': key, 'from': before[key], 'to': after[key]} for key in after if before[key] != after[key]]


def _stretches(points):
    stretches = []
    for index, point in enumerate(points):
        if stretches and stretches[-1]['setup'] == point['setup']:
            stretches[-1]['last'] = index
        else:
            stretches.append({'setup': point['setup'], 'first': index, 'last': index})
    previous = None
    for stretch in stretches:
        scores = [point['correct'] for point in points[stretch['first']:stretch['last'] + 1]]
        stretch.update(runs=len(scores), lowest=min(scores), highest=max(scores),
                       changes=_changes(previous['setup'], stretch['setup']) if previous else [],
                       verdict=_verdict(previous, scores) if previous else 'first')
        stretch['closest'] = _closest(points, stretches, stretch, scores) if len(stretch['changes']) > 1 else None
        previous = stretch
    return stretches


def _closest(points, stretches, stretch, scores):
    """The newest earlier setup that differs in exactly one thing, with every earlier run of that setup."""
    for index in range(len(stretches) - 1, -1, -1):
        setup = stretches[index]['setup']
        if stretches[index]['first'] >= stretch['first']:
            continue
        changes = _changes(setup, stretch['setup'])
        if len(changes) != 1:
            continue
        earlier = [point['correct'] for point in points[:stretch['first']] if point['setup'] == setup]
        found = {'stretch': index, 'change': changes[0], 'runs': len(earlier),
                 'lowest': min(earlier), 'highest': max(earlier)}
        return {**found, 'verdict': _verdict(found, scores)}
    return None


def _verdict(previous, scores):
    if min(previous['runs'], len(scores)) < RUNS_FOR_COMPARISON:
        return 'too-few-runs'
    if min(scores) > previous['highest']:
        return 'every-run-higher'
    if max(scores) < previous['lowest']:
        return 'every-run-lower'
    return 'overlaps'


def report(store=None):
    """Build the score history from saved runs. Read-only; oldest run first in each line."""
    store = store or Store()
    listing = store.list()
    left_out = {'incomplete': 0, 'other_question_set': 0, 'unreadable': len(listing.get('rejected', []))}
    groups = {}
    for record in listing.get('runs', []):
        if record.get('kind') != 'ability':
            continue
        try:
            run = store.load(record['id'])
        except (OSError, ValueError):
            left_out['unreadable'] += 1
            continue
        test = _test_of(run.get('suite_version'))
        if test is None:
            continue
        if (run.get('state') != 'completed' or not run['items'] or not _dict(run.get('coverage')).get('complete')
                or not _dict(run.get('restoration')).get('succeeded')):
            left_out['incomplete'] += 1
            continue
        groups.setdefault((run['model'], *test), []).append(run)
    lines = []
    for (model, path, test, version), runs in groups.items():
        # A lap covers part of a test, so only the fullest question set forms the line.
        sets = [frozenset(item['item_id'] for item in run['items']) for run in runs]
        full = max(sets, key=lambda ids: (len(ids), sets.count(ids), sorted(ids)))
        kept = [run for run, ids in zip(runs, sets) if ids == full]
        left_out['other_question_set'] += len(runs) - len(kept)
        kept.sort(key=lambda run: (run['created'], run['id']))
        points = [{'run_id': run['id'], 'created': run['created'],
                   'correct': sum(item['score'] for item in run['items']), 'seconds': _seconds(run),
                   'setup': _setup(run)}
                  for run in kept[-MAX_POINTS:]]
        lines.append({'model': model, 'path': path, 'test': test, 'version': version, 'total': len(full),
                      'runs': len(kept), 'can_start': _startable(path, test, version), 'points': points, 'stretches': _stretches(points)})
    lines.sort(key=lambda line: (line['points'][-1]['created'], line['test'], line['model']), reverse=True)
    return {'schema': SCHEMA, 'runs_for_comparison': RUNS_FOR_COMPARISON, 'lines': lines,
            'left_out': left_out, 'limitations': LIMITATIONS}
