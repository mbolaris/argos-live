"""Observe the live XFCE idle configuration in the disposable VM."""
import os
import re
import subprocess
import time

SETTINGS = {
    'xfce4-screensaver': {'/saver/idle-activation/enabled': 'true',
                         '/saver/idle-activation/delay': '60', '/lock/enabled': 'false'},
    'xfce4-power-manager': {'/xfce4-power-manager/blank-on-ac': '60',
                           '/xfce4-power-manager/dpms-enabled': 'true',
                           '/xfce4-power-manager/dpms-on-ac-sleep': '120',
                           '/xfce4-power-manager/dpms-on-ac-off': '180'},
}


def parse_xset(text):
    saver = re.search(r'timeout:\s*(\d+)\s+cycle:\s*(\d+)', text)
    dpms = re.search(r'Standby:\s*(\d+)\s+Suspend:\s*(\d+)\s+Off:\s*(\d+)', text)
    return {'saver_seconds': list(map(int, saver.groups())) if saver else None,
            'dpms_seconds': list(map(int, dpms.groups())) if dpms else None,
            'dpms_enabled': bool(re.search(r'DPMS is Enabled', text))}


def display_policy_check():
    import json
    env = dict(os.environ, DISPLAY=':0', XAUTHORITY='/home/argos/.Xauthority', LC_ALL='C')
    def query(args):
        return subprocess.check_output(args, env=env, text=True, timeout=10).strip()
    deadline = time.monotonic() + 45
    while True:
        try:
            values = {channel: {key: query(['xfconf-query', '-c', channel, '-p', key])
                                for key in settings} for channel, settings in SETTINGS.items()}
            observed = parse_xset(query(['xset', 'q']))
            matches = values == SETTINGS and observed['saver_seconds'] == [3600, 3600]
            dpms_supported = observed['dpms_seconds'] is not None
            dpms_matches = (not dpms_supported or (observed['dpms_enabled'] and
                             observed['dpms_seconds'] == [7200, 7200, 10800]))
            if matches and dpms_matches:
                result = {'xfce_settings_verified': True, 'x_saver_verified': True,
                          'x_dpms_supported': dpms_supported, 'x_dpms_verified': dpms_supported}
                print('ARGOS_DISPLAY_POLICY ' + json.dumps(result), flush=True)
                return result
        except (OSError, subprocess.SubprocessError):
            pass
        if time.monotonic() >= deadline:
            raise ValueError('Live XFCE display policy did not match expected settings')
        time.sleep(3)
