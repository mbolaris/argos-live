import copy
import csv
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
sys.path.insert(0, str(ROOT / 'tests'))
from argoslive import bench_ability, bench_speed, results
from test_bench_ability import AbilityBackend
from test_bench_speed import Backend


def ability_result(answer='reference'):
    return bench_ability.run(AbilityBackend(answer), 'fixture:latest', hardware=lambda: {})


class ResultsTests(unittest.TestCase):
    def test_round_trip_list_delete_and_duplicate_protection(self):
        value = ability_result()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'results'
            store = results.Store(root)
            self.assertEqual(store.list(), {'runs': [], 'rejected': []})
            path = store.save(value)
            self.assertEqual(store.load(value['id']), value)
            self.assertEqual(store.list()['runs'][0]['id'], value['id'])
            if os.name != 'nt':
                self.assertEqual(root.stat().st_mode & 0o777, 0o700)
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(ValueError):
                store.save(value)
            store.delete(value['id'])
            self.assertFalse(path.exists())
            with self.assertRaisesRegex(ValueError, 'not found'):
                store.load(value['id'])

    def test_schema_bounds_id_and_corrupt_files(self):
        value = ability_result()
        for update in ({'schema': 'argos-bench/2'}, {'id': '../escape'}, {'created': 'yesterday'},
                       {'created': '2026-10-04T00:00:00'}, {'hardware': {'x': float('nan')}}):
            changed = dict(value, **update)
            with self.assertRaises(ValueError):
                results.validate(changed)
        with tempfile.TemporaryDirectory() as temp:
            store = results.Store(temp)
            path = store.save(value)
            for raw in (b'{', b'\xff', b'x' * (results.LIMIT + 1), b'{"id":1,"id":2}'):
                path.write_bytes(raw)
                with self.assertRaises(ValueError):
                    store.load(value['id'])
                self.assertEqual(store.list()['rejected'], [path.name])
            changed = dict(value, id='a' * 32)
            path.write_text(json.dumps(changed))
            with self.assertRaisesRegex(ValueError, 'embedded ID'):
                store.load(value['id'])
            store.delete(value['id'])

    def test_comparison_rank_accuracy_and_csv(self):
        good, wrong = ability_result(), ability_result('wrong')
        good['model'] = '=SUM(1,2)'
        compared = results.compare([wrong, good])
        self.assertEqual([row['value'] for row in compared['rows']], [1, 0])
        self.assertEqual(compared['suite_version'], 'ability/quick/1.0.0')
        rows = list(csv.DictReader(io.StringIO(results.export_csv(compared))))
        self.assertEqual(rows[0]['model'], "'=SUM(1,2)")
        self.assertEqual(rows[0]['value'], '1.0')
        self.assertIn('Hardware', compared['limitations'])

    def test_matched_details_keep_measurements_separate(self):
        first, second = ability_result(), ability_result('wrong')
        first['id'], second['id'] = 'a' * 32, 'b' * 32
        second['created'] = '2999-01-01T00:00:00+00:00'
        second['items'][0]['output'] = 'x' * 5000
        compared = results.compare([second, first])
        self.assertEqual([r['id'] for r in compared['runs']], [first['id'], second['id']])
        self.assertEqual([r['accuracy'] for r in compared['runs']], [1, 0])
        row = compared['items'][0]['runs']
        self.assertEqual(len(row[second['id']]['output']), results.ITEM_OUTPUT_LIMIT)
        self.assertEqual(row[first['id']]['outcome'], 'pass')
        self.assertEqual(compared['rows'][0]['metric'], 'accuracy')

    def test_comparison_reports_workspace_instruction_change(self):
        first, second = ability_result(), ability_result('wrong')
        first['id'], second['id'] = 'a' * 32, 'b' * 32
        second['created'] = '2999-01-01T00:00:00+00:00'
        first['prompt_fingerprint'] = {'workspace_agents_sha256': '1' * 64}
        second['prompt_fingerprint'] = {'workspace_agents_sha256': '2' * 64}
        compared = results.compare([first, second])
        self.assertTrue(compared['workspace_agents_changed'])
        self.assertEqual([row['prompt_fingerprint']['workspace_agents_sha256'] for row in compared['runs']],
                         ['1' * 64, '2' * 64])
        with self.assertRaisesRegex(ValueError, 'prompt fingerprint'):
            results.validate(dict(first, prompt_fingerprint={'workspace_agents_sha256': 'not-a-hash'}))

    def test_ability_comparison_allows_model_change_but_not_other_settings(self):
        first, second = ability_result(), ability_result('wrong')
        first['id'], second['id'] = 'a' * 32, 'b' * 32
        second['created'] = '2999-01-01T00:00:00+00:00'
        first['model'] = first['settings']['assistant_model'] = 'ollama/small'
        second['model'] = second['settings']['assistant_model'] = 'ollama/large'
        compared = results.compare([first, second])
        self.assertEqual([row['model'] for row in compared['rows']], ['ollama/small', 'ollama/large'])
        self.assertNotIn('assistant_model', compared['settings'])
        changed = copy.deepcopy(second)
        changed['settings']['temperature'] = 0.2
        with self.assertRaisesRegex(ValueError, 'non-model settings'):
            results.compare([first, changed])

    def test_cross_provider_recipe_comparison_is_descriptive_and_rejects_other_params(self):
        from argoslive.recipe import canonical
        recipe = canonical('standard')
        first = ability_result()
        second = copy.deepcopy(first)
        first['id'], second['id'] = 'a' * 32, 'b' * 32
        second['created'] = '2999-01-01T00:00:00+00:00'

        def embedded_result(value, identity, params):
            value['model'] = identity
            value['recipe'] = recipe
            value['settings'] = {
                'execution_path': 'openclaw embedded; ephemeral state; tools denied; v2',
                'suite_sha256': '1' * 64, 'assistant_model': identity,
                'model': {'primary': identity, 'metadata': {}},
                'configured_generation': {scope: dict(params) for scope in
                    ('defaults', 'default_params', 'model_params', 'agent_params',
                     'agent_model_params', 'provider_model_params')}}
            value['prompt_fingerprint'] = {'workspace_agents_sha256': None,
                'evaluation_config_sha256': '2' * 64, 'workspace_context_sha256': '3' * 64}
            return value

        embedded_result(first, 'ollama/qwen3.8:27b',
                        {'temperature': 0.0, 'seed': 1, 'num_ctx': 2048,
                         'num_predict': 128, 'think': False})
        qwen4 = 'llamacpp/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD_Q4_K_M'
        embedded_result(second, qwen4,
                        {'temperature': 0.0, 'seed': 1, 'maxTokens': 128})
        second['settings']['recipe_application'] = {
            'thinking': 'not set by recipe; configured model/default controls remain in effect'}
        compared = results.compare([first, second])
        self.assertEqual(compared['comparison_mode'], 'descriptive-model')
        self.assertTrue(compared['configuration_changes'][1]['provider_recipe_fields_differ'])
        self.assertIn('descriptive model comparison', compared['limitations'])

        changed = copy.deepcopy(second)
        changed['settings']['configured_generation']['provider_model_params']['top_p'] = 0.9
        with self.assertRaisesRegex(ValueError, 'configuration setting'):
            results.compare([first, changed])

    def test_matched_speed_details_need_every_run(self):
        speed = bench_speed.run(Backend(), 'fixture:latest', hardware=lambda: {})
        other = dict(copy.deepcopy(speed), id='c' * 32, created='2999-01-01T00:00:00+00:00')
        compared = results.compare([speed, other])
        self.assertNotIn('items', compared)
        measured = [p for p in compared['runs'][0]['prompts'] if not p['skipped']]
        self.assertTrue(measured)
        for prompt in measured:
            for field in ('generation_tokens_per_second', 'prompt_tokens_per_second', 'time_to_first_token_seconds'):
                self.assertTrue(prompt[field] is None or isinstance(prompt[field], (int, float)), field)
                self.assertIn(field + '_reported_runs', prompt)
        self.assertTrue(any(isinstance(p['generation_tokens_per_second'], (int, float)) for p in measured))

    def test_mixed_kind_version_settings_and_duplicate_refused(self):
        first, second = ability_result(), ability_result()
        speed = bench_speed.run(Backend(), 'fixture:latest', hardware=lambda: {})
        for values in ([first, speed], [first, dict(second, suite_version='ability/quick/2.0.0')],
                       [first, dict(second, settings={'temperature': 1})], [first, first], [first]):
            with self.assertRaises(ValueError):
                results.compare(values)

    def test_json_compare_rejection_reports_safe_pair_diagnostics(self):
        first, second = ability_result(), ability_result('wrong')
        first['id'], second['id'] = 'a' * 32, 'b' * 32
        second['suite_version'] = 'argos-openclaw-ability/quick/2.0.0'
        first['settings']['execution_path'] = second['settings']['execution_path'] = 'fixture-path'
        first['settings']['credential_marker'] = 'must-not-be-returned'
        second['settings']['credential_marker'] = 'must-not-be-returned'
        with tempfile.TemporaryDirectory() as temp:
            store = results.Store(temp)
            store.save(first)
            store.save(second)
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(results.main(['--results-dir', temp, '--compare',
                    first['id'], second['id'], '--json']), 0)
            text = output.getvalue()
            rejected = json.loads(text)
        self.assertEqual(rejected['status'], 'rejected')
        self.assertEqual(rejected['error_code'], 'suite_or_settings_mismatch')
        self.assertFalse(rejected['pair_checks']['same_suite_version'])
        self.assertTrue(rejected['pair_checks']['same_execution_path'])
        self.assertTrue(rejected['pair_checks']['same_non_model_settings'])
        self.assertTrue(rejected['pair_checks']['same_coverage'])
        self.assertTrue(rejected['pair_checks']['both_complete'])
        self.assertTrue(rejected['pair_checks']['both_restored'])
        self.assertEqual(len(rejected['runs'][0]['settings_fingerprint']), 64)
        self.assertNotIn('must-not-be-returned', text)

    def test_partial_cleanup_and_tampered_summary_refused(self):
        first, second = ability_result(), ability_result()
        for update in ({'summary': dict(second['summary'], accuracy=100)},
                       {'restoration': {'succeeded': False}},
                       {'state': 'cancelled', 'coverage': {'completed': 20, 'total': 20, 'complete': False}},
                       {'coverage': {'completed': 19, 'total': 20, 'complete': True}}):
            with self.assertRaises(ValueError):
                results.compare([first, dict(second, **update)])
        changed = copy.deepcopy(second)
        changed['items'][0]['category'] = 'another-category'
        changed['summary'] = bench_ability.summaries(changed['items'])
        with self.assertRaisesRegex(ValueError, 'coverage differs'):
            results.compare([first, changed])

    def test_speed_medians_unknown_and_coverage(self):
        first = bench_speed.run(Backend(), 'fixture:latest', hardware=lambda: {})
        second = bench_speed.run(Backend(), 'fixture:latest', hardware=lambda: {})
        second['prompts'][0]['runs'][0]['generation_tokens_per_second'] = None
        second['prompts'][0]['summary']['generation_tokens_per_second']['median'] = 999
        compared = results.compare([first, second])
        short = [r for r in compared['rows'] if r['metric'].startswith('short')]
        self.assertEqual([r['value'] for r in short], [20, None])
        changed = copy.deepcopy(second)
        changed['prompts'][0]['context_tokens'] = 999
        with self.assertRaisesRegex(ValueError, 'coverage differs'):
            results.compare([first, changed])

    def test_cli_list_compare_export_inspect_delete(self):
        with tempfile.TemporaryDirectory() as temp:
            store = results.Store(temp)
            first, second = ability_result(), ability_result('wrong')
            store.save(first)
            store.save(second)
            def invoke(*args):
                output = io.StringIO()
                with redirect_stdout(output):
                    self.assertEqual(results.main(['--results-dir', temp, *args]), 0)
                return output.getvalue()
            self.assertIn(first['id'], invoke())
            self.assertEqual(len(json.loads(invoke('--json'))['runs']), 2)
            self.assertEqual(json.loads(invoke('--load', first['id']))['summary']['accuracy'], 1)
            self.assertIn('Metric', invoke('--compare', first['id'], second['id']))
            self.assertEqual(len(list(csv.DictReader(io.StringIO(invoke(
                '--compare', first['id'], second['id'], '--csv'))))), 2)
            self.assertIn(first['id'], invoke('--delete', first['id']))
            self.assertEqual(len(store.list()['runs']), 1)

    @unittest.skipIf(os.name == 'nt', 'Unprivileged symlink fixture uses Linux')
    def test_symlink_outside_store_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            store = results.Store(root)
            outside = root / 'outside'
            outside.write_text('private fixture')
            linked = root / ('a' * 32 + '.json')
            linked.symlink_to(outside)
            for operation in (store.load, store.delete):
                with self.assertRaises(ValueError):
                    operation('a' * 32)
            self.assertEqual(outside.read_text(), 'private fixture')


if __name__ == '__main__':
    unittest.main()
