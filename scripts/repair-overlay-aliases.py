#!/usr/bin/env python3
"""Find and repair saved files that hide unrelated files after an image change.

Overlayfs links each file copied to persistence with the image inode it came
from. A replacement image reuses those inode numbers for other files, so one
saved file can make an unrelated image file read with the wrong content. On
2026-12-22 /etc/host.conf returned the text of /etc/hostname on image 003.

Never edit the file that reads wrongly: that writes to the saved file. Give the
saved file a fresh inode instead. Reporting is the default; --apply repairs
regular files below /etc after copying them to a new backup directory.
"""
import argparse
import filecmp
import hashlib
import json
import os
from pathlib import Path
import stat


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def find(root, upper, lower, tree='etc'):
    """Return saved/hidden pairs that share an inode but not the image content."""
    root, upper, lower = Path(root), Path(upper), Path(lower)
    seen, pairs = {}, []
    for directory, _, names in os.walk(root / tree):
        for name in names:
            path = Path(directory) / name
            try:
                info = path.lstat()
            except OSError:
                continue
            if stat.S_ISREG(info.st_mode):
                seen.setdefault((info.st_dev, info.st_ino), []).append(path.relative_to(root))
    for paths in seen.values():
        saved = [path for path in paths if os.path.lexists(upper / path)]
        for hidden in paths:
            if (len(saved) == 1 and hidden not in saved and (lower / hidden).is_file()
                    and not (lower / hidden).is_symlink()
                    and not filecmp.cmp(lower / hidden, root / hidden, shallow=False)):
                pairs.append((saved[0].as_posix(), hidden.as_posix()))
    return sorted(pairs)


def replace(path, backup):
    """Swap in an identical file with a new inode, keeping owner and mode."""
    path, before = Path(path), Path(path).lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise ValueError('Only a regular file with one link can be repaired')
    data, saved = path.read_bytes(), Path(backup)
    with open(saved, 'xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(saved, 0o600)
    fresh = path.with_name(path.name + '.argos-new')
    fd = os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if hasattr(os, 'chown'):
            os.chown(fresh, before.st_uid, before.st_gid)
        os.chmod(fresh, stat.S_IMODE(before.st_mode))
        os.replace(fresh, path)
    except BaseException:
        if os.path.lexists(fresh):
            os.unlink(fresh)
        raise
    if path.read_bytes() != data or stat.S_IMODE(path.lstat().st_mode) != stat.S_IMODE(before.st_mode):
        raise ValueError('Replaced file differs from its backup')
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--upper', type=Path, required=True, help='saved layer, such as /run/live/persistence/sdf3/rw')
    parser.add_argument('--lower', type=Path, default=Path('/run/live/rootfs/filesystem.squashfs'))
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--backup', type=Path, help='new directory for copies, required with --apply')
    args = parser.parse_args()
    if not args.upper.is_dir() or not args.lower.is_dir():
        parser.error('Saved layer or image directory is missing')
    pairs, repaired = find('/', args.upper, args.lower), []
    if args.apply and pairs:
        if args.backup is None:
            parser.error('--apply requires --backup')
        args.backup.mkdir(mode=0o700)
        # One saved file at a time. Stop at the first result that is not proven.
        for saved in sorted({saved for saved, _ in pairs}):
            sha256 = replace('/' + saved, args.backup / saved.replace('/', '__'))
            os.sync()
            Path('/proc/sys/vm/drop_caches').write_text('2')
            for hidden in (hidden for name, hidden in pairs if name == saved):
                if digest('/' + hidden) != digest(args.lower / hidden):
                    raise SystemExit(f'Stopped: /{hidden} still reads wrongly. Backups are in {args.backup}')
            repaired.append({'path': '/' + saved, 'sha256': sha256})
    print(json.dumps({'schema': 'argos-overlay-aliases/1',
                      'found': [{'saved': '/' + a, 'hidden': '/' + b} for a, b in pairs],
                      'repaired': repaired}, indent=2))
    return 1 if pairs and not repaired else 0


if __name__ == '__main__':
    raise SystemExit(main())
