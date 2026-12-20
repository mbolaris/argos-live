"""Offline tests for the privacy-preserving home activity summary."""
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web import activity


class ActivityTests(unittest.TestCase):
    def test_practice_and_comparison_logs_are_summarized_without_answers(self):
        with tempfile.TemporaryDirectory() as temp:
            archive = Path(temp) / 'archive'
            models = Path(temp) / 'models'
            (archive / 'logs').mkdir(parents=True)
            (models / 'logs').mkdir(parents=True)
            practice = {
                'suite': 'argos-larch-row-ice-storm-v1/1', 'run_id': 'larch-1',
                'started': '2026-12-13T10:00:00Z', 'completed': '2026-12-13T10:05:00Z',
                'status': 'complete', 'models': ['ollama/qwen3.8:27b'],
                'expected_records': 8,
                'records': [{'status': 'complete', 'answer': 'PRIVATE HOUSEHOLD ANSWER'} for _ in range(8)],
            }
            (archive / 'logs/larch.json').write_text(json.dumps(practice), encoding='utf-8')
            challenge = {
                'suite_id': 'offline-archive-adversarial-v1', 'run_id': 'challenge-1',
                'run_at_utc': '2026-12-13T10:01:00Z', 'models': ['ollama/model-a', 'ollama/model-b'],
                'records': [{'answer': 'PRIVATE', 'returncode': 0} for _ in range(20)],
            }
            (models / 'logs/challenge-v1-model-comparison-one.json').write_text(
                json.dumps(challenge), encoding='utf-8')
            result = activity.snapshot(archive, models)
            self.assertEqual([r['id'] for r in result['runs']], ['larch-1', 'challenge-1'])
            larch = result['runs'][0]
            self.assertEqual(larch['title'], 'Larch Row Ice Storm V1')
            self.assertEqual((larch['status'], larch['completed'], larch['total'], larch['issues']),
                             ('complete', 8, 8, 0))
            self.assertEqual(larch['model'], 'qwen3.8:27b')
            self.assertNotIn('PRIVATE', json.dumps(result))

    def test_running_becomes_stale_and_full_failed_run_is_complete_with_issues(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            logs = root / 'logs'
            logs.mkdir()
            partial = logs / 'household.json'
            partial.write_text(json.dumps({
                'suite': 'argos-household-practice-v2/1', 'run_id': 'old', 'status': 'running',
                'expected_records': 4, 'records': [{'status': 'complete'}],
            }), encoding='utf-8')
            old = time.time() - activity.STALE_AFTER - 30
            import os
            os.utime(partial, (old, old))
            done = logs / 'broad-50.json'
            done.write_text(json.dumps({
                'run_id': 'broad', 'models': ['ollama/m'], 'expected_records': 2,
                'records': [{'returncode': 0}, {'returncode': 1, 'answer': 'secret'}],
            }), encoding='utf-8')
            rows = {row['id']: row for row in activity.snapshot(root, root)['runs']}
            self.assertEqual(rows['old']['status'], 'stale')
            self.assertEqual(rows['broad']['status'], 'complete')
            self.assertEqual(rows['broad']['issues'], 1)

    def test_malformed_and_oversized_files_are_ignored_and_output_is_bounded(self):
        with tempfile.TemporaryDirectory() as temp:
            logs = Path(temp) / 'logs'
            logs.mkdir()
            (logs / 'bad.json').write_text('{bad', encoding='utf-8')
            (logs / 'huge.json').write_bytes(b' ' * (activity.MAX_FILE + 1))
            self.assertEqual(activity.snapshot(temp, temp), {'runs': []})

    def test_live_queue_total_current_title_and_mtime_staleness(self):
        with tempfile.TemporaryDirectory() as temp:
            logs = Path(temp) / 'logs' / 'live-eval'
            logs.mkdir(parents=True)
            path = logs / 'cand.status.json'
            path.write_text(json.dumps({
                'schema_version': 1, 'run_id': 'cand', 'state': 'running',
                'models': ['ollama/model-a', 'ollama/model-b'],
                'suites': ['standard', 'hard-math', 'field-math'],
                'current': {'label': 'field-math'},
                'steps': [{'label': 'memory index', 'finished': 1},
                          {'label': 'standard', 'finished': 1},
                          {'label': 'hard-math a', 'finished': 1},
                          {'label': 'hard-math b', 'finished': 1}],
                'updated': '2020-01-01T00:00:00Z',
            }), encoding='utf-8')
            result = activity.snapshot(models_root=temp)['runs'][0]
            self.assertEqual((result['completed'], result['total']), (4, 5))
            self.assertIn('field-math', result['title'])
            self.assertEqual(result['model'], 'model-a, model-b')
            # The status is recent by its file timestamp, regardless of stale embedded text.
            self.assertEqual(result['status'], 'running')
            old = time.time() - activity.LIVE_STALE_AFTER - 20
            import os
            os.utime(path, (old, old))
            self.assertEqual(activity.snapshot(models_root=temp)['runs'][0]['status'], 'stale')

    def test_standard_final_result_replaces_progress_and_field_math_uses_expected_work(self):
        with tempfile.TemporaryDirectory() as temp:
            logs = Path(temp) / 'logs'
            standard = logs / 'standard-one'
            standard.mkdir(parents=True)
            (standard / '0.jsonl').write_text(json.dumps({
                'phase': 'scored', 'completed': 1, 'total': 70,
                'receipt': {'score': 1, 'outcome': 'pass'},
            }) + '\n', encoding='utf-8')
            (standard / '0.json').write_text(json.dumps({
                'id': 'standard-result', 'suite': 'standard', 'model': 'model-a',
                'state': 'complete', 'items': [{'score': 1} for _ in range(70)],
            }), encoding='utf-8')
            (logs / 'field-math-one.json').write_text(json.dumps({
                'suite_id': 'field-math/1', 'run_id': 'field-one',
                'models': ['ollama/a', 'ollama/b'],
                'records': [{'returncode': 0} for _ in range(6)],
            }), encoding='utf-8')
            rows = activity.snapshot(models_root=temp)['runs']
            self.assertEqual(sum(row['id'] == 'standard-result' for row in rows), 1)
            field = next(row for row in rows if row['id'] == 'field-one')
            self.assertEqual((field['completed'], field['total'], field['status']), (6, 12, 'incomplete'))


if __name__ == '__main__':
    unittest.main()
