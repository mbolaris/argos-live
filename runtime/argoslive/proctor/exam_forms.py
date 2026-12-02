"""Policy and sidecar validation for original exam-style Proctor cartridges."""
import copy
import json
from pathlib import Path
import re

from ..shakedown import taxonomy

DATA = Path(__file__).resolve().parents[1] / 'data'
DEFINITION = DATA / 'proctor-sat-style.json'
SIDECAR = DATA / 'proctor-sat-style-sidecar.json'
SCHEMA = 'argos-proctor-exam-sidecar/1'
LIMIT = 4 * 1024 * 1024
FORM_IDS = {'sat-practice-v1': 'practice-', 'sat-sealed-v1': 'heldout-'}
MODULE_DOMAINS = {
    'rw1': 'reading_writing', 'rw_easy': 'reading_writing', 'rw_hard': 'reading_writing',
    'math1': 'math', 'math_easy': 'math', 'math_hard': 'math',
}
TITLE_FORBIDDEN = re.compile(r'\bSAT\b|college\s+board', re.I)


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate key in exam form JSON')
        result[key] = value
    return result


def _read(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('Exam form artifact exceeds the metadata limit')
    return json.loads(raw, object_pairs_hook=_pairs)


def load():
    """Load and validate the shipped definition and private review sidecar."""
    definition = _read(DEFINITION)
    sidecar = _read(SIDECAR)
    return validate(definition, sidecar)


def _path_summary(form):
    modules = {module['module_id']: module for module in form['modules']}
    paths = []
    pending = [(form['entry_module_id'], ())]
    while pending:
        module_id, prior = pending.pop()
        if module_id is None:
            paths.append(prior)
            continue
        if module_id not in modules or module_id in prior:
            raise ValueError(f"Invalid exam route at module {module_id!r}")
        module = modules[module_id]
        next_ids = {route['next_module_id'] for route in module['routes']}
        for next_id in next_ids:
            pending.append((next_id, prior + (module_id,)))
    return [tuple(modules[module_id] for module_id in path) for path in paths]


def validate(definition, sidecar):
    """Validate exam labeling, content coverage, adaptive paths and distractor cards."""
    if not isinstance(definition, dict) or set(definition) != {'manifest', 'forms'}:
        raise ValueError('Invalid exam cartridge definition')
    manifest = definition['manifest']
    required_manifest = {'cartridge_id', 'version', 'title', 'content_origin', 'calibration_status',
                         'start_window_ms', 'abort_on_timeout', 'modelled_on', 'disclaimer'}
    if not isinstance(manifest, dict) or not required_manifest.issubset(manifest):
        raise ValueError('Exam-style manifest needs modelled_on and disclaimer fields')
    if not isinstance(manifest.get('title'), str):
        raise ValueError('Exam-style title must be text')
    if manifest['title'] and TITLE_FORBIDDEN.search(manifest['title']):
        raise ValueError('Exam title must use the style-form name, not a trademarked test name')
    if manifest['content_origin'] != 'argos_original' or manifest['calibration_status'] != 'uncalibrated':
        raise ValueError('Exam forms must contain original, uncalibrated content')
    if (not isinstance(manifest['modelled_on'], str) or
            not manifest['modelled_on'].startswith('Abbreviated Digital SAT public structure:') or
            not isinstance(manifest['disclaimer'], str) or
            'not the SAT' not in manifest['disclaimer'] or
            'not affiliated with or endorsed by College Board' not in manifest['disclaimer'] or
            'raw counts only' not in manifest['disclaimer']):
        raise ValueError('Exam-style description and non-affiliation disclaimer are required')
    if not isinstance(definition['forms'], list) or len(definition['forms']) != 2:
        raise ValueError('The SAT-style short form needs independent practice and sealed forms')
    if any(not isinstance(form, dict) for form in definition['forms']):
        raise ValueError('Expected one practice form and one sealed form')
    form_ids = [form.get('form_id') for form in definition['forms']]
    if any(not isinstance(form_id, str) for form_id in form_ids):
        raise ValueError('Expected one practice form and one sealed form')
    forms = {form['form_id']: form for form in definition['forms']
             if isinstance(form.get('form_id'), str)}
    if len(forms) != 2 or len(set(form_ids)) != 2 or set(forms) != set(FORM_IDS):
        raise ValueError('Expected one practice form and one sealed form')

    items_by_id = {}
    item_partition = {}
    seen_prompts = set()
    for form_id, prefix in FORM_IDS.items():
        form = forms[form_id]
        if (set(form) != {'form_id', 'entry_module_id', 'modules'} or
                not isinstance(form.get('entry_module_id'), str)):
            raise ValueError(f'Invalid form header for {form_id}')
        modules = form.get('modules')
        if (not isinstance(modules, list) or len(modules) != 6 or
                any(not isinstance(module, dict) or not isinstance(module.get('module_id'), str)
                    for module in modules)):
            raise ValueError(f'Invalid two-section module set for {form_id}')
        module_names = [module['module_id'].removeprefix(prefix.rstrip('-') + '_')
                        for module in modules]
        if len(set(module_names)) != 6 or set(module_names) != set(MODULE_DOMAINS):
            raise ValueError(f'Expected two routed second-module choices per section in {form_id}')
        if len({module['module_id'] for module in modules}) != len(modules):
            raise ValueError(f'Duplicate module ID in {form_id}')
        for module in modules:
            short_name = module['module_id'].removeprefix(prefix.rstrip('-') + '_')
            if (type(module.get('ordinal')) is not int or
                    module['ordinal'] != ('rw1 rw_easy rw_hard math1 math_easy math_hard'.split().index(short_name) + 1)
                    or type(module.get('duration_ms')) is not int or module['duration_ms'] <= 0
                    or type(module.get('break_ms')) is not int or module['break_ms'] != 0
                    or module.get('aids') != []):
                raise ValueError(f'Invalid module timing or order in {form_id}/{short_name}')
            expected_domain = MODULE_DOMAINS[short_name]
            questions = module.get('items')
            if not isinstance(questions, list) or len(questions) != 5:
                raise ValueError(f'Every module must contain five items in {form_id}/{short_name}')
            if any(not isinstance(item, dict) or item.get('domain') != expected_domain
                   for item in questions):
                raise ValueError(f'Item section does not match its module in {form_id}/{short_name}')
            if not isinstance(module.get('routes'), list) or not module['routes']:
                raise ValueError(f'Missing routing rules in {form_id}/{short_name}')
            if short_name in {'rw1', 'math1'}:
                easy = 'rw_easy' if short_name == 'rw1' else 'math_easy'
                hard = 'rw_hard' if short_name == 'rw1' else 'math_hard'
                expected_routes = [
                    {'minimum': 0, 'maximum': 2, 'next_module_id': f'{prefix.rstrip("-")}_{easy}'},
                    {'minimum': 3, 'maximum': 5, 'next_module_id': f'{prefix.rstrip("-")}_{hard}'},
                ]
                # The form prefix uses a hyphen in item IDs and an underscore in module IDs.
                if module['routes'] != expected_routes:
                    raise ValueError(f'Adaptive routing threshold is invalid in {form_id}/{short_name}')
            elif short_name in {'rw_easy', 'rw_hard'}:
                if module['routes'] != [{'minimum': 0, 'maximum': 5,
                                         'next_module_id': f'{prefix.rstrip("-")}_math1'}]:
                    raise ValueError(f'Invalid section transition in {form_id}/{short_name}')
            elif module['routes'] != [{'minimum': 0, 'maximum': 5, 'next_module_id': None}]:
                raise ValueError(f'Invalid terminal routing in {form_id}/{short_name}')
            for item in questions:
                item_id = item.get('item_id')
                if (not isinstance(item_id, str) or not item_id.startswith(prefix) or item_id in items_by_id):
                    raise ValueError(f'Invalid or repeated item ID in {form_id}')
                prompt = item.get('prompt')
                normalized_prompt = ' '.join(prompt.casefold().split()) if isinstance(prompt, str) else ''
                if not normalized_prompt or normalized_prompt in seen_prompts:
                    raise ValueError(f'Missing or repeated item prompt in {item_id}')
                seen_prompts.add(normalized_prompt)
                if (item.get('response_type') not in {'mcq_single', 'numeric_grid'} or
                        not isinstance(item.get('choices'), dict) or
                        not isinstance(item.get('correct'), str) or
                        (item['response_type'] == 'mcq_single' and item.get('correct') not in item['choices']) or
                        (item['response_type'] == 'numeric_grid' and item['choices'])):
                    raise ValueError(f'Invalid answer contract in {item_id}')
                items_by_id[item_id] = item
                item_partition[item_id] = 'practice' if form_id == 'sat-practice-v1' else 'sealed'
        paths = _path_summary(form)
        if len(paths) != 4:
            raise ValueError(f'Expected four adaptive paths in {form_id}')
        for path in paths:
            path_names = [module['module_id'].removeprefix(prefix.rstrip('-') + '_') for module in path]
            domains = [item['domain'] for module in path for item in module['items']]
            if (len(path) != 4 or path_names[0] != 'rw1' or path_names[2] != 'math1' or
                    path_names[1] not in {'rw_easy', 'rw_hard'} or
                    path_names[3] not in {'math_easy', 'math_hard'} or
                    domains.count('reading_writing') != 10 or domains.count('math') != 10):
                raise ValueError(f'Every adaptive path must administer 10 items per section in {form_id}')

    if not isinstance(sidecar, dict) or set(sidecar) != {
            'schema', 'cartridge_id', 'version', 'review_method', 'cards'}:
        raise ValueError('Invalid exam review sidecar header')
    if (sidecar['schema'] != SCHEMA or sidecar['cartridge_id'] != manifest['cartridge_id'] or
            sidecar['version'] != manifest['version'] or not isinstance(sidecar['cards'], list)):
        raise ValueError('Exam review sidecar does not match the cartridge version')
    if not isinstance(sidecar['review_method'], str) or not sidecar['review_method'].strip():
        raise ValueError('The subject-matter review method must be recorded')
    expected_ids = set(items_by_id)
    seen = set()
    for card in sidecar['cards']:
        keys = {'item_id', 'partition', 'section', 'skill', 'console', 'family',
                'correct_reason', 'wrong_options'}
        if not isinstance(card, dict) or set(card) != keys:
            raise ValueError('Malformed exam review card')
        item_id = card['item_id']
        if item_id not in expected_ids or item_id in seen:
            raise ValueError(f'Unknown or duplicate exam review item {item_id!r}')
        seen.add(item_id)
        item = items_by_id[item_id]
        expected_partition = item_partition[item_id]
        if (card['partition'] != expected_partition or card['section'] != item['domain'] or
                not isinstance(card['skill'], str) or not card['skill'].strip() or
                not isinstance(card['correct_reason'], str) or len(card['correct_reason']) < 12):
            raise ValueError(f'Invalid review details for {item_id}')
        console = taxonomy.console(card['console'])
        family = taxonomy.family(card['family'])
        if family['console'] != card['console']:
            raise ValueError(f'Fault family and console disagree for {item_id}')
        wrong = card['wrong_options']
        if item['response_type'] == 'mcq_single':
            required_wrong = set(item['choices']) - {item['correct']}
        else:
            required_wrong = {'numeric_response'}
        if not isinstance(wrong, dict) or set(wrong) != required_wrong:
            raise ValueError(f'Every wrong option needs a review code for {item_id}')
        for answer_key, entry in wrong.items():
            if not isinstance(entry, dict) or set(entry) != {'code', 'why'}:
                raise ValueError(f'Malformed distractor review for {item_id}/{answer_key}')
            if (entry['code'] not in console['codes'] or entry['code'] not in family['codes'] or
                    not isinstance(entry['why'], str) or len(entry['why']) < 12):
                raise ValueError(f'Invalid distractor diagnosis for {item_id}/{answer_key}')
    if seen != expected_ids:
        raise ValueError('Exam review sidecar does not cover every item exactly once')
    return {'definition': copy.deepcopy(definition), 'sidecar': copy.deepcopy(sidecar),
            'forms': len(forms), 'banked_items': len(items_by_id),
            'practice_items': sum(value == 'practice' for value in item_partition.values()),
            'sealed_items': sum(value == 'sealed' for value in item_partition.values())}
