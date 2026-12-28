"""Offline tests for the Argos Library. A small stand-in plays the part of Kiwix."""
from http.client import HTTPConnection
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import threading
import unittest
from unittest import mock
from urllib.parse import parse_qs, quote, unquote, urlsplit

LIBRARY_DIR = Path(__file__).resolve().parents[1] / 'scripts/offline_archive/library'
sys.dont_write_bytecode = True
_SPEC = importlib.util.spec_from_file_location('argos_library', LIBRARY_DIR / 'argos_library.py')
lib = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(lib)

WIKI = 'wikipedia_en_all_maxi_2026-08'
HOW = 'wikihow_en_maxi_2023-03'
SPANISH = 'wiktionary_es_all_2026-10'
TALKS = 'ted_mul_ted-ed_2026-09'
BOOKS = [(WIKI, 'wikipedia_en_all', 'Wikipedia', 'eng', 900), (HOW, 'wikihow_en_maxi', 'wikiHow', 'eng', 100),
         (SPANISH, 'wiktionary_es_all', 'Wikcionario', 'spa', 50), (TALKS, 'ted_mul_ted-ed', 'TED ted-ed', 'eng,spa', 40)]
LONG = 'A pump moves water from a low place to a high place by pushing on it with a piston. ' * 3
PAGES = {
    f'{WIKI}/Hand_pump': f'<html><head lang="en"><title>Hand pump</title></head><body><img src="icon.png" width="20">'
                         f'<img src="./img/pump.jpg" width="250"><p>Short.</p><p>{LONG}</p></body></html>',
    f'{HOW}/Boil-Water': f'<head><title>4 Ways to Boil Water - wikiHow</title></head><p>{LONG}</p>',
}


class StandIn(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *args):
        pass

    def reply(self, status, body=b'', kind='text/html; charset=utf-8', **headers):
        self.send_response(status)
        for name, value in {'Content-Type': kind, 'Content-Length': str(len(body)), **headers}.items():
            self.send_header(name.replace('_', '-'), value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        if parts.path == '/catalog/v2/entries':
            entries = ''.join(
                f'<entry><title>{title}</title><language>{lang}</language><name>{name}</name><tags>_ftindex:yes</tags>'
                f'<articleCount>{count}</articleCount><link href="/content/{slug}"/></entry>'
                for slug, name, title, lang, count in BOOKS)
            return self.reply(200, f'<feed xmlns="http://www.w3.org/2005/Atom">{entries}</feed>'.encode(), 'application/xml')
        if parts.path == '/search':
            if TALKS in query['books.name']:  # Kiwix refuses to search a book in several languages.
                return self.reply(400)
            rows = [(WIKI, 'Hand_pump', 'Hand pump'), (WIKI, 'User:Someone', 'Someone')]
            items = ''.join(f'<li><a href="/content/{b}/{quote(p)}">{t}</a><cite>about {t}</cite></li>'
                            for b, p, t in rows if b in query['books.name'] and 'pump' in query['pattern'][0])
            return self.reply(200, f'<div class="header">Results</div><div class="results"><ul>{items}</ul></div>'.encode())
        if parts.path == '/suggest':
            rows = [{'kind': 'path', 'path': 'Hand_pump', 'value': 'Hand pump &amp; well'}] if query['content'] == [WIKI] else []
            if query['content'] == [TALKS]:
                rows = [{'kind': 'path', 'path': f'talk-{n}', 'value': f'Pump talk {n}'} for n in range(int(query['count'][0]))]
                rows.append({'kind': 'pattern', 'value': 'pump '})
            return self.reply(200, json.dumps(rows).encode(), 'application/json')
        if parts.path == '/random':
            book = query['content'][0]
            path = next(p for p in PAGES if p.startswith(book))
            return self.reply(302, Location=f'/content/{path}')
        if parts.path == f'/content/{WIKI}/Away':
            return self.reply(302, Location='https://example.com/')
        if parts.path == f'/content/{WIKI}/clip.webm':
            return self.reply(206, b'45', 'video/webm', Content_Range='bytes 4-5/10', Seen_Range=self.headers.get('Range', ''))
        page = PAGES.get(unquote(parts.path[len('/content/'):]))
        if page is None:
            return self.reply(404)
        return self.reply(200, page.encode(), ETag='"kiwix"', Content_Security_Policy="default-src 'self'")


class LibraryCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name) / 'argos-archive'
        kitchen = 'core/food/kitchen/'
        files = {'core/water/well.md': '# Well\nDraw water.', f'{kitchen}stew.md': '# Bean stew', f'{kitchen}toast.md': '# Toast',
                 'core/source/WHO-care.pdf': '%PDF-1.4 care', 'core/source/readable/care.md': '# Care', 'secret.md': 'no',
                 'core/private.txt': 'no'}
        for name, text in files.items():
            path = cls.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding='utf-8')
        index = [{'path': 'core/water/well.md', 'title': 'Hand pump and well care', 'tags': ['water'], 'summary': 'Keep it clean.'},
                 {'path': f'{kitchen}stew.md', 'title': 'Bean stew', 'tags': ['recipe', 'beans', 'onions', 'tomatoes'], 'summary': 'Stew.'},
                 {'path': f'{kitchen}toast.md', 'title': 'Toast', 'tags': ['recipe', 'bread'], 'summary': 'Toast.'},
                 {'path': 'core/source/WHO-care.pdf', 'title': 'Care'},
                 {'path': 'core/source/readable/care.md', 'title': 'Care', 'tags': []},
                 {'path': 'core/../secret.md', 'title': 'Bad', 'tags': []}]
        (cls.root / 'core/INDEX.json').write_text(json.dumps(index), encoding='utf-8')
        kiwix = ThreadingHTTPServer(('127.0.0.1', 0), StandIn)
        cls.library = lib.Library([cls.root], Path(cls.temp.name) / 'state', kiwix.server_address)
        cls.app, cls.pages = lib.make_servers(cls.library, 0, 0)
        for server in (kiwix, cls.app, cls.pages):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)
        cls.addClassCleanup(cls.library.pool.shutdown)

    def setUp(self):
        (self.library.state_dir / 'state.json').unlink(missing_ok=True)

    def ask(self, server, method, path, body=None, **headers):
        connection = HTTPConnection(*server.server_address, timeout=10)
        self.addCleanup(connection.close)
        connection.request(method, path, body, {k.replace('_', '-'): v for k, v in headers.items()})
        response = connection.getresponse()
        return response, response.read()

    def api(self, path, status=200):
        response, body = self.ask(self.app, 'GET', '/api/' + path)
        self.assertEqual(response.status, status, body)
        return json.loads(body)

    def change(self, body, status=200, **headers):
        headers = {'Content_Type': 'application/json', 'Origin': self.app.origins[0], **headers}
        response, answer = self.ask(self.app, 'POST', '/api/state', json.dumps(body), **headers)
        self.assertEqual(response.status, status, answer)
        return json.loads(answer)


