"""Owner-operated root installer for the single reviewed optional backend.

This does not stop services, reserve workloads, reset quarantine, download models,
restart chat or run evaluations. The operator must hold maintenance admission and
follow the reviewed backup/drain/health protocol. No automatic retry or reboot.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import socket
import stat
import tempfile

from . import backend_release as release

ORIGINAL_SHA256 = 'e38ef99ac4a7af0f7a7bec618ed38c77617fad8c412c025d69df49b4d7001786'


def mkdir(path):
    if not os.path.lexists(path):
        mkdir(path.parent)
        path.mkdir(mode=0o755)
    release.controlled(path)


def sync_dir(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def publish(path, value, *, mode=0o600):
    """Atomic replacement only inside previously checked root-controlled state."""
    release.controlled(path.parent)
    if os.path.lexists(path):
        release.controlled(path, regular=True)
    fd, name = tempfile.mkstemp(prefix='.pending-', dir=path.parent)
    with os.fdopen(fd, 'w', encoding='utf-8') as stream:
        os.fchmod(stream.fileno(), mode)
        json.dump(value, stream, sort_keys=True)
        stream.write('\n')
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(name, path)
    sync_dir(path.parent)


@contextmanager
def locked():
    import fcntl
    if os.geteuid() != release.ROOT_UID:
        raise ValueError('Backend installation requires root')
    mkdir(release.state())
    path = release.state() / 'install.lock'
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        release.controlled(path, regular=True)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(fd)


def original():
    path = release.ROOT / 'usr/bin/ollama'
    release.controlled(path, regular=True)
    if release.digest(path) != ORIGINAL_SHA256:
        raise ValueError('Original backend changed; refusing selection or rollback')


@contextmanager
def offline():
    # Bind both service ports for the duration of a selector write. Reuse handles
    # TIME_WAIT, without SO_REUSEPORT or adopting/killing an existing listener.
    sockets = []
    try:
        for port in (11434, 18789):
            handle = socket.socket()
            sockets.append(handle)
            handle.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            handle.bind(('127.0.0.1', port))
            handle.listen(1)
        yield
    finally:
        for handle in sockets:
            handle.close()


def stage(source):
    """Copy, hash and fsync a new artifact; never replace the stock binary."""
    destination = release.binary()
    artifact = destination.parent.parent
    if os.path.lexists(artifact):
        release.verify_artifact()
        return {'staged': True, 'already_present': True, 'release': dict(release.RELEASE)}
    mkdir(artifact.parent)
    pending = Path(tempfile.mkdtemp(prefix='.stage-', dir=artifact.parent))
    (pending / 'bin').mkdir(mode=0o755)
    (pending / 'lib').mkdir(mode=0o755)
    # No commands run from source; the copied bytes must exactly match the
    # reviewed artifact. Bound reads even if a source file changes during copy.
    descriptor = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as incoming:
        info = os.fstat(incoming.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size != release.RELEASE['binary_bytes']:
            raise ValueError('Backend source size/type differs')
        with (pending / 'bin/ollama').open('xb') as outgoing:
            remaining = release.RELEASE['binary_bytes']
            while remaining:
                chunk = incoming.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError('Backend source ended early')
                outgoing.write(chunk)
                remaining -= len(chunk)
            if incoming.read(1):
                raise ValueError('Backend source grew during copy')
            outgoing.flush()
            os.fsync(outgoing.fileno())
    staged = pending / 'bin/ollama'
    staged.chmod(0o755)
    if release.digest(staged) != release.RELEASE['binary_sha256']:
        raise ValueError('Backend source hash differs')
    (pending / 'lib/ollama').symlink_to(release.ROOT / release.PAYLOAD)
    pending.chmod(0o755)
    for path in (pending / 'bin', pending / 'lib', pending):
        sync_dir(path)
    # Check native compatibility BEFORE publishing the artifact directory.
    if release.payload_digest() != release.RELEASE['native_payload_sha256']:
        raise ValueError('Native payload differs')
    os.rename(pending, artifact)
    sync_dir(artifact.parent)
    release.verify_artifact(full=False)
    return {'staged': True, 'already_present': False, 'release': dict(release.RELEASE)}


def transaction(stamp):
    if not isinstance(stamp, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', stamp):
        raise ValueError('Invalid backend transaction stamp')
    return release.state() / 'transactions' / (stamp + '.json')


def activate(stamp):
    receipt = transaction(stamp)
    if os.path.lexists(receipt):
        raise ValueError('Backend transaction already used; inspect its receipt')
    if release.selection() is not None:
        raise ValueError('Backend already selected; no replacement transaction supported')
    release.verify_artifact()
    original()
    mkdir(receipt.parent)
    selected = {'schema': 'argos-backend-selection/1', 'transaction': stamp,
                'release': dict(release.RELEASE)}
    with offline():
        # Write the recoverable intent first. A crash before active.json leaves
        # stock selected; a crash after it can roll back using this same receipt.
        publish(receipt, {'schema': 'argos-backend-transaction/1',
                          'before': None, 'after': selected,
                          'original_sha256': ORIGINAL_SHA256})
        # Public artifact metadata must be readable by the unprivileged desktop
        # service. Only root can write it; rollback snapshots remain root-only.
        publish(release.state() / 'active.json', selected, mode=0o644)
    return {'selected': True, 'transaction': stamp, 'release': dict(release.RELEASE)}


def rollback(stamp):
    receipt = transaction(stamp)
    info = release.controlled(receipt, regular=True)
    if info.st_size > 8192:
        raise ValueError('Backend transaction exceeds bound')
    expected = {'schema': 'argos-backend-transaction/1', 'before': None,
                'after': {'schema': 'argos-backend-selection/1', 'transaction': stamp,
                          'release': dict(release.RELEASE)},
                'original_sha256': ORIGINAL_SHA256}
    if json.loads(receipt.read_text(encoding='utf-8')) != expected:
        raise ValueError('Backend transaction does not match reviewed rollback')
    original()
    active = release.state() / 'active.json'
    with offline():
        # Do not require a healthy fork artifact to undo its selection. Never
        # remove an unrelated/later transaction or any binary/model/owner data.
        if os.path.lexists(active):
            info = release.controlled(active, regular=True)
            if info.st_size > 4096 or json.loads(active.read_text(encoding='utf-8')) != expected['after']:
                raise ValueError('Current backend selection differs; rollback refused')
            active.unlink()
            sync_dir(active.parent)
        publish(receipt.parent / (stamp + '.rollback.json'),
                {'schema': 'argos-backend-rollback/1', 'transaction': stamp,
                 'original_sha256': ORIGINAL_SHA256})
    return {'selected': False, 'transaction': stamp, 'original_sha256': ORIGINAL_SHA256}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('stage', 'activate', 'rollback', 'verify'))
    parser.add_argument('argument', nargs='?')
    args = parser.parse_args()
    with locked():
        if args.action == 'stage':
            if not args.argument:
                parser.error('stage requires the reviewed artifact source')
            result = stage(args.argument)
        elif args.action in ('activate', 'rollback'):
            result = globals()[args.action](args.argument)
        else:
            result = {'selection': release.selection()}
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
