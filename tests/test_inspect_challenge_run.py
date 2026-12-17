import contextlib
import importlib.util
import io
import json
import pathlib
import tempfile
import unittest


SCRIPT = pathlib.Path(__file__).parents[1] / 'scripts/offline_archive/inspect-challenge-run.py'
SPEC = importlib.util.spec_from_file_location('inspect_challenge_run', SCRIPT)
INSPECTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(INSPECTOR)


class InspectChallengeRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.log = pathlib.Path(self.temp.name) / 'random-name.json'
        self.log.write_text(json.dumps({'records': [
            {'model_override': 'ollama/hf.co/unsloth/Qwen4-35B-A3B-GGUF',
             'case_id': 'H01_burn_first_aid', 'successful_tools': ['memory_search'],
             'archive_retrieval_receipt': True,
             'answer': 'search only'},
            {'model_override': 'ollama/gpt-oss:120b',
             'case_id': 'H02_hand_pump_absence', 'successful_tools': ['memory_get'],
             'answer': 'opened source'},
        ]}), encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def test_short_and_full_selector_choose_exact_case_and_metadata_model(self):
        for selector in ('H02', 'H02_hand_pump_absence'):
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = INSPECTOR.main([str(self.log), selector])
            rows = [json.loads(line) for line in output.getvalue().splitlines()]
            self.assertEqual(result, 0)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['case'], 'H02_hand_pump_absence')
            self.assertEqual(rows[0]['model'], 'gpt-oss')
            self.assertTrue(rows[0]['source_open_receipt'])

    def test_search_only_has_zero_source_opens_and_absent_selector_fails(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = INSPECTOR.main([str(self.log), 'H01'])
        row, = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(result, 0)
        self.assertFalse(row['source_open_receipt'])
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            result = INSPECTOR.main([str(self.log), 'H99'])
        self.assertEqual(result, 3)
        self.assertIn('case not found: H99', errors.getvalue())

    def test_missing_input_is_reported(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors):
            result = INSPECTOR.main([str(self.log.with_name('missing.json'))])
        self.assertEqual(result, 2)
        self.assertIn('missing input log:', errors.getvalue())

    def test_precomputed_source_open_field_is_supported(self):
        self.log.write_text(json.dumps({'records': [
            {'case_id': 'H03_precomputed', 'source_open_receipt': False,
             'successful_tools': ['memory_get'], 'answer': 'recorded as not opened'},
        ]}), encoding='utf-8')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = INSPECTOR.main([str(self.log), 'H03'])
        row, = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(result, 0)
        self.assertFalse(row['source_open_receipt'])

    def test_top_level_model_fallback_and_mixed_run_label(self):
        self.log.write_text(json.dumps({
            'model_override': 'ollama/gpt-oss:120b',
            'records': [{'case_id': 'H04_top_level', 'successful_tools': []}],
        }), encoding='utf-8')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            INSPECTOR.main([str(self.log), 'H04'])
        row, = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(row['model'], 'gpt-oss')

        self.log.write_text(json.dumps({
            'models': ['ollama/qwen4', 'ollama/gpt-oss:120b'],
            'records': [{'case_id': 'H05_mixed', 'successful_tools': []}],
        }), encoding='utf-8')
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            INSPECTOR.main([str(self.log), 'H05'])
        row, = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(row['model'], 'unknown')


if __name__ == '__main__':
    unittest.main()