class SecondDriveTests(LibraryCase):
    """A second archive drive only adds books, so losing it must be said rather than show as fewer books."""
    def setUp(self):
        super().setUp()
        self.second = self.root.with_name(self.root.name + '2')
        self.book = self.second / 'zim' / f'{TALKS}.zim'
        self.book.parent.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.second, True)
        self.book.write_bytes(b'')
        self.state_dir = Path(tempfile.mkdtemp(dir=self.temp.name))
        self.lib = self.open()

    def open(self, state=None):
        value = lib.Library([self.root, self.second], state or self.state_dir, self.library.kiwix)
        self.addCleanup(value.pool.shutdown)
        return value

    def test_a_connected_drive_is_remembered_and_raises_no_problem(self):
        value = self.lib.overview()
        self.assertEqual((value['problems'], value['away'], value['books']), ([], [], 4))
        self.assertEqual(json.loads((self.state_dir / 'drives.json').read_text(encoding='utf-8')), {self.second.name: [TALKS]})

    def test_a_missing_drive_is_named_and_its_books_leave_the_shelves(self):
        self.lib.overview()
        shutil.rmtree(self.second)
        for library in (self.lib, self.open()):  # The second one stands for a restart without the drive.
            library._books = (0, [])
            value = library.overview()
            self.assertEqual(len(value['problems']), 1)
            self.assertIn('second archive drive is not connected, so its book cannot', value['problems'][0])
            self.assertEqual((value['away'], value['books']), ([TALKS], 3))
            self.assertNotIn(TALKS, [b['slug'] for s in value['shelves'] for b in s['books']])
            for ask in (lambda: library.known(TALKS), lambda: library.search('pump', book=TALKS)):
                with self.assertRaisesRegex(lib.NotFound, 'archive drive that is not connected'):
                    ask()
            with self.assertRaisesRegex(lib.NotFound, 'not in the library'):
                library.known('nowhere')
            self.assertTrue(library.search('hand pump', shelf='encyclopedia')['results'])

    def test_an_empty_mount_point_counts_as_missing(self):
        self.lib.overview()
        self.book.unlink()
        self.lib._books = (0, [])
        self.assertIn('not connected', self.lib.overview()['problems'][0])

    def test_one_archive_drive_is_not_a_fault(self):
        shutil.rmtree(self.second)
        value = self.open(Path(tempfile.mkdtemp(dir=self.temp.name))).overview()
        self.assertEqual((value['problems'], value['away']), ([], []))

    def test_a_drive_that_is_back_but_not_loaded_says_what_to_do(self):
        self.lib.overview()
        agent = self.lib.agent()
        listed = [b for b in agent.book_catalog() if b['slug'] != TALKS]
        self.lib._books = (0, [])
        with mock.patch.object(agent, 'book_catalog', return_value=listed):
            value = self.lib.overview()
        self.assertIn('second archive drive is connected, but its book is not loaded yet', value['problems'][0])
        self.assertEqual(value['away'], [])

    @unittest.skipUnless(Path('/sys/dev/block').is_dir(), 'needs Linux')
    def test_a_drive_pulled_out_while_mounted_counts_as_missing(self):
        self.assertFalse(lib.Library.unplugged(self.second))
        with mock.patch.object(lib.os, 'major', return_value=4094), mock.patch.object(lib.os, 'minor', return_value=1048574):
            self.assertTrue(lib.Library.unplugged(self.second))


