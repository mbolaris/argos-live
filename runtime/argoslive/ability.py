"""Deterministic nonexecuting ability scorers and versioned original suites."""
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import re

DATA = Path(__file__).with_name('data') / 'ability'
KINDS = {'numeric', 'choice', 'instruction', 'json', 'tool-call', 'tool-sequence'}
DEFAULT_KINDS = {'numeric', 'choice', 'instruction', 'json', 'tool-call'}
SUITE_COUNTS = {'quick': 20, 'standard': 70, 'challenge': 40, 'challenge-hard': 80, 'challenge-deep': 100, 'tool-schema': 40,
                'tool-plan': 40, 'tool-sequence': 40, 'mission-ops': 40, 'mission-budget': 30,
                'long-jobs': 24, 'pc-admin': 25}
PC_ADMIN_COUNTS = {'1.0.0': 30, '1.1.0': 30, '1.2.0': 25}
MISSION_OPS_COUNTS = {'1.0.0': 60, '1.0.1': 60, '1.0.2': 40, '1.0.3': 40}
MISSION_BUDGET_COUNTS = {'1.0.0': 24, '1.0.1': 30}
SUITE_KINDS = {'tool-schema': {'tool-call'}, 'tool-plan': {'tool-call'},
               'tool-sequence': {'tool-sequence'}, 'mission-ops': {'numeric', 'choice', 'json', 'tool-sequence'},
               'mission-budget': {'json'}, 'long-jobs': {'json'}, 'pc-admin': {'json'}}
# Suites written by scripts/build-worked-suites.py: each item names its family as its category.
WORKED_FAMILIES = {'long-jobs': ('queue', 'recover', 'shelf'),
                   'pc-admin': ('storage', 'access', 'network', 'backup', 'incident')}
# Practice and held-out questions of each type. Before 1.3.0, long-jobs had other question types.
LONG_JOBS_COUNTS = {'queue': (4, 2), 'recover': (4, 2), 'shelf': (8, 4)}
EARLY_LONG_JOBS_COUNTS = {
    '1.2.0': dict.fromkeys(('queue', 'recover'), (8, 4)),
    **dict.fromkeys(('1.0.0', '1.1.0'), dict.fromkeys(('dossier', 'plan', 'recover', 'repair'), (3, 3)))}
# mission-ops item families (ID prefix -> scorer kind), balanced by partition.
MISSION_OPS_FAMILIES = {'ledger': 'numeric', 'gonogo': 'choice', 'replay': 'json',
                        'manifest': 'json', 'procedure': 'tool-sequence'}
SUITE_NAMES = ('quick, standard, challenge, challenge-hard, challenge-deep, tool-schema, tool-plan, '
               'tool-sequence, mission-ops, mission-budget, long-jobs, or pc-admin')
LIMIT = 65536


def object_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key')
        result[key] = value
    return result


def decode(text):
    def reject(value):
        raise ValueError('Nonfinite JSON number')
    return json.loads(text, object_pairs_hook=object_pairs, parse_constant=reject)


