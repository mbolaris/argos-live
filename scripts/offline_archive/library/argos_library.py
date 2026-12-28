#!/usr/bin/env python3
"""Argos Library: a local, human-friendly front end to the offline archive.

Standard library only, so it runs from the archive drive on any Linux machine with
Python 3.9 or newer. Two loopback servers keep book pages away from the app:

* the app origin serves the interface, search and saved items;
* the pages origin relays Kiwix books, which may contain their own scripts.

Nothing here contacts the internet or writes to the archive. The Models page, which
shows and tries the language models on the drives, is in model_archive.py.

The "Your area" shelf shows the owner's own Markdown guides. They are read from a folder in
the owner's home, never from the archive drive or this project.
"""
import argparse
import datetime
import html
import importlib.util
import json
import os
import random
import re
import shutil
import signal
import sys
import tempfile
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

VERSION = '1.3.0'
HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
from model_archive import ModelArchive, ModelError  # noqa: E402  (beside this file, wherever it is installed)

STATIC = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/models': ('models.html', 'text/html; charset=utf-8'),
    '/models.js': ('models.js', 'text/javascript; charset=utf-8'),
    '/portrait.js': ('portrait.js', 'text/javascript; charset=utf-8'),
    '/models.css': ('models.css', 'text/css; charset=utf-8'),
    '/icon.svg': ('icon.svg', 'image/svg+xml'),
    '/icon.png': ('icon.png', 'image/png'),
    '/app.webmanifest': ('app.webmanifest', 'application/manifest+json'),
}
PAGE_STATIC = {
    '/__library/reader.js': ('reader.js', 'text/javascript; charset=utf-8'),
    '/__library/reader.css': ('reader.css', 'text/css; charset=utf-8'),
}
# The interface files name their own addresses as __BASE__/app.js and so on. The server fills in
# the path the visitor's browser sees: nothing on loopback, /library behind the phone relay.
BASE_MARK = b'__BASE__'
# Behind the relay Argos itself answers at / on the same address, so the header links back to it.
ARGOS_MARK = b'<!--argos-->'
ARGOS_LINK = b'<a class="argos" href="/" title="Back to Argos">Argos</a>'
MAX_STATE = 2_000_000
MAX_SAVED = 2000
MAX_TRAIL = 400
MAX_TICKS = 1000
MAX_POST = 20_000
MAX_CHAT_POST = 400_000
HTML_SCAN = 600_000
# The owner's own guides: Markdown files and the pictures they show, all in one folder.
LOCAL_FOLDER = 'Documents/Local survival guides'
LOCAL_PICTURES = {'.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.webp': 'image/webp'}
MAX_LOCAL_GUIDES = 200
MAX_LOCAL_PICTURE = 20_000_000

# A book joins the first shelf whose pattern matches its name.
SHELVES = [
    ('local', 'Your area', 'Guides written for where you live, kept in your own Documents folder.', None),
    ('guides', 'Field guides', 'Checked guides and the source documents behind them.', None),
    ('kitchen', 'Kitchen', 'Recipes, cooking reference and historical cookbooks.',
     r'^cooking\.stackexchange|^zimgit-food|preppingfood'),
    ('health', 'Health', 'Medical encyclopedias, textbooks and first aid.',
     r'^wikipedia_en_medicine|^mdwiki|^medlineplus|^gutenberg_en_lcc-r$|^nhs\.|military-medicine|^medcoe'
     r'|^zimgit-medicine|libretexts\.org_en_med|cdc\.gov'),
    ('repair', 'Repair & build', 'Fix the house, the car and everything with a battery.',
     r'^ifixit|^(diy|mechanics|electronics|woodworking|bicycles|3dprinting|engineering|arduino|raspberrypi'
     r'|robotics|ham)\.stackexchange|^gutenberg_en_lcc-t$|^zimgit-knots'),
    ('howto', 'How to do anything', 'Step-by-step instructions and preparedness.',
     r'^wikihow|^lrnselfreliance|^ready\.gov|^beready|^zimgit-|^urban-prepper|^canadian-prepper|^s2underground'
     r'|^(lifehacks|crafts|parenting|pets|money|law)\.stackexchange'),
    ('land', 'Garden, land & energy', 'Growing food, small farms, water and power.',
     r'^(gardening|sustainability|outdoors)\.stackexchange|^gutenberg_en_lcc-s$|^appropedia|^energypedia'),
    ('science', 'Science & math', 'Courses, textbooks, simulations and expert answers.',
     r'^(physics|chemistry|math|biology|astronomy|earthscience|space|stats|psychology|puzzling|aviation)'
     r'\.stackexchange|^wikiversity|^phet|^apod|^libretexts|^gutenberg_en_lcc-q$|^wikispecies|^ncase'),
    ('watch', 'Watch & learn', 'Video lessons and talks.', r'^khanacademy|^crashcourse|^ted_'),
    ('computing', 'Computing', 'Programming answers and reference manuals.',
     r'^stackoverflow|^superuser|^serverfault|^askubuntu|^devdocs|^docs\.python|^cheatography'
     r'|^(unix|security|cs|softwareengineering|networkengineering|reverseengineering|tex|gis|blender)\.'),
    ('places', 'Places & maps', 'Travel guides and street maps.', r'^wikivoyage|^maps_|^travel\.|^openstreetmap'),
    ('words', 'Words & languages', 'Dictionaries, and encyclopedias in other languages.',
     r'^wiktionary|^wikipedia_(?!en_)|^english\.|^literature\.|^wikiquote'),
    ('books', 'Books & texts', 'Whole books: classics, textbooks and old technical manuals.',
     r'^wikibooks|^wikisource|^gutenberg|^open-textbook|^milneopen|^folgerpedia|^survivorlibrary|^armypubs'
     r'|^onemorelibrary|^xkcd|^explainxkcd|^history\.|^philosophy\.|^scifi\.|^music\.|^boardgames\.|^chess\.|^internet-encyclopedia'),
    ('encyclopedia', 'Encyclopedia', 'English Wikipedia, with pictures.', r'^wikipedia_en_'),
    ('more', 'More', 'Everything else on the drives.', r''),
]
SUGGEST_FROM = [r'^wikipedia_en_all', r'^wikihow', r'^ifixit', r'^wikipedia_en_medicine', r'^wikivoyage',
                r'^appropedia', r'^wikibooks']
# One pick a day from each of these, in this order.
DAILY = [
    ('Read about', r'^wikipedia_en_all'), ('Learn to', r'^wikihow'), ('Take apart', r'^ifixit'),
    ('Visit', r'^wikivoyage'), ('Someone asked', r'^(physics|chemistry|electronics|diy|gardening|space|astronomy)\.'),
    ('Build', r'^appropedia'),
]
# Account, tag and housekeeping pages, never worth opening from a list.
DULL_PATH = re.compile(
    r'^(?:users?/|tags?(?:/|$)|questions/tagged|(?:Category|Special|User|Template|Help|Portal|File|Talk)[:_]'
    r'|(?:Main-?_?Page|index|home)(?:\.html)?$)', re.I)
# Fine to find by searching, but a poor random pick.
THIN_PATH = re.compile(r'^(?:search/|Info/|Wiki/|Device/|Item/|Store/|Answers/)', re.I)
DULL_TITLE = re.compile(r'disambiguation|^list of|^user |^index of|\(number\)|^\d+$', re.I)
SITE_SUFFIX = re.compile(
    r'\s+(?:[-–|]\s+(?:wikihow.*|ifixit.*|.*stack exchange.*|.*stack overflow.*|appropedia.*|wikipedia.*)'
    r'|\(with pictures\).*)$', re.I)
