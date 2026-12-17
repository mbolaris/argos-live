#!/usr/bin/env python3
"""Download the approved Kiwix books in second-drive-books.tsv to the second archive drive.

Safe to stop and run again: partial files resume, finished files are skipped. A book
is renamed to .zim only after it matches the SHA-256 that Kiwix publishes.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

SOURCE = 'lb.download.kiwix.org'
CURL = ['/usr/bin/curl', '--silent', '--show-error', '--fail', '--proto', '=https', '--user-agent', 'ArgosOfflineArchive/1.0',
        '--connect-timeout', '30']
ROUNDING = 1024  # The catalog rounds sizes up to whole kilobytes.
LOCK = threading.Lock()


def read_list(path):
    rows = []
    for line in Path(path).read_text(encoding='utf-8').splitlines()[3:]:
        _, name, size, _, url = line.split('\t')
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*\.zim', name):
            raise ValueError(f'Unsafe file name: {name!r}')
        parts = urlsplit(url)
        if (parts.scheme, parts.netloc) != ('https', SOURCE) or not parts.path.endswith('/' + name):
            raise ValueError(f'Unexpected source for {name}')
        rows.append((name, int(size), url))
    # Each mirror connection is slow, so start the giants at once and fill in the
    # rest smallest first.
    return sorted(rows, key=lambda row: (row[1] < 50e9, row[1]))


def sha256(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as stream:
        while block := stream.read(8 << 20):
            digest.update(block)
    return digest.hexdigest()


def published_hash(name, url):
    """Taken from Kiwix itself: redirects to mirrors are not followed."""
    text = subprocess.run([*CURL, '--max-time', '60', '--retry', '4', url + '.sha256'], capture_output=True, text=True, check=True).stdout
    match = re.fullmatch(r'([0-9a-f]{64})\s+\*?(\S+)\s*', text)
    if not match or match[2] != name:
        raise ValueError('Kiwix did not return a checksum for this file')
    return match[1]


def source(url, mirror, attempt):
    """Use the chosen mirror, and on every second attempt whichever one Kiwix picks.

    Kiwix may pick a slow one, so that attempt ends after ten minutes. The file resumes.
    """
    if not mirror:
        return [url]
    return [mirror.rstrip('/') + urlsplit(url).path.removeprefix('/zim')] if attempt % 2 else ['--max-time', '600', url]


class Fetcher:
    def __init__(self, target, rows, reserve, mirror=None):
        self.mirror = mirror
        self.folder, self.rows, self.reserve = Path(target) / 'zim', rows, reserve
        self.sums, self.status = Path(target) / 'SHA256SUMS', Path(target) / 'download-status.json'
        self.known = dict(reversed(line.split('  ', 1)) for line in self.sums.read_text().splitlines()) if self.sums.exists() else {}
        self.failed = {}

    def save(self, path, text):
        temporary = path.with_name(path.name + '.new')
        temporary.write_text(text)
        os.replace(temporary, path)

    def report(self):
        with LOCK:
            done = [(n, s) for n, s, _ in self.rows if f'zim/{n}' in self.known]
            self.save(self.status, json.dumps({
                'updated': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'books_done': len(done), 'books': len(self.rows),
                'bytes_done': sum(s for _, s in done), 'bytes': sum(s for _, s, _ in self.rows), 'failed': self.failed}, indent=1))

    def book(self, row):
        name, size, url = row
        final, part = self.folder / name, self.folder / (name + '.part')
        if f'zim/{name}' in self.known and final.is_file() and abs(final.stat().st_size - size) <= ROUNDING:
            return
        attempt = failures = 0
        while failures < 8:
            attempt += 1
            before = part.stat().st_size if part.exists() else 0
            try:
                expected = published_hash(name, url)
                if final.is_file():
                    os.replace(final, part)  # Not in our checksum list, so check it like any other.
                have = part.stat().st_size if part.exists() else 0
                whole = have > 0 and abs(have - size) <= ROUNDING
                if not (whole and sha256(part) == expected):
                    if whole or have > size:
                        part.unlink()
                        have = 0
                    if shutil.disk_usage(self.folder).free - (size - have) < self.reserve:
                        raise OSError('Not enough free space')
                    subprocess.run([*CURL, '--location', '--max-redirs', '5', '--continue-at', '-', '--speed-limit', '20000',
                                    '--speed-time', '90', '--output', str(part), *source(url, self.mirror, attempt)], check=True)
                    if sha256(part) != expected:
                        part.unlink()
                        raise ValueError('checksum did not match; starting this file again')
                os.replace(part, final)
                with LOCK:
                    self.known[f'zim/{name}'] = expected
                    self.save(self.sums, ''.join(f'{h}  {n}\n' for n, h in sorted(self.known.items())))
                    self.failed.pop(name, None)
                print(f'done {name}', flush=True)
                return self.report()
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                print(f'attempt {attempt} {name}: {exc}', file=sys.stderr, flush=True)
                self.failed[name] = str(exc)[-200:]
                self.report()
                # A connection that stalls after making progress just resumes.
                if part.exists() and part.stat().st_size > before:
                    time.sleep(15)
                else:
                    failures += 1
                    time.sleep(min(600, 15 * 2 ** failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--list', default=Path(__file__).with_name('second-drive-books.tsv'))
    parser.add_argument('--target', default='/mnt/argos-archive2')
    parser.add_argument('--reserve-gb', type=float, default=40, help='space to leave free')
    parser.add_argument('--streams', type=int, default=6)
    parser.add_argument('--mirror', help='https folder of a Kiwix mirror that matches /zim, used before the default one')
    options = parser.parse_args()
    if options.mirror and not options.mirror.startswith('https://'):
        parser.error('--mirror must be an https address')
    if not os.path.ismount(options.target):
        sys.exit(f'{options.target} is not mounted')
    fetcher = Fetcher(options.target, read_list(options.list), int(options.reserve_gb * 1e9), options.mirror)
    fetcher.folder.mkdir(exist_ok=True)
    fetcher.report()
    with ThreadPoolExecutor(options.streams) as pool:
        list(pool.map(fetcher.book, fetcher.rows))
    fetcher.report()
    missing = [n for n, _, _ in fetcher.rows if f'zim/{n}' not in fetcher.known]
    print(f'{len(fetcher.rows) - len(missing)} of {len(fetcher.rows)} books ready', flush=True)
    sys.exit(1 if missing else 0)


if __name__ == '__main__':
    main()
