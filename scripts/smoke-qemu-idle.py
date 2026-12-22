#!/usr/bin/env python3
"""Verify accelerated idle transitions in an isolated QEMU guest."""
import argparse
import base64
import hashlib
import importlib.util
import json
from pathlib import Path
import shlex
import shutil
import socket
import subprocess
import tempfile
import time

spec = importlib.util.spec_from_file_location('firmware', Path(__file__).with_name('smoke-qemu-firmware.py'))
firmware = importlib.util.module_from_spec(spec)
spec.loader.exec_module(firmware)


def run(iso, expected, output, desktop_wait, full_duration=False):
    if output.exists():
        raise ValueError('Report path must be fresh')
    digest = hashlib.sha256()
    with iso.open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            digest.update(chunk)
    if digest.hexdigest() != expected:
        raise ValueError('ISO checksum differs')
    with tempfile.TemporaryDirectory(prefix='argos-idle-') as directory:
        root = Path(directory)
        shutil.copyfile('/usr/share/OVMF/OVMF_VARS_4M.fd', root / 'vars.fd')
        args = ['qemu-system-x86_64', '-accel', 'kvm', '-cpu', 'host', '-smp', '2', '-m', '8192',
                '-display', 'none', '-vga', 'std', '-nic', 'none', '-boot', 'order=d,strict=on',
                '-drive', f'if=pflash,format=raw,readonly=on,file=/usr/share/OVMF/OVMF_CODE_4M.fd',
                '-drive', f'if=pflash,format=raw,file={root}/vars.fd',
                '-drive', f'file={iso},media=cdrom,format=raw,readonly=on',
                '-qmp', f'unix:{root}/qmp.sock,server=on,wait=off', '-device', 'virtio-serial-pci',
                '-chardev', f'socket,id=probe,path={root}/probe.sock,server=on,wait=off',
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
                qmp = firmware.QMP(root / 'qmp.sock')
                time.sleep(10)
                qmp.command('system_reset')
                qmp.guest_menu('uefi', root)
                time.sleep(desktop_wait)
                with socket.socket(socket.AF_UNIX) as channel:
                    channel.settimeout(12000 if full_duration else 200)
                    channel.connect(str(root / 'probe.sock'))
                    qmp.key('ctrl-alt-t')
                    time.sleep(3)
                    qmp.type_text("sudo sh -c 'exec 3<>/dev/virtio-ports/argos.probe; sh <&3 >&3 2>&3'")
                    qmp.key('ret')
                    time.sleep(3)
                    probe = 'qemu-idle-duration-probe.py' if full_duration else 'qemu-idle-transition-probe.py'
                    source = Path(__file__).with_name(probe).read_bytes()
                    encoded = base64.b64encode(source).decode()
                    command = 'python3 -c ' + shlex.quote('import base64;exec(base64.b64decode(' + repr(encoded) + '))')
                    channel.sendall((command + '\n').encode())
                    data = b''
                    woke_display = False
                    reported_stages = set()
                    while len(data) < 100000:
                        part = channel.recv(4096)
                        if not part:
                            break
                        data += part
                        for stage in ('ready', 'saver-active', 'standby', 'dpms-off'):
                            if stage not in reported_stages and ('ARGOS_IDLE_STAGE ' + stage).encode() in data:
                                print('Idle stage', stage, flush=True)
                                reported_stages.add(stage)
                        if full_duration and 'ready' in reported_stages and 'input' not in reported_stages:
                            qmp.key('shift')
                            reported_stages.add('input')
                        if not woke_display and b'ARGOS_IDLE_STAGE dpms-off' in data:
                            qmp.key('shift')
                            woke_display = True
                        if b'ARGOS_IDLE_FAILURE ' in data:
                            line = data.split(b'ARGOS_IDLE_FAILURE ', 1)[1].split(b'\n', 1)[0]
                            raise ValueError('Guest idle check failed: ' + line.decode('ascii', errors='replace'))
                        if b'ARGOS_IDLE_PROBE ' in data:
                            line = data.split(b'ARGOS_IDLE_PROBE ', 1)[1].split(b'\n', 1)
                            if len(line) == 2:
                                result = json.loads(line[0].strip())
                                required = (('initial_defaults_verified', 'production_timing_verified', 'screensaver_activated', 'dpms_standby', 'dpms_off', 'input_woke_display')
                                            if full_duration else ('initial_defaults_verified', 'accelerated_screensaver_activated', 'accelerated_dpms_off', 'input_woke_display'))
                                if not all(result.get(k) is True for k in required):
                                    raise ValueError('Idle transition evidence incomplete')
                                result.update(schema='argos-qemu-idle-duration/1' if full_duration else 'argos-qemu-idle/1',
                                              iso_sha256=expected, physical_acceptance=False, production_timing_verified=full_duration)
                                output.write_text(json.dumps(result, indent=2) + '\n')
                                return
                    raise ValueError('Idle probe did not complete')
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
    parser.add_argument('--desktop-wait', type=int, default=120)
    parser.add_argument('--full-duration', action='store_true', help='Observe the shipped timers for about three hours')
    args = parser.parse_args()
    run(args.iso.resolve(), args.sha256, args.output, args.desktop_wait, args.full_duration)
