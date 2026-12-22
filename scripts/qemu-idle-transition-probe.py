"""Observe accelerated idle transitions inside a disposable Argos VM."""
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def main():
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
    import pwd
    user = pwd.getpwnam('argos')
    env = dict(os.environ, DISPLAY=':0', XAUTHORITY='/home/argos/.Xauthority', LC_ALL='C',
               DBUS_SESSION_BUS_ADDRESS=f'unix:path=/run/user/{user.pw_uid}/bus')
    os.environ.update(DISPLAY=env['DISPLAY'], XAUTHORITY=env['XAUTHORITY'])

    def query(*args):
        return subprocess.check_output(['runuser', '-u', 'argos', '--', *args], env=env,
                                       text=True, timeout=15).strip()

    def setting(channel, prop, value):
        query('xfconf-query', '-c', channel, '-p', prop, '-s', value)

    def wait_for(predicate, seconds, label):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(1)
        raise TimeoutError(label + ' did not occur')

    # Check shipped settings before applying test-only shorter timers.
    expected = {'/saver/idle-activation/delay': '60', '/lock/enabled': 'false'}
    for prop, value in expected.items():
        if query('xfconf-query', '-c', 'xfce4-screensaver', '-p', prop) != value:
            raise ValueError('Unexpected initial XFCE settings')
    if query('xfconf-query', '-c', 'xfce4-power-manager', '-p', '/xfce4-power-manager/dpms-on-ac-off') != '180':
        raise ValueError('Unexpected initial power settings')
    # A real X input event resets the idle clock and wakes the display.
    def wake():
        x11, xtst = ctypes.CDLL('libX11.so.6'), ctypes.CDLL('libXtst.so.6')
        x11.XOpenDisplay.argtypes, x11.XOpenDisplay.restype = [ctypes.c_char_p], ctypes.c_void_p
        x11.XFlush.argtypes = x11.XCloseDisplay.argtypes = [ctypes.c_void_p]
        x11.XKeysymToKeycode.argtypes, x11.XKeysymToKeycode.restype = [ctypes.c_void_p, ctypes.c_ulong], ctypes.c_ubyte
        xtst.XTestFakeKeyEvent.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_int, ctypes.c_ulong]
        display = x11.XOpenDisplay(b':0')
        if not display:
            raise ValueError('X display unavailable')
        try:
            key = x11.XKeysymToKeycode(display, 0xffe1)
            xtst.XTestFakeKeyEvent(display, key, 1, 0)
            xtst.XTestFakeKeyEvent(display, key, 0, 0)
            x11.XFlush(display)
        finally:
            x11.XCloseDisplay(display)
    query('xfce4-screensaver-command', '--deactivate')
    setting('xfce4-screensaver', '/saver/idle-activation/delay', '1')
    wake()
    wait_for(lambda: 'is inactive' in query('xfce4-screensaver-command', '--query'), 15, 'Screensaver reset')
    started = time.monotonic()
    wait_for(lambda: 'is active' in query('xfce4-screensaver-command', '--query'), 110, 'Screensaver activation')
    saver_elapsed = time.monotonic() - started
    if saver_elapsed < 45:
        raise ValueError('Screensaver activated before the shortened idle delay')
    query('xfce4-screensaver-command', '--deactivate')
    setting('xfce4-screensaver', '/saver/idle-activation/enabled', 'false')
    setting('xfce4-power-manager', '/xfce4-power-manager/dpms-enabled', 'false')
    query('xset', 's', 'off')
    query('xset', '+dpms')
    query('xset', 'dpms', '3', '5', '12')
    wake()
    dpms_started = time.monotonic()
    wait_for(lambda: 'Monitor is Off' in query('xset', 'q'), 30, 'DPMS off')
    dpms_elapsed = time.monotonic() - dpms_started
    print('ARGOS_IDLE_STAGE dpms-off', flush=True)
    wait_for(lambda: 'Monitor is On' in query('xset', 'q'), 15, 'DPMS wake')
    print('ARGOS_IDLE_PROBE ' + json.dumps({'initial_defaults_verified': True,
          'accelerated_screensaver_activated': True, 'accelerated_dpms_off': True,
          'input_woke_display': True, 'screensaver_delay_minutes': 1,
          'screensaver_elapsed_seconds': round(saver_elapsed, 1),
          'dpms_off_elapsed_seconds': round(dpms_elapsed, 1), 'dpms_seconds': [3, 5, 12]}), flush=True)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        import traceback
        frame = traceback.extract_tb(error.__traceback__)[-1]
        labels = {'Screensaver reset did not occur', 'Screensaver activation did not occur',
                  'DPMS off did not occur', 'DPMS wake did not occur'}
        label = str(error).replace(' ', '_') if str(error) in labels else 'unspecified'
        print('ARGOS_IDLE_FAILURE ' + type(error).__name__ + ' line ' + str(frame.lineno) + ' ' + label, flush=True)
        raise SystemExit(1) from None
