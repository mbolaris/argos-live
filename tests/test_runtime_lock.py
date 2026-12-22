import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class RuntimeLockTests(unittest.TestCase):
    def test_image_and_lock_generation_share_pinned_overrides(self):
        pins = dict(line.split('=', 1) for line in (ROOT / 'versions.env').read_text().splitlines()
                    if line and not line.startswith('#'))
        lock = json.loads((ROOT / 'live/config/includes.chroot/usr/local/share/argos-live/package-lock.json').read_text())
        packages = lock['packages']
        self.assertEqual(packages['']['dependencies']['openclaw'], pins['OPENCLAW_VERSION'])
        self.assertEqual(packages['node_modules/openclaw']['integrity'], pins['OPENCLAW_INTEGRITY'])
        for package, pin in [('ws', 'OPENCLAW_WS_OVERRIDE'), ('parse5', 'OPENCLAW_PARSE5_OVERRIDE')]:
            entry = packages['node_modules/' + package]
            self.assertEqual(entry['version'], pins[pin])
            self.assertTrue(entry['integrity'].startswith('sha512-'))
            for script in ['scripts/lock-runtime.sh', 'live/config/hooks/live/010-argos.hook.chroot',
                           '.github/workflows/native-chat.yml',
                           '.github/workflows/native-prompt-control.yml',
                           '.github/workflows/openclaw-compatibility.yml']:
                content = (ROOT / script).read_text()
                self.assertIn('"' + package + '":"%s"', content)
                self.assertIn('$' + pin, content)
                self.assertIn('node_modules/' + package, content)