class InterfaceTests(LibraryCase):
    def test_overview_groups_every_book_and_guide(self):
        value = self.api('library')
        shelves = {s['id']: s for s in value['shelves']}
        self.assertEqual(value['books'], 4)
        self.assertEqual(shelves['guides']['pages'], 2)
        self.assertEqual(shelves['kitchen']['pages'], 2)
        self.assertEqual([b['slug'] for b in shelves['words']['books']], [SPANISH])
        self.assertEqual(value['problems'], [])

    def test_search_hides_account_pages_and_includes_guides(self):
        self.assertEqual([r['path'] for r in self.api('search?q=hand+pump&shelf=encyclopedia')['results']], ['Hand_pump'])
        self.assertEqual([g['path'] for g in self.api('search?q=hand+pump&shelf=guides')['guides']], ['core/water/well.md'])
        self.assertEqual(self.api(f'search?q=pump&book={WIKI}')['results'][0]['book'], WIKI)
        self.api('search?q=pump&shelf=nowhere', 400)
        self.api('search?q=pump&book=nowhere', 404)

    def test_books_kiwix_cannot_search_are_matched_by_title(self):
        for where in (f'book={TALKS}', 'shelf=watch'):
            rows = self.api(f'search?q=pump&limit=3&{where}')['results']
            self.assertEqual([r['title'] for r in rows], ['Pump talk 0', 'Pump talk 1', 'Pump talk 2'])
            self.assertEqual({r['book'] for r in rows}, {TALKS})

    def test_suggestions_show_plain_titles(self):
        rows = self.api('suggest?q=hand')
        self.assertIn('Hand pump & well', [r['title'] for r in rows])

    def test_card_takes_the_first_real_paragraph_and_picture(self):
        card = self.api(f'card?book={WIKI}&path=Hand_pump')
        self.assertTrue(card['text'].startswith('A pump moves water'))
        self.assertEqual(card['image'], f'/content/{WIKI}/img/pump.jpg')

    def test_pantry_ranks_by_ingredients_used(self):
        value = self.api('pantry?items=' + quote('tomato, bean, bread'))
        self.assertEqual([(r['title'], r['used']) for r in value['results']], [('Bean stew', ['tomato', 'bean']), ('Toast', ['bread'])])

    def test_days_finds_stay_the_same_all_day(self):
        first = self.api('today?date=2026-12-17')
        self.assertIn('Boil Water', ' '.join(p['title'] for p in first['picks']))
        self.assertNotIn('wikiHow', ' '.join(p['title'] for p in first['picks']))
        self.assertEqual(first['on_this_day']['path'], 'December_17')
        self.assertEqual(self.api('today?date=2026-12-17'), first)

    def test_web_links_open_the_offline_copy(self):
        found = self.api('resolve?url=' + quote('https://en.wikipedia.org/wiki/Hand_pump#Use', safe=''))
        self.assertEqual((found['book'], found['path'], found['anchor']), (WIKI, 'Hand_pump', 'Use'))
        for url in ('https://en.wikipedia.org/wiki/Nothing', 'https://example.com/x', 'https://evil.en.wikipedia.org.example.com/wiki/Hand_pump'):
            self.assertFalse(self.api('resolve?url=' + quote(url, safe=''))['found'], url)
        self.api('resolve?url=' + quote('file:///etc/passwd', safe=''), 400)

    def test_a_stopped_book_server_is_reported_and_guides_still_open(self):
        spare = lib.Library([self.root], self.library.state_dir, ('127.0.0.1', 9))
        spare._agent = self.library.agent()
        base, spare._agent.BASE = spare._agent.BASE, 'http://127.0.0.1:9'
        self.addCleanup(setattr, spare._agent, 'BASE', base)
        self.addCleanup(spare.pool.shutdown)
        value = spare.overview()
        self.assertEqual(value['problems'], ['The book server is not running.'])
        self.assertEqual([s['id'] for s in value['shelves']], ['guides', 'kitchen'])
        self.assertIn('Draw water.', spare.guide('core/water/well.md')['content'])


class SavedTests(LibraryCase):
    ITEM = {'book': WIKI, 'path': 'Hand_pump', 'title': 'Hand pump'}

    def test_save_note_visit_and_remove(self):
        self.change({'action': 'save', 'item': self.ITEM, 'note': 'For the well'})
        self.assertEqual(self.change({'action': 'save', 'item': self.ITEM})['saved'][0]['note'], 'For the well')
        for _ in range(2):
            state = self.change({'action': 'visit', 'item': self.ITEM})
        self.assertEqual((len(state['saved']), len(state['trail'])), (1, 1))
        self.assertEqual(self.api('state'), state)
        self.assertEqual(self.change({'action': 'unsave', 'item': self.ITEM})['saved'], [])

    def test_unreadable_saved_file_is_never_overwritten(self):
        path = self.library.state_dir / 'state.json'
        path.parent.mkdir(exist_ok=True)
        path.write_text('{"saved": [broken', encoding='utf-8')
        self.change({'action': 'visit', 'item': self.ITEM}, 400)
        self.assertEqual(path.read_text(encoding='utf-8'), '{"saved": [broken')

    def test_changes_are_refused_from_book_pages_and_other_sites(self):
        body = {'action': 'save', 'item': self.ITEM}
        for headers in ({'Origin': self.pages.origins[0]}, {'Origin': 'https://example.com'}, {'Origin': 'null'},
                        {'Content_Type': 'text/plain'}, {'Host': 'example.com'}):
            with self.subTest(headers=headers):
                self.change(body, 403, **headers)
        self.assertEqual(self.api('state')['saved'], [])

    def test_bad_changes_are_refused(self):
        for body in ([], {}, {'action': 'save'}, {'action': 'race', 'clicks': True, 'seconds': 2}, {'action': 'save', 'item': {'title': 'x'}}):
            with self.subTest(body=body):
                self.change(body, 400)


