"""The ISO's NTFS daemon must survive systemd-shutdown's final killing spree (BACKLOG H5).

Toronado boots the ISO by loopback from an NTFS partition, so the live root depends on the
ntfs-3g FUSE daemon that live-boot starts in the initramfs. systemd-shutdown spares processes whose
argv[0] starts with '@'. The image's initramfs hook replaces Debian's mount.ntfs links with a
wrapper that starts ntfs-3g under such a name.
"""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / 'live/config/includes.chroot/etc/initramfs-tools/hooks/argos-ntfs-root-daemon'
CHROOT_HOOK = ROOT / 'live/config/hooks/live/010-argos.hook.chroot'
WRAPPER_EXEC = 'exec -a "@${0##*/}" /usr/bin/ntfs-3g "$@"'
POSIX_SH = os.name == 'posix' and shutil.which('sh')
# The wrapper runs under busybox ash, the initramfs shell, which has exec -a.
BUSYBOX = os.path.exists('/usr/bin/busybox')


class HookText(unittest.TestCase):
    def test_hook_runs_after_debians_ntfs_hook_and_writes_the_wrapper(self):
        text = HOOK.read_text(encoding='utf-8')
        self.assertTrue(text.startswith('#!/bin/sh\n'))
        self.assertIn('PREREQ="ntfs_3g"', text)
        self.assertIn(WRAPPER_EXEC, text)
        self.assertIn('for helper in mount.ntfs mount.ntfs-3g; do', text)
        # dash and klibc sh lack exec -a; the wrapper must name busybox, and only be written with it.
        self.assertIn("#!/usr/bin/busybox sh\n# Argos:", text)
        self.assertIn('[ -x "${DESTDIR}/usr/bin/busybox" ] || exit 0', text)
        self.assertNotIn('\r', text)

    def test_hook_is_executable_in_git(self):
        if not shutil.which('git'):
            self.skipTest('git unavailable')
        mode = subprocess.run(['git', 'ls-files', '-s', str(HOOK.relative_to(ROOT))], cwd=ROOT,
                              capture_output=True, text=True).stdout.split()[:1]
        if not mode:
            self.skipTest('not a git checkout')
        self.assertEqual(mode, ['100755'])

    def test_image_build_regenerates_and_verifies_every_initrd(self):
        text = CHROOT_HOOK.read_text(encoding='utf-8')
        chmod = text.index('chmod 0755 /etc/initramfs-tools/hooks/argos-ntfs-root-daemon')
        update = text.index('update-initramfs -u -k all')
        self.assertLess(chmod, update)
        check = text[update:text.index('done\n', text.index('for initrd in /boot/initrd.img-*'))]
        self.assertIn('unmkinitramfs', check)
        self.assertIn(WRAPPER_EXEC, check)
        self.assertIn('! -L', check)


@unittest.skipUnless(POSIX_SH, 'needs a POSIX shell')
class HookBehaviour(unittest.TestCase):
    def setUp(self):
        self.destdir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.destdir)
        (self.destdir / 'usr/bin').mkdir(parents=True)
        (self.destdir / 'usr/sbin').mkdir(parents=True)

    def run_hook(self, *args):
        return subprocess.run(['sh', str(HOOK), *args], env={**os.environ, 'DESTDIR': str(self.destdir)},
                              capture_output=True, text=True, check=True)

    def test_prereqs_names_debians_hook(self):
        self.assertEqual(self.run_hook('prereqs').stdout.strip(), 'ntfs_3g')
        self.assertEqual(list((self.destdir / 'usr/sbin').iterdir()), [])

    def test_without_ntfs_3g_or_busybox_debians_links_are_kept(self):
        self.run_hook()
        self.assertEqual(list((self.destdir / 'usr/sbin').iterdir()), [])
        os.symlink(os.path.realpath(sys.executable), self.destdir / 'usr/bin/ntfs-3g')
        os.symlink('/usr/bin/ntfs-3g', self.destdir / 'usr/sbin/mount.ntfs')
        self.run_hook()
        self.assertTrue((self.destdir / 'usr/sbin/mount.ntfs').is_symlink())

    def test_links_become_wrappers_that_run_ntfs_3g_under_an_at_name(self):
        ntfs = self.destdir / 'usr/bin/ntfs-3g'
        os.symlink(os.path.realpath(sys.executable), ntfs)
        os.symlink('/bin/true', self.destdir / 'usr/bin/busybox')
        for helper in ('mount.ntfs', 'mount.ntfs-3g'):
            os.symlink('/usr/bin/ntfs-3g', self.destdir / 'usr/sbin' / helper)
        self.run_hook()
        for helper in ('mount.ntfs', 'mount.ntfs-3g'):
            wrapper = self.destdir / 'usr/sbin' / helper
            self.assertFalse(wrapper.is_symlink())
            self.assertTrue(os.access(wrapper, os.X_OK))
            self.assertIn(WRAPPER_EXEC, wrapper.read_text())
        if not BUSYBOX or not sys.platform.startswith('linux'):
            self.skipTest('needs Linux and /usr/bin/busybox')
        # Point the wrapper at the stub (an interpreter, so its own argv[0] is kept) and read
        # the name the kernel records for the process, as systemd-shutdown does.
        wrapper = self.destdir / 'usr/sbin/mount.ntfs'
        local = self.destdir / 'mount.ntfs'
        local.write_text(wrapper.read_text().replace('/usr/bin/ntfs-3g', str(ntfs)))
        local.chmod(0o755)
        out = self.destdir / 'cmdline'
        code = f"open({str(out)!r}, 'wb').write(open('/proc/self/cmdline', 'rb').read())"
        subprocess.run([str(local), '-c', code, '/dev/sdz3', '/run/live/findiso'], check=True)
        argv = out.read_bytes().split(b'\0')
        self.assertEqual(argv[0], b'@mount.ntfs')
        self.assertEqual(argv[-3:-1], [b'/dev/sdz3', b'/run/live/findiso'])


if __name__ == '__main__':
    unittest.main()
