import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('firmware', ROOT / 'scripts/smoke-qemu-firmware.py')
firmware = importlib.util.module_from_spec(spec)
spec.loader.exec_module(firmware)


class FirmwareTests(unittest.TestCase):
    def test_waits_for_guest_reset(self):
        qmp = firmware.QMP.__new__(firmware.QMP)
        qmp.events = [{'event': 'RESET', 'data': {'guest': False}}]
        qmp.stream = io.BytesIO((json.dumps({'event': 'RESET', 'data': {'guest': True}}) + '\n').encode())
        qmp.wait_guest_reset()
        self.assertEqual(qmp.events, [])

    def test_keyboard_mapping(self):
        qmp = firmware.QMP.__new__(firmware.QMP)
        keys = []
        qmp.key = keys.append
        qmp.type_text("a </x>&'")
        self.assertEqual(keys, ['a', 'spc', 'shift-comma', 'slash', 'x',
                                'shift-dot', 'shift-7', 'apostrophe'])

    def test_rejects_changed_iso_and_existing_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            iso = root / 'test.iso'
            iso.write_bytes(b'fixture')
            report = root / 'report.json'
            with self.assertRaisesRegex(ValueError, 'checksum'):
                firmware.run(iso, '0' * 64, report, None, None, 0)
            report.write_text('existing')
            with self.assertRaisesRegex(ValueError, 'fresh'):
                firmware.run(iso, '0' * 64, report, None, None, 0)
            self.assertEqual(report.read_text(), 'existing')