class LocalGuideTests(LibraryCase):
    """The owner's own guides come from their home folder, never from the archive or this project."""
    GUIDE = ('---\nshort: Water\nsummary: Where the water is.\n---\n# Finding water\n\n![Map](map.png)\n\n'
             'Walk to the creek and look for the marked crossing before you need it.\n\n## Making it safe\n\n'
             '| Water | Bleach |\n|---|---|\n| 1 gallon | 8 drops |\n\n- [ ] Buy **plain** bleach\n\n'
             '## Sources\n\nCreek, creek, creek: https://example.com/creek\n')

    def setUp(self):
        super().setUp()
        self.folder = Path(tempfile.mkdtemp(dir=self.temp.name))
        (self.folder / '1-water.md').write_text(self.GUIDE, encoding='utf-8')
        (self.folder / '2-plain.md').write_text('Only words, with no heading or block at the top of the file, about acorns.', encoding='utf-8')
        for name, data in {'map.png': b'\x89PNG', 'README.md': b'# Not a guide', 'notes.txt': b'no', 'page.html': b'<script>'}.items():
            (self.folder / name).write_bytes(data)
        self.library.local = self.folder
        self.addCleanup(setattr, self.library, 'local', None)

    def test_guides_have_their_own_shelf(self):
        shelf = self.api('library')['shelves'][0]
        self.assertEqual((shelf['id'], shelf['pages'], [g['short'] for g in shelf['guides']]), ('local', 2, ['Water', '2 plain']))
        rows = self.api('local')
        self.assertEqual([(r['title'], r['summary'], r['picture']) for r in rows][0], ('Finding water', 'Where the water is.', 'map.png'))
        self.assertNotIn('content', rows[0])

    def test_without_a_folder_nothing_changes(self):
        for folder in (None, self.folder / 'missing'):
            self.library.local = folder
            self.assertNotIn('local', [s['id'] for s in self.api('library')['shelves']])
            self.assertEqual(self.api('local'), [])
            self.assertEqual(self.api('search?q=water&shelf=local')['guides'], [])
            self.api('surprise?shelf=local', 404)
            self.assertEqual(self.ask(self.app, 'GET', '/local/map.png')[0].status, 404)

    def test_the_guide_opens_without_its_settings_block(self):
        guide = self.api('guide?path=local/1-water.md')
        self.assertTrue(guide['content'].startswith('# Finding water'))
        self.assertEqual((guide['kind'], guide['truncated']), ('local', False))
        for name in ('README.md', 'notes.txt', '../secret.md', 'missing.md', ''):
            self.api('guide?path=local/' + quote(name, safe=''), 404)

    def test_search_reads_every_word_and_names_the_section(self):
        row = self.api('search?q=bleach+drops&shelf=local')['guides'][0]
        self.assertEqual((row['path'], row['at']), ('local/1-water.md', 'Making it safe'))
        self.assertIn('8 drops', row['summary'])
        self.assertNotIn('|', row['summary'])
        self.assertEqual(self.api('search?q=creek&shelf=local')['guides'][0]['at'], '')  # Not the list of sources
        self.assertEqual([r['path'] for r in self.api('search?q=acorns&shelf=local')['guides']], ['local/2-plain.md'])
        first = self.api('suggest?q=bleach')[0]
        self.assertEqual((first['guide'], first['source']), ('local/1-water.md', 'Your area'))

    def test_a_changed_guide_shows_at_once(self):
        self.api('local')
        (self.folder / '1-water.md').write_text('# Dry season\n\nThe creek stops in August.', encoding='utf-8')
        self.assertEqual(self.api('local')[0]['title'], 'Dry season')
        self.assertEqual(self.api('search?q=bleach&shelf=local')['guides'], [])

    def test_only_pictures_in_the_folder_are_served(self):
        response, body = self.ask(self.app, 'GET', '/local/map.png')
        self.assertEqual((response.status, response.getheader('Content-Type'), body), (200, 'image/png', b'\x89PNG'))
        self.assertEqual(response.getheader('Cross-Origin-Resource-Policy'), 'same-origin')
        self.assertIn("default-src 'none'", response.getheader('Content-Security-Policy'))
        for name in ('page.html', 'notes.txt', '1-water.md', '../state/state.json', '..%5cx.png', '%2e%2e/map.png', '', '.png'):
            self.assertEqual(self.ask(self.app, 'GET', '/local/' + name)[0].status, 404, name)
        self.assertEqual(self.ask(self.pages, 'GET', '/local/map.png')[0].status, 404)
        self.assertEqual(self.ask(self.app, 'GET', '/local/map.png', Host='example.com')[0].status, 403)

    @unittest.skipIf(os.name == 'nt', 'Windows needs a privilege to make links')
    def test_links_out_of_the_folder_are_refused(self):
        (self.folder / 'out.png').symlink_to('/etc/hostname')
        (self.folder / 'out.md').symlink_to('/etc/hostname')
        self.assertEqual(self.ask(self.app, 'GET', '/local/out.png')[0].status, 404)
        self.assertNotIn('local/out.md', [g['path'] for g in self.api('local')])

    def test_guides_open_without_the_archive_drive(self):
        spare = lib.Library([self.root / 'gone'], self.library.state_dir, ('127.0.0.1', 9), self.folder)
        self.addCleanup(spare.pool.shutdown)
        with mock.patch.object(spare, 'agent', side_effect=lib.Unavailable('gone')):
            self.assertEqual([s['id'] for s in spare.overview()['shelves']], ['local'])
            self.assertEqual(spare.search('bleach', 'local')['guides'][0]['path'], 'local/1-water.md')
            self.assertIn('Making it safe', spare.guide('local/1-water.md')['content'])

    def test_checklist_ticks_are_remembered(self):
        line = {'action': 'tick', 'guide': 'local/1-water.md', 'text': 'Buy plain bleach'}
        self.change({**line, 'on': True})
        self.change({**line, 'on': True})
        self.assertEqual(self.api('state')['ticks'], [{'guide': line['guide'], 'text': line['text']}])
        self.assertEqual(self.change({**line, 'on': False})['ticks'], [])
        for bad in ({**line, 'on': 'yes'}, {**line, 'text': '', 'on': True}, {**line, 'guide': None, 'on': True}):
            self.change(bad, 400)

    def test_the_project_holds_no_personal_guides(self):
        self.assertEqual([p.name for p in LIBRARY_DIR.rglob('*.md')], [])


