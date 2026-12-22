import importlib.util
import os
from pathlib import Path
import stat
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'scripts/repair-overlay-aliases.py'
spec = importlib.util.spec_from_file_location('overlay_aliases', SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class OverlayAliasTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        for layer in ('root', 'upper', 'lower'):
            (self.base / layer / 'etc').mkdir(parents=True)
        self.root, self.upper, self.lower = (self.base / x for x in ('root', 'upper', 'lower'))
        (self.upper / 'etc/hostname').write_bytes(b'argos-live\n')
        (self.lower / 'etc/host.conf').write_bytes(b'multi on\n')
        (self.root / 'etc/hostname').write_bytes(b'argos-live\n')

    def find(self):
        return module.find(self.root, self.upper, self.lower)

    def test_shared_inode_with_wrong_content_is_reported(self):
        os.link(self.root / 'etc/hostname', self.root / 'etc/host.conf')
        self.assertEqual(self.find(), [('etc/hostname', 'etc/host.conf')])

    def test_correct_image_file_and_owner_edits_are_not_reported(self):
        (self.root / 'etc/host.conf').write_bytes(b'multi on\n')
        self.assertEqual(self.find(), [])
        # An owner edit has its own saved copy; differing from the image is intended.
        (self.root / 'etc/host.conf').write_bytes(b'multi off\n')
        (self.upper / 'etc/host.conf').write_bytes(b'multi off\n')
        self.assertEqual(self.find(), [])

    def test_replace_keeps_content_and_mode_with_a_new_inode_and_backup(self):
        path = self.root / 'etc/hostname'
        os.chmod(path, 0o644)
        before = path.stat()
        keep = open(path, 'rb')  # Hold the old inode so its number cannot be reused.
        self.addCleanup(keep.close)
        if os.name == 'nt':
            keep.close()
        module.replace(path, self.base / 'saved')
        self.assertEqual(path.read_bytes(), b'argos-live\n')
        self.assertEqual((self.base / 'saved').read_bytes(), b'argos-live\n')
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), stat.S_IMODE(before.st_mode))
        if os.name != 'nt':
            self.assertNotEqual(path.stat().st_ino, before.st_ino)
        self.assertFalse((self.root / 'etc/hostname.argos-new').exists())

    def test_replace_refuses_links_and_existing_backups(self):
        path = self.root / 'etc/hostname'
        (self.base / 'saved').write_bytes(b'earlier')
        with self.assertRaises(FileExistsError):
            module.replace(path, self.base / 'saved')
        os.link(path, self.root / 'etc/second')
        with self.assertRaisesRegex(ValueError, 'one link'):
            module.replace(path, self.base / 'other')
        self.assertEqual(path.read_bytes(), b'argos-live\n')


if __name__ == '__main__':
    unittest.main()