def shape(value, expected):
    """Closed reference-derived schema; booleans are not integers."""
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(shape(value[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(value) == len(expected) and all(shape(v, e) for v, e in zip(value, expected))
    return type(expected) in (str, int, bool, type(None))


def answer_text(text):
    text = text.strip()
    if text.startswith('```') and text.endswith('```'):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[0] in ('```', '```json', '```text'):
            text = '\n'.join(lines[1:-1]).strip()
    return text


def last_object(text):
    """The last JSON object in a reply that may show its work first."""
    ends = [m.end() for m in re.finditer(r'\}', text)][-1:]
    for end in ends:
        for start in reversed([m.start() for m in re.finditer(r'\{', text[:end])][-64:]):
            try:
                if isinstance(decode(text[start:end]), dict):
                    return text[start:end]
            except (ValueError, RecursionError):
                continue
    raise ValueError('Expected a JSON object')


def numeric(text):
    text = re.sub(r'^(?:answer|result|final answer|the answer is)\s*:?\s*', '', text, flags=re.I)
    text = text[:-1] if text.endswith('.') else text
    text = text.strip()
    if not re.fullmatch(r'[+-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?', text):
        raise ValueError('Expected one numeric answer')
    try:
        result = Decimal(text.replace(',', ''))
    except InvalidOperation as exc:
        raise ValueError('Invalid numeric answer') from exc
    if not result.is_finite():
        raise ValueError('Nonfinite answer')
    return result


def score(item, response):
    result = {'item_id': item['id'], 'score': 0, 'outcome': 'format_error',
              'format_valid': False, 'tool_execution_verified': False}
    if not isinstance(response, str) or len(response) > LIMIT:
        return result
    try:
        if len(response.encode('utf-8')) > LIMIT:
            return result
    except UnicodeError:
        return result
    text = answer_text(response)
    rule = item['scorer']
    try:
        kind = rule['kind']
        if kind == 'numeric':
            correct = numeric(text) == Decimal(rule['expected'])
        elif kind == 'choice':
            text = re.sub(r'^(?:answer|the answer is)\s*:?\s*', '', text, flags=re.I).strip('(). ')
            if not re.fullmatch(r'[A-Da-d]', text):
                raise ValueError('Expected a choice letter')
            correct = text.upper() == rule['expected']
        elif kind == 'instruction':
            if not text:
                raise ValueError('Empty answer')
            words = re.findall(r"\b[\w'-]+\b", text)
            correct = (rule['min_words'] <= len(words) <= rule['max_words']
                       and all(word.lower() in {w.lower() for w in words} for word in rule['keywords'])
                       and ('\n' not in text if rule['one_line'] else True)
                       and (text.isupper() if rule.get('uppercase') else True))
        elif kind in ('json', 'tool-call', 'tool-sequence'):
            value = decode(last_object(text) if rule.get('reply') == 'last-object' else text)
            if not shape(value, rule['expected']):
                raise ValueError('Expected closed JSON schema')
            if kind == 'tool-call' and not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', value['name']):
                raise ValueError('Invalid tool name')
            if kind == 'tool-sequence' and any(
                    not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', call['name'])
                    for call in value['steps']):
                raise ValueError('Invalid tool name')
            correct = value == rule['expected']
        else:
            raise ValueError('Unsupported scorer')
    except (ValueError, TypeError, KeyError, RecursionError, InvalidOperation):
        return result
    result.update(score=int(correct), outcome='pass' if correct else 'wrong_answer', format_valid=True)
    return result


def validate(data):
    expected_count = None
    if isinstance(data, dict):
        suite, version = data.get('suite'), data.get('version')
        if suite == 'mission-ops' and isinstance(version, str):
            expected_count = MISSION_OPS_COUNTS.get(version)
        elif suite == 'mission-budget' and isinstance(version, str):
            expected_count = MISSION_BUDGET_COUNTS.get(version)
        elif suite == 'pc-admin' and isinstance(version, str):
            expected_count = PC_ADMIN_COUNTS.get(version)
        elif isinstance(suite, str):
            expected_count = SUITE_COUNTS.get(suite)
    if (not isinstance(data, dict) or data.get('schema') != 'argos-ability-suite/1'
            or not isinstance(data.get('suite'), str)
            or data.get('suite') not in SUITE_COUNTS
            or not isinstance(data.get('version'), str)
            or not re.fullmatch(r'\d+\.\d+\.\d+', data.get('version', ''))
            or data.get('license') != 'MIT' or data.get('source') != 'original-argos-live'
            or data.get('omitted_categories') != ['code-execution']
            or not isinstance(data.get('items'), list)
            or expected_count is None or len(data['items']) != expected_count):
        raise ValueError('Invalid ability suite (expected ' + SUITE_NAMES + ')')
    seen, kinds = set(), set()
    for item in data['items']:
        if (not isinstance(item, dict) or not re.fullmatch(r'[a-z]+-\d{2}', item.get('id', ''))
                or item['id'] in seen or not isinstance(item.get('prompt'), str)
                or not 1 <= len(item['prompt']) <= 4096
                or not isinstance(item.get('scorer'), dict) or item['scorer'].get('kind') not in KINDS):
            raise ValueError('Invalid ability item')
        seen.add(item['id'])
        kinds.add(item['scorer']['kind'])
        rule = item['scorer']
        kind = rule['kind']
        if kind == 'instruction':
            if (type(rule.get('min_words')) is not int or type(rule.get('max_words')) is not int
                    or not 0 <= rule['min_words'] <= rule['max_words'] <= 256
                    or type(rule.get('one_line')) is not bool or type(rule.get('uppercase', False)) is not bool
                    or not isinstance(rule.get('keywords'), list) or not rule['keywords']
                    or any(not isinstance(word, str) or not re.fullmatch(r'[a-zA-Z]{1,64}', word) for word in rule['keywords'])):
                raise ValueError('Invalid instruction constraints')
        elif kind == 'numeric':
            if not isinstance(rule.get('expected'), str) or len(rule['expected']) > 128:
                raise ValueError('Invalid numeric reference')
        elif kind == 'choice':
            if rule.get('expected') not in ('A', 'B', 'C', 'D'):
                raise ValueError('Invalid choice reference')
        elif kind in ('tool-call', 'tool-sequence'):
            expected = rule.get('expected')
            if kind == 'tool-call':
                if (not isinstance(expected, dict) or set(expected) != {'name', 'arguments'}
                        or not isinstance(expected['arguments'], dict) or not isinstance(expected['name'], str)
                        or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', expected['name'])):
                    raise ValueError('Invalid inert tool reference')
                targets = [expected]
            else:
                # mission-ops procedures repeat a tool once per loop, so they allow longer plans.
                lengths = range(4, 9) if data['suite'] == 'mission-ops' else (2, 3)
                if (data['suite'] not in ('tool-sequence', 'mission-ops') or not isinstance(expected, dict)
                        or set(expected) != {'steps'} or not isinstance(expected['steps'], list)
                        or len(expected['steps']) not in lengths):
                    raise ValueError('Invalid inert tool sequence reference')
                targets = expected['steps']
                if any(not isinstance(call, dict) or set(call) != {'name', 'arguments'}
                       or not isinstance(call['name'], str)
                       or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', call['name'])
                       or not isinstance(call['arguments'], dict) for call in targets):
                    raise ValueError('Invalid inert tool sequence step')
                if data['suite'] == 'tool-sequence' and len({call['name'] for call in targets}) != len(targets):
                    raise ValueError('Tool sequence steps must use distinct tools')
            has_schemas = 'available_tools' in rule
            if data['suite'] in ('tool-schema', 'tool-plan', 'tool-sequence') and not has_schemas:
                raise ValueError('Missing provided tool schemas')
            if ((kind == 'tool-call' and data['suite'] == 'challenge' and
                 ((data['version'] == '1.0.0' and has_schemas) or
                  (data['version'] != '1.0.0' and not has_schemas))) or
                    has_schemas and data['suite'] not in ('challenge', 'challenge-hard', 'challenge-deep', 'tool-schema', 'tool-plan', 'tool-sequence', 'mission-ops')):
                raise ValueError('Challenge tool-schema version mismatch')
            if has_schemas:
                partition = rule.get('partition')
                schemas = rule.get('available_tools')
                schema_count = {'tool-schema': 3, 'tool-plan': 4,
                                'tool-sequence': 4, 'mission-ops': 5}.get(data['suite'], 4)
                partition_valid = (partition in ('practice', 'heldout')
                                   if data['suite'] in ('challenge-hard', 'challenge-deep', 'tool-schema', 'tool-plan', 'tool-sequence', 'mission-ops')
                                   else partition is None)
                if (not partition_valid or not isinstance(schemas, list)
                        or len(schemas) != schema_count):
                    raise ValueError('Invalid tool-suite partition or available tools')
                names = set()
                targets_by_name = {}
                for schema in schemas:
                    if (not isinstance(schema, dict) or set(schema) != {'name', 'description', 'arguments'}
                            or not isinstance(schema['name'], str)
                            or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', schema['name'])
                            or not isinstance(schema['description'], str)
                            or not 1 <= len(schema['description']) <= 256
                            or schema['name'] in names or not isinstance(schema['arguments'], dict)
                            or not schema['arguments']):
                        raise ValueError('Invalid provided tool schema')
                    names.add(schema['name'])
                    targets_by_name[schema['name']] = schema
                    if any(not isinstance(key, str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,63}', key)
                           or value not in ('string', 'integer', 'boolean')
                           for key, value in schema['arguments'].items()):
                        raise ValueError('Invalid provided argument schema')
                type_names = {str: 'string', int: 'integer', bool: 'boolean'}
                for target_call in targets:
                    target = targets_by_name.get(target_call['name'])
                    if (target is None or set(target_call['arguments']) != set(target['arguments']) or
                            any(type_names.get(type(value)) != target['arguments'][key]
                                for key, value in target_call['arguments'].items())):
                        raise ValueError('Expected tool call does not match a provided schema')
                if json.dumps({'tools': schemas}, separators=(',', ':'), ensure_ascii=False) not in item['prompt']:
                    raise ValueError('Prompt does not include its available tool schemas')
        for field, outcome in [('reference', 'pass'), ('wrong', 'wrong_answer'), ('malformed', 'format_error')]:
            if not isinstance(item.get(field), str) or score(item, item[field])['outcome'] != outcome:
                raise ValueError('Reference/wrong/format fixtures do not match scorer')
    expected_kinds = SUITE_KINDS.get(data['suite'], DEFAULT_KINDS)
    if kinds != expected_kinds:
        raise ValueError('Missing scorer category')
    if data['suite'] == 'challenge' and data['version'] in ('1.1.0', '1.2.0', '1.3.0', '1.3.1'):
        action_items = [item for item in data['items'] if item['scorer']['kind'] == 'tool-call']
        positions = []
        for item in action_items:
            schemas = item['scorer']['available_tools']
            positions.append(next(index for index, schema in enumerate(schemas)
                                  if schema['name'] == item['scorer']['expected']['name']))
        if (len(action_items) != 8 or any(not 0 <= position < 4 for position in positions) or
                sorted(positions.count(position) for position in range(4)) != [2, 2, 2, 2]):
            raise ValueError('Challenge tool target position must be balanced')
    if data['suite'] == 'challenge-deep':
        partitions = {partition: [item for item in data['items']
                                  if item['scorer'].get('partition') == partition]
                      for partition in ('practice', 'heldout')}
        expected_kinds = ('numeric', 'choice', 'instruction', 'json', 'tool-call')
        for partition, items in partitions.items():
            counts = {kind: sum(item['scorer']['kind'] == kind for item in items)
                      for kind in expected_kinds}
            if len(items) != 50 or counts != {kind: 10 for kind in expected_kinds}:
                raise ValueError('Challenge-deep requires ten items of every type in each partition')
        tool_positions = []
        schema_names = {'practice': set(), 'heldout': set()}
        argument_keys = {'practice': set(), 'heldout': set()}
        for item in data['items']:
            if item['scorer']['kind'] == 'tool-call':
                schemas = item['scorer'].get('available_tools')
                if not isinstance(schemas, list):
                    raise ValueError('Challenge-deep tool calls require provided schemas')
                partition = item['scorer']['partition']
                name = item['scorer']['expected']['name']
                schema_names[partition].update(schema['name'] for schema in schemas)
                argument_keys[partition].update(key for schema in schemas for key in schema['arguments'])
                tool_positions.append((partition, next(
                    index for index, schema in enumerate(schemas) if schema['name'] == name)))
        if (schema_names['practice'] & schema_names['heldout'] or
                argument_keys['practice'] & argument_keys['heldout']):
            raise ValueError('Challenge-deep practice and held-out tool schemas must be disjoint')
        for partition in ('practice', 'heldout'):
            positions = [position for side, position in tool_positions if side == partition]
            if len(positions) != 10 or max(positions.count(i) for i in range(4)) - min(
                    positions.count(i) for i in range(4)) > 1:
                raise ValueError('Challenge-deep tool target positions must be balanced')
    if data['suite'] == 'mission-ops':
        _validate_mission_ops(data['items'], per_partition=MISSION_OPS_COUNTS[data['version']] // 10)
    if data['suite'] in WORKED_FAMILIES:
        families = WORKED_FAMILIES[data['suite']]
        _validate_worked(data['items'], EARLY_LONG_JOBS_COUNTS.get(data['version'], LONG_JOBS_COUNTS) if data['suite'] == 'long-jobs'
                         else dict.fromkeys(families, (3, len(data['items']) // len(families) - 3)))
    if data['suite'] == 'mission-budget':
        from . import budgeted
        from math import gcd
        from collections import Counter
        if (data.get('budget_contract') != budgeted.contract_for_version(data['version']) or
                data['version'] not in MISSION_BUDGET_COUNTS):
            raise ValueError('Invalid mission-budget contract')
        counts = Counter()
        for item in data['items']:
            family = item['id'].split('-')[0]
            side = item['scorer'].get('partition')
            expected = item['scorer'].get('expected')
            keys = ('numerator', 'denominator') if side == 'practice' else ('upper', 'lower')
            if (family not in {'sampling', 'fuel', 'causal', 'knowledge', 'channels', 'depth'} or
                    side not in ('practice', 'heldout') or not isinstance(expected, dict) or set(expected) != set(keys) or
                    any(type(value) is not int for value in expected.values()) or expected[keys[1]] <= 0 or
                    gcd(expected[keys[0]], expected[keys[1]]) != 1 or
                    any('"'+key+'"' not in item['prompt'] for key in keys) or
                    '4096' not in item['prompt']):
                raise ValueError('Invalid mission-budget task or explicit output contract')
            counts[family, side] += 1
        per_partition = {'1.0.0': {'practice': 2, 'heldout': 2},
                         '1.0.1': {'practice': 3, 'heldout': 2}}[data['version']]
        expected = {(family, side): per_partition[side]
                    for family in ('sampling', 'fuel', 'causal', 'knowledge', 'channels', 'depth')
                    for side in ('practice', 'heldout')}
        if counts != expected:
            raise ValueError('mission-budget family and partition counts do not match its version')
    if data['suite'] in ('tool-schema', 'tool-plan', 'tool-sequence'):
        partitions = {partition: [item for item in data['items']
                                  if item['scorer'].get('partition') == partition]
                      for partition in ('practice', 'heldout')}
        if any(len(items) != 20 for items in partitions.values()):
            raise ValueError('Tool-schema suite requires balanced practice and held-out partitions')
        names, argument_keys = {}, {}
        for partition, items in partitions.items():
            names[partition] = {schema['name'] for item in items
                                for schema in item['scorer']['available_tools']}
            argument_keys[partition] = {key for item in items for schema in item['scorer']['available_tools']
                                        for key in schema['arguments']}
            target_positions = [0] * (3 if data['suite'] == 'tool-schema' else 4)
            counts = {}
            for item in items:
                expected = item['scorer']['expected']
                if data['suite'] == 'tool-sequence':
                    targets = expected['steps']
                    for call in targets:
                        counts[call['name']] = counts.get(call['name'], 0) + 1
                    expected_name = targets[0]['name']
                else:
                    expected_name = expected['name']
                    counts[expected_name] = counts.get(expected_name, 0) + 1
                position = next(index for index, schema in enumerate(item['scorer']['available_tools'])
                                if schema['name'] == expected_name)
                target_positions[position] += 1
                if data['suite'] == 'tool-sequence':
                    if len(targets) not in (2, 3):
                        raise ValueError('Tool sequence length must be two or three')
                    for index, call in enumerate(targets[1:], 1):
                        expected_refs = [value for value in call['arguments'].values()
                                         if isinstance(value, str) and value.startswith('$step')]
                        matches = [re.fullmatch(r'\$step([1-9][0-9]*)\.[a-z][a-z0-9_]*', ref)
                                   for ref in expected_refs]
                        if (not matches or any(match is None for match in matches) or
                                any(int(match.group(1)) > index for match in matches) or
                                max(int(match.group(1)) for match in matches) != index):
                            raise ValueError('Each later tool step requires a reference to the previous result')
                    if 'Reference bindings:' not in item['prompt']:
                        raise ValueError('Tool sequence prompt must state exact reference bindings')
            if data['suite'] == 'tool-sequence':
                if len(counts) != 10 or set(counts.values()) != {5}:
                    raise ValueError('Each tool sequence partition requires ten balanced target tools')
                lengths = [len(item['scorer']['expected']['steps']) for item in items]
                if lengths.count(2) != 10 or lengths.count(3) != 10:
                    raise ValueError('Tool sequence partitions require balanced two- and three-step tasks')
            elif len(counts) != 4 or set(counts.values()) != {5}:
                raise ValueError('Each tool partition requires four balanced target tools')
            if max(target_positions) - min(target_positions) > 1:
                raise ValueError('Tool target position must be balanced across available tools')
        if (names['practice'] & names['heldout'] or
                argument_keys['practice'] & argument_keys['heldout']):
            raise ValueError('Practice and held-out tool names and argument keys must be disjoint')
    return data


def _validate_worked(items, wanted):
    """The wanted number of practice and held-out items for every family, and prompts that name each output key."""
    counts = {}
    for item in items:
        family, rule = item.get('category'), item['scorer']
        if (item['id'].rsplit('-', 1)[0] != family or rule.get('reply') != 'last-object' or not isinstance(rule.get('expected'), dict) or not rule['expected']
                or any(f'"{key}"' not in item['prompt'] for key in rule['expected'])):
            raise ValueError('Invalid worked item family or output keys')
        counts[family, rule.get('partition')] = counts.get((family, rule.get('partition')), 0) + 1
    if counts != {(family, side): number for family, numbers in wanted.items() for side, number in zip(('practice', 'heldout'), numbers)}:
        raise ValueError('Worked suites need their set practice and held-out counts for every family')


def _validate_mission_ops(items, *, per_partition):
    """Balanced families, stated output keys, and disjoint practice and held-out vocabularies."""
    counts = {}
    names = {'practice': set(), 'heldout': set()}
    keys = {'practice': set(), 'heldout': set()}
    for item in items:
        family, number = item['id'].rsplit('-', 1)
        rule = item['scorer']
        partition = rule.get('partition')
        if (MISSION_OPS_FAMILIES.get(family) != rule['kind'] or partition not in names
                or partition != ('practice' if int(number) <= 6 else 'heldout')):
            raise ValueError('Invalid mission-ops item family or partition')
        counts[family, partition] = counts.get((family, partition), 0) + 1
        if rule['kind'] == 'json':
            if not isinstance(rule['expected'], dict) or any(
                    f'"{key}"' not in item['prompt'] for key in rule['expected']):
                raise ValueError('Mission-ops JSON prompts must name every output key')
            keys[partition].update(rule['expected'])
        if rule['kind'] == 'tool-sequence':
            if not isinstance(rule.get('available_tools'), list):
                raise ValueError('Mission-ops procedures require provided schemas')
            names[partition].update(schema['name'] for schema in rule['available_tools'])
            keys[partition].update(key for schema in rule['available_tools'] for key in schema['arguments'])
            if '"steps"' not in item['prompt'] or '"name" and "arguments"' not in item['prompt']:
                raise ValueError('Mission-ops procedures must state the step shape')
    if counts != {(family, partition): per_partition for family in MISSION_OPS_FAMILIES
                  for partition in ('practice', 'heldout')}:
        raise ValueError('Mission-ops requires balanced items of every family in each partition')
    if names['practice'] & names['heldout'] or keys['practice'] & keys['heldout']:
        raise ValueError('Mission-ops practice and held-out tool names and keys must be disjoint')


ARCHIVED_SUITE_FILES = {('mission-ops', '1.0.0'): 'archive/mission-ops-1.0.0.json',
                        ('mission-ops', '1.0.1'): 'archive/mission-ops-1.0.1.json',
                        ('mission-ops', '1.0.2'): 'archive/mission-ops-1.0.2.json',
                        ('challenge', '1.0.0'): 'archive/challenge-1.0.0.json',
                        ('challenge', '1.1.0'): 'archive/challenge-1.1.0.json',
                        ('challenge', '1.2.0'): 'archive/challenge-1.2.0.json',
                        ('challenge', '1.3.0'): 'archive/challenge-1.3.0.json',
                        ('tool-plan', '1.0.0'): 'archive/tool-plan-1.0.0.json',
                        ('mission-budget', '1.0.0'): 'archive/mission-budget-1.0.0.json',
                        ('long-jobs', '1.0.0'): 'archive/long-jobs-1.0.0.json',
                        ('long-jobs', '1.1.0'): 'archive/long-jobs-1.1.0.json',
                        ('long-jobs', '1.2.0'): 'archive/long-jobs-1.2.0.json',
                        ('pc-admin', '1.0.0'): 'archive/pc-admin-1.0.0.json',
                        ('pc-admin', '1.1.0'): 'archive/pc-admin-1.1.0.json'}


def load(suite='quick', version=None):
    if not isinstance(suite, str) or suite not in SUITE_COUNTS:
        raise ValueError('Choose ' + SUITE_NAMES)
    if version is not None and not isinstance(version, str):
        raise ValueError('Unknown version for ability suite')
    archived = ARCHIVED_SUITE_FILES.get((suite, version)) if version is not None else None
    path = DATA / archived if archived is not None else DATA / (suite + '.json')
    with path.open('rb') as stream:
        raw = stream.read(1024**2 + 1)
    if len(raw) > 1024**2:
        raise ValueError('Suite exceeds metadata limit')
    data = validate(decode(raw))
    if version is not None and data.get('version') != version:
        raise ValueError('Unknown version for ability suite')
    return data