class PageTests(LibraryCase):
    def test_book_pages_gain_the_reader_and_keep_their_policy(self):
        response, body = self.ask(self.pages, 'GET', f'/content/{WIKI}/Hand_pump')
        self.assertEqual(body.count(b'/__library/reader.js'), 1)
        self.assertLess(body.index(b'<head lang="en">'), body.index(b'reader.js'))
        self.assertEqual(int(response.getheader('Content-Length')), len(body))
        self.assertIsNone(response.getheader('ETag'))
        policies = response.headers.get_all('Content-Security-Policy')
        self.assertEqual(policies, ["default-src 'self'", 'frame-ancestors ' + ' '.join(self.app.origins)])

    def test_media_ranges_pass_through_unchanged(self):
        response, body = self.ask(self.pages, 'GET', f'/content/{WIKI}/clip.webm', Range='bytes=4-5')
        self.assertEqual((response.status, body, response.getheader('Content-Range')), (206, b'45', 'bytes 4-5/10'))

    def test_pages_never_leave_the_library(self):
        for path in (f'/content/{WIKI}/Away', '/search?pattern=x', '/skin/x', '//example.com/', '/files/core/private.txt',
                     '/files/core/../secret.pdf', '/files/%2e%2e/x.pdf', '/files/C:/x.pdf'):
            with self.subTest(path=path):
                self.assertEqual(self.ask(self.pages, 'GET', path)[0].status, 404)
        self.assertEqual(self.ask(self.pages, 'GET', f'/content/{WIKI}/Hand_pump', Host='example.com')[0].status, 403)

    def test_pdf_pairs_with_its_readable_copy(self):
        entry = next(g for g in self.api('guides') if g['path'].endswith('care.md'))
        response, body = self.ask(self.pages, 'GET', '/files/' + entry['pdf'])
        self.assertEqual((response.status, response.getheader('Content-Type'), body), (200, 'application/pdf', b'%PDF-1.4 care'))

    def test_only_indexed_guides_open(self):
        self.assertIn('Draw water.', self.api('guide?path=core/water/well.md')['content'])
        for path in ('core/private.txt', 'secret.md', 'core/../secret.md', '/etc/passwd', ''):
            self.api('guide?path=' + quote(path), 404)

    @unittest.skipIf(os.name == 'nt', 'Windows needs a privilege to make links')
    def test_links_out_of_the_archive_are_refused(self):
        (self.root / 'core/out.pdf').symlink_to('/etc/hostname')
        self.assertEqual(self.ask(self.pages, 'GET', '/files/core/out.pdf')[0].status, 404)

    def test_interface_files_load_under_a_strict_policy(self):
        for path in lib.STATIC:
            response, body = self.ask(self.app, 'GET', path)
            self.assertEqual(response.status, 200)
            self.assertTrue(body)
        policy = response.getheader('Content-Security-Policy')
        self.assertIn("default-src 'none'", policy)
        self.assertNotIn('unsafe', policy)
        self.assertEqual(self.ask(self.app, 'GET', '/', Host='example.com')[0].status, 403)