OFFLINE_SITES = [
    # (host pattern, book pattern built from the match, path prefixes to remove)
    (r'(?:www\.)?([a-z-]{2,12})(?:\.m)?\.(wikipedia|wiktionary|wikibooks|wikivoyage|wikiversity|wikisource|wikiquote)\.org',
     lambda m: rf'^{m[2]}_{re.escape(m[1])}_all', ('/wiki/',)),
    (r'(?:www\.)?wikihow\.com', lambda m: r'^wikihow_en', ('/',)),
    (r'(?:www\.)?ifixit\.com', lambda m: r'^ifixit_en', ('/',)),
    (r'(?:www\.)?appropedia\.org', lambda m: r'^appropedia_en', ('/wiki/', '/')),
    (r'(?:www\.)?energypedia\.info', lambda m: r'^energypedia_en', ('/wiki/', '/')),
    (r'([a-z0-9]+)\.stackexchange\.com', lambda m: rf'^{re.escape(m[1])}\.stackexchange', ('/',)),
    (r'(stackoverflow|superuser|serverfault|askubuntu)\.com', lambda m: rf'^{m[1]}\.com', ('/',)),
]
# Well-connected articles, so a link race always has a route.
RACE_TITLES = """Apollo_11 Bread Bicycle Beekeeping Submarine Volcano Radio Coffee Lighthouse Antarctica Penicillin
Telescope Earthquake Chess Honey Steam_engine Great_Wall_of_China Solar_System Octopus Guitar Vaccine Printing_press
Hurricane Bridge Silk_Road Compass Whale Microscope Tea Roman_Empire Battery_(electricity) Jazz Mount_Everest Salt
Transistor Dinosaur Map Photography Gold Potato Clock Moon Library Glass Railway Mathematics Dog Pacific_Ocean
Leonardo_da_Vinci Marie_Curie Nikola_Tesla Charles_Darwin Aristotle Tokyo Cairo Iceland Brazil Egypt Sahara Pizza
Cheese Football Olympic_Games Internet Television Concrete Aluminium Influenza Heart Brain DNA Photosynthesis
Evolution Democracy Pirate Samurai Vikings""".split()


class Unavailable(Exception):
    """The archive part needed for this request is not running or not mounted."""


class NotFound(Exception):
    """No such page, book or file."""


def clean(value, limit=300):
    return ' '.join(str(value or '').split())[:limit]


def fold(text):
    plain = unicodedata.normalize('NFKD', str(text)).encode('ascii', 'ignore').decode()
    return re.findall(r'[a-z0-9]+', plain.lower())


def stem(word):
    """Enough for an ingredient list: beans/bean, tomatoes/tomato, berries/berry."""
    if len(word) > 4 and word.endswith('ies'):
        return word[:-3] + 'y'
    if len(word) > 4 and word.endswith(('oes', 'ches', 'shes', 'sses')):
        return word[:-2]
    if len(word) > 3 and word.endswith('s') and not word.endswith('ss'):
        return word[:-1]
    return word


def page_title(title, path):
    """Book titles carry site names, and some old books have none at all."""
    title = html.unescape(clean(title))
    title = SITE_SUFFIX.sub('', title).strip()
    if not re.search(r'\w', title):
        leaf = PurePosixPath(path).name
        title = re.sub(r'\.\d+$', '', leaf).replace('_', ' ').replace('-', ' ')
    return title or path


def read_local(name, text):
    """One of the owner's guides. It may open with a short block of `name: value` lines."""
    lines, facts = text.replace('\r\n', '\n').lstrip('\ufeff').split('\n'), {}
    if lines[0].strip() == '---' and '---' in [line.strip() for line in lines[1:20]]:
        end = next(i for i, line in enumerate(lines[1:20], 1) if line.strip() == '---')
        facts = {key.strip().lower(): clean(value, 400) for key, mark, value in
                 (line.partition(':') for line in lines[1:end]) if mark}
        lines = lines[end + 1:]
    sections = [['', []]]
    for line in lines:
        head = re.match(r'#{1,6}\s+(.*?)\s*#*$', line)
        if head:
            sections.append([plain(head[1]), []])
        elif not re.fullmatch(r'[\s|:-]*', line):  # Blank lines, rules and the line under a table's headings
            line = re.sub(r'^\s*(?:[-*+>]|\d+[.)])\s+', '', line)
            row = line.strip()
            if row.startswith('|') and row.endswith('|'):
                line = re.sub(r'\s*[|]\s*', ' · ', row.strip('| ')) + ';'
            sections[-1][1].append(line)
    sections = [(head, plain(' '.join(own))) for head, own in sections]
    heading = next((head for head, _ in sections if head), '')
    title = facts.get('title') or heading or PurePosixPath(name).stem.replace('-', ' ').replace('_', ' ')
    opening = next((own for _, own in sections if len(own) > 60), '')
    shown = re.search(r'!\[[^\]]*\]\(([^/\\:)\s]+)\)', '\n'.join(lines))
    return {'path': f'local/{name}', 'title': clean(title), 'short': clean(facts.get('short') or title, 60),
            'summary': facts.get('summary') or opening[:300], 'source': facts.get('source', ''),
            'license': facts.get('license', ''), 'kind': 'local', 'topic': 'local', 'pdf': '',
            'picture': unquote(shown[1]) if shown and PurePosixPath(shown[1]).suffix.lower() in LOCAL_PICTURES else '',
            'title_words': set(fold(title + ' ' + facts.get('short', ''))), 'sections': sections,
            'stems': {stem(word) for head, own in sections for word in fold(head + ' ' + own)},
            'content': '\n'.join(lines).strip('\n')}


def plain(text):
    """Markdown without its marks, for lists and search."""
    text = re.sub(r'!\[[^\]]*\]\([^)]*\)|\s*\[\d+\](?!\()', '', text)
    text = re.sub(r'\[([^\]]*)\]\([^)]*\)', r'\1', text)
    return clean(re.sub(r'\*\*|`|(?<!\w)[*_](?=\w)|(?<=[\w.!?])[*_](?!\w)', '', text), 200_000)


def excerpt(text, wanted, size=300):
    """The part of a section where the searched words sit closest together."""
    words = [(m.start(), stem(''.join(fold(m[0])))) for m in re.finditer(r'\w+', text)]
    hits = [(at, word) for at, word in words if word in wanted]
    if not hits:
        return text[:size]
    best = max(hits, key=lambda hit: (len({w for at, w in hits if hit[0] <= at < hit[0] + size - 40}), -hit[0]))
    begin = max(0, best[0] - 40)
    begin = text.rfind(' ', 0, begin) + 1 if begin else 0
    return ('… ' if begin else '') + text[begin:begin + size].strip()


