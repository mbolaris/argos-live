"""Read-only inventory for the desktop and the private monitor."""
import json
from pathlib import Path
import re
import shutil
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.parse import unquote
from xml.etree import ElementTree as ET


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def catalog():
    client = build_opener(ProxyHandler({}), NoRedirect())
    with client.open('http://127.0.0.1:8080/catalog/v2/entries?count=500', timeout=4) as response:
        root = ET.fromstring(response.read(4000000))
    books = {}
    for entry in root.findall('{*}entry'):
        for link in entry.findall('{*}link'):
            href = link.get('href', '')
            if href.startswith('/content/'):
                slug = unquote(href[9:].strip('/'))
                books[slug] = {
                    'title': entry.findtext('{*}title', '')[:100],
                    'language': entry.findtext('{*}language', '')[:10],
                    'articles': int(entry.findtext('{*}articleCount', '0'))}
                break
    return books


def inventory(root=Path('/mnt/argos-archive')):
    if not root.is_mount():
        return {'mounted': False}
    try:
        books = catalog()
    except (OSError, ValueError, ET.ParseError):
        books = {}
    usage = shutil.disk_usage(root)
    items = []
    for directory in ('zim', 'maps'):
        for path in sorted((root/directory).rglob('*.zim')):
            if (not re.fullmatch(r'[A-Za-z0-9_.-]{1,180}', path.stem)
                    or path.resolve() != path or not path.is_file()):
                continue
            info = books.get(path.stem, {})
            items.append(dict(slug=path.stem, size=path.stat().st_size, served=bool(info), **info))
    guides = []
    count = None
    try:
        entries = json.loads((root/'core/INDEX.json').read_text(encoding='utf8'))
        for entry in entries:
            path = entry['path']
            if (re.fullmatch(r'core/(water|food|repair|medicine|shelter|agriculture|radio|energy|chemistry)/[a-z0-9.-]+\.md', path)
                    and (root/path).is_file() and (root/path).resolve() == root/path):
                guides.append(dict(title=str(entry['title'])[:140], path=path))
        count = len(entries)
    except (OSError, KeyError, TypeError, ValueError):
        guides = []
    return dict(mounted=True, total=usage.total, used=usage.used, free=usage.free,
                books=items, guides=guides, indexed=count)