class PhoneTests(LibraryCase):
    """The owner's phone arrives through a private https relay, never directly."""
    REMOTE = ['https://argos.example.ts.net:8443', 'https://argos.example.ts.net:8444']

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.phone_app, cls.phone_pages = lib.make_servers(cls.library, 0, 0, cls.REMOTE)
        for server in (cls.phone_app, cls.phone_pages):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)

    def test_each_route_gets_its_own_page_address(self):
        host = 'argos.example.ts.net:8443'
        self.assertEqual(json.loads(self.ask(self.phone_app, 'GET', '/api/library', Host=host)[1])['pages_origin'], self.REMOTE[1])
        local = json.loads(self.ask(self.phone_app, 'GET', '/api/library')[1])
        self.assertIsInstance(local['pages'], int)  # the entry count on the home page
        self.assertEqual(local['pages_origin'], self.phone_pages.origins[0])
        policy = self.ask(self.phone_app, 'GET', '/', Host=host)[0].getheader('Content-Security-Policy')
        self.assertIn(f'frame-src {" ".join(self.phone_pages.origins)}', policy)

    def test_only_the_two_named_addresses_are_answered(self):
        page = f'/content/{WIKI}/Hand_pump'
        for server, path, host, status in (
                (self.phone_app, '/', 'argos.example.ts.net:8443', 200), (self.phone_app, '/', 'argos.example.ts.net:8444', 403),
                (self.phone_app, '/', 'argos.example.ts.net', 403), (self.phone_pages, page, 'argos.example.ts.net:8444', 200),
                (self.phone_pages, page, 'argos.example.ts.net:8443', 403), (self.app, '/', 'argos.example.ts.net:8443', 403)):
            with self.subTest(host=host, path=path):
                self.assertEqual(self.ask(server, 'GET', path, Host=host)[0].status, status)

    def test_phone_can_save_but_its_book_pages_cannot(self):
        body = json.dumps({'action': 'save', 'item': SavedTests.ITEM})
        for origin, status in zip(self.REMOTE, (200, 403)):
            response, _ = self.ask(self.phone_app, 'POST', '/api/state', body, Host='argos.example.ts.net:8443', Origin=origin,
                                   Content_Type='application/json')
            self.assertEqual(response.status, status)

    def test_servers_stay_on_loopback(self):
        self.assertEqual({s.server_address[0] for s in (self.phone_app, self.phone_pages)}, {'127.0.0.1'})

    def test_remote_settings_are_checked(self):
        path = Path(self.temp.name) / 'remote.json'
        self.assertIsNone(lib.read_remote(path))
        path.write_text(json.dumps({'app': self.REMOTE[0], 'pages': self.REMOTE[1]}))
        self.assertEqual(lib.read_remote(path), self.REMOTE)
        for app, pages in ((self.REMOTE[0], self.REMOTE[0]), ('http://a.b:1', self.REMOTE[1]), (self.REMOTE[0], 'https://x; script-src *')):
            path.write_text(json.dumps({'app': app, 'pages': pages}))
            with self.assertRaises(ValueError):
                lib.read_remote(path)


