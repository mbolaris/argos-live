"""Observe the shipped idle timers without modifying guest settings."""
import json
from pathlib import Path
import subprocess
import time
import os
import sys


def main():
    import pwd
    if not Path('/dev/virtio-ports/argos.probe').exists():
        raise ValueError('Dedicated VM test channel required')
    if subprocess.check_output(['systemd-detect-virt', '--vm'], text=True).strip() not in ('kvm', 'qemu'):
        raise ValueError('QEMU guest required')
    if not {'nopersistence', 'argos.guest=1'}.issubset(Path('/proc/cmdline').read_text().split()):
        raise ValueError('Unpersisted guest required')
    sys.path.insert(0, '/usr/local/lib/argos-live')
    from argoslive import session_mode
    from argoslive.web.status import mounts_and_blocks, persistence
    mounts, blocks = mounts_and_blocks()
    if not session_mode.guest() or persistence(mounts, blocks)['active']:
        raise ValueError('Unpersisted guest required')
    session_mode.require_ram(Path('/home/argos'), mounts)
    user = pwd.getpwnam('argos')
    env = dict(os.environ, DISPLAY=':0', XAUTHORITY='/home/argos/.Xauthority', LC_ALL='C',
               DBUS_SESSION_BUS_ADDRESS=f'unix:path=/run/user/{user.pw_uid}/bus')
    os.environ.update(DISPLAY=env['DISPLAY'], XAUTHORITY=env['XAUTHORITY'])

    def query(*args):
        return subprocess.check_output(['runuser', '-u', 'argos', '--', *args], env=env,
                                       text=True, timeout=15).strip()

    # Read the X server's idle counter without generating input.
    import ctypes
    class SaverInfo(ctypes.Structure):
        _fields_ = [('window', ctypes.c_ulong), ('state', ctypes.c_int), ('kind', ctypes.c_int),
                    ('til_or_since', ctypes.c_ulong), ('idle', ctypes.c_ulong), ('mask', ctypes.c_ulong)]
    x11, xss = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXss.so.1')
    x11.XOpenDisplay.argtypes, x11.XOpenDisplay.restype = [ctypes.c_char_p], ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes, x11.XDefaultRootWindow.restype = [ctypes.c_void_p], ctypes.c_ulong
    x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
    xss.XScreenSaverQueryInfo.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(SaverInfo)]
    display = x11.XOpenDisplay(b':0')
    if not display:
        raise ValueError('X display unavailable')
    try:
        root = x11.XDefaultRootWindow(display)
        info = SaverInfo()
        def idle_seconds():
            if not xss.XScreenSaverQueryInfo(display, root, ctypes.byref(info)):
                raise ValueError('X idle counter unavailable')
            return info.idle / 1000

        for channel, settings in {
            'xfce4-screensaver': {'/saver/idle-activation/enabled': 'true', '/saver/idle-activation/delay': '60',
                                 '/lock/enabled': 'false'},
            'xfce4-power-manager': {'/xfce4-power-manager/dpms-enabled': 'true',
                                   '/xfce4-power-manager/dpms-on-ac-sleep': '120',
                                   '/xfce4-power-manager/dpms-on-ac-off': '180'},
        }.items():
            for prop, value in settings.items():
                if query('xfconf-query', '-c', channel, '-p', prop) != value:
                    raise ValueError('Unexpected shipped XFCE settings')
        for prop in ('/screensavers/xfce-blank/dpms-sleep-after', '/screensavers/xfce-blank/dpms-off-after'):
            if float(query('xfconf-query', '-c', 'xfce4-screensaver', '-p', prop)) != 0:
                raise ValueError('Screensaver DPMS must be disabled')
        xset = query('xset', 'q')
        import re
        if not re.search(r'Standby:\s*7200\s+Suspend:\s*7200\s+Off:\s*10800', xset):
            raise ValueError('Unexpected shipped DPMS timers')
        print('ARGOS_IDLE_STAGE ready', flush=True)
        deadline = time.monotonic() + 30
        while idle_seconds() > 3:
            if time.monotonic() > deadline:
                raise ValueError('Initial input did not reset idle counter')
            time.sleep(.5)
        started = time.monotonic()
        saver_at = None
        standby_at = None
        while time.monotonic() - started < 11000:
            elapsed = time.monotonic() - started
            if idle_seconds() + 10 < elapsed:
                raise ValueError('Unexpected input interrupted the idle interval')
            if saver_at is None and 'is active' in query('xfce4-screensaver-command', '--query'):
                saver_at = elapsed
                if saver_at < 3570:
                    raise ValueError('Screensaver activated early')
                print('ARGOS_IDLE_STAGE saver-active', flush=True)
            display_state = query('xset', 'q')
            if standby_at is None and any(state in display_state for state in ('Monitor is in Standby', 'Monitor is in Suspend')):
                if saver_at is None or elapsed < 7170:
                    raise ValueError('Display entered standby early or before screensaver')
                standby_at = elapsed
                print('ARGOS_IDLE_STAGE standby', flush=True)
            if 'Monitor is Off' in display_state:
                if saver_at is None or standby_at is None or elapsed < 10770:
                    raise ValueError('Display turned off early or before screensaver')
                print('ARGOS_IDLE_STAGE dpms-off', flush=True)
                off_at = elapsed
                break
            time.sleep(15)
        else:
            raise TimeoutError('Production DPMS off did not occur')
        deadline = time.monotonic() + 20
        while 'Monitor is On' not in query('xset', 'q'):
            if time.monotonic() > deadline:
                raise TimeoutError('Display did not wake')
            time.sleep(.5)
        print('ARGOS_IDLE_PROBE ' + json.dumps({'initial_defaults_verified': True,
              'production_timing_verified': True, 'screensaver_activated': True,
              'dpms_standby': True, 'dpms_off': True, 'input_woke_display': True,
              'screensaver_elapsed_seconds': round(saver_at, 1),
              'dpms_standby_elapsed_seconds': round(standby_at, 1),
              'dpms_off_elapsed_seconds': round(off_at, 1)}), flush=True)
    finally:
        x11.XCloseDisplay(display)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        import traceback
        line = traceback.extract_tb(error.__traceback__)[-1].lineno
        print('ARGOS_IDLE_FAILURE ' + type(error).__name__ + ' line ' + str(line), flush=True)
        raise SystemExit(1) from None
