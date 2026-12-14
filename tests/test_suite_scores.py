"""The score projection drops private fields and preserves comparability metadata."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web import suite_scores


def row(**changes):
    value = {
        'schema_version': 1, 'run_id': 'run-a', 'suite': 'offline-archive',
        'suite_version': '1', 'rubric_version': '1', 'model': 'qwen4-unbound:35b-a3b-q4_k_m',
        'recorded': '2026-12-13T21:00:00Z', 'harness': 'lab-11436-embedded',
        'review_kind': 'provisional-assistant', 'network_physically_disconnected': False,
        'attempts': 10, 'pass': 5, 'partial': 1, 'fail': 4, 'critical': 2,
        'timeout_or_run_failure': 0, 'answers': ['private answer text'],
    }
    value.update(changes)
    return value


class SuiteScoreTests(unittest.TestCase):
    def test_projection_keeps_counts_and_omits_answer_payloads(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scores.jsonl'
            path.write_text(json.dumps(row()) + '\n', encoding='utf-8')
            result = suite_scores.snapshot(path)
        self.assertTrue(result['available'])
        self.assertEqual(result['rows'][0]['model'], 'Qwen4 Unbound 35B-A3B')
        self.assertEqual(result['rows'][0]['pass'], 5)
        self.assertEqual(result['rows'][0]['rubric_version'], '1')
        self.assertNotIn('answers', result['rows'][0])

    def test_malformed_and_nonconserving_rows_are_counted_as_skipped(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scores.jsonl'
            path.write_text('{bad json}\n' + json.dumps(row(fail=3)) + '\n', encoding='utf-8')
            result = suite_scores.snapshot(path)
        self.assertTrue(result['available'])
        self.assertEqual(result['rows'], [])
        self.assertEqual(result['skipped'], 2)

    def test_legacy_rows_without_version_metadata_are_shown_without_comparison_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scores.jsonl'
            value = row()
            value.pop('suite_version')
            value.pop('rubric_version')
            path.write_text(json.dumps(value) + '\n', encoding='utf-8')
            result = suite_scores.snapshot(path)
        self.assertTrue(result['available'])
        self.assertEqual(result['skipped'], 0)
        self.assertEqual(result['rows'][0]['suite_version'], 'not recorded')
        self.assertEqual(result['rows'][0]['rubric_version'], 'not recorded')

    def test_missing_ledger_is_reported_without_error(self):
        with tempfile.TemporaryDirectory() as directory:
            result = suite_scores.snapshot(Path(directory) / 'missing.jsonl')
        self.assertFalse(result['available'])
        self.assertEqual(result['rows'], [])


if __name__ == '__main__':
    unittest.main()
