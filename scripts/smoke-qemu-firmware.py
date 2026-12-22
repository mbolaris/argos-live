#!/usr/bin/env python3
"""Boot an Argos ISO through OVMF and verify a disposable guest reboot."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import tempfile
import time


class QMP:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(360)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile('rwb', buffering=0)
        self.events = []
        greeting = json.loads(self.stream.readline())
        if 'QMP' not in greeting:
            raise ValueError('Invalid QMP greeting')
        self.command('qmp_capabilities')

    def command(self, name, arguments=None):
        self.stream.write((json.dumps({'execute': name, 'arguments': arguments or {}}) + '\n').encode())
        while True:
            response = json.loads(self.stream.readline())
            if 'event' in response:
                self.events.append(response)
            elif 'error' in response:
                raise ValueError('QMP command failed: ' + name)
            elif 'return' in response:
                return response['return']

    def key(self, key):
        self.command('human-monitor-command', {'command-line': 'sendkey ' + key + ' 20'})
        time.sleep(.06)

    def type_text(self, text):
        keys = {' ': 'spc', '-': 'minus', '.': 'dot', '/': 'slash', "'": 'apostrophe',
                '<': 'shift-comma', '>': 'shift-dot', '&': 'shift-7'}
        for char in text:
            self.key(keys.get(char, char))

    def guest_menu(self):
        # OVMF starts the unmodified ISO's GRUB menu with desktop selected.
        time.sleep(5)
        self.key('down')
        self.key('down')
        self.key('ret')

    def wait_guest_reset(self):
        while True:
            while self.events:
                event = self.events.pop(0)
                if event.get('event') == 'RESET' and event.get('data', {}).get('guest') is True:
                    return
            response = json.loads(self.stream.readline())
            if 'event' in response:
                self.events.append(response)

    def close(self):
        self.stream.close()
        self.sock.close()


def guest_probe(qmp, root, mode, desktop_wait):
    time.sleep(desktop_wait)
    with socket.socket(socket.AF_UNIX) as channel:
        channel.settimeout(180)
        channel.connect(str(root / 'probe.sock'))
        qmp.key('ctrl-alt-t')
        time.sleep(3)
        qmp.type_text("sudo sh -c 'exec 3<>/dev/virtio-ports/argos.probe; sh <&3 >&3 2>&3'")
        qmp.key('ret')
        time.sleep(3)
        source = Path(__file__).with_name('qemu-firmware-guest-probe.py').read_bytes()
        encoded = base64.b64encode(source).decode()
        command = 'python3 -c ' + shlex.quote('import base64;exec(base64.b64decode(' + repr(encoded) + '))')
        channel.sendall((command + ' ' + mode + '\n').encode())
        data = b''
        while len(data) < 100000:
            part = channel.recv(4096)
            if not part:
                break
            data += part
            if b'ARGOS_FIRMWARE_PROBE ' in data:
                line = data.split(b'ARGOS_FIRMWARE_PROBE ', 1)[1].split(b'\n', 1)
                if len(line) == 2:
                    result = json.loads(line[0].strip())
                    # Keep the channel open while the first guest requests reboot.
                    if mode == 'first':
                        qmp.wait_guest_reset()
                    return result
        raise ValueError('Guest probe did not return a result')


def run(iso, expected, output, code, variables, desktop_wait):
    if output.exists():
        raise ValueError('Report path must be fresh')
    digest = hashlib.sha256()
    with iso.open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError('ISO checksum differs')
    with tempfile.TemporaryDirectory(prefix='argos-firmware-') as directory:
        root = Path(directory)
        shutil.copyfile(variables, root / 'vars.fd')
        args = ['qemu-system-x86_64', '-accel', 'kvm', '-cpu', 'host', '-smp', '2', '-m', '8192',
                '-display', 'none', '-vga', 'std', '-nic', 'none', '-boot', 'order=d,strict=on',
                '-drive', f'if=pflash,format=raw,readonly=on,file={code}',
                '-drive', f'if=pflash,format=raw,file={root}/vars.fd',
                '-drive', f'file={iso},media=cdrom,format=raw,readonly=on',
                '-qmp', f'unix:{root}/qmp.sock,server=on,wait=off',
                '-device', 'virtio-serial-pci', '-chardev', f'socket,id=probe,path={root}/probe.sock,server=on,wait=off',
                '-device', 'virtserialport,chardev=probe,name=argos.probe']
        with (root / 'qemu.log').open('wb') as log:
            process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT)
            qmp = None
            try:
                deadline = time.monotonic() + 30
                while not (root / 'qmp.sock').exists():
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise ValueError('QEMU failed to start')
                    time.sleep(.2)
                qmp = QMP(root / 'qmp.sock')
                # Reset once to start from the same OVMF menu timing on each run.
                time.sleep(10)
                qmp.command('system_reset')
                qmp.guest_menu()
                first = guest_probe(qmp, root, 'first', desktop_wait)
                qmp.guest_menu()
                second = guest_probe(qmp, root, 'second', desktop_wait)
                for item in (first, second):
                    if not (item['uefi'] and item['guest_cmdline'] and item['ram_home']
                            and not item['persistence_active'] and not item['marker_present_before']):
                        raise ValueError('Guest probe failed its safety checks')
                if not first['marker_written'] or second['marker_written'] or first['boot_id'] == second['boot_id']:
                    raise ValueError('Guest reboot reset was not established')
                report = {'schema': 'argos-qemu-firmware/1', 'iso_sha256': expected,
                          'firmware': 'OVMF UEFI', 'boot_method': 'unmodified ISO via firmware',
                          'acceleration': 'kvm', 'network': False, 'physical_disks': False,
                          'guest_reboot_reset_verified': True, 'guest_ram_policy_verified': True,
                          'marker_absent_after_reboot': True, 'distinct_boot_ids': True,
                          'physical_acceptance': False, 'secure_boot_verified': False}
                output.write_text(json.dumps(report, indent=2) + '\n')
            finally:
                if qmp is not None:
                    qmp.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('iso', type=Path)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--ovmf-code', type=Path, default=Path('/usr/share/OVMF/OVMF_CODE_4M.fd'))
    parser.add_argument('--ovmf-vars', type=Path, default=Path('/usr/share/OVMF/OVMF_VARS_4M.fd'))
    parser.add_argument('--desktop-wait', type=int, default=120)
    args = parser.parse_args()
    run(args.iso.resolve(), args.sha256, args.output, args.ovmf_code, args.ovmf_vars, args.desktop_wait)