class OneAddressTests(LibraryCase):
    """The phone reaches the Library at https://<name>/library/ beside Argos, and book pages stay on :8444."""
    REMOTE = ['https://argos.example.ts.net/library', 'https://argos.example.ts.net:8444']
    HOST = 'argos.example.ts.net'
    ORIGIN = 'https://argos.example.ts.net'
    TEXT = [path for path, (_, kind) in lib.STATIC.items() if not kind.startswith('image/')]
    # String pieces in the scripts that start with a slash but are not addresses.
    NOT_ADDRESSES = {'/', '/kitchen/', '/use', '/stop', '/status'}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.one_app, cls.one_pages = lib.make_servers(cls.library, 0, 0, cls.REMOTE)
        for server in (cls.one_app, cls.one_pages):
            threading.Thread(target=server.serve_forever, daemon=True).start()
            cls.addClassCleanup(server.server_close)
            cls.addClassCleanup(server.shutdown)

    def get(self, path, server=None, **headers):
        return self.ask(server or self.one_app, 'GET', path, **{'Host': self.HOST, **headers})

    def post(self, path, origin=None, **headers):
        body = json.dumps({'action': 'save', 'item': SavedTests.ITEM})
        headers = {'Host': self.HOST, 'Origin': origin or self.ORIGIN, 'Content_Type': 'application/json', **headers}
        return self.ask(self.one_app, 'POST', path, body, **headers)[0].status

    def addresses(self, path, body):
        """Every same-site address a served file names, in the form the browser will request."""
        text = body.decode()
        if path == '/app.webmanifest':
            manifest = json.loads(text)
            return [manifest['start_url'], manifest['scope']] + [icon['src'] for icon in manifest['icons']]
        if path.endswith('.js'):
            # A quoted piece starting with a slash, ending at its quote or at a ${...} part.
            return [a for a in re.findall(r'[`\'"](/[^`\'"$\s]*)(?=[`\'"]|\$\{)', text) if a not in self.NOT_ADDRESSES]
        if path.endswith('.css'):
            return re.findall(r'url\(\s*[\'"]?(/[^\'")]*)', text)
        return [a for a in re.findall(r'(?:src|href)="([^"#][^"]*)"', text) if not a.startswith('#')]

    def test_every_file_and_api_works_with_or_without_the_mount_path(self):
        # Tailscale Serve may pass /library/x on unchanged or strip it to /x; both must work.
        for prefix in ('/library', ''):
            for path in lib.STATIC:
                with self.subTest(prefix=prefix, path=path):
                    response, body = self.get(prefix + path)
                    self.assertEqual(response.status, 200)
                    self.assertTrue(body)
                    self.assertIn(f'frame-src {" ".join(self.one_pages.origins)};', response.getheader('Content-Security-Policy'))
            with self.subTest(prefix=prefix, path='/api/library'):
                response, body = self.get(prefix + '/api/library')
                self.assertEqual(response.status, 200, body)
                self.assertEqual(json.loads(body)['pages_origin'], self.REMOTE[1])
            # The route is reached; this test library has no model drive, so it answers as on main.
            response, body = self.get(prefix + '/api/models')
            self.assertEqual((response.status, json.loads(body)['error']), (503, 'The model drive is not set up here.'))
            self.assertEqual(self.get(prefix + '/api/nowhere')[0].status, 404)
            self.assertEqual(self.post(prefix + '/api/state'), 200)
        self.assertEqual(self.api('state')['saved'][0]['path'], 'Hand_pump')

    def test_every_served_address_carries_the_mount_path(self):
        for prefix in ('/library', ''):
            for path in self.TEXT:
                with self.subTest(prefix=prefix, path=path):
                    response, body = self.get(prefix + path)
                    self.assertEqual(response.status, 200)
                    self.assertNotIn(b'__BASE__', body)
                    self.assertNotIn(b'<!--argos-->', body)
                    found = self.addresses(path, body)
                    if path in ('/', '/models'):
                        # The one way back to Argos, which answers at / on the same address.
                        self.assertEqual(body.count(lib.ARGOS_LINK), 1)
                        found.remove('/')
                    self.assertEqual([a for a in found if not a.startswith('/library/')], [])
        self.assertIn(b'fetch(`/library/api/${path}', self.get('/library/app.js')[1])
        self.assertIn(b"fetch('/library/api/models/chat'", self.get('/library/models.js')[1])
        self.assertIn(b'href="/library/models"', self.get('/library/')[1])
        self.assertIn(b'href="/library/"', self.get('/library/models')[1])

    def test_the_bare_mount_path_gains_its_slash(self):
        for path, where in (('/library', '/library/'), ('/library?x=1', '/library/?x=1')):
            response, _ = self.get(path)
            self.assertEqual((response.status, response.getheader('Location')), (308, where))

    def test_loopback_keeps_the_plain_addresses(self):
        for server in (self.app, self.one_app):
            with self.subTest(server=server.origins[-1]):
                for path in self.TEXT:
                    response, body = self.ask(server, 'GET', path)
                    self.assertEqual(response.status, 200)
                    self.assertNotIn(b'/library', body)
                    self.assertNotIn(b'__BASE__', body)
                    self.assertNotIn(b'class="argos"', body)
                    self.assertEqual([a for a in self.addresses(path, body) if a.startswith('/library')], [])
                self.assertIn(b'<script src="/app.js" defer>', self.ask(server, 'GET', '/')[1])
                self.assertIn(b'fetch(`/api/${path}', self.ask(server, 'GET', '/app.js')[1])
        manifest = json.loads(self.ask(self.app, 'GET', '/app.webmanifest')[1])
        self.assertEqual((manifest['start_url'], manifest['scope'], manifest['icons'][0]['src']), ('/', '/', '/icon.png'))
        self.assertEqual(self.app.base, '')
        self.assertEqual(self.app.bases, {})
        self.assertEqual(self.ask(self.app, 'GET', '/library/')[0].status, 404)  # no mount path set up, as on main

    def test_the_port_less_address_is_answered_and_nothing_else(self):
        for host, status in ((self.HOST, 200), ('argos.example.ts.net:8443', 403), ('argos.example.ts.net:8444', 403),
                             ('example.com', 403), ('argos.example.ts.net.example.com', 403)):
            with self.subTest(host=host):
                self.assertEqual(self.get('/library/', Host=host)[0].status, status)
        for origin, status in ((self.ORIGIN, 200), (self.REMOTE[1], 403), ('https://argos.example.ts.net:8443', 403),
                               ('https://argos.example.ts.net:443', 403), ('http://argos.example.ts.net', 403),
                               ('https://example.com', 403), ('null', 403)):
            with self.subTest(origin=origin):
                self.assertEqual(self.post('/library/api/state', origin), status)
        self.assertEqual(self.post('/library/api/state', Host='example.com'), 403)
        self.assertEqual(self.post('/library/api/state', Content_Type='text/plain'), 403)

    def test_book_pages_keep_their_own_origin(self):
        page = f'/content/{WIKI}/Hand_pump'
        response, body = self.get(page, self.one_pages, Host='argos.example.ts.net:8444')
        self.assertEqual(response.status, 200)
        self.assertEqual(response.headers.get_all('Content-Security-Policy')[-1],
                         'frame-ancestors ' + ' '.join(self.one_app.origins))
        self.assertEqual(self.one_app.origins[-1], self.ORIGIN)
        self.assertNotIn(self.REMOTE[1], self.one_app.origins)
        # Book scripts must never run on the Argos and Library address.
        for host in (self.HOST, 'argos.example.ts.net:8443'):
            self.assertEqual(self.get(page, self.one_pages, Host=host)[0].status, 403)
        self.assertEqual(self.get(page)[0].status, 404)
        self.assertEqual(self.get('/library' + page)[0].status, 404)

    def test_remote_settings_may_give_the_app_a_path(self):
        path = Path(self.temp.name) / 'remote-path.json'
        for app in ('https://argos.example.ts.net/library', 'https://argos.example.ts.net/library/',
                    'https://argos.example.ts.net:443/library'):
            path.write_text(json.dumps({'app': app, 'pages': self.REMOTE[1]}))
            with self.subTest(app=app):
                self.assertEqual(lib.read_remote(path), [app, self.REMOTE[1]])
                self.assertEqual(lib.split_address(app), (self.ORIGIN, '/library'))
        self.assertEqual(lib.split_address('https://argos.example.ts.net:8443'), ('https://argos.example.ts.net:8443', ''))
        for app, pages in ((self.REMOTE[0], self.ORIGIN), (self.REMOTE[0], 'https://argos.example.ts.net:443'),
                           (self.REMOTE[0], self.REMOTE[1] + '/books'), ('https://argos.example.ts.net/api', self.REMOTE[1]),
                           ('https://argos.example.ts.net/models', self.REMOTE[1]), ('https://argos.example.ts.net/../x', self.REMOTE[1]),
                           ('https://argos.example.ts.net/library?x=1', self.REMOTE[1]), ('http://argos.example.ts.net/library', self.REMOTE[1]),
                           ('https://argos.example.ts.net/a b', self.REMOTE[1])):
            path.write_text(json.dumps({'app': app, 'pages': pages}))
            with self.subTest(app=app, pages=pages), self.assertRaises(ValueError):
                lib.read_remote(path)


