"""Validation for the original, uncalibrated text-only reasoning battery."""
import copy
import json
from pathlib import Path
import re

from ..shakedown import taxonomy

DATA = Path(__file__).resolve().parents[1] / 'data'
DEFINITION = DATA / 'proctor-reasoning-battery.json'
SIDECAR = DATA / 'proctor-reasoning-battery-sidecar.json'
SCHEMA = 'argos-proctor-exam-sidecar/1'
LIMIT = 4 * 1024 * 1024
FORM_PREFIXES = {
    'reasoning-practice-v1': ('reasoning-practice-', 'practice'),
    'reasoning-heldout-v1': ('reasoning-heldout-', 'sealed'),
}
SECTION_ORDER = ('patterns', 'series', 'relations')
SECTION_SIZES = {'patterns': 7, 'series': 7, 'relations': 6}
SECTION_TIMES = {'patterns': 8 * 60_000, 'series': 8 * 60_000, 'relations': 8 * 60_000}
LETTERS = set('ABCD')
ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\Z')


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate key in reasoning form JSON')
        result[key] = value
    return result


def _read(path):
    with Path(path).open('rb') as stream:
        raw = stream.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError('Reasoning form artifact exceeds the metadata limit')
    return json.loads(raw, object_pairs_hook=_pairs)


def load():
    return validate(_read(DEFINITION), _read(SIDECAR))