class Card(HTMLParser):
    """Take a page's title, opening text and first real picture."""
    SKIP = {'script', 'style', 'table', 'nav', 'header', 'footer', 'sup', 'noscript', 'svg', 'button', 'form', 'aside'}
    VOID = {'img', 'br', 'hr', 'meta', 'link', 'input', 'source', 'wbr', 'col', 'area', 'base', 'embed', 'track'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title = ''
        self.heading = ''
        self.description = ''
        self.image = ''
        self.paragraphs = []
        self.text_size = 0
        self._skip = []
        self._target = None
        self._buffer = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta' and (attrs.get('name') or attrs.get('property') or '').lower() in ('description', 'og:description'):
            self.description = self.description or clean(attrs.get('content'), 400)
        if tag == 'img':
            self._picture(attrs)
        if tag in self.VOID:
            return
        if tag in self.SKIP:
            self._skip.append(tag)
            return
        if not self._skip and tag in ('p', 'title', 'h1'):
            self._finish()
            self._target = tag

    def handle_endtag(self, tag):
        if self._skip and tag == self._skip[-1]:
            self._skip.pop()
        elif tag == self._target:
            self._finish()

    def handle_data(self, data):
        if self._skip:
            return
        if self._target:
            self._buffer.append(data)
        self.text_size += len(data.strip())

    def _finish(self):
        text = clean(''.join(self._buffer), 700)
        if self._target == 'title':
            self.title = self.title or text
        elif self._target == 'h1':
            self.heading = self.heading or text
        elif self._target == 'p' and len(text) > 60 and len(self.paragraphs) < 3:
            self.paragraphs.append(text)
        self._target, self._buffer = None, []

    def _picture(self, attrs):
        if self.image:
            return
        source = attrs.get('src') or ''
        size = 0
        for key in ('width', 'data-width'):
            digits = re.match(r'\d+', attrs.get(key) or '')
            if digits:
                size = int(digits[0])
                break
        lowered = (source + ' ' + (attrs.get('alt') or '') + ' ' + (attrs.get('class') or '')).lower()
        if not source or source.startswith('data:') or 0 < size < 120:
            return
        if any(word in lowered for word in ('icon', 'logo', 'avatar', 'banner-wrap', 'button', 'ambox', 'question_book')):
            return
        self.image = source


def read_card(text, book, path):
    parser = Card()
    parser.feed(text[:HTML_SCAN])
    parser._finish()
    title = page_title(parser.title or parser.heading, path)
    lead = parser.paragraphs[0] if parser.paragraphs else parser.description
    image = ''
    if parser.image:
        base = f'/content/{quote(book)}/{quote(path, safe="/:")}'
        joined = urlsplit(urljoin(base, parser.image))
        if not joined.netloc and joined.path.startswith(f'/content/{quote(book)}/'):
            image = joined.path
    return {'book': book, 'path': path, 'title': title, 'text': lead[:360], 'image': image, 'size': parser.text_size}


class Library:
    def __init__(self, roots, state_dir, kiwix=('127.0.0.1', 8080), local=None):
        self.roots = [Path(root) for root in roots]
        self.local = Path(local) if local else None
        self._local = {}
        self.root = self.roots[0]
        self.kiwix = kiwix
        self.state_dir = Path(state_dir)
        self.lock = threading.Lock()
        self._books = (0, [])
        self._seen = None
        self._index = (None, [], [])
        self._agent = None
        self.pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix='library')

    # -- archive parts -------------------------------------------------------

    def agent(self):
        """The agent's own search code, so people and Argos search the same way."""
        if self._agent is None:
            source = HERE.parent / 'offline-kiwix-mcp.py'
            if not source.is_file():
                raise Unavailable('The archive search tool is missing.')
            sys.dont_write_bytecode = True
            sys.path.insert(0, str(source.parent))
            spec = importlib.util.spec_from_file_location('argos_offline_search', source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.ROOT = self.root
            module.BASE = f'http://{self.kiwix[0]}:{self.kiwix[1]}'
            self._agent = module
        return self._agent

    def fetch(self, target, limit=HTML_SCAN, redirects=4):
        """Read one local Kiwix page. Redirects never leave Kiwix."""
        for _ in range(redirects):
            connection = HTTPConnection(*self.kiwix, timeout=20)
            try:
                connection.request('GET', target)
                response = connection.getresponse()
                if response.status in (301, 302, 303, 307, 308):
                    target = response.getheader('Location') or ''
                    if not target.startswith('/') or target.startswith('//'):
                        raise NotFound('That link leaves the library.')
                    continue
                if response.status == 404:
                    raise NotFound('That page is not in the library.')
                if response.status != 200:
                    raise Unavailable(f'The book server answered {response.status}.')
                return target, response.getheader('Content-Type') or '', response.read(limit)
            except (OSError, HTTPException) as exc:
                raise Unavailable('The book server is not running.') from exc
            finally:
                connection.close()
        raise NotFound('Too many redirects.')

    @staticmethod
    def unplugged(root):
        """True when a book drive was never mounted, or was pulled out while its files are still remembered."""
        try:
            if not any(True for _ in (root / 'zim').iterdir()):
                return True
            device = os.stat(root).st_dev
        except OSError:
            return True
        blocks = Path('/sys/dev/block')
        if not hasattr(os, 'major') or not os.major(device) or not blocks.is_dir():
            return False
        return not (blocks / f'{os.major(device)}:{os.minor(device)}').exists()

    def away(self):
        """Books last seen on a further drive that is not connected now: {drive: [slug, ...]}.

        Only a drive this library has already used can go missing, so one archive drive is not a fault.
        """
        return {root.name: self.seen()[root.name] for root in self.roots[1:]
                if self.seen().get(root.name) and self.unplugged(root)}

    def seen(self):
        if self._seen is None:
            with self.lock:
                value = self._load(self.state_dir / 'drives.json')
            self._seen = {k: [str(s) for s in v] for k, v in value.items() if isinstance(v, list)}
        return self._seen

    def remember(self, books):
        now = dict(self.seen())
        for root in self.roots[1:]:
            own = sorted(b['slug'] for b in books if b['archive_file'].startswith(str(root) + os.sep))
            if own and not self.unplugged(root):
                now[root.name] = own
        if now != self.seen():
            self._seen = now
            try:
                with self.lock:
                    self._store(self.state_dir / 'drives.json', now)
            except (OSError, ValueError):
                pass  # The warning is a help, never a reason to refuse a search.

    def drive_problems(self, books):
        away, problems = self.away(), []
        for place, root in enumerate(self.roots[1:], 2):
            name = 'second' if place == 2 else f'number {place}'
            count = len(self.seen().get(root.name, []))
            those = 'its book' if count == 1 else f'its {count} books'
            if root.name in away:
                problems.append(f'The {name} archive drive is not connected, so {those} cannot be opened or searched. '
                                'Reconnect it, then open Argos Library from the desktop.')
            elif count and not any(b['slug'] in set(self.seen()[root.name]) for b in books):
                problems.append(f'The {name} archive drive is connected, but {those} {"is" if count == 1 else "are"} not loaded yet. '
                                'Open Argos Library from the desktop to load the drive.')
        return problems

    def books(self):
        stamp, books = self._books
        if books and time.monotonic() - stamp < 15:
            return books
        try:
            catalog = self.agent().book_catalog()
        except Unavailable:
            raise
        except Exception as exc:  # urllib, XML and socket failures all mean the same thing here
            raise Unavailable('The book server is not running.') from exc
        books = []
        for entry in catalog:
            name = entry['name']
            shelf = next(key for key, _, _, pattern in SHELVES if pattern is not None and re.search(pattern, name))
            books.append({**entry, 'shelf': shelf})
        self.remember(books)
        lost = {slug for slugs in self.away().values() for slug in slugs}
        books = [b for b in books if b['slug'] not in lost]
        books.sort(key=lambda b: ('eng' not in b['language'].split(','), -b['article_count']))
        self._books = (time.monotonic(), books)
        return books

    def book(self, pattern):
        return next((b for b in self.books() if re.search(pattern, b['name'])), None)

    def index(self):
        """Curated guides and kitchen entries from the core index."""
        path = self.root / 'core/INDEX.json'
        try:
            stamp = path.stat().st_mtime_ns
        except OSError as exc:
            raise Unavailable('The archive drive is not mounted.') from exc
        if self._index[0] == stamp:
            return self._index[1], self._index[2]
        try:
            rows = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise Unavailable('The guide index cannot be read.') from exc
        rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get('path'), str)
                and r['path'].startswith('core/') and '..' not in r['path'].split('/')]
        pdfs = {self._key(r['path']): r['path'] for r in rows if r['path'].endswith('.pdf')}
        guides, kitchen = [], []
        for row in rows:
            if not row['path'].endswith('.md') or row['path'] == 'core/README.md':
                continue
            tags = [str(t) for t in row.get('tags') or []]
            title = clean(row.get('title')) or PurePosixPath(row['path']).stem
            entry = {
                'path': row['path'], 'title': title, 'summary': clean(row.get('summary'), 400),
                'source': clean(row.get('source'), 400), 'license': clean(row.get('license'), 200),
                'words': set(fold(title + ' ' + ' '.join(tags))), 'title_words': set(fold(title)),
            }
            entry['stems'] = {stem(w) for w in entry['words']}
            if row['path'].startswith('core/food/kitchen/'):
                entry['kind'] = next((k for k in ('historical', 'reference', 'recipe') if k in tags), 'recipe')
                kitchen.append(entry)
            else:
                entry['kind'] = 'document' if row['path'].startswith('core/source/') else 'guide'
                entry['topic'] = 'documents' if entry['kind'] == 'document' else row['path'].split('/')[1]
                entry['pdf'] = pdfs.get(self._key(row['path']), '')
                guides.append(entry)
        self._index = (stamp, guides, kitchen)
        return guides, kitchen

    @staticmethod
    def _key(path):
        return re.sub(r'[^a-z0-9]', '', re.sub(r'^who-(?:icrc-)?', '', PurePosixPath(path).stem.lower()))

    @staticmethod
    def public(entry):
        return {k: v for k, v in entry.items() if k not in ('words', 'title_words', 'stems', 'sections', 'content')}

    # -- the owner's own guides ----------------------------------------------

    def local_file(self, name, suffixes):
        """A plain file directly inside the owner's folder, or nothing."""
        if self.local is None or not name or name != PurePosixPath(name).name or '\\' in name or name.startswith('.'):
            return None
        path = self.local / name
        if path.suffix.lower() not in suffixes or path.is_symlink() or not path.is_file():
            return None
        return path

    def local_guides(self):
        """Read the folder each time, so a new or changed guide shows at once."""
        try:
            names = sorted(p.name for p in self.local.iterdir()) if self.local else []
        except OSError:
            names = []
        fresh, guides = {}, []
        for name in names:
            path = self.local_file(name, ('.md',))
            if path is None or name.lower() == 'readme.md' or len(guides) >= MAX_LOCAL_GUIDES:
                continue
            try:
                facts = path.stat()
                stamp = facts.st_mtime_ns, facts.st_size
                known = self._local.get(name)
                if not known or known[0] != stamp:
                    with path.open('rb') as stream:
                        known = stamp, read_local(name, stream.read(MAX_STATE).decode('utf-8', 'replace'))
            except OSError:
                continue
            fresh[name] = known
            guides.append({**known[1], 'changed': datetime.date.fromtimestamp(facts.st_mtime).isoformat()})
        self._local = fresh
        return guides

    def match_local(self, query, limit):
        """Search every word of the owner's guides, and point at the section that answers best."""
        content = {stem(w) for w in fold(self.keywords(query))} or {stem(w) for w in fold(query) if len(w) > 1}
        ranked = []
        for entry in self.local_guides():
            hits = content & entry['stems']
            if not hits or len(hits) < (len(content) + 1) // 2:
                continue

            def worth(section):
                # The title covers the whole guide, so it says nothing about its first section.
                head = set() if section[0] == entry['title'] else {stem(w) for w in fold(section[0])}
                own = [stem(w) for w in fold(section[1])]
                return len(content & head.union(own)), len(content & head), sum(w in content for w in own)

            head, own = max((s for s in entry['sections'] if not re.match(r'(?:sources?|references?)\b', s[0], re.I)),
                            key=worth, default=('', ''))
            in_title = len(content & {stem(w) for w in entry['title_words']})
            ranked.append((-len(hits), -in_title, entry['path'],
                           {**self.public(entry), 'summary': excerpt(own, content) or entry['summary'],
                            'at': '' if head == entry['title'] else head}))
        ranked.sort(key=lambda item: item[:3])
        return [item[3] for item in ranked[:limit]]

    def picture(self, name):
        path = self.local_file(name, LOCAL_PICTURES)
        if path is None or path.stat().st_size > MAX_LOCAL_PICTURE:
            raise NotFound('No such picture.')
        return path.read_bytes(), LOCAL_PICTURES[path.suffix.lower()]

    # -- answers for the interface -------------------------------------------

    def overview(self):
        problems = []
        try:
            books = self.books()
        except Unavailable as exc:
            books, _ = [], problems.append(str(exc))
        else:
            problems += self.drive_problems(books)
        try:
            guides, kitchen = self.index()
        except Unavailable as exc:
            guides, kitchen = [], []
            problems.append(str(exc))
        local = self.local_guides()
        shelves = []
        for key, name, note, _ in SHELVES:
            own = [b for b in books if b['shelf'] == key]
            count = sum(b['article_count'] for b in own)
            if key == 'local':
                count = len(local)
            elif key == 'guides':
                count = len(guides)
            elif key == 'kitchen':
                count += len(kitchen)
            if count:
                shelves.append({'id': key, 'name': name, 'note': note, 'pages': count, 'books': [
                    {k: b[k] for k in ('slug', 'name', 'title', 'language')} | {'pages': b['article_count']} for b in own]})
            if count and key == 'local':
                shelves[-1]['guides'] = [{k: g[k] for k in ('path', 'title', 'short', 'summary')} for g in local]
            elif count and key == 'guides':
                shelves[-1]['topics'] = sorted({g['topic'] for g in guides} - {'documents'})
        drives = []
        for root in self.roots:
            if root.is_mount():
                usage = shutil.disk_usage(root)
                drives.append({'name': root.name, 'total': usage.total, 'free': usage.free,
                               'books': sum(1 for b in books if b['archive_file'].startswith(str(root) + '/'))})
        return {'version': VERSION, 'shelves': shelves, 'pages': sum(s['pages'] for s in shelves),
                'books': len(books), 'drives': drives, 'problems': problems,
                'away': sorted(slug for slugs in self.away().values() for slug in slugs)}

    def match_entries(self, entries, query, limit):
        words = [w for w in fold(query) if len(w) > 1]
        content = {stem(w) for w in fold(self.keywords(query))} or {stem(w) for w in words}
        ranked = []
        for entry in entries:
            hits = content & entry['stems']
            if not hits or len(hits) < (len(content) + 1) // 2:
                continue
            in_title = len(content & {stem(w) for w in entry['title_words']})
            ranked.append((-len(hits), -in_title, entry['kind'] != 'guide', len(entry['title']), entry['title'], entry))
        ranked.sort(key=lambda item: item[:5])
        return [self.public(item[5]) for item in ranked[:limit]]

    def keywords(self, query):
        try:
            return self.agent().keyword_query(query)
        except Unavailable:
            return query

    def find(self, query, books, limit):
        """Search some books the way the agent does, including its dead-end fallback."""
        agent = self.agent()
        books = [b for b in books if b['full_text_index']]
        if not books:
            return [], []
        try:
            rows = agent.run_query(query, books)
            keywords = agent.keyword_query(query)
            ignored = []
            if len(rows) < 3 and keywords and keywords.lower() != query.lower().rstrip('?'):
                rows += agent.run_query(keywords, books)
            terms = keywords.split()[:agent.MAX_RANKED_TERMS]
            if len(rows) < 3 and len(terms) > 2:
                counts = {term: agent.match_count(term, books) for term in terms}
                rarest = sorted((t for t in terms if counts[t]), key=counts.get)
                for size in (3, 2):
                    kept = [t for t in terms if t in rarest[:size]]
                    if len(kept) < size or len(kept) == len(terms):
                        continue
                    more = agent.run_query(' '.join(kept), books)
                    if more:
                        ignored = [t for t in terms if t not in kept]
                        rows += more
                        break
        except HTTPError as exc:
            raise Unavailable('Some books could not be searched for this.') from exc
        except (OSError, ValueError, RuntimeError) as exc:
            raise Unavailable('The book server is not running.') from exc
        results, seen = [], set()
        for row in rows:
            key = row['book_slug'], row['article_path']
            if key in seen or DULL_PATH.match(row['article_path']):
                continue
            seen.add(key)
            results.append({'book': row['book_slug'], 'path': row['article_path'],
                            'title': page_title(row['article_title'], row['article_path']),
                            'text': row['snippet'].strip('. ')[:320]})
        return results[:limit], ignored

    def search(self, query, shelf=None, book=None, limit=6):
        query = clean(query, 200)
        if len(query) < 2:
            raise ValueError('Type at least two letters.')
        limit = max(1, min(int(limit), 50))
        payload = {'query': query, 'shelf': shelf, 'book': book, 'guides': [], 'results': [], 'ignored': []}
        if book:
            chosen = [b for b in self.books() if b['slug'] == book]
            if not chosen:
                self.known(book)
        else:
            if shelf not in {key for key, *_ in SHELVES}:
                raise ValueError('Unknown shelf.')
            if shelf == 'local':  # Works without the book server, and even without the archive drive.
                return payload | {'guides': self.match_local(query, limit)}
            if shelf in ('guides', 'kitchen'):
                guides, kitchen = self.index()
                payload['guides'] = self.match_entries(guides if shelf == 'guides' else kitchen, query, limit)
            # Kiwix can only search one language at a time.
            chosen = [b for b in self.books() if b['shelf'] == shelf and 'eng' in b['language'].split(',')]
        whole = [b for b in chosen if b['full_text_index'] and ',' not in b['language']]
        # Maps and simulations have no word index, and Kiwix refuses to search a
        # book in several languages. Their page titles can still be matched.
        titles = list({row['title'].casefold(): row for b in reversed(chosen) if b not in whole
                       for row in reversed(self.title_matches(b, query, limit))}.values())[::-1]
        payload['results'], payload['ignored'] = self.find(query, whole, limit)
        if titles:
            keep = max(limit - len(titles), limit - limit // 3)
            payload['results'] = payload['results'][:keep]
            payload['results'] += [{k: row[k] for k in ('book', 'path', 'title')} | {'text': ''}
                                   for row in titles[:limit - len(payload['results'])]]
        return payload

    def title_matches(self, book, query, count=5):
        target = f'/suggest?content={quote(book["slug"])}&term={quote(query)}&count={count}'
        try:
            rows = json.loads(self.fetch(target)[2])
        except (Unavailable, NotFound, ValueError):
            return []
        return [{'book': book['slug'], 'shelf': book['shelf'], 'source': book['title'], 'path': r['path'],
                 'title': page_title(r.get('value'), r['path'])}
                for r in rows if r.get('kind') == 'path' and r.get('path') and not DULL_PATH.match(r['path'])]

    def suggest(self, query):
        query = clean(query, 120)
        if len(query) < 2:
            return []
        books = [b for b in (self.book(p) for p in SUGGEST_FROM) if b]
        groups = list(self.pool.map(lambda book: self.title_matches(book, query), books))
        wanted = query.casefold()
        # The encyclopedia leads each round, since it is what most people expect first.
        rows = [(not row['title'].casefold() == wanted, not row['title'].casefold().startswith(wanted),
                 place + (2 if order else 0), len(row['title']), order, row)
                for order, group in enumerate(groups) for place, row in enumerate(group)]
        rows.sort(key=lambda item: item[:5])
        chosen, titles = [], set()
        for *_, row in rows:
            key = row['title'].casefold(), row['shelf']
            if key not in titles:
                titles.add(key)
                chosen.append(row)
        try:
            guides = self.match_entries([g for g in self.index()[0] if g['kind'] == 'guide'], query, 2)
        except Unavailable:
            guides = []
        own = [{'guide': g['path'], 'title': g['title'], 'at': g['at'], 'source': 'Your area', 'shelf': 'local'}
               for g in self.match_local(query, 2)]
        return own + [{'guide': g['path'], 'title': g['title'], 'source': 'Field guide', 'shelf': 'guides'}
                      for g in guides] + chosen[:9]

    def card(self, book, path):
        self.known(book)
        final, kind, body = self.fetch(f'/content/{quote(book)}/{quote(path, safe="/:")}')
        if 'html' not in kind:
            raise NotFound('That page has no text preview.')
        slug, _, real = final[len('/content/'):].partition('/')
        return read_card(body.decode('utf-8', 'replace'), unquote(slug), unquote(real.split('?')[0]))

    def known(self, book):
        if not any(b['slug'] == book for b in self.books()):
            if any(book in slugs for slugs in self.away().values()):
                raise NotFound('That book is on an archive drive that is not connected.')
            raise NotFound('That book is not in the library.')

    def lucky(self, book, tries=10):
        """Sample a few random pages and keep the one with most to read."""
        best = None
        for _ in range(tries):
            try:
                final, kind, body = self.fetch(f'/random?content={quote(book["slug"])}')
            except NotFound:
                continue
            slug, _, path = final[len('/content/'):].partition('/')
            path = unquote(path.split('?')[0])
            if not path or 'html' not in kind or DULL_PATH.match(path) or THIN_PATH.match(path):
                continue
            card = read_card(body.decode('utf-8', 'replace'), unquote(slug), path)
            if DULL_TITLE.search(card['title']):
                continue
            card['score'] = min(card['size'], 30_000) + (9_000 if card['image'] else 0) + (6_000 if len(card['text']) > 100 else 0)
            if best is None or card['score'] > best['score']:
                best = card
        if best is None:
            raise NotFound('Nothing turned up. Try again.')
        best.pop('score')
        return {**best, 'shelf': book['shelf'], 'source': book['title']}

    def surprise(self, shelf=None):
        if shelf == 'local':
            guides = self.local_guides()
            if not guides:
                raise NotFound('That shelf is empty.')
            entry = random.choice(guides)
            return {'guide': entry['path'], 'title': entry['title'], 'text': entry['summary'], 'shelf': shelf}
        if shelf in ('guides', 'kitchen'):
            guides, kitchen = self.index()
            entry = random.choice(guides if shelf == 'guides' else [k for k in kitchen if k['kind'] == 'recipe'] or kitchen)
            return {'guide': entry['path'], 'title': entry['title'], 'text': entry['summary'], 'shelf': shelf}
        books = [b for b in self.books() if b['language'] == 'eng' and not b['name'].startswith(('maps_', 'gutenberg'))]
        if shelf:
            books = [b for b in books if b['shelf'] == shelf] or [b for b in self.books() if b['shelf'] == shelf]
            if not books:
                raise NotFound('That shelf is empty.')
            return self.lucky(random.choice(books), 6)
        # Choose the shelf first, so Wikipedia does not win every time.
        open_shelves = sorted({b['shelf'] for b in books} - {'words', 'computing'})
        if not open_shelves:
            raise NotFound('There are no books to pick from.')
        chosen = random.choice(open_shelves)
        return self.lucky(random.choice([b for b in books if b['shelf'] == chosen]), 6)

    def today(self, day):
        try:
            date = datetime.date.fromisoformat(str(day))
        except ValueError:
            raise ValueError('Give the date as YYYY-MM-DD.') from None
        cache = self.state_dir / 'today.json'
        with self.lock:
            saved = self._load(cache)
        if saved.get('date') == date.isoformat() and saved.get('version') == VERSION and saved.get('picks'):
            return saved
        chosen = [(label, book) for label, pattern in DAILY for book in [self._pick_book(pattern)] if book]

        def pick(item):
            try:
                return {'label': item[0], **self.lucky(item[1], 14)}
            except (NotFound, Unavailable):
                return None

        picks = [p for p in self.pool.map(pick, chosen) if p]
        try:
            recipe = random.choice([k for k in self.index()[1] if k['kind'] == 'recipe' and k['summary']])
            picks.append({'label': 'Cook', 'guide': recipe['path'], 'title': recipe['title'], 'text': recipe['summary'],
                          'shelf': 'kitchen', 'source': 'Kitchen'})
        except (IndexError, Unavailable):
            pass
        payload = {'date': date.isoformat(), 'version': VERSION, 'picks': picks}
        wiki = self.book(r'^wikipedia_en_all')
        if wiki:
            payload['on_this_day'] = {'book': wiki['slug'], 'path': f'{date:%B}_{date.day}', 'title': f'{date:%B} {date.day}'}
        with self.lock:
            self._store(cache, payload)
        return payload

    def _pick_book(self, pattern):
        options = [b for b in self.books() if re.search(pattern, b['name'])]
        return random.choice(options) if options else None

    def race(self):
        wiki = self.book(r'^wikipedia_en_all')
        if not wiki:
            raise Unavailable('The link race needs English Wikipedia.')
        for _ in range(8):
            start, goal = random.sample(RACE_TITLES, 2)
            try:
                first, last = self.card(wiki['slug'], start), self.card(wiki['slug'], goal)
            except NotFound:
                continue
            if first['path'] != last['path']:
                return {'start': first, 'goal': last}
        raise NotFound('No race could be set up. Try again.')

    def pantry(self, items, limit=40):
        """Rank recipes by how many of the named ingredients they use."""
        wanted = []
        for item in re.split(r'[,;\n]+', str(items or ''))[:20]:
            words = {stem(w) for w in fold(item)}
            if words:
                wanted.append((clean(item, 40), words))
        if not wanted:
            raise ValueError('Name at least one ingredient.')
        ranked = []
        for entry in self.index()[1]:
            if entry['kind'] != 'recipe':
                continue
            used = [name for name, words in wanted if words <= entry['stems']]
            if used:
                ranked.append((-len(used), len(entry['words']), entry['title'], used, entry))
        ranked.sort(key=lambda item: item[:3])
        return {'items': [name for name, _ in wanted], 'total': len(ranked),
                'results': [{**self.public(e), 'used': used} for *_, used, e in ranked[:limit]]}

    def guide(self, relative):
        if relative.startswith('local/'):
            entry = next((g for g in self.local_guides() if g['path'] == relative), None)
            if entry is None:
                raise NotFound('That guide is not in your folder.')
            return {**self.public(entry), 'content': entry['content'], 'truncated': False}
        guides, kitchen = self.index()
        entry = next((e for e in guides + kitchen if e['path'] == relative), None)
        if entry is None:
            raise NotFound('That guide is not in the index.')
        base = (self.root / 'core').resolve()
        path = (self.root / relative).resolve()
        if base not in path.parents or not path.is_file():
            raise NotFound('That guide file is missing.')
        with path.open('rb') as stream:
            raw = stream.read(2_000_001)
        return {**self.public(entry), 'content': raw[:2_000_000].decode('utf-8', 'replace'), 'truncated': len(raw) > 2_000_000}

    def document(self, relative):
        """PDF files named in the index, plus the manuals folder."""
        path = PurePosixPath(relative)
        if path.suffix.lower() != '.pdf' or '..' in path.parts or path.is_absolute() or path.parts[:1] not in (('core',), ('manuals',)):
            raise NotFound('No such document.')
        base = (self.root / path.parts[0]).resolve()
        real = (self.root / path).resolve()
        if base not in real.parents or not real.is_file():
            raise NotFound('No such document.')
        return real

    def resolve(self, url):
        """Find the offline copy of a web link, if a book has one."""
        parts = urlsplit(str(url or '')[:2000])
        if parts.scheme not in ('http', 'https') or not parts.hostname:
            raise ValueError('Not a web link.')
        for pattern, book_pattern, prefixes in OFFLINE_SITES:
            match = re.fullmatch(pattern, parts.hostname)
            if not match:
                continue
            path = unquote(parts.path)
            prefix = next((p for p in prefixes if path.startswith(p) and len(path) > len(p)), None)
            if prefix is None:
                break
            # Skip the medical extract when the full encyclopedia has the page too.
            for book in [b for b in self.books() if re.search(book_pattern(match), b['name'])]:
                target = f'/content/{quote(book["slug"])}/{quote(path[len(prefix):], safe="/:")}'
                try:
                    final = self.fetch(target, limit=1)[0]
                except NotFound:
                    continue
                slug, _, real = final[len('/content/'):].partition('/')
                return {'found': True, 'book': unquote(slug), 'path': unquote(real), 'anchor': parts.fragment}
            break
        return {'found': False, 'host': parts.hostname}

    # -- saved items ---------------------------------------------------------

    @staticmethod
    def _load(path):
        try:
            value = json.loads(path.read_text(encoding='utf-8'))
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}

    def _store(self, path, value):
        data = json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode()
        if len(data) > MAX_STATE:
            raise ValueError('The saved list is full.')
        self.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        handle, temporary = tempfile.mkstemp(prefix='.library-', dir=self.state_dir)
        try:
            with os.fdopen(handle, 'wb') as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def state(self):
        with self.lock:
            value = self._load(self.state_dir / 'state.json')
        return {'saved': value.get('saved') or [], 'trail': value.get('trail') or [], 'races': value.get('races') or [],
                'ticks': value.get('ticks') or []}

    @staticmethod
    def item(value):
        if not isinstance(value, dict):
            raise ValueError('Nothing to save.')
        item = {'title': clean(value.get('title'), 200) or 'Untitled'}
        if value.get('guide'):
            item['guide'] = clean(value['guide'], 400)
        else:
            item['book'], item['path'] = clean(value.get('book'), 200), str(value.get('path') or '')[:800]
            if not item['book'] or not item['path']:
                raise ValueError('Nothing to save.')
        return item

    @staticmethod
    def same(left, right):
        return all(left.get(k) == right.get(k) for k in ('guide', 'book', 'path'))

    def update(self, change):
        """Apply one small change, so two open windows do not erase each other."""
        action = change.get('action') if isinstance(change, dict) else None
        path = self.state_dir / 'state.json'
        now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')
        with self.lock:
            if path.exists() and not self._load(path):
                raise ValueError('The saved list cannot be read, so it was left alone.')
            value = {'saved': [], 'trail': [], 'races': [], 'ticks': [], **self._load(path)}
            if action == 'save':
                item = self.item(change.get('item'))
                old = next((s for s in value['saved'] if self.same(s, item)), {})
                note = clean(change['note'], 2000) if 'note' in change else old.get('note', '')
                value['saved'] = [s for s in value['saved'] if not self.same(s, item)]
                if len(value['saved']) >= MAX_SAVED:
                    raise ValueError('The saved list is full. Remove something first.')
                value['saved'].insert(0, {**item, 'at': old.get('at', now), 'note': note})
            elif action == 'unsave':
                item = self.item(change.get('item'))
                value['saved'] = [s for s in value['saved'] if not self.same(s, item)]
            elif action == 'visit':
                item = self.item(change.get('item'))
                if not (value['trail'] and self.same(value['trail'][0], item)):
                    value['trail'] = [{**item, 'at': now}, *value['trail']][:MAX_TRAIL]
            elif action == 'clear-trail':
                value['trail'] = []
            elif action == 'tick':
                # One line of a checklist in a guide, remembered by its words so an edited guide stays right.
                tick = {'guide': clean(change.get('guide'), 400), 'text': clean(change.get('text'), 400)}
                if not tick['guide'] or not tick['text'] or type(change.get('on')) is not bool:
                    raise ValueError('Not a checklist line.')
                value['ticks'] = [t for t in value['ticks'] if t != tick]
                if change['on']:
                    value['ticks'] = [*value['ticks'], tick][-MAX_TICKS:]
            elif action == 'race':
                clicks, seconds = change.get('clicks'), change.get('seconds')
                if (type(clicks) is not int or type(seconds) is not int
                        or not 0 < clicks < 1000 or not 0 <= seconds < 86400):
                    raise ValueError('Not a race result.')
                value['races'] = [{'start': clean(change.get('start')), 'goal': clean(change.get('goal')),
                                   'clicks': clicks, 'seconds': seconds, 'at': now}, *value['races']][:100]
            else:
                raise ValueError('Unknown change.')
            self._store(path, value)
        return {key: value[key] for key in ('saved', 'trail', 'races', 'ticks')}


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    server_version = 'ArgosLibrary'
    sys_version = ''
    timeout = 60

    def log_message(self, *args):
        pass  # Addresses contain what someone is reading.

    def allowed_host(self):
        # A web page elsewhere can point its own name at this machine; refuse it.
        return (self.headers.get('Host') or '') in self.server.hosts

    def send(self, status, body, kind='application/json; charset=utf-8', extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        for name, value in (('Cache-Control', 'no-store'), *extra):
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def static(self, entry, extra=(), base=None):
        name, kind = entry
        body = (HERE / 'static' / name).read_bytes()
        if base is not None and not kind.startswith('image/'):
            body = body.replace(BASE_MARK, base.encode()).replace(ARGOS_MARK, ARGOS_LINK if base else b'')
        self.send(200, body, kind, extra)

    def guarded(self, work):
        try:
            work()
        except NotFound as exc:
            self.send(404, {'error': str(exc)})
        except Unavailable as exc:
            self.send(503, {'error': str(exc)})
        except ModelError as exc:
            self.send(exc.status, {'error': str(exc), **exc.extra})
        except ValueError as exc:
            self.send(400, {'error': str(exc)})
        except (BrokenPipeError, ConnectionResetError, TimeoutError):
            self.close_connection = True

    def do_HEAD(self):
        self.do_GET()


class AppHandler(Handler):
    def do_GET(self):
        if not self.allowed_host():
            return self.send(403, {'error': 'Open the library from this computer.'})
        self.guarded(self.route)

    def base(self):
        """The path prefix this visitor's browser sees: /library through the relay, none on loopback."""
        return self.server.bases.get(self.headers.get('Host') or '', '')

    def local(self, path):
        """Tailscale Serve may or may not strip its mount path, so /library/x and /x mean the same."""
        base = self.server.base
        if base and (path == base or path.startswith(base + '/')):
            return path[len(base):] or '/'
        return path or '/'

    def route(self):
        library, parts = self.server.library, urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(parts.query).items()}
        base = self.base()
        if base and parts.path == base:
            # Without the slash the browser would treat /library as a file in the Argos folder.
            return self.send(308, b'', 'text/plain; charset=utf-8',
                             [('Location', base + '/' + (f'?{parts.query}' if parts.query else ''))])
        path = self.local(parts.path)
        if path in STATIC:
            pages = ' '.join(self.server.page_origins)
            policy = (f"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; manifest-src 'self'; "
                      f"img-src 'self' data: {pages}; frame-src {pages}; base-uri 'none'; form-action 'none'; "
                      f"frame-ancestors 'none'")
            return self.static(STATIC[path], [('Content-Security-Policy', policy)], base)
        if path.startswith('/local/'):
            body, kind = library.picture(unquote(path[len('/local/'):]))
            return self.send(200, body, kind, [('Content-Security-Policy', "default-src 'none'"),
                                               ('Cross-Origin-Resource-Policy', 'same-origin')])
        routes = {
            '/api/library': lambda: library.overview() | {'pages_origin': self.pages_origin()},
            '/api/search': lambda: library.search(query.get('q'), query.get('shelf'), query.get('book'), query.get('limit', 6)),
            '/api/suggest': lambda: library.suggest(query.get('q')),
            '/api/card': lambda: library.card(query.get('book', ''), query.get('path', '')),
            '/api/surprise': lambda: library.surprise(query.get('shelf')),
            '/api/today': lambda: library.today(query.get('date')),
            '/api/race': library.race,
            '/api/pantry': lambda: library.pantry(query.get('items')),
            '/api/guides': lambda: [library.public(g) for g in library.index()[0]],
            '/api/local': lambda: [library.public(g) for g in library.local_guides()],
            '/api/guide': lambda: library.guide(query.get('path', '')),
            '/api/resolve': lambda: library.resolve(query.get('url')),
            '/api/state': library.state,
            '/api/models': lambda: self.models().overview(),
            '/api/models/status': lambda: self.models().runner.status(),
        }
        if path not in routes:
            raise NotFound('Nothing here.')
        self.send(200, routes[path]())

    def models(self):
        if self.server.models is None:
            raise ModelError('The model drive is not set up here.')
        return self.server.models

    def pages_origin(self):
        """Book pages use the second address of whichever route this visitor took."""
        own = [origin.split('://', 1)[1] for origin in self.server.origins]
        return self.server.page_origins[own.index(self.headers['Host'])]

    def do_POST(self):
        origin = self.headers.get('Origin')
        kind = (self.headers.get('Content-Type') or '').split(';')[0].strip()
        length = self.headers.get('Content-Length') or ''
        # Book pages run on the other port, so their requests carry a different origin.
        if not self.allowed_host() or origin not in self.server.origins or kind != 'application/json':
            return self.refuse(403, 'Not allowed.', length)
        path = self.local(self.path)
        changes = {
            '/api/state': lambda body: self.send(200, self.server.library.update(body)),
            '/api/models/use': lambda body: self.send(200, self.models().runner.use(body.get('model'), body.get('force') is True)),
            '/api/models/stop': lambda body: self.send(200, self.models().runner.stop()),
            '/api/models/chat': lambda body: self.stream(self.models().runner.chat(body)),
        }
        limit = MAX_CHAT_POST if path == '/api/models/chat' else MAX_POST
        if not length.isdigit() or int(length) > limit or path not in changes:
            return self.refuse(400, 'Not a valid change.', length)

        def work():
            body = json.loads(self.rfile.read(int(length)))
            if not isinstance(body, dict):
                raise ValueError('Not a valid change.')
            changes[path](body)
        self.guarded(work)

    def refuse(self, status, words, length):
        # Hanging up on an unread request can reset the connection before the answer arrives.
        self.close_connection = True
        if length.isdigit():
            try:
                self.rfile.read(min(int(length), MAX_POST))
            except OSError:
                return
        self.send(status, {'error': words})

    def stream(self, pieces):
        """One small JSON object per line, sent as soon as the model writes it."""
        self.close_connection = True
        self.send_response(200)
        for name, value in (('Content-Type', 'application/x-ndjson; charset=utf-8'), ('Cache-Control', 'no-store'),
                            ('X-Content-Type-Options', 'nosniff'), ('Connection', 'close')):
            self.send_header(name, value)
        self.end_headers()
        try:
            for piece in pieces:
                self.wfile.write(json.dumps(piece, ensure_ascii=False).encode() + b'\n')
                self.wfile.flush()
        finally:
            pieces.close()


