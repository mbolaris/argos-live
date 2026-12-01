import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('smoke_native_chat', ROOT / 'scripts/smoke-native-chat.py')
smoke = importlib.util.module_from_spec(spec)
spec.loader.exec_module(smoke)


class NativeChatCaptureTests(unittest.TestCase):
    def test_allocation_diagnostics_publish_only_bounded_labels_and_numbers(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'private.log'
            path.write_text('PRIVATE_TOKEN PRIVATE_PROMPT /owner/path\n'
                            'load_tensors: AMX model buffer size = 414.51 MiB\n'
                            'load_tensors: CPU_Mapped model buffer size = 10.00 MiB\n'
                            'llama_context: CPU KV buffer size = 1024.50 MiB\n'
                            'load_tensors: offloaded 0/29 layers to GPU\n')
            value = smoke.allocation_diagnostics(path)
            self.assertEqual(value['buffers'][0], {'backend': 'AMX', 'kind': 'model', 'mib': 414.51})
            self.assertEqual(value['layers'], [{'offloaded': 0, 'total': 29}])
            self.assertNotIn('PRIVATE', json.dumps(value))
            self.assertNotIn('/owner/path', json.dumps(value))

    def metrics(self, events):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'requests.jsonl'
            path.write_text(''.join(json.dumps(event) + '\n' for event in events), encoding='utf-8')
            return smoke.request_metrics({'ARGOS_NATIVE_REQUEST_LOG': str(path)})

    def test_request_log_requires_matching_process_summary_and_hides_raw_fields(self):
        events = [
            {'kind': 'probe', 'pid': 123, 'probe_loaded': True, 'runtime_fetch_hooked': True},
            {'kind': 'request', 'pid': 123, 'body_inspected': True, 'num_predict': 32,
             'prompt': 'PRIVATE_PROMPT'},
            {'kind': 'summary', 'pid': 123, 'request_count': 1,
             'requests_logged': 1, 'log_failed': False},
        ]
        metrics = self.metrics(events)
        self.assertFalse(metrics['requests_truncated'])
        self.assertEqual(metrics['request_count'], 1)
        self.assertEqual(metrics['missing_summary_count'], 0)
        self.assertEqual(metrics['summary_mismatch_count'], 0)
        self.assertNotIn('PRIVATE_PROMPT', json.dumps(metrics))

    def test_missing_process_summary_is_reported_with_bounded_counters(self):
        metrics = self.metrics([
            {'kind': 'probe', 'pid': 123, 'probe_loaded': True, 'runtime_fetch_hooked': True},
            {'kind': 'request', 'pid': 123, 'body_inspected': True, 'num_predict': 32},
        ])
        self.assertTrue(metrics['requests_truncated'])
        self.assertEqual(metrics['probe_process_count'], 1)
        self.assertEqual(metrics['summary_process_count'], 0)
        self.assertEqual(metrics['request_process_count'], 1)
        self.assertEqual(metrics['missing_summary_count'], 1)
        self.assertEqual(metrics['request_without_probe_count'], 0)


if __name__ == '__main__':
    unittest.main()
