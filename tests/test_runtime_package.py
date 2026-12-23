import importlib.util
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('package_cli', ROOT / 'runtime/argos.py')
cli = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli)


class RuntimePackageTests(unittest.TestCase):
    def test_image_includes_and_proves_the_code_sandbox(self):
        packages = (ROOT / 'live/config/package-lists/argos.list.chroot').read_text()
        self.assertIn('\nbubblewrap\n', '\n' + packages)
        spec = importlib.util.spec_from_file_location('guest_check', ROOT / 'scripts/qemu-guest-check.py')
        guest = importlib.util.module_from_spec(spec)
        with patch.object(sys, 'path', list(sys.path)):
            spec.loader.exec_module(guest)
        from argoslive import code_sandbox
        good = {'state': 'completed', 'stdout': 'blocked False\n'}
        slow = {'state': 'timeout', 'stdout': ''}
        with patch.object(guest.os, 'geteuid', return_value=1000, create=True), \
             patch.object(code_sandbox, 'run') as run:
            run.side_effect = [slow, good]
            guest.code_sandbox_check()
            for bad in ({'state': 'error', 'stdout': ''}, {'state': 'completed', 'stdout': 'open False\n'},
                        {'state': 'completed', 'stdout': 'blocked True\n'}):
                run.side_effect = [bad]
                with self.assertRaises(ValueError):
                    guest.code_sandbox_check()
            run.side_effect = [slow, slow, slow]
            with self.assertRaises(ValueError):
                guest.code_sandbox_check()
            run.side_effect = code_sandbox.Unavailable('missing')
            with self.assertRaises(code_sandbox.Unavailable):
                guest.code_sandbox_check()

    def test_image_installs_and_enables_non_blocking_network_time_sync(self):
        packages = (ROOT / 'live/config/package-lists/argos.list.chroot').read_text()
        self.assertIn('\nsystemd-timesyncd\n', '\n' + packages)
        hook = (ROOT / 'live/config/hooks/live/010-argos.hook.chroot').read_text()
        self.assertIn('systemctl enable systemd-timesyncd.service', hook)
        account_unit = (ROOT / 'live/config/includes.chroot/etc/systemd/system/'
                        'argos-timesync-account.service').read_text()
        self.assertIn('DefaultDependencies=no', account_unit)
        self.assertIn('After=local-fs.target', account_unit)
        self.assertIn('Before=systemd-timesyncd.service sysinit.target', account_unit)
        self.assertIn('ExecStart=/usr/bin/systemd-sysusers '
                      '/usr/lib/sysusers.d/systemd-timesync.conf', account_unit)
        self.assertNotIn('\nUser=', account_unit)
        dropin = (ROOT / 'live/config/includes.chroot/etc/systemd/system/'
                  'systemd-timesyncd.service.d/10-argos-sysusers.conf').read_text()
        self.assertIn('Requires=argos-timesync-account.service', dropin)
        self.assertIn('After=argos-timesync-account.service', dropin)
        self.assertNotIn('ExecStartPre=', dropin)
        guest_check = (ROOT / 'scripts/qemu-guest-check.py').read_text()
        self.assertIn("systemctl', 'is-enabled', 'systemd-timesyncd.service'", guest_check)
        self.assertIn("systemctl', 'is-active', 'systemd-timesyncd.service'", guest_check)
        self.assertIn("'getent', 'passwd', 'systemd-timesync'", guest_check)
        self.assertIn("'argos-timesync-account.service'", guest_check)
        self.assertNotIn('systemd-time-wait-sync.service', hook + guest_check)

    @unittest.skipUnless(shutil.which('systemd-sysusers'),
                         'Persistent-account migration fixture requires systemd-sysusers')
    def test_sysusers_recreates_missing_account_from_older_persistent_etc(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            etc = root / 'etc'
            etc.mkdir()
            (etc / 'passwd').write_text(
                'root:x:0:0:root:/root:/bin/sh\n'
                'argos:x:1000:1000:Argos:/home/argos:/bin/bash\n')
            (etc / 'group').write_text('root:x:0:\nargos:x:1000:\n')
            (etc / 'shadow').write_text('root:*:19700:0:99999:7:::\n')
            result = subprocess.run(
                [shutil.which('systemd-sysusers'), f'--root={root}', '--inline',
                 'u! systemd-timesync - "systemd Time Synchronization"'],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
            self.assertRegex((etc / 'passwd').read_text(), r'(?m)^systemd-timesync:[^\n]+$',
                             'service user was not recreated in persistent /etc/passwd')
            self.assertRegex((etc / 'group').read_text(), r'(?m)^systemd-timesync:[^\n]+$',
                             'service group was not recreated in persistent /etc/group')

    def test_checkout_and_installed_paths(self):
        self.assertEqual(cli.runtime_package_path(), ROOT / 'runtime')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.assertEqual(cli.runtime_package_path(root / 'bin/argos'),
                             Path('/usr/local/lib/argos-live'))
            self.assertEqual(cli.runtime_package_path(root / 'bin/argos', root / 'lib'),
                             root / 'lib')

    def test_checkout_cli_help(self):
        result = subprocess.run([sys.executable, str(ROOT / 'runtime/argos.py'), '--help'],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('setup', result.stdout)
        for name in ('bench', 'pull', 'pack', 'dashboard', 'desktop', 'addons', 'proctor'):
            self.assertIn(name, result.stdout)
        self.assertTrue(cli.argoslive.__version__)

    def test_live_overlay_refresh_is_staged_and_enabled_before_desktop(self):
        unit = ROOT / 'live/config/includes.chroot/etc/systemd/system/argos-refresh-runtime.service'
        launcher = ROOT / 'runtime/argos-refresh-runtime'
        service = unit.read_text()
        self.assertTrue(launcher.is_file())
        launcher_text = launcher.read_text()
        self.assertIn('from argoslive import image_refresh', launcher_text)
        self.assertIn('/run/live/rootfs/filesystem.squashfs/usr/local/lib/argos-live', launcher_text)
        self.assertIn("Path('/usr/local/lib/argos-live')", launcher_text)
        self.assertIn("Path('/var/lib/argos-live/runtime-refresh/active-runtime.json')", launcher_text)
        self.assertIn("'--record-override' in sys.argv", launcher_text)
        self.assertIn("not hasattr(image_refresh, 'record_override')", launcher_text)
        self.assertIn('manifest(INSTALLED_RUNTIME / \'argoslive\') == manifest(IMAGE_RUNTIME / \'argoslive\')', launcher_text)
        refresh = (ROOT / 'runtime/argoslive/image_refresh.py').read_text()
        self.assertIn("Path('usr/local/lib/argos-live/argoslive')", refresh)
        self.assertIn("Path('usr/local/share/argos-live/plugins/argos-improve')", refresh)
        self.assertIn('pre-change snapshot', refresh)
        self.assertIn('Before=display-manager.service', service)
        self.assertIn('After=local-fs.target', service)
        self.assertIn('/usr/local/sbin/argos-refresh-runtime', service)
        for script in ('scripts/build.sh', 'scripts/sync-build-runtime.sh'):
            content = (ROOT / script).read_text()
            self.assertIn('argos-refresh-runtime', content)
        hook = (ROOT / 'live/config/hooks/live/010-argos.hook.chroot').read_text()
        self.assertIn('systemctl enable argos-refresh-runtime.service', hook)

    def test_mission_control_is_default_and_chat_is_an_explicit_action(self):
        menu = ROOT / 'live/config/includes.chroot/usr/share/applications/argos-model-lab.desktop'
        self.assertIn('Exec=argos desktop --model-lab', menu.read_text())
        desktop = (ROOT / 'runtime/argoslive/desktop.py').read_text()
        self.assertIn("view='lab' if args.model_lab else None", desktop)
        self.assertIn('Controller(home, auto_open_chat=False)', desktop)
        javascript = (ROOT / 'runtime/argoslive/web/static/app.js').read_text(encoding='utf-8')
        self.assertNotIn('value.auto_open_chat &&', javascript)
        self.assertIn("document.getElementById('chat').addEventListener('click'", javascript)
        page = (ROOT / 'runtime/argoslive/web/static/index.html').read_text(encoding='utf-8')
        self.assertIn('Recommended next mission', page)
        self.assertIn('id="chat" class="mission-secondary"', page)
        self.assertIn('id="chat-fallback"', page)

    def test_group_and_delegated_help(self):
        for command in (['bench'], ['pack'], ['bench', 'speed'], ['bench', 'ability'], ['bench', 'documents'], ['bench', 'results'], ['bench', 'all'], ['pull'],
                        ['pack', 'export'], ['pack', 'import'], ['pack', 'apply'],
                        ['pack', 'rollback'], ['dashboard'], ['desktop'], ['addons'], ['proctor']):
            with self.subTest(command=command):
                result = subprocess.run([sys.executable, str(ROOT / 'runtime/argos.py'),
                                         *command, '--help'], capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn('usage:', result.stdout)

    def test_delegation_preserves_options_and_pack_operation(self):
        from unittest.mock import Mock, patch
        module = Mock()
        with patch('importlib.import_module', return_value=module):
            cli.main(['bench', 'speed', '--model', 'fixture:test', '--size', 'short', '--json'])
            module.main.assert_called_with(['--model', 'fixture:test', '--size', 'short', '--json'])
            cli.main(['pull', '--state', 'fixture.json', 'create', 'fixture:test'])
            module.main.assert_called_with(['--state', 'fixture.json', 'create', 'fixture:test'])
            cli.main(['pack', 'apply', 'fixture-stage', '--gateway-stopped'])
            module.main.assert_called_with(['apply', 'fixture-stage', '--gateway-stopped'])

    def test_legacy_json_option_on_either_side_of_command(self):
        for argv in (['--json', 'hw'], ['hw', '--json']):
            args, remaining = cli.command_parser().parse_known_args(argv)
            self.assertTrue(args.json)
            self.assertEqual(args.command, 'hw')
            self.assertEqual(remaining, [])

    @unittest.skipUnless(sys.platform != 'win32' and shutil.which('bash'),
                         'Package installation fixture requires Linux bash/tar')
    def test_package_installs_without_caches_and_imports(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'lib'
            subprocess.run(['bash', str(ROOT / 'scripts/install-runtime-package.sh'),
                            str(target)], check=True, timeout=30)
            self.assertEqual((target / 'argoslive/__init__.py').read_bytes(),
                             (ROOT / 'runtime/argoslive/__init__.py').read_bytes())
            self.assertEqual(list(target.rglob('*.pyc')), [])
            self.assertEqual(list(target.rglob('__pycache__')), [])
            program = ('import sys; sys.path.insert(0, sys.argv[1]); '
                       'import argoslive, argoslive.pack_apply, argoslive.catalog, argoslive.addons; '
                       'from argoslive.web.server import ASSETS; '
                       'from argoslive.ability import load, DATA; '
                       'from argoslive.owner_recovery_eval import load as recovery_decisions; '
                       'from argoslive.coding import load as coding; '
                       'from argoslive.proctor.cartridge import DIRECTORY; '
                       'from argoslive.proctor_service import PILOT_DEFINITION, COMPOSED_DEFINITION; '
                       'assert (DIRECTORY / "cartridge.sql").is_file(); '
                       'assert (DIRECTORY / "state.sql").is_file(); '
                       'assert PILOT_DEFINITION.is_file(); '
                       'assert COMPOSED_DEFINITION.is_file(); '
                       'assert len(load()["items"]) == 20; assert len(load("standard")["items"]) == 70; '
                       'assert len(load("challenge")["items"]) == 40; '
                       'assert load("challenge")["version"] == "1.3.1"; '
                       'assert load("challenge", version="1.0.0")["version"] == "1.0.0"; '
                       'assert load("challenge", version="1.2.0")["version"] == "1.2.0"; '
                       'assert load("challenge", version="1.3.0")["version"] == "1.3.0"; '
                       'assert len(load("tool-plan")["items"]) == 40; '
                       'assert load("tool-plan", version="1.0.0")["version"] == "1.0.0"; '
                       'assert len(load("tool-sequence")["items"]) == 40; '
                       'assert len(recovery_decisions()["items"]) == 8; '
                       'assert len(coding()["items"]) == 16; '
                       'assert recovery_decisions()["calibration_status"] == "uncalibrated"; '
                       'assert (DATA / "NOTICE.txt").is_file(); '
                       'from argoslive.doc_trial import load as docs; assert len(docs()["items"]) == 32; '
                       'assert (ASSETS / "index.html").is_file(); '
                       'argoslive.catalog.load(); argoslive.addons.load(); print(argoslive.__version__)')
            result = subprocess.run([sys.executable, '-c', program, str(target)],
                                    capture_output=True, text=True, check=True, timeout=30)
            self.assertEqual(result.stdout.strip(), cli.argoslive.__version__)