class PagesHandler(Handler):
    """Relay book pages, adding the reader's script to each one."""
    PASS = ('Content-Type', 'Cache-Control', 'ETag', 'Content-Range', 'Accept-Ranges', 'Last-Modified')

    def do_GET(self):
        if not self.allowed_host():
            return self.send(403, {'error': 'Open the library from this computer.'})
        self.guarded(self.route)

    def route(self):
        path = urlsplit(self.path).path
        if path in PAGE_STATIC:
            return self.static(PAGE_STATIC[path])
        if path.startswith('/files/'):
            return self.document(self.server.library.document(unquote(path[len('/files/'):])))
        if not path.startswith(('/content/', '/raw/', '/catalog/v2/illustration/')):
            raise NotFound('That link leaves the library.')
        self.relay()

    def document(self, path):
        size = path.stat().st_size
        self.send_response(200)
        for name, value in (('Content-Type', 'application/pdf'), ('Content-Length', str(size)),
                            ('X-Content-Type-Options', 'nosniff'), ('Content-Security-Policy', self.server.ancestors)):
            self.send_header(name, value)
        self.end_headers()
        if self.command != 'HEAD':
            with path.open('rb') as stream:
                shutil.copyfileobj(stream, self.wfile)

    def relay(self):
        connection = HTTPConnection(*self.server.library.kiwix, timeout=60)
        headers = {k: self.headers[k] for k in ('Range', 'If-None-Match', 'Accept-Language') if self.headers.get(k)}
        try:
            try:
                connection.request(self.command, self.path, headers=headers)
                response = connection.getresponse()
            except (OSError, HTTPException) as exc:
                raise Unavailable('The book server is not running.') from exc
            kind = response.getheader('Content-Type') or ''
            location = response.getheader('Location')
            if location and (not location.startswith('/') or location.startswith('//')):
                raise NotFound('That link leaves the library.')
            page = response.status == 200 and 'text/html' in kind and self.command == 'GET'
            body = response.read() if page else None
            if page:
                tags = (b'<link rel="stylesheet" href="/__library/reader.css">'
                        b'<script src="/__library/reader.js"></script>')
                body, done = re.subn(rb'<head(?:\s[^>]*)?>', lambda m: m[0] + tags, body, count=1, flags=re.I)
                if not done:
                    body = tags + body
            self.send_response(response.status)
            for name in self.PASS:
                value = response.getheader(name)
                # An edited page no longer matches Kiwix's tag for it.
                if value and not (page and name in ('ETag', 'Last-Modified')):
                    self.send_header(name, value)
            if location:
                self.send_header('Location', location)
            policy = response.getheader('Content-Security-Policy')
            if policy:
                self.send_header('Content-Security-Policy', policy)
            self.send_header('Content-Security-Policy', self.server.ancestors)
            self.send_header('Referrer-Policy', 'no-referrer')
            length = str(len(body)) if page else response.getheader('Content-Length')
            if length is None and response.status not in (204, 304):
                self.close_connection = True
                self.send_header('Connection', 'close')
            elif length is not None:
                self.send_header('Content-Length', length)
            self.end_headers()
            if page:
                self.wfile.write(body)
            elif self.command != 'HEAD':
                shutil.copyfileobj(response, self.wfile, 256 * 1024)
        finally:
            connection.close()


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != 'nt'

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            super().handle_error(request, client_address)


