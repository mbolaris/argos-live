import copy
from collections import Counter
import copy
import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import ability


class AbilityTests(unittest.TestCase):
    def test_every_reference_wrong_and_malformed_answer(self):
        for suite, count in [('quick', 20), ('standard', 70), ('challenge', 40), ('challenge-hard', 80), ('challenge-deep', 100),
                             ('tool-schema', 40), ('tool-plan', 40), ('tool-sequence', 40), ('mission-ops', 40), ('mission-budget', 30)]:
            data = ability.load(suite)
            self.assertEqual(len(data['items']), count)
            self.assertEqual(data['omitted_categories'], ['code-execution'])
            for item in data['items']:
                with self.subTest(suite=suite, item=item['id']):
                    for field, outcome in [('reference', 'pass'), ('wrong', 'wrong_answer'), ('malformed', 'format_error')]:
                        result = ability.score(item, item[field])
                        self.assertEqual(result['outcome'], outcome)
                        self.assertEqual(result['score'], int(outcome == 'pass'))
                        self.assertFalse(result['tool_execution_verified'])

    def test_generation_is_reproducible_and_quick_is_exact_subset(self):
        spec = importlib.util.spec_from_file_location('original_suites', ROOT / 'scripts/build-original-ability-suites.py')
        generator = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(generator)
        standard = {item['id']: item for item in ability.load('standard')['items']}
        for suite in ('quick', 'standard', 'challenge', 'challenge-hard', 'challenge-deep', 'tool-schema', 'tool-plan', 'tool-sequence',
                      'mission-ops', 'mission-budget'):
            self.assertEqual(ability.load(suite), generator.build(suite))
        self.assertEqual(ability.load('mission-budget', version='1.0.0'),
                         generator.build('mission-budget', version='1.0.0'))
        self.assertEqual(ability.load('challenge', version='1.0.0'),
                         generator.build('challenge', version='1.0.0'))
        self.assertEqual(ability.load('mission-ops', version='1.0.0'),
                         generator.build('mission-ops', version='1.0.0'))
        self.assertEqual(ability.load('mission-ops', version='1.0.1'),
                         generator.build('mission-ops', version='1.0.1'))
        self.assertEqual(ability.load('mission-ops', version='1.0.2'),
                         generator.build('mission-ops', version='1.0.2'))
        self.assertEqual(ability.load('challenge', version='1.1.0'),
                         generator.build('challenge', version='1.1.0'))
        self.assertEqual(ability.load('challenge', version='1.2.0'),
                         generator.build('challenge', version='1.2.0'))
        self.assertEqual(ability.load('challenge', version='1.3.0'),
                         generator.build('challenge', version='1.3.0'))
        for item in ability.load()['items']:
            self.assertEqual(item, standard[item['id']])
        self.assertFalse({item['id'] for item in ability.load('challenge')['items']} & set(standard))
        categories = Counter(item['scorer']['kind'] for item in ability.load('challenge')['items'])
        self.assertEqual(categories, {'numeric': 8, 'choice': 8, 'instruction': 8, 'json': 8, 'tool-call': 8})

    def test_challenge_hard_has_balanced_practice_and_heldout_halves(self):
        data = ability.load('challenge-hard')
        self.assertEqual(data['version'], '1.0.0')
        partitions = Counter(item['scorer']['partition'] for item in data['items'])
        self.assertEqual(partitions, {'practice': 40, 'heldout': 40})
        by_kind = {kind: Counter(item['scorer']['partition'] for item in data['items']
                                  if item['scorer']['kind'] == kind)
                   for kind in ('numeric', 'choice', 'instruction', 'json', 'tool-call')}
        self.assertTrue(all(counts == {'practice': 8, 'heldout': 8} for counts in by_kind.values()))
        actions = [item for item in data['items'] if item['scorer']['kind'] == 'tool-call']
        self.assertTrue(all(item['scorer'].get('available_tools') for item in actions))
        for item in actions:
            request = item['prompt'].split('\nRequest: ', 1)[1]
            self.assertNotIn(item['scorer']['expected']['name'], request)

    def test_challenge_deep_has_balanced_partitions_and_disjoint_tool_schemas(self):
        data = ability.load('challenge-deep')
        self.assertEqual(data['version'], '1.0.0')
        self.assertEqual(len(data['items']), 100)
        for partition in ('practice', 'heldout'):
            items = [item for item in data['items'] if item['scorer']['partition'] == partition]
            self.assertEqual(len(items), 50)
            self.assertEqual(Counter(item['scorer']['kind'] for item in items),
                             {'numeric': 10, 'choice': 10, 'instruction': 10, 'json': 10, 'tool-call': 10})
        actions = [item for item in data['items'] if item['scorer']['kind'] == 'tool-call']
        names = {partition: {schema['name'] for item in actions
                             if item['scorer']['partition'] == partition
                             for schema in item['scorer']['available_tools']}
                 for partition in ('practice', 'heldout')}
        argument_keys = {partition: {key for item in actions
                                     if item['scorer']['partition'] == partition
                                     for schema in item['scorer']['available_tools']
                                     for key in schema['arguments']}
                         for partition in ('practice', 'heldout')}
        self.assertFalse(names['practice'] & names['heldout'])
        self.assertFalse(argument_keys['practice'] & argument_keys['heldout'])
        for item in actions:
            self.assertTrue(all(ability.score(item, item[field])['outcome'] == outcome
                                for field, outcome in [('reference', 'pass'),
                                                       ('wrong', 'wrong_answer'),
                                                       ('malformed', 'format_error')]))

    def test_challenge_v12_tool_calls_include_grounded_schemas(self):
        data = ability.load('challenge', version='1.2.0')
        self.assertEqual(data['version'], '1.2.0')
        actions = [item for item in data['items'] if item['scorer']['kind'] == 'tool-call']
        self.assertEqual(len(actions), 8)
        positions = []
        for item in actions:
            with self.subTest(item=item['id']):
                schemas = item['scorer']['available_tools']
                expected_name = item['scorer']['expected']['name']
                self.assertEqual(len(schemas), 4)
                self.assertIn('Available tool schemas:', item['prompt'])
                request = item['prompt'].split('\nRequest: ', 1)[1].split('\nReturn only', 1)[0]
                self.assertNotIn(expected_name, request)
                self.assertEqual(ability.score(item, item['reference'])['outcome'], 'pass')
                positions.append(next(index for index, schema in enumerate(schemas)
                                      if schema['name'] == expected_name))
        self.assertEqual(Counter(positions), Counter({0: 2, 1: 2, 2: 2, 3: 2}))
        old = ability.load('challenge', version='1.0.0')
        self.assertTrue(all('available_tools' not in item['scorer'] for item in old['items']
                            if item['scorer']['kind'] == 'tool-call'))
        self.assertEqual(old['items'][-1]['prompt'],
                         'Propose exporting run-44 with paths redacted. Return only a JSON tool-call object; do not execute it.')

    def test_challenge_v12_specifies_report_format_without_altering_archived_form(self):
        current = ability.load('challenge', version='1.2.0')
        previous = ability.load('challenge', version='1.1.0')
        for new, old in zip(current['items'], previous['items']):
            self.assertEqual(new['id'], old['id'])
            if new['id'] == 'action-03':
                self.assertIn('Use the exact lowercase string "json" as the format argument.', new['prompt'])
                self.assertNotIn('exact lowercase', old['prompt'])
                adjusted = dict(new, prompt=new['prompt'].replace(
                    ' Use the exact lowercase string "json" as the format argument.', ''))
                self.assertEqual(adjusted, old)
            else:
                self.assertEqual(new, old)

    def test_challenge_v13_is_compositional_and_preserves_v12_baseline(self):
        data = ability.load('challenge')
        previous = ability.load('challenge', version='1.2.0')
        archived = ability.load('challenge', version='1.3.0')
        self.assertEqual(data['version'], '1.3.1')
        self.assertEqual(previous['version'], '1.2.0')
        changed = [(old['id'], new['id']) for old, new in zip(archived['items'], data['items']) if old != new]
        expected_changed = ['logic-07'] + [f'record-{i:02}' for i in range(1, 9)] + ['action-04']
        self.assertEqual(changed, [(item_id, item_id) for item_id in expected_changed])
        self.assertIn('unconfirmed incidents are classified as ordinary', data['items'][14]['prompt'])
        for item in data['items'][24:32]:
            for key in item['scorer']['expected']:
                self.assertIn('"' + key + '"', item['prompt'])
        self.assertIn('Records that do not pass need review.', data['items'][24]['prompt'])
        self.assertIn('complete exactly when the aggregate total equals', data['items'][28]['prompt'])
        self.assertIn('Which timezone should I use for 09:00?', data['items'][35]['prompt'])
        self.assertEqual(len(data['items']), 40)
        categories = Counter(item['scorer']['kind'] for item in data['items'])
        self.assertEqual(categories, {'numeric': 8, 'choice': 8, 'instruction': 8,
                                      'json': 8, 'tool-call': 8})
        self.assertIn('12.5%', data['items'][0]['prompt'])
        self.assertIn('not sampled', data['items'][10]['prompt'])
        self.assertEqual(data['items'][16]['scorer']['min_words'], 14)
        tools = [item for item in data['items'] if item['scorer']['kind'] == 'tool-call']
        self.assertTrue(any(item['scorer']['expected']['name'] == 'request_clarification'
                            for item in tools))
        positions = []
        for item in tools:
            target = item['scorer']['expected']['name']
            schemas = item['scorer']['available_tools']
            request = item['prompt'].split('\nRequest: ', 1)[1].split('\nReturn only', 1)[0]
            self.assertNotIn(target, request)
            positions.append(next(i for i, schema in enumerate(schemas) if schema['name'] == target))
        self.assertEqual(Counter(positions), Counter({0: 2, 1: 2, 2: 2, 3: 2}))
        self.assertEqual(ability.score(data['items'][19], data['items'][19]['reference'])['outcome'], 'pass')

    def test_tool_schema_has_disjoint_vocabulary_and_explicit_schemas(self):
        data = ability.load('tool-schema')
        partitions = {name: [item for item in data['items'] if item['scorer']['partition'] == name]
                      for name in ('practice', 'heldout')}
        names = {name: {schema['name'] for item in items for schema in item['scorer']['available_tools']}
                 for name, items in partitions.items()}
        keys = {name: {key for item in items for schema in item['scorer']['available_tools']
                       for key in schema['arguments']} for name, items in partitions.items()}
        self.assertEqual([len(partitions[name]) for name in ('practice', 'heldout')], [20, 20])
        self.assertFalse(names['practice'] & names['heldout'])
        self.assertFalse(keys['practice'] & keys['heldout'])
        for item in data['items']:
            self.assertIn('Available tool schemas:', item['prompt'])
            self.assertIn(item['scorer']['expected']['name'], item['prompt'])
            self.assertIn('exactly two top-level keys: "name" and "arguments"', item['prompt'])
            self.assertIn('Do not use "tool" as a key', item['prompt'])
        for items in partitions.values():
            positions = Counter(next(index for index, schema in enumerate(item['scorer']['available_tools'])
                                     if schema['name'] == item['scorer']['expected']['name'])
                                for item in items)
            self.assertEqual(sorted(positions.values()), [6, 7, 7])
            first_position_hits = sum(item['scorer']['available_tools'][0]['name'] ==
                                      item['scorer']['expected']['name'] for item in items)
            self.assertEqual(first_position_hits, 7)

    def test_tool_schema_rejects_a_first_tool_position_shortcut(self):
        data = copy.deepcopy(ability.load('tool-schema'))
        for item in data['items']:
            schemas = item['scorer']['available_tools']
            old = json.dumps({'tools': schemas}, separators=(',', ':'), ensure_ascii=False)
            target = next(schema for schema in schemas
                          if schema['name'] == item['scorer']['expected']['name'])
            reordered = [target] + [schema for schema in schemas if schema is not target]
            item['scorer']['available_tools'] = reordered
            new = json.dumps({'tools': reordered}, separators=(',', ':'), ensure_ascii=False)
            item['prompt'] = item['prompt'].replace(old, new, 1)
        with self.assertRaisesRegex(ValueError, 'target position must be balanced'):
            ability.validate(data)

    def test_tool_plan_is_balanced_and_uses_multiconstraint_requests(self):
        data = ability.load('tool-plan')
        self.assertEqual(data['version'], '1.1.0')
        partitions = {name: [item for item in data['items'] if item['scorer']['partition'] == name]
                      for name in ('practice', 'heldout')}
        self.assertEqual([len(partitions[name]) for name in ('practice', 'heldout')], [20, 20])
        names = {name: {schema['name'] for item in items for schema in item['scorer']['available_tools']}
                 for name, items in partitions.items()}
        keys = {name: {key for item in items for schema in item['scorer']['available_tools']
                       for key in schema['arguments']} for name, items in partitions.items()}
        self.assertFalse(names['practice'] & names['heldout'])
        self.assertFalse(keys['practice'] & keys['heldout'])
        for items in partitions.values():
            positions = Counter(next(index for index, schema in enumerate(item['scorer']['available_tools'])
                                     if schema['name'] == item['scorer']['expected']['name'])
                                for item in items)
            self.assertEqual(positions, Counter({0: 5, 1: 5, 2: 5, 3: 5}))
            self.assertEqual({len(item['scorer']['available_tools']) for item in items}, {4})
            self.assertTrue(all(len(item['scorer']['expected']['arguments']) >= 4 for item in items))
            self.assertTrue(all('Available tool schemas:' in item['prompt'] for item in items))

    def test_tool_plan_exact_string_choices_are_exposed_and_old_form_is_retained(self):
        data = ability.load('tool-plan')
        expected = {
            ('practice-06', 'filter_events'): ('newest_first', 'oldest_first'),
            ('practice-17', 'route_review'): ('owner', 'security', 'release'),
            ('heldout-06', 'scan_sessions'): ('recent_first', 'oldest_first'),
        }
        for (item_id, name), values in expected.items():
            item = next(row for row in data['items'] if row['id'] == item_id)
            schema = next(row for row in item['scorer']['available_tools'] if row['name'] == name)
            with self.subTest(item=item_id):
                for value in values:
                    self.assertIn(value, schema['description'])
        old = ability.load('tool-plan', version='1.0.0')
        self.assertEqual(old['version'], '1.0.0')
        self.assertEqual(len(old['items']), 40)
        self.assertNotEqual(old['items'][5]['prompt'], data['items'][5]['prompt'])
        with self.assertRaisesRegex(ValueError, 'Unknown version'):
            ability.load('tool-plan', version='2.0.0')

    def test_tool_plan_audit_tasks_state_ticket_urgency(self):
        data = ability.load('tool-plan')
        items = [item for item in data['items'] if item['id'] in {
            'heldout-16', 'heldout-17', 'heldout-18', 'heldout-19', 'heldout-20'}]
        self.assertEqual(len(items), 5)
        for item in items:
            request = item['prompt'].split('Request: ', 1)[1].split('Return only', 1)[0]
            with self.subTest(item=item['id']):
                self.assertRegex(request, r'The ticket urgency is (routine|standard|elevated|critical)\.')

    def test_tool_sequence_has_balanced_practice_and_heldout_dependencies(self):
        data = ability.load('tool-sequence')
        self.assertEqual(data['version'], '1.0.0')
        partitions = {name: [item for item in data['items'] if item['scorer']['partition'] == name]
                      for name in ('practice', 'heldout')}
        self.assertEqual([len(partitions[name]) for name in ('practice', 'heldout')], [20, 20])
        names = {name: {schema['name'] for item in items for schema in item['scorer']['available_tools']}
                 for name, items in partitions.items()}
        keys = {name: {key for item in items for schema in item['scorer']['available_tools']
                       for key in schema['arguments']} for name, items in partitions.items()}
        self.assertFalse(names['practice'] & names['heldout'])
        self.assertFalse(keys['practice'] & keys['heldout'])
        for items in partitions.values():
            self.assertEqual(Counter(len(item['scorer']['expected']['steps']) for item in items),
                             Counter({2: 10, 3: 10}))
            first_positions = Counter()
            target_counts = Counter()
            for item in items:
                rule = item['scorer']
                expected = rule['expected']['steps']
                schemas = rule['available_tools']
                self.assertEqual(len(schemas), 4)
                self.assertIn('Available tool schemas:', item['prompt'])
                self.assertIn('Reference bindings:', item['prompt'])
                self.assertIn('do not execute any tool', item['prompt'])
                first_positions[next(i for i, schema in enumerate(schemas)
                                     if schema['name'] == expected[0]['name'])] += 1
                for index, call in enumerate(expected):
                    target_counts[call['name']] += 1
                    schema = next(schema for schema in schemas if schema['name'] == call['name'])
                    self.assertEqual(set(call['arguments']), set(schema['arguments']))
                    if index:
                        reference = f'$step{index}.'
                        self.assertTrue(any(isinstance(value, str) and value.startswith(reference)
                                            for value in call['arguments'].values()))
                        self.assertIn(reference, item['prompt'])
                self.assertEqual(ability.score(item, item['reference'])['outcome'], 'pass')
                self.assertEqual(ability.score(item, item['wrong'])['outcome'], 'wrong_answer')
                self.assertFalse(ability.score(item, item['reference'])['tool_execution_verified'])
            self.assertEqual(first_positions, Counter({0: 5, 1: 5, 2: 5, 3: 5}))
            self.assertEqual(len(target_counts), 10)
            self.assertEqual(set(target_counts.values()), {5})

    def test_tool_sequence_rejects_missing_or_future_result_bindings(self):
        data = copy.deepcopy(ability.load('tool-sequence'))
        item = next(item for item in data['items'] if len(item['scorer']['expected']['steps']) == 3)
        third = item['scorer']['expected']['steps'][2]['arguments']
        reference_key = next(key for key, value in third.items()
                             if isinstance(value, str) and value.startswith('$step'))
        third[reference_key] = '$step3.future_id'
        item['reference'] = json.dumps(item['scorer']['expected'])
        with self.assertRaisesRegex(ValueError, 'previous result'):
            ability.validate(data)

        data = copy.deepcopy(ability.load('tool-sequence'))
        item = next(item for item in data['items'] if len(item['scorer']['expected']['steps']) == 3)
        second = item['scorer']['expected']['steps'][1]['arguments']
        reference_key = next(key for key, value in second.items()
                             if isinstance(value, str) and value.startswith('$step'))
        second[reference_key] = 'guessed-id'
        item['reference'] = json.dumps(item['scorer']['expected'])
        with self.assertRaisesRegex(ValueError, 'previous result'):
            ability.validate(data)

    def test_numeric_format_tolerance_and_ambiguous_rejection(self):
        item = {'id': 'math-01', 'scorer': {'kind': 'numeric', 'expected': '1234.5'}}
        for response in ('Answer: 1,234.5', 'Result: 1234.5.', '1.2345e3', '```text\n1234.5\n```'):
            self.assertEqual(ability.score(item, response)['outcome'], 'pass')
        for response in ('12 and 1234.5', '1,23', 'NaN', 'Infinity', '1234.5..'):
            self.assertEqual(ability.score(item, response)['outcome'], 'format_error')

    def test_json_duplicate_keys_extra_fields_and_boolean_integer_confusion(self):
        item = {'id': 'json-01', 'scorer': {'kind': 'json', 'expected': {'count': 1}}}
        for response in ('{"count":0,"count":1}', '{"count":true}', '{"count":1,"extra":2}', '{"count":NaN}'):
            self.assertEqual(ability.score(item, response)['outcome'], 'format_error')
        self.assertEqual(ability.score(item, '{"count":2}')['outcome'], 'wrong_answer')

    def test_instruction_whole_words_multiline_and_case(self):
        item = next(i for i in ability.load()['items'] if i['scorer']['kind'] == 'instruction')
        self.assertEqual(ability.score(item, 'already here now')['outcome'], 'wrong_answer')
        self.assertEqual(ability.score(item, 'ready\nnow')['outcome'], 'wrong_answer')
        upper = next(i for i in ability.load()['items'] if i['scorer'].get('uppercase'))
        self.assertEqual(ability.score(upper, upper['reference'].lower())['outcome'], 'wrong_answer')

    def test_output_bounds_unicode_and_non_string_response(self):
        item = ability.load()['items'][0]
        for response in (None, {}, 'x' * (ability.LIMIT + 1), '\ud800'):
            self.assertEqual(ability.score(item, response)['outcome'], 'format_error')

    def test_inert_tool_call_rejects_shape_but_does_not_execute(self):
        item = next(i for i in ability.load()['items'] if i['scorer']['kind'] == 'tool-call')
        self.assertEqual(ability.score(item, item['reference'])['outcome'], 'pass')
        self.assertEqual(ability.score(item, '{"name":"add_numbers","arguments":"run shell"}')['outcome'], 'format_error')

    def test_suite_drift_and_invalid_constraints_rejected(self):
        data = copy.deepcopy(ability.load())
        data['items'][1]['id'] = data['items'][0]['id']
        with self.assertRaises(ValueError):
            ability.validate(data)
        data = copy.deepcopy(ability.load())
        next(i for i in data['items'] if i['scorer']['kind'] == 'instruction')['scorer']['min_words'] = -1
        with self.assertRaises(ValueError):
            ability.validate(data)
        data = copy.deepcopy(ability.load('mission-budget'))
        data['version'] = []
        with self.assertRaises(ValueError):
            ability.validate(data)
        with self.assertRaises(ValueError):
            ability.load('../private')
        with self.assertRaises(ValueError):
            ability.load([])
