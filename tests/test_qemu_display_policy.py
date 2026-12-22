import importlib.util
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('display_policy', ROOT / 'scripts/qemu-display-policy-check.py')
display = importlib.util.module_from_spec(spec)
spec.loader.exec_module(display)


class DisplayPolicyTests(unittest.TestCase):
    def test_xset_timers_and_dpms(self):
        result = display.parse_xset('timeout:  3600    cycle:  3600\n'
                                    'Standby: 7200    Suspend: 7200    Off: 10800\nDPMS is Enabled')
        self.assertEqual(result, {'saver_seconds': [3600, 3600],
                                  'dpms_seconds': [7200, 7200, 10800], 'dpms_enabled': True})

    def test_unsupported_dpms_is_explicit(self):
        result = display.parse_xset('timeout: 0 cycle: 0\nServer does not have the DPMS Extension')
        self.assertIsNone(result['dpms_seconds'])
        self.assertFalse(result['dpms_enabled'])
