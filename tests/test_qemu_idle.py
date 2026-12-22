import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


idle = load('idle_runner', 'smoke-qemu-idle.py')
probe = load('idle_probe', 'qemu-idle-transition-probe.py')


class IdleTests(unittest.TestCase):
    def test_rejects_unverified_iso_and_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            iso, report = root / 'test.iso', root / 'report.json'
            iso.write_bytes(b'fixture')
            with self.assertRaisesRegex(ValueError, 'checksum'):
                idle.run(iso, '0' * 64, report, 0)
            report.write_text('existing')
            with self.assertRaisesRegex(ValueError, 'fresh'):
                idle.run(iso, '0' * 64, report, 0)
            self.assertEqual(report.read_text(), 'existing')

    def test_probe_refuses_without_vm_channel(self):
        with patch.object(probe, 'Path') as path, patch.object(probe.subprocess, 'check_output') as command:
            path.return_value.exists.return_value = False
            with self.assertRaisesRegex(ValueError, 'channel'):
                probe.main()
            command.assert_not_called()
