import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CHROOT = ROOT / 'live/config/includes.chroot'
SCRIPT = CHROOT / 'usr/local/bin/argos-get-app'

FLATPAK = '''#!/bin/bash
echo "$*" >> "$CALLS"
if [[ "$1" == info ]]; then exit "${INSTALLED:-1}"; fi
if [[ "$1" == install ]]; then exit "${INSTALL_STATUS:-0}"; fi
'''
FINDMNT = '''#!/bin/bash
if [[ "$*" == *ext4* ]]; then printf '%s\\n' "$DRIVES"; else printf '%s\\n' / "$SAVED"; fi
'''
DF = '''#!/bin/bash
if [[ "$*" == *-BG* ]]; then printf 'Avail\\n %sG\\n' "${FREE:-200}"; else printf 'Avail\\n 200G\\n'; fi
'''


class ImageTests(unittest.TestCase):
    def test_everyday_apps_are_in_the_image(self):
        packages = (ROOT / 'live/config/package-lists/argos.list.chroot').read_text().split()
        for name in ('filezilla', 'transmission-gtk', 'vlc', 'flatpak', 'steam-devices', 'xdg-desktop-portal-gtk'):
            self.assertIn(name, packages)
        self.assertEqual(len(packages), len(set(packages)))
        self.assertIn('usr/local/bin/argos-get-app"', (ROOT / 'scripts/build.sh').read_text())
        for name in ('steam', 'retrodeck'):
            menu = (CHROOT / f'usr/share/applications/argos-get-{name}.desktop').read_text()
            self.assertIn(f'\nExec=argos-get-app {name}\n', menu)
            self.assertIn('\nTerminal=true\n', menu)


@unittest.skipUnless(os.name == 'posix' and shutil.which('bash'), 'The installer is a Linux shell script')
class InstallerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home, self.calls = self.root / 'home', self.root / 'calls'
        self.home.mkdir()
        self.calls.touch()
        tools = self.root / 'bin'
        tools.mkdir()
        for name, text in (('flatpak', FLATPAK), ('findmnt', FINDMNT), ('df', DF),
                           ('setsid', '#!/bin/bash\nshift\nexec "$@"\n')):
            (tools / name).write_text(text)
            (tools / name).chmod(0o755)
        self.env = {**os.environ, 'PATH': f'{tools}:{os.environ["PATH"]}', 'HOME': str(self.home),
                    'CALLS': str(self.calls), 'SAVED': '/run/live/persistence/sdf3', 'DRIVES': ''}

    def run_it(self, app, answer='\n', **env):
        done = subprocess.run(['bash', str(SCRIPT), app], input=answer, capture_output=True, text=True,
                              env={**self.env, **env}, timeout=30)
        return done.returncode, done.stdout + done.stderr, self.calls.read_text()

    def test_steam_is_installed_and_kept_to_its_games_folder(self):
        status, said, calls = self.run_it('steam')
        self.assertEqual(status, 0, said)
        self.assertIn('install --user -y --noninteractive flathub com.valvesoftware.Steam', calls)
        games = self.home / 'Games'
        self.assertIn(f'--nofilesystem=/mnt --nofilesystem=/media --nofilesystem=/run/media --filesystem={games} ', calls)
        self.assertTrue((games / 'Steam').is_dir())
        self.assertIn(f'add {games}/Steam and make it the default', said)

    def test_retrodeck_keeps_its_own_access(self):
        status, said, calls = self.run_it('retrodeck')
        self.assertEqual(status, 0, said)
        self.assertNotIn('override', calls)
        self.assertTrue((self.home / 'Games/RetroDECK').is_dir())

    def test_an_installed_app_is_opened_instead(self):
        status, _said, calls = self.run_it('steam', INSTALLED='0')
        self.assertEqual(status, 0)
        self.assertIn('run --user com.valvesoftware.Steam', calls)
        self.assertNotIn('install', calls)

    def test_it_refuses_before_downloading(self):
        for env, answer, reason in (({'SAVED': '/boot'}, '\n', 'Saved data is not open'),
                                    ({'FREE': '9'}, '\n', 'There is 9 GB'),
                                    ({}, '7\n', 'not one of the choices'), ({}, 'x\n', 'not one of the choices')):
            status, said, calls = self.run_it('steam', answer, **env)
            self.assertEqual(status, 1, said)
            self.assertIn(reason, said)
            self.assertIn('Steam was not installed.', said)
            self.assertNotIn('flathub', calls)

    def test_a_failed_download_is_reported(self):
        status, said, calls = self.run_it('steam', INSTALL_STATUS='3')
        self.assertEqual(status, 3)
        self.assertIn('Steam was not installed.', said)
        self.assertNotIn('override', calls)


if __name__ == '__main__':
    unittest.main()