def origins(port):
    return [f'http://127.0.0.1:{port}', f'http://localhost:{port}']


APP_ADDRESS = r'https://[a-z0-9.-]+(?::\d{1,5})?(?:/[A-Za-z0-9][A-Za-z0-9._~-]*)*/?'
PAGES_ADDRESS = r'https://[a-z0-9.-]+(?::\d{1,5})?'


def split_address(address):
    """https://name:8443 gives ('https://name:8443', ''); https://name/library gives ('https://name', '/library').

    Browsers leave out port 443 in Host and Origin, so it is left out here too.
    """
    parts = urlsplit(address)
    origin = f'https://{parts.hostname}' + (f':{parts.port}' if parts.port not in (None, 443) else '')
    return origin, parts.path.rstrip('/')


def read_remote(path):
    """Private addresses that reach this app from the owner's phone, if set up.

    The servers stay on loopback. A local relay such as Tailscale Serve forwards the
    two https addresses to them, and only requests for these names are answered.
    The app address may end in a path, such as https://name/library, when the relay
    mounts the app under that path beside Argos. Book pages always keep their own origin.
    """
    try:
        value = json.loads(Path(path).read_text(encoding='utf-8'))
    except FileNotFoundError:
        return None
    pair = [str(value[key]) for key in ('app', 'pages')]
    if not re.fullmatch(APP_ADDRESS, pair[0]) or not re.fullmatch(PAGES_ADDRESS, pair[1]):
        raise ValueError(f'{path} must give two different https addresses, app and pages.')
    (app, base), (pages, _) = split_address(pair[0]), split_address(pair[1])
    if app == pages:
        raise ValueError(f'{path} must give two different https addresses, app and pages.')
    if base and (base.split('/')[1] == 'api' or base in STATIC):
        raise ValueError(f'{path}: the app path {base} would hide one of its own pages.')
    return pair


