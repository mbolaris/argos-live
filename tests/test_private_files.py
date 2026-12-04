import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.private_files import allocation_diagnostics, private_log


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


if __name__ == '__main__':
    unittest.main()
