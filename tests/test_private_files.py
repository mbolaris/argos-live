import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.private_files import allocation_diagnostics, cpu_only_allocations, private_log


@unittest.skipUnless(sys.platform == 'linux', 'Owner-only diagnostic permissions require Linux')
class AllocationDiagnosticsTests(unittest.TestCase):
    def test_only_bounded_labels_and_numbers_are_returned(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'ollama.log'
            with private_log(path) as stream:
                stream.write(b'PRIVATE_TOKEN PRIVATE_PROMPT /owner/path\n'
                             b'load_tensors: AMX model buffer size = 414.51 MiB\n'
                             b'load_tensors: CPU_Mapped model buffer size = 10.00 MiB\n'
                             b'llama_context: CPU KV buffer size = 1024.50 MiB\n'
                             b'load_tensors: offloaded 0/29 layers to GPU\n')
            value = allocation_diagnostics(path)
            self.assertEqual(value['buffers'][0], {'backend': 'AMX', 'kind': 'model', 'mib': 414.51})
            self.assertEqual(value['layers'], [{'offloaded': 0, 'total': 29}])
            self.assertNotIn('PRIVATE', json.dumps(value))
            self.assertNotIn('/owner/path', json.dumps(value))

    def test_group_readable_log_is_not_parsed(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'public.log'
            path.write_text('load_tensors: AMX model buffer size = 1 MiB\n', encoding='utf-8')
            path.chmod(0o644)
            self.assertEqual(allocation_diagnostics(path), {'available': False})


class CpuOnlyAllocationTests(unittest.TestCase):
    def amx_run(self):
        # Allocations from hosted run 50381504597, where ps reported 434645237 bytes of VRAM.
        return {'available': True, 'layers': [], 'buffers': [
            {'backend': 'AMX', 'kind': 'model', 'mib': 414.51},
            {'backend': 'CPU', 'kind': 'model', 'mib': 83.71},
            {'backend': 'CPU', 'kind': 'KV', 'mib': 224.0},
            {'backend': 'CPU', 'kind': 'compute', 'mib': 30.02}]}

    def test_amx_and_cpu_buffers_are_cpu_only(self):
        self.assertTrue(cpu_only_allocations(self.amx_run()))
        value = self.amx_run()
        value['layers'] = [{'offloaded': 0, 'total': 29}]
        value['buffers'].append({'backend': 'CPU_REPACK', 'kind': 'model', 'mib': 1.0})
        self.assertTrue(cpu_only_allocations(value))

    def test_any_device_buffer_or_offload_or_missing_evidence_is_refused(self):
        for change in ('cuda', 'vulkan', 'offloaded', 'no-model', 'unavailable', 'empty'):
            with self.subTest(change=change):
                value = self.amx_run()
                if change == 'cuda':
                    value['buffers'].append({'backend': 'CUDA0', 'kind': 'model', 'mib': 10.0})
                elif change == 'vulkan':
                    value['buffers'].append({'backend': 'Vulkan0', 'kind': 'KV', 'mib': 10.0})
                elif change == 'offloaded':
                    value['layers'] = [{'offloaded': 3, 'total': 29}]
                elif change == 'no-model':
                    value['buffers'] = [b for b in value['buffers'] if b['kind'] != 'model']
                elif change == 'unavailable':
                    value = {'available': False}
                elif change == 'empty':
                    value['buffers'] = []
                self.assertFalse(cpu_only_allocations(value))


if __name__ == '__main__':
    unittest.main()