def make_servers(library, app_port=8090, pages_port=8091, remote=None, models=None):
    app = Server(('127.0.0.1', app_port), AppHandler)
    try:
        pages = Server(('127.0.0.1', pages_port), PagesHandler)
    except OSError:
        app.server_close()
        raise
    addresses = [split_address(address) for address in remote] if remote else []
    for place, server in enumerate((app, pages)):
        server.library = library
        server.origins = origins(server.server_address[1]) + ([addresses[place][0]] if remote else [])
        server.hosts = {origin.split('://', 1)[1] for origin in server.origins}
    # Only the relay's address carries the path; loopback visitors keep the plain addresses.
    app.base = addresses[0][1] if remote else ''
    app.bases = {app.origins[-1].split('://', 1)[1]: app.base} if remote else {}
    app.page_origins = pages.origins
    app.models = models
    pages.ancestors = 'frame-ancestors ' + ' '.join(app.origins)
    return app, pages


def main():
    state = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'argos-live/library'
    parser = argparse.ArgumentParser(description='Browse the offline archive at http://127.0.0.1:8090')
    parser.add_argument('--root', action='append', help='archive drive; repeat for more drives')
    parser.add_argument('--models', action='append', help='drive holding language models; repeat for more drives')
    parser.add_argument('--state', default=str(state), help='where saved pages are kept')
    parser.add_argument('--local', default=str(Path.home() / LOCAL_FOLDER), help='folder with your own Markdown guides')
    parser.add_argument('--port', type=int, default=8090, help='app port; book pages use the next port')
    parser.add_argument('--kiwix-port', type=int, default=8080)
    options = parser.parse_args()
    roots = options.root or ['/mnt/argos-archive', '/mnt/argos-archive2']
    library = Library(roots, options.state, ('127.0.0.1', options.kiwix_port), options.local)
    models = ModelArchive(options.models or ['/mnt/argos-models', '/mnt/argos-archive'], options.state)
    app, pages = make_servers(library, options.port, options.port + 1, read_remote(Path(options.state) / 'remote.json'), models)
    # End like Ctrl+C when asked to stop, so a model server we started is not left running.
    signal.signal(signal.SIGTERM, signal.default_int_handler)
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    print(f'Argos Library {VERSION}: http://127.0.0.1:{options.port}' + (f', and {app.base}/ through the relay' if app.base else ''),
          flush=True)
    try:
        app.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        models.runner.stop()
        pages.shutdown()


if __name__ == '__main__':
    main()
