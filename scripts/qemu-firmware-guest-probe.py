"""Run by the firmware smoke harness inside its disposable QEMU guest."""
import json
from pathlib import Path
import subprocess
import sys
import time


def probe(mode, firmware):
    if mode not in ('first', 'second'):
        raise ValueError('Unknown probe mode')
    if firmware not in ('uefi', 'bios') or Path('/sys/firmware/efi').is_dir() != (firmware == 'uefi'):
        raise ValueError('Unexpected guest firmware mode')
    if not Path('/dev/virtio-ports/argos.probe').exists():
        raise ValueError('The dedicated test channel is required')
    virtualization = subprocess.check_output(['systemd-detect-virt', '--vm'], text=True).strip()
    if virtualization not in ('kvm', 'qemu'):
        raise ValueError('Probe requires a QEMU virtual machine')
    cmdline = Path('/proc/cmdline').read_text().split()
    if 'nopersistence' not in cmdline or 'argos.guest=1' not in cmdline:
        raise ValueError('Probe requires the guest boot entry')
    sys.path.insert(0, '/usr/local/lib/argos-live')
    from argoslive import session_mode
    from argoslive.web.status import mounts_and_blocks, persistence
    mounts, blocks = mounts_and_blocks()
    if not session_mode.guest() or persistence(mounts, blocks)['active']:
        raise ValueError('Probe requires an unpersisted guest')
    session_mode.require_ram(Path('/home/argos'), mounts)
    marker = Path('/home/argos/.argos-guest-reset-probe')
    if marker.exists():
        raise ValueError('Previous guest marker survived reboot')
    if mode == 'first':
        with marker.open('x') as stream:
            stream.write('disposable guest marker')
        subprocess.run(['sync'], check=True)
    result = {'mode': mode, 'uefi': firmware == 'uefi', 'bios': firmware == 'bios', 'guest_cmdline': True, 'ram_home': True,
              'persistence_active': False, 'marker_present_before': False,
              'marker_written': mode == 'first',
              'boot_id': Path('/proc/sys/kernel/random/boot_id').read_text().strip()}
    print('ARGOS_FIRMWARE_PROBE ' + json.dumps(result), flush=True)
    if mode == 'first':
        time.sleep(2)
        subprocess.run(['systemctl', 'reboot'], check=True)


if __name__ == '__main__':
    probe(sys.argv[1], sys.argv[2])
