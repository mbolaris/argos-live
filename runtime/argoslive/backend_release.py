"""Root-controlled, opt-in backend release; the original installation is preserved.

No environment variable, owner config, or model response can supply a pin/path.
An absent selection retains the stock backend; an invalid selection fails closed.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path('/')
ROOT_UID = 0
STATE = 'var/lib/argos-live/backend-updates'
PAYLOAD = 'usr/lib/ollama'
RELEASE = {
    'schema': 'argos-inference-backend/1',
    'version': '0.40.12-argos-tool-free1',
    'binary_sha256': '9d0122ced692888392aad21a1ec5fdcd1208333a75401fd3b5e0750f06c88713',
    'binary_bytes': 43421848,
    'native_payload_sha256': 'aeec9ffaf1d48bcab760560c3612058b84f3ec7626f6504bf678e017ecfe6f49',
    'patch_sha256': 'f73e1a2a609496308ba193e723606ece2079039a1929e93853e87f4f710099e1',
    'source_commit': 'f067033f9126993b6172bdfffa71a74ad693fda4',
}


def validate_receipt(value):
    # Exact keys and types, including integer-vs-boolean, not a configurable pin.
    if (not isinstance(value, dict) or value != RELEASE or set(value) != set(RELEASE)
            or any(type(value[k]) is not type(v) for k, v in RELEASE.items())):
        raise ValueError('Unreviewed inference backend receipt')


def state():
    return ROOT / STATE


def binary():
    return state() / 'artifacts' / RELEASE['binary_sha256'] / 'bin/ollama'


def controlled(path, *, regular=False):
    """Reject symlinks, untrusted ancestry and writable/hard-linked files."""
    path = Path(path)
    path.relative_to(ROOT)
    chain = [path]
    while chain[-1] != ROOT:
        chain.append(chain[-1].parent)
    for candidate in reversed(chain):
        info = candidate.lstat()
        if (info.st_uid != ROOT_UID or info.st_mode & 0o022 or
                stat.S_ISLNK(info.st_mode) or
                not (stat.S_ISDIR(info.st_mode) or
                     candidate == path and stat.S_ISREG(info.st_mode))):
            raise ValueError('Backend path is not root controlled')
    if regular and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
        raise ValueError('Backend file must be regular and singly linked')
    return info


def digest(path):
    hashed = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            hashed.update(chunk)
    return hashed.hexdigest()


def payload_digest():
    root = ROOT / PAYLOAD
    controlled(root)
    items = {}
    for path in sorted(root.rglob('*')):
        # Installed .so aliases are expected. Check every link in the chain,
        # disallow directory aliases and escapes, then hash under the alias name
        # as in the acceptance manifest. No writable/out-of-tree library target.
        target = path
        for _ in range(16):
            controlled(target.parent)
            info = target.lstat()
            if not stat.S_ISLNK(info.st_mode):
                break
            if info.st_uid != ROOT_UID:
                raise ValueError('Native payload alias is not root owned')
            destination = Path(os.readlink(target))
            target = Path(os.path.abspath(target.parent / destination))
            target.relative_to(root)
        else:
            raise ValueError('Native payload alias chain exceeds bound')
        info = controlled(target)
        if target != path and not stat.S_ISREG(info.st_mode):
            raise ValueError('Native payload alias must target a file')
        if stat.S_ISREG(info.st_mode):
            controlled(target, regular=True)
            items[path.relative_to(root).as_posix()] = digest(target)
    if 'llama-server' not in items:
        raise ValueError('Native backend runner unavailable')
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def verify_artifact(*, full=True):
    path = binary()
    info = controlled(path, regular=True)
    if (not info.st_mode & stat.S_IXUSR or info.st_size != RELEASE['binary_bytes']
            or digest(path) != RELEASE['binary_sha256']):
        raise ValueError('Backend artifact differs from reviewed main build')
    link = path.parent.parent / 'lib/ollama'
    controlled(link.parent)
    # Only this fixed link is permitted, never a link to owner-writable code.
    if (not link.is_symlink() or link.lstat().st_uid != ROOT_UID
            or os.readlink(link) != str(ROOT / PAYLOAD)):
        raise ValueError('Backend native payload link differs')
    controlled(ROOT / PAYLOAD)
    if full and payload_digest() != RELEASE['native_payload_sha256']:
        raise ValueError('Backend native payload differs from accepted payload')
    return path


def selection(*, full=True):
    active = state() / 'active.json'
    # lexists distinguishes absence from a broken/hostile symlink.
    if not os.path.lexists(active):
        # Missing parents are normal on stock images. Existing ancestors still
        # must be trusted so a user cannot hide an invalid selection behind them.
        parent = active.parent
        while not os.path.lexists(parent):
            parent = parent.parent
        controlled(parent)
        return None
    info = controlled(active, regular=True)
    if info.st_size > 4096:
        raise ValueError('Backend selection exceeds bound')
    value = json.loads(active.read_text(encoding='utf-8'))
    if (not isinstance(value, dict) or set(value) != {'schema', 'transaction', 'release'}
            or value['schema'] != 'argos-backend-selection/1'
            or not isinstance(value['transaction'], str)
            or not re.fullmatch(r'[A-Za-z0-9_-]{1,32}', value['transaction'])):
        raise ValueError('Invalid backend selection')
    validate_receipt(value['release'])
    verify_artifact(full=full)
    return value


def live_receipt():
    """Bind evaluation provenance to the actual selected listening executable.

    Full native payload hashing is done at service startup; repeat the binary
    check and listener identity around each item without rehashing 2.4GB/item.
    Stock runs keep their historical settings. No inference or model downloads.
    """
    if sys.platform != 'linux':
        return None
    selected = selection(full=False)
    if selected is None:
        return None
    from .ollama import Client
    from .owned_ollama import owns_port
    expected = binary()
    matched = False
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            actual, installed = (proc / 'exe').stat(), expected.stat()
            if (os.readlink(proc / 'exe') == str(expected)
                    and owns_port(int(proc.name), 11434)
                    and (actual.st_dev, actual.st_ino) == (installed.st_dev, installed.st_ino)):
                matched = True
                break
        except (OSError, ValueError):
            continue
    if not matched or Client('http://127.0.0.1:11434', timeout=5).version() != RELEASE['version']:
        raise ValueError('Selected backend does not own the evaluation listener')
    return dict(selected['release'])
