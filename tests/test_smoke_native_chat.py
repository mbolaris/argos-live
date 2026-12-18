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


class NativeChatCpuEvidenceTests(unittest.TestCase):
    SPLIT = {'mode': 'split', 'size_bytes': 4406997154, 'vram_bytes': 434645237, 'offloaded_layers': None}

    def facts(self, log):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ollama.log'
            path.write_text(log, encoding='utf-8')
            return smoke.backend_facts(path)

    def test_ps_cpu_placement_is_enough(self):
        self.assertEqual(smoke.cpu_evidence({'mode': 'CPU'}, {'backend_log': 'unreadable'}), 'ps')

    def test_cpu_only_backend_log_overrides_reported_vram(self):
        facts = self.facts('inference compute id=cpu library=cpu\nload_backend: loaded CPU backend from x\n')
        self.assertEqual(facts['loaded_backends'], ['cpu'])
        self.assertEqual(smoke.cpu_evidence(self.SPLIT, facts), 'backend_log')
        self.assertEqual(smoke.cpu_evidence(
            self.SPLIT, {**facts, 'gpu_offload_layers': (0, 29)}), 'backend_log')

    def test_any_gpu_sign_keeps_the_failure(self):
        cpu = {'backend_log': 'readable', 'compute_libraries': ['cpu'],
               'loaded_backends': ['cpu'], 'gpu_offload_layers': None}
        for change in ({'compute_libraries': ['cpu', 'vulkan']}, {'loaded_backends': ['cpu', 'cuda']},
                       {'loaded_backends': []}, {'gpu_offload_layers': (3, 29)},
                       {'backend_log': 'unreadable'}):
            with self.subTest(change=change):
                self.assertIsNone(smoke.cpu_evidence(self.SPLIT, {**cpu, **change}))
        self.assertIsNone(smoke.cpu_evidence(self.SPLIT, {'backend_log': 'unreadable'}))


if __name__ == '__main__':
    unittest.main()
