import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('image_plan', ROOT / 'scripts/plan-preserving-image.py')
plan = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(plan)


class ImageGeometryTests(unittest.TestCase):
    def layout(self, mounted=False):
        return {'sector_bytes': 512, 'device_bytes': 8192, 'mounted': mounted,
                'protected_ranges': [{'name': 'persistence', 'start_bytes': 4096, 'size_bytes': 4096}]}

    def test_boundary_and_overlap(self):
        clear = plan.assess(4096, self.layout())
        self.assertEqual(clear['status'], 'geometry_clear_review_required')
        self.assertFalse(clear['authorized_to_write'])
        self.assertTrue(clear['partition_table_review_required'])
        blocked = plan.assess(4608, self.layout(mounted=True))
        self.assertEqual(blocked['overlaps'], [{'name': 'persistence', 'overlap_bytes': 512}])
        self.assertEqual(blocked['blockers'], ['device_mounted', 'protected_range_overlap'])

    def test_invalid_geometry_fails_closed(self):
        for change in ({'sector_bytes': 0}, {'device_bytes': 8191}, {'mounted': None},
                       {'protected_ranges': []},
                       {'protected_ranges': [{'name': 'x', 'start_bytes': 7680, 'size_bytes': 1024}]}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                plan.assess(4096, dict(self.layout(), **change))
        with self.assertRaises(ValueError):
            plan.assess(4097, self.layout())
        self.assertIn('image_exceeds_device', plan.assess(8704, self.layout())['blockers'])

    def test_cli_reports_block_and_hashes_regular_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / 'test.iso'
            image.write_bytes(bytes(4608))
            layout = root / 'layout.json'
            layout.write_text(json.dumps(self.layout()), encoding='utf-8')
            result = subprocess.run([sys.executable, str(ROOT / 'scripts/plan-preserving-image.py'),
                                     str(image), '--layout', str(layout)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            report = json.loads(result.stdout)
            self.assertEqual(report['status'], 'blocked')
            self.assertEqual(len(report['image_sha256']), 64)
            with self.assertRaises(ValueError):
                plan.image_identity(root)
            layout.write_text('{}', encoding='utf-8')
            invalid = subprocess.run([sys.executable, str(ROOT / 'scripts/plan-preserving-image.py'),
                                      str(image), '--layout', str(layout)], capture_output=True, text=True)
            self.assertEqual(invalid.returncode, 1)
            self.assertTrue(invalid.stderr.endswith('\n'))


if __name__ == '__main__':
    unittest.main()