def validate(definition, sidecar):
    """Validate labels, 20-item section paths, original keys and distractor review."""
    if not isinstance(definition, dict) or set(definition) != {'manifest', 'forms'}:
        raise ValueError('Invalid reasoning cartridge definition')
    manifest = definition['manifest']
    required = {'cartridge_id', 'version', 'title', 'content_origin', 'calibration_status',
                'start_window_ms', 'abort_on_timeout', 'modelled_on', 'disclaimer'}
    if not isinstance(manifest, dict) or set(manifest) != required:
        raise ValueError('Reasoning form manifest is incomplete')
    if (manifest['cartridge_id'] != 'reasoning-battery' or
            manifest['title'] != 'Reasoning battery (IQ-test style)' or
            manifest['content_origin'] != 'argos_original' or
            manifest['calibration_status'] != 'uncalibrated'):
        raise ValueError('Reasoning battery must be original and explicitly uncalibrated')
    if (not isinstance(manifest['modelled_on'], str) or
            not manifest['modelled_on'].startswith('Original matrix-pattern, series, analogy and spatial-rule') or
            not isinstance(manifest['disclaimer'], str) or
            'not an IQ test' not in manifest['disclaimer'] or
            'human norms' not in manifest['disclaimer'] or
            'no IQ score or percentile' not in manifest['disclaimer']):
        raise ValueError('Reasoning form needs its style description and human-norm disclaimer')
    if (type(manifest['start_window_ms']) is not int or manifest['start_window_ms'] != 60_000 or
            type(manifest['abort_on_timeout']) is not bool or manifest['abort_on_timeout']):
        raise ValueError('Invalid reasoning form start or timeout policy')
    forms_value = definition['forms']
    if not isinstance(forms_value, list) or len(forms_value) != 2:
        raise ValueError('Reasoning battery needs separate practice and held-out forms')
    forms = {form.get('form_id'): form for form in forms_value if isinstance(form, dict)}
    if len(forms) != 2 or set(forms) != set(FORM_PREFIXES):
        raise ValueError('Reasoning battery needs one practice and one held-out form')

    items_by_id, partitions, prompts = {}, {}, set()
    for form_id, (prefix, partition) in FORM_PREFIXES.items():
        form = forms[form_id]
        if (set(form) != {'form_id', 'entry_module_id', 'modules'} or
                not isinstance(form['entry_module_id'], str)):
            raise ValueError(f'Invalid form header for {form_id}')
        modules = form['modules']
        if not isinstance(modules, list) or len(modules) != len(SECTION_ORDER):
            raise ValueError(f'Expected three timed sections in {form_id}')
        expected_ids = [f'{prefix.rstrip("-")}_{section}' for section in SECTION_ORDER]
        if form['entry_module_id'] != expected_ids[0]:
            raise ValueError(f'Invalid entry section in {form_id}')
        for ordinal, (module, section, module_id) in enumerate(
                zip(modules, SECTION_ORDER, expected_ids), 1):
            if not isinstance(module, dict) or set(module) != {
                    'module_id', 'ordinal', 'duration_ms', 'break_ms', 'aids', 'items', 'routes'}:
                raise ValueError(f'Invalid section module in {form_id}/{section}')
            if (module['module_id'] != module_id or type(module['ordinal']) is not int or
                    module['ordinal'] != ordinal or module['duration_ms'] != SECTION_TIMES[section] or
                    type(module['break_ms']) is not int or module['break_ms'] != 0 or module['aids'] != []):
                raise ValueError(f'Invalid section order or timing in {form_id}/{section}')
            questions = module['items']
            if (not isinstance(questions, list) or len(questions) != SECTION_SIZES[section] or
                    any(not isinstance(item, dict) or item.get('domain') != section for item in questions)):
                raise ValueError(f'Invalid question count or section in {form_id}/{section}')
            next_id = expected_ids[ordinal] if ordinal < len(expected_ids) else None
            if module['routes'] != [{'minimum': 0, 'maximum': SECTION_SIZES[section],
                                     'next_module_id': next_id}]:
                raise ValueError(f'Invalid section route in {form_id}/{section}')
            for item in questions:
                item_id = item.get('item_id')
                if (not isinstance(item_id, str) or not ID.fullmatch(item_id) or
                        not item_id.startswith(prefix) or item_id in items_by_id):
                    raise ValueError(f'Invalid or duplicate question ID in {form_id}/{section}')
                prompt = item.get('prompt')
                normalized = ' '.join(prompt.casefold().split()) if isinstance(prompt, str) else ''
                if not normalized or normalized in prompts:
                    raise ValueError(f'Missing or repeated prompt in {item_id}')
                prompts.add(normalized)
                choices = item.get('choices')
                if (item.get('response_type') != 'mcq_single' or not isinstance(choices, dict) or
                        set(choices) != LETTERS or any(not isinstance(v, str) or not v.strip() for v in choices.values()) or
                        not isinstance(item.get('correct'), str) or item['correct'] not in LETTERS):
                    raise ValueError(f'Invalid answer contract in {item_id}')
                items_by_id[item_id] = item
                partitions[item_id] = partition

    if not isinstance(sidecar, dict) or set(sidecar) != {
            'schema', 'cartridge_id', 'version', 'review_method', 'cards'}:
        raise ValueError('Invalid reasoning sidecar header')
    if (sidecar['schema'] != SCHEMA or sidecar['cartridge_id'] != manifest['cartridge_id'] or
            sidecar['version'] != manifest['version'] or not isinstance(sidecar['cards'], list) or
            not isinstance(sidecar['review_method'], str) or
            'second-pass' not in sidecar['review_method'].casefold()):
        raise ValueError('Reasoning sidecar does not match the reviewed cartridge')
    seen = set()
    for card in sidecar['cards']:
        keys = {'item_id', 'partition', 'section', 'skill', 'console', 'family',
                'correct_reason', 'wrong_options'}
        if not isinstance(card, dict) or set(card) != keys:
            raise ValueError('Malformed reasoning review card')
        item_id = card['item_id']
        if item_id not in items_by_id or item_id in seen:
            raise ValueError(f'Unknown or duplicate reasoning review item {item_id!r}')
        seen.add(item_id)
        item = items_by_id[item_id]
        if (card['partition'] != partitions[item_id] or card['section'] != item['domain'] or
                not isinstance(card['skill'], str) or not card['skill'].strip() or
                not isinstance(card['correct_reason'], str) or len(card['correct_reason']) < 16):
            raise ValueError(f'Invalid review details for {item_id}')
        console = taxonomy.console(card['console'])
        family = taxonomy.family(card['family'])
        if family['console'] != card['console']:
            raise ValueError(f'Fault family and console disagree for {item_id}')
        wrong = card['wrong_options']
        expected_wrong = LETTERS - {item['correct']}
        if not isinstance(wrong, dict) or set(wrong) != expected_wrong:
            raise ValueError(f'Every wrong option needs a review code for {item_id}')
        for answer, entry in wrong.items():
            if (not isinstance(entry, dict) or set(entry) != {'code', 'why'} or
                    entry['code'] not in console['codes'] or entry['code'] not in family['codes'] or
                    not isinstance(entry['why'], str) or len(entry['why']) < 24):
                raise ValueError(f'Invalid distractor diagnosis for {item_id}/{answer}')
    if seen != set(items_by_id):
        raise ValueError('Reasoning sidecar does not cover every question exactly once')
    return {'forms': len(forms), 'practice_items': sum(v == 'practice' for v in partitions.values()),
            'sealed_items': sum(v == 'sealed' for v in partitions.values()),
            'sections': list(SECTION_ORDER)}
