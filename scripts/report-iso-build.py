#!/usr/bin/env python3
"""Verify public CI outputs before recording an ISO candidate checksum."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def _scan_stream(stream):
    patterns = [rb'-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----',
                rb'gh[pousr]_[A-Za-z0-9]{20,}', rb'github_pat_[A-Za-z0-9_]{20,}',
                rb'\bsk-[A-Za-z0-9_-]{20,}']
    tail = b''
    for chunk in iter(lambda: stream.read(1024**2), b''):
        combined = tail + chunk
        if any(re.search(pattern, combined) for pattern in patterns):
            raise ValueError('Credential-shaped material detected; build log must not be uploaded')
        tail = combined[-4096:]


def scan_log(path):
    # Snapshot retries can produce very large diagnostics. Stream the entire file
    # without loading it into memory or rejecting a successful build by size.
    with path.open('rb') as stream:
        _scan_stream(stream)


def scan_log_tail(path, max_bytes=1024**2):
    # Heartbeats only expose a short tail; the full log is scanned once on exit.
    with path.open('rb') as stream:
        stream.seek(max(0, path.stat().st_size - max_bytes))
        _scan_stream(stream)


def desktop_idle_policy_defaults():
    base = ROOT / 'live/config/includes.chroot/etc/xdg/xfce4/xfconf/xfce-perchannel-xml'

    def value(filename, path):
        node = ET.parse(base / filename).getroot()
        for part in path.split('/'):
            node = node.find(f"./property[@name='{part}']")
            if node is None:
                raise ValueError('Missing XFCE idle-policy setting: ' + filename + ':' + path)
        return node.get('value')

    result = {
        'screensaver_idle_minutes': int(value('xfce4-screensaver.xml', 'saver/idle-activation/delay')),
        'screensaver_enabled': value('xfce4-screensaver.xml', 'saver/idle-activation/enabled') == 'true',
        'screensaver_lock_enabled': value('xfce4-screensaver.xml', 'lock/enabled') == 'true',
        'screen_lock_on_saver_enabled': value('xfce4-screensaver.xml', 'lock/saver-activation/enabled') == 'true',
        'screensaver_dpms_standby_seconds': int(value('xfce4-screensaver.xml', 'screensavers/xfce-blank/dpms-sleep-after')),
        'screensaver_dpms_off_minutes': int(value('xfce4-screensaver.xml', 'screensavers/xfce-blank/dpms-off-after')),
        'power_manager_blank_on_ac_minutes': int(value('xfce4-power-manager.xml', 'xfce4-power-manager/blank-on-ac')),
        'dpms_enabled': value('xfce4-power-manager.xml', 'xfce4-power-manager/dpms-enabled') == 'true',
        'dpms_standby_minutes': int(value('xfce4-power-manager.xml', 'xfce4-power-manager/dpms-on-ac-sleep')),
        'dpms_off_minutes': int(value('xfce4-power-manager.xml', 'xfce4-power-manager/dpms-on-ac-off')),
    }
    expected = {'screensaver_idle_minutes': 60, 'screensaver_enabled': True,
                'screensaver_lock_enabled': False, 'screen_lock_on_saver_enabled': False,
                'screensaver_dpms_standby_seconds': 7200, 'screensaver_dpms_off_minutes': 180,
                'power_manager_blank_on_ac_minutes': 60, 'dpms_enabled': True,
                'dpms_standby_minutes': 120, 'dpms_off_minutes': 180}
    if result != expected:
        raise ValueError('Image XFCE/DPMS default configuration does not match the reviewed policy')
    return result


def report(root, commit):
    if not re.fullmatch(r'[a-f0-9]{40}', commit):
        raise ValueError('Expected exact Git commit')
    iso = root / 'argos-live-amd64.iso'
    for name in ('argos-live-amd64.iso', 'SHA256SUMS', 'packages.txt', 'build.log'):
        path = root / name
        if not path.is_file() or path.is_symlink():
            raise ValueError('Missing or linked build artifact: ' + name)
    with iso.open('rb') as stream:
        stream.seek(0x8001)
        if stream.read(5) != b'CD001':
            raise ValueError('Output lacks an ISO9660 descriptor')
    if (root / 'SHA256SUMS').stat().st_size > 256:
        raise ValueError('Invalid checksum record')
    checksum = (root / 'SHA256SUMS').read_text().strip()
    if not re.fullmatch(r'[a-f0-9]{64}  argos-live-amd64\.iso', checksum):
        raise ValueError('Unexpected checksum filename or format')
    digest = hashlib.sha256()
    with iso.open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 * 1024**2), b''):
            digest.update(chunk)
    if digest.hexdigest() != checksum.split()[0]:
        raise ValueError('ISO checksum differs from the build output')
    packages = root / 'packages.txt'
    if not 1 <= packages.stat().st_size <= 16 * 1024**2:
        raise ValueError('Invalid package manifest size')
    manifest = packages.read_text()
    for package in ('linux-image-amd64', 'xfce4', 'xfce4-screensaver', 'lightdm', 'python3'):
        if not re.search(r'^' + re.escape(package) + r'\s', manifest, re.M):
            raise ValueError('Required image package is missing: ' + package)
    scan_log(root / 'build.log')
    pins = {}
    for line in (ROOT / 'versions.env').read_text().splitlines():
        key, separator, value = line.partition('=')
        if separator and re.fullmatch(r'[A-Z][A-Z0-9_]*', key):
            pins[key] = value
    return {'schema': 'argos-iso-build/1', 'commit': commit, 'pins': pins,
            'iso_sha256': digest.hexdigest(), 'iso_bytes': iso.stat().st_size,
            'packages_sha256': hashlib.sha256(packages.read_bytes()).hexdigest(),
            'runtime_lock_sha256': hashlib.sha256((ROOT / 'live/config/includes.chroot/usr/local/share/argos-live/package-lock.json').read_bytes()).hexdigest(),
            'desktop_idle_policy_image_defaults': desktop_idle_policy_defaults(),
            'credential_pattern_scan_passed': True, 'boot_acceptance': False,
            'physical_acceptance': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('artifacts', type=Path, nargs='?')
    parser.add_argument('--commit')
    parser.add_argument('--log-only', action='store_true')
    parser.add_argument('--scan-log', type=Path,
                        help='scan a private full stage log without creating a build report')
    parser.add_argument('--scan-log-tail', type=Path,
                        help='scan only the recent private log tail for a heartbeat')
    args = parser.parse_args()
    if args.scan_log:
        scan_log(args.scan_log)
    elif args.scan_log_tail:
        scan_log_tail(args.scan_log_tail)
    elif args.log_only:
        if args.artifacts is None:
            parser.error('artifacts directory is required with --log-only')
        scan_log(args.artifacts / 'build.log')
    elif args.commit:
        if args.artifacts is None:
            parser.error('artifacts directory is required with --commit')
        print(json.dumps(report(args.artifacts, args.commit), indent=2))
    else:
        parser.error('--commit is required unless --log-only is used')


if __name__ == '__main__':
    main()
