import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
sys.path.insert(0, str(ROOT / 'tests'))
from argoslive import backend_release as release, backend_install as install
from argoslive import owned_ollama, results
from test_owned_ollama import FAKE
from test_results import ability_result


class ReceiptTests(unittest.TestCase):
    def test_exact_receipt_and_comparison_boundary(self):
        first, second = ability_result(), ability_result()
        second['settings']['inference_backend'] = dict(release.RELEASE)
        results.validate(second)
        with self.assertRaisesRegex(ValueError, 'non-model settings'):
            results.compare([first, second])
        for change in ({'version': owned_ollama.PIN}, {'binary_bytes': True},
                       {'binary_sha256': '0' * 64}, {'path': '/tmp/unreviewed'}):
            forged = copy.deepcopy(second)
            forged['settings']['inference_backend'].update(change)
            with self.assertRaises(ValueError):
                results.validate(forged)
        first['settings']['inference_backend'] = dict(release.RELEASE)
        results.compare([first, second])


@unittest.skipUnless(sys.platform == 'linux', 'Linux root ownership and atomic installation')
class InstallationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.root.chmod(0o755)
        for name, value in [('ROOT', self.root), ('ROOT_UID', os.getuid())]:
            patcher = patch.object(release, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        native = self.root / release.PAYLOAD
        native.mkdir(parents=True)
        (native / 'llama-server').write_bytes(b'accepted native runner')
        (native / 'lib.so.1').write_bytes(b'accepted native library')
        (native / 'lib.so').symlink_to('lib.so.1')
        self.stock = self.root / 'usr/bin/ollama'
        self.stock.parent.mkdir(parents=True)
        self.stock.write_bytes(b'unchanged original backend')
        self.stock.chmod(0o755)
        self.source = self.root / 'reviewed-binary'
        self.source.write_text(FAKE.replace(owned_ollama.PIN, release.RELEASE['version']))
        receipt = dict(release.RELEASE, binary_bytes=self.source.stat().st_size,
                       binary_sha256=release.digest(self.source),
                       native_payload_sha256=release.payload_digest())
        for obj, name, value in [(release, 'RELEASE', receipt),
                                 (install, 'ORIGINAL_SHA256', release.digest(self.stock))]:
            patcher = patch.object(obj, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def stage(self):
        with install.locked():
            return install.stage(self.source)

    def activate(self, stamp='fixture1'):
        with install.locked():
            return install.activate(stamp)

    def rollback(self, stamp='fixture1'):
        with install.locked():
            return install.rollback(stamp)

    def test_install_activate_owned_default_and_rollback(self):
        self.assertIsNone(release.selection())
        before = self.stock.read_bytes()
        self.assertFalse(self.stage()['already_present'])
        self.assertTrue(self.stage()['already_present'])
        self.activate()
        self.assertEqual(release.selection()['release'], release.RELEASE)
        self.assertEqual((release.state() / 'active.json').stat().st_mode & 0o777, 0o644)
        self.assertEqual(install.transaction('fixture1').stat().st_mode & 0o777, 0o600)
        self.assertEqual(release.binary().stat().st_mode & 0o777, 0o755)
        models = self.root / 'models'
        models.mkdir()
        # Real supervised server, exact fork version and PID/port ownership.
        with owned_ollama.owned(models, timeout=5) as client:
            self.assertEqual(client.version(), release.RELEASE['version'])
        # An explicit executable never bypasses the stock version guard.
        with self.assertRaisesRegex(ValueError, 'pinned runtime'):
            with owned_ollama.owned(models, executable=release.binary(), timeout=5):
                self.fail('Explicit executable weakened the original pin')
        self.rollback()
        self.assertIsNone(release.selection())
        self.assertEqual(self.stock.read_bytes(), before)
        self.assertTrue(release.binary().is_file())
        self.rollback()  # Idempotent after a crash/repeated rollback request.
        with self.assertRaisesRegex(ValueError, 'already used'):
            self.activate()

    def test_native_alias_manifest_matches_acceptance_and_rejects_escape(self):
        native = self.root / release.PAYLOAD
        items = {p.relative_to(native).as_posix(): release.digest(p)
                 for p in native.rglob('*') if p.is_file()}
        self.assertEqual(release.payload_digest(),
                         hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest())
        (native / 'lib.so').unlink()
        (native / 'lib.so').symlink_to(self.source)
        with self.assertRaises(ValueError):
            release.payload_digest()

    def test_wrong_source_never_published_original_unchanged(self):
        original = self.stock.read_bytes()
        self.source.write_bytes(b'x' * release.RELEASE['binary_bytes'])
        with self.assertRaisesRegex(ValueError, 'hash differs'):
            self.stage()
        self.assertFalse(release.binary().exists())
        self.assertIsNone(release.selection())
        self.assertEqual(self.stock.read_bytes(), original)

    def test_live_receipt_requires_the_actual_selected_listening_executable(self):
        self.stage()
        self.activate()
        proc = self.root / 'fixture-proc'
        (proc / '42').mkdir(parents=True)
        executable = proc / '42/exe'
        executable.symlink_to(release.binary())

        def paths(value):
            return proc if str(value) == '/proc' else Path(value)

        with patch.object(release, 'Path', side_effect=paths), \
                patch('argoslive.owned_ollama.owns_port', return_value=True) as owns, \
                patch('argoslive.ollama.Client.version', return_value=release.RELEASE['version']) as version:
            self.assertEqual(release.live_receipt(), release.RELEASE)
            owns.assert_called_with(42, 11434)
            version.return_value = owned_ollama.PIN
            with self.assertRaisesRegex(ValueError, 'evaluation listener'):
                release.live_receipt()
            version.return_value = release.RELEASE['version']
            owns.return_value = False
            with self.assertRaisesRegex(ValueError, 'evaluation listener'):
                release.live_receipt()
            # Same bytes and same reported version at another path do not prove
            # the selected inode owns the listener; never tag that run as fork.
            owns.return_value = True
            other = self.root / 'other-binary'
            other.write_bytes(release.binary().read_bytes())
            executable.unlink()
            executable.symlink_to(other)
            with self.assertRaisesRegex(ValueError, 'evaluation listener'):
                release.live_receipt()

    def test_selection_tampering_fails_closed_but_artifact_failure_can_rollback(self):
        self.stage()
        self.activate()
        release.binary().write_bytes(b'corrupt')
        with self.assertRaises(ValueError):
            release.selection()
        self.rollback()
        self.assertIsNone(release.selection())

    def test_wrong_transaction_and_changed_original_refuse_rollback(self):
        self.stage()
        self.activate()
        active = release.state() / 'active.json'
        before = active.read_bytes()
        with self.assertRaises((OSError, ValueError)):
            self.rollback('other')
        self.assertEqual(active.read_bytes(), before)
        self.stock.write_bytes(b'changed original')
        with self.assertRaisesRegex(ValueError, 'Original backend changed'):
            self.rollback()
        self.assertEqual(active.read_bytes(), before)

    def test_snapshot_survives_activation_write_failure(self):
        self.stage()
        publish = install.publish

        def fail_active(path, value, **options):
            if path.name == 'active.json':
                raise OSError('simulated power loss before selector replacement')
            publish(path, value, **options)

        with patch.object(install, 'publish', side_effect=fail_active):
            with self.assertRaises(OSError):
                self.activate()
        self.assertIsNone(release.selection())
        self.assertTrue(install.transaction('fixture1').is_file())
        self.rollback()

    def test_live_listener_refuses_without_snapshot_or_selection(self):
        self.stage()
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 11434))
            listener.listen()
            with self.assertRaises(OSError):
                self.activate()
        self.assertFalse(install.transaction('fixture1').exists())
        self.assertIsNone(release.selection())

    def test_untrusted_paths_permissions_links_and_receipts_refused(self):
        self.stage()
        self.activate()
        active = release.state() / 'active.json'
        saved = active.read_bytes()
        for mode in (0o666, 0o664):
            active.chmod(mode)
            with self.assertRaises(ValueError):
                release.selection()
        active.chmod(0o600)
        active.unlink()
        active.symlink_to(self.source)
        with self.assertRaises(ValueError):
            release.selection()
        active.unlink()
        active.write_bytes(saved)
        value = json.loads(saved)
        value['release']['version'] = 'unreviewed'
        active.write_text(json.dumps(value))
        with self.assertRaises(ValueError):
            release.selection()
        active.write_bytes(saved)
        release.binary().parent.chmod(0o777)
        with self.assertRaises(ValueError):
            release.selection()

    def test_original_is_retained_if_native_payload_or_selection_link_invalid(self):
        self.stage()
        (self.root / release.PAYLOAD / 'lib.so.1').write_bytes(b'changed library')
        with self.assertRaisesRegex(ValueError, 'payload differs'):
            self.activate()
        self.assertIsNone(release.selection())
        active = release.state() / 'active.json'
        active.symlink_to(self.root / 'missing')
        with self.assertRaises(ValueError):
            release.selection()


if __name__ == '__main__':
    unittest.main()