class MirrorTests(unittest.TestCase):
    URL = 'https://lb.download.kiwix.org/zim/other/book.zim'
    MIRROR = 'https://mirror.example/kiwix/zim'

    def setUp(self):
        path = Path(lib.__file__).with_name('fetch-books.py')
        spec = importlib.util.spec_from_file_location('fetch_books', path)
        self.fetch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.fetch)

    def test_mirror_is_tried_first_then_kiwix_for_a_while(self):
        self.assertEqual(self.fetch.source(self.URL, self.MIRROR + '/', 1), [self.MIRROR + '/other/book.zim'])
        self.assertEqual(self.fetch.source(self.URL, self.MIRROR, 2), ['--max-time', '600', self.URL])
        self.assertEqual(self.fetch.source(self.URL, None, 2), [self.URL])

    def fetch_book(self, chunks):
        """Each download call appends one chunk; None means the connection fails with nothing."""
        calls, waits, body = [], [], b''.join(chunk for chunk in chunks if chunk)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / 'zim').mkdir()
            part = Path(folder) / 'zim' / 'book.zim.part'

            def run(command, **_):
                chunk = chunks[len(calls)] if len(calls) < len(chunks) else None
                calls.append(command[-1])
                if chunk:
                    with part.open('ab') as stream:
                        stream.write(chunk)
                if part.exists() and part.stat().st_size == len(body):
                    return
                raise self.fetch.subprocess.CalledProcessError(28, 'curl')

            with mock.patch.object(self.fetch.subprocess, 'run', run), mock.patch.object(self.fetch.time, 'sleep', waits.append), \
                    mock.patch.object(self.fetch, 'published_hash', lambda *_: hashlib.sha256(body).hexdigest()), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                fetcher = self.fetch.Fetcher(folder, [('book.zim', max(len(body), 1), self.URL)], 0, self.MIRROR)
                fetcher.book(fetcher.rows[0])
            return calls, waits, 'zim/book.zim' in fetcher.known

    def test_many_stalls_with_progress_still_finish_on_the_mirror(self):
        calls, waits, ready = self.fetch_book([b'x' * 2000] * 12)
        self.assertTrue(ready)
        self.assertEqual(calls[:3], [self.MIRROR + '/other/book.zim', self.URL, self.MIRROR + '/other/book.zim'])
        self.assertEqual(waits, [15] * 11)

    def test_dead_source_gives_up(self):
        calls, waits, ready = self.fetch_book([])
        self.assertFalse(ready)
        self.assertEqual((len(calls), waits[-1]), (8, 600))


class ShelfTests(unittest.TestCase):
    def test_current_and_proposed_books_land_on_the_right_shelf(self):
        expected = {
            'wikipedia_en_all': 'encyclopedia', 'wikipedia_en_medicine': 'health', 'wikipedia_fr_all': 'words',
            'wikihow_en_maxi': 'howto', 'ifixit_en_all': 'repair', 'diy.stackexchange.com_en_all': 'repair',
            'cooking.stackexchange.com_en_all': 'kitchen', 'gutenberg_en_lcc-s': 'land', 'gutenberg_en_lcc-r': 'health',
            'gutenberg_en_all': 'books', 'maps_en_united-states-of-america': 'places', 'stackoverflow.com_en_all': 'computing',
            'khanacademy_en_all': 'watch', 'ted_mul_all': 'watch', 'mdwiki_en_all': 'health', 'libretexts.org_en_med': 'health',
            'libretexts.org_en_phys': 'science', 'survivorlibrary.com_en_all': 'books', 'devdocs_en_python': 'computing',
            'zimgit-water_en': 'howto', 'zimgit-medicine_en': 'health', 'something_new': 'more',
        }
        for name, shelf in expected.items():
            with self.subTest(name=name):
                self.assertEqual(next(k for k, _, _, p in lib.SHELVES if p is not None and lib.re.search(p, name)), shelf)


if __name__ == '__main__':
    unittest.main()
