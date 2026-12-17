"""Offline tests for the archive lookup tool. No Kiwix server or archive is used."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
from urllib.error import HTTPError
from urllib.parse import quote, unquote

TOOL_DIR = Path(__file__).resolve().parents[1] / 'scripts/offline_archive'
sys.path.insert(0, str(TOOL_DIR))
try:
    _SPEC = importlib.util.spec_from_file_location('offline_kiwix_mcp', TOOL_DIR / 'offline-kiwix-mcp.py')
    kiwix = importlib.util.module_from_spec(_SPEC)
    _SPEC.loader.exec_module(kiwix)
finally:
    sys.path.remove(str(TOOL_DIR))

WIKI = 'wikipedia_en_all_maxi_2026-08'
MED = 'wikipedia_en_medicine_nopic_2026-10'
IFIXIT = 'ifixit_en_all_2025-12'
MAP = 'maps_en_united-states-of-america_2026-06'
PHET = 'phet_en_all_2026-11'
TALKS = 'ted_mul_ted-ed_2026-09'
BOOKS = [{'slug': slug, 'name': name, 'title': title, 'language': 'eng,spa' if slug == TALKS else 'eng',
          'full_text_index': slug not in (MAP, PHET),
          'article_count': 5, 'archive_file': f'/mnt/argos-archive/zim/{slug}.zim'}
         for slug, name, title in ((WIKI, 'wikipedia_en_all', 'Wikipedia'),
                                   (MED, 'wikipedia_en_medicine', 'WikiMed'),
                                   (IFIXIT, 'ifixit_en_all', 'iFixit in English'),
                                   (MAP, 'maps_en_usa', 'United States of America'),
                                   (PHET, 'phet_en_all', 'PhET Interactive Simulations'),
                                   (TALKS, 'ted_mul_ted-ed', 'TED ted-ed'))]


def results_page(rows):
    items = ''.join(f'<li><a href="/content/{book}/{quote(path)}">{title}</a><cite>snippet {title}</cite></li>'
                    for book, path, title in rows)
    return f'<div class="results"><ul>{items}</ul></div>'.encode()


BROKEN = object()


class FakeKiwix:
    def __init__(self, pages=None, searches=None, counts=None, titles=None):
        self.pages, self.searches, self.counts = pages or {}, searches or {}, counts or {}
        self.titles, self.title_queries = titles or {}, []
        self.queries, self.counted = [], []

    def fetch(self, path, params=None, limit=0):
        if path == '/search':
            values = dict(params)
            if TALKS in [v for k, v in params if k == 'books.name']:
                raise HTTPError(path, 400, 'Two or more languages', None, None)
            if values['pageLength'] == '1':
                self.counted.append(values['pattern'])
                total = self.counts.get(values['pattern'], 0)
                return f'<div class="header">Results 1-1 of {total:,} for "x"</div>'.encode()
            self.queries.append(values['pattern'])
            return results_page(self.searches.get(values['pattern'], []))
        if path == '/suggest':
            values = dict(params)
            self.title_queries.append((values['content'], values['term']))
            if self.titles is BROKEN:
                raise HTTPError(path, 500, 'Broken', None, None)
            words = values['term'].lower().split()
            rows = [{'kind': 'path', 'path': p, 'value': t} for b, p, t in self.titles
                    if b == values['content'] and all(w in t.lower() for w in words)][:int(values['count'])]
            return json.dumps(rows + [{'kind': 'pattern', 'value': values['term']}]).encode()
        key = unquote(path[len('/content/'):])
        if key not in self.pages:
            raise HTTPError(path, 404, 'Not Found', None, None)
        return self.pages[key].encode()


class ToolCase(unittest.TestCase):
    def use(self, **kwargs):
        fake = FakeKiwix(**kwargs)
        for name, value in (('fetch', fake.fetch), ('book_catalog', lambda: [dict(b) for b in BOOKS])):
            patcher = mock.patch.object(kiwix, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        return fake

    def call(self, name, **args):
        result = kiwix.call_tool(name, args)
        self.assertEqual(json.loads(result['content'][0]['text']), result['structuredContent'])
        return result['structuredContent']


class ReadArgumentTests(ToolCase):
    def setUp(self):
        self.use(pages={f'{WIKI}/Bloomery': '<h1>Bloomery</h1><p>A furnace.</p>',
                        f'{WIKI}/Seed_saving': '<p>Keep seed dry.</p>'},
                 searches={'Afridev': [(IFIXIT, 'Device/Afridev', 'Afridev')]})

    def test_argument_names_seen_in_transcripts_all_open_the_article(self):
        for args in ({'book_slug': WIKI}, {'book': WIKI}, {'book_slug': WIKI, 'slug': WIKI},
                     {'book_slug': WIKI, 'book': WIKI}, {'book': WIKI + '.zim'},
                     {'archive_file': f'/mnt/argos-archive/zim/wikipedia/{WIKI}.zim'},
                     {'book': f'zim/wikipedia/{WIKI}.zim'}, {'book': 'wikipedia_en_all'}):
            with self.subTest(args=args):
                value = self.call('read', article_path='Bloomery', **args)
                self.assertEqual(value['book_slug'], WIKI)
                self.assertIn('A furnace.', value['text'])

    def test_search_result_fields_are_accepted_by_read_schema(self):
        read = next(t for t in kiwix.TOOLS if t['name'] == 'read')['inputSchema']
        self.assertLessEqual({'book_slug', 'article_path'}, set(read['properties']))
        self.assertEqual(read['required'], ['article_path'])

    def test_conflicting_or_ambiguous_books_are_rejected_with_choices(self):
        with self.assertRaisesRegex(ValueError, 'different books'):
            self.call('read', article_path='Bloomery', book_slug=WIKI, book=MED)
        with self.assertRaisesRegex(ValueError, f'more than one book.*{WIKI}.*{MED}'):
            self.call('read', article_path='Bloomery', book='wikipedia')
        with self.assertRaisesRegex(ValueError, 'book_slug is required'):
            self.call('read', article_path='Bloomery')

    def test_spaces_in_a_title_are_retried_as_underscores(self):
        self.assertEqual(self.call('read', article_path='Seed saving', book=WIKI)['article_path'], 'Seed_saving')

    def test_missing_article_names_the_closest_path(self):
        with self.assertRaisesRegex(ValueError, 'Device/Afridev'):
            self.call('read', article_path='Afridev', book_slug=IFIXIT)

    def test_unsafe_paths_stay_blocked(self):
        for path in ('../secret', 'a/../../b', 'a\\b', '%2e%2e/x', ''):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.call('read', article_path=path, book_slug=WIKI)


class PagingTests(ToolCase):
    def long_article(self):
        paragraphs = [f'Paragraph {n} says "keep {n} litres" in reserve – désinfecté.' for n in range(1500)]
        middle = ''.join(f'<p>{p}</p>' for p in paragraphs[:700])
        rest = ''.join(f'<p>{p}</p>' for p in paragraphs[700:])
        return paragraphs, f'<h1>Reserve</h1>{middle}<h2>Second part</h2>{rest}'

    def test_pages_join_to_the_whole_article_and_fit_the_agent_limit(self):
        paragraphs, body = self.long_article()
        self.use(pages={f'{WIKI}/Reserve': body})
        offset, text, pages = 0, '', 0
        while offset is not None:
            value = self.call('read', book_slug=WIKI, article_path='Reserve', offset=offset)
            # The agent receives the payload escaped once more inside its envelope.
            self.assertLess(kiwix.escaped_size(value), 14_000)
            self.assertEqual(value['offset'], len(text))
            text, offset, pages = text + value['text'], value['next_offset'], pages + 1
            self.assertEqual('note' in value, offset is not None)
        self.assertGreater(pages, 3)
        self.assertEqual(len(text), value['total_chars'])
        for paragraph in paragraphs:
            self.assertIn(paragraph, text)

    def test_section_opens_at_its_heading_and_explicit_offset_wins(self):
        _, body = self.long_article()
        self.use(pages={f'{WIKI}/Reserve': body})
        first = self.call('read', book_slug=WIKI, article_path='Reserve')
        self.assertEqual([s['title'] for s in first['sections']], ['Reserve', 'Second part'])
        second = self.call('read', book_slug=WIKI, article_path='Reserve', section='second PART')
        self.assertTrue(second['text'].startswith('## Second part\nParagraph 700 '))
        after = self.call('read', book_slug=WIKI, article_path='Reserve', section='Second part',
                          offset=second['next_offset'])
        self.assertEqual(after['offset'], second['next_offset'])
        with self.assertRaisesRegex(ValueError, 'Sections: Reserve; Second part'):
            self.call('read', book_slug=WIKI, article_path='Reserve', section='absent')

    def test_offset_past_the_end_is_an_error(self):
        self.use(pages={f'{WIKI}/Short': '<p>Short text.</p>'})
        with self.assertRaisesRegex(ValueError, 'offset must be'):
            self.call('read', book_slug=WIKI, article_path='Short', offset=999)

    def test_many_headings_leave_room_for_text(self):
        body = ''.join(f'<h2>Heading number {n} with a long descriptive title</h2><p>Body {n}.</p>' for n in range(400))
        self.use(pages={f'{WIKI}/Many': body})
        value = self.call('read', book_slug=WIKI, article_path='Many')
        self.assertLessEqual(len(value['sections']), kiwix.MAX_SECTIONS)
        self.assertGreater(len(value['text']), 6_000)
        self.assertLess(kiwix.escaped_size(value), 14_000)


class ArticleTextTests(unittest.TestCase):
    def text(self, body):
        parser = kiwix.ArticleText()
        parser.feed(body)
        parser.close()
        return parser.text()

    def test_table_cells_stay_apart(self):
        self.assertEqual(self.text('<table><tr><th>Age</th><th>Dose</th></tr><tr><td>Adult</td><td>2</td>'
                                   '<td>500 mg</td></tr></table><p>After</p>'),
                         'Age | Dose\nAdult | 2 | 500 mg\nAfter')

    def test_empty_cells_hold_their_column(self):
        self.assertEqual(self.text('<table><tr><td>14 AWG</td><td></td><td>15 A</td></tr></table>'),
                         '14 AWG | | 15 A')

    def test_blocks_inside_a_cell_do_not_merge_words(self):
        self.assertEqual(self.text('<tr><td><p>Wash</p><p>hands</p></td><td><ul><li>Dry</li></ul></td></tr>'),
                         'Wash hands | Dry')

    def test_exponents_and_fractions_keep_their_meaning(self):
        self.assertEqual(self.text('<p>10<sup>3</sup> per m<sup>2</sup>, 10<sup>-6</sup></p>'),
                         '10^3 per m^2, 10^-6')
        self.assertEqual(self.text('<p>Add 1<sup>1</sup>/<sub>2</sub> cups</p>'), 'Add 1 1/2 cups')
        self.assertEqual(self.text('<p>Boil it.<sup class="reference">[1]</sup> 1<sup>st</sup> step</p>'),
                         'Boil it.[1] 1st step')

    def test_adjacent_blocks_and_hidden_content(self):
        self.assertEqual(self.text('<div>Do not</div><div>enter</div><nav>menu<div>x</div></nav>'
                                   '<script>bad()</script><p>one\n two</p>'), 'Do not\nenter\none two')


class SearchTests(ToolCase):
    QUESTION = 'How do I replace the pump rod on an Afridev hand pump?'
    GUIDE = (IFIXIT, 'Guide/Afridev+Pump+Rod+Replacement/16183', 'Afridev Pump Rod Replacement')

    def test_question_with_no_match_is_retried_as_keywords(self):
        fake = self.use(searches={'replace pump rod Afridev hand': [self.GUIDE]})
        value = self.call('search', query=self.QUESTION)
        self.assertEqual(fake.queries, [self.QUESTION, 'replace pump rod Afridev hand'])
        self.assertEqual(value['results'][0]['article_path'], self.GUIDE[1])
        self.assertEqual(value['results'][0]['book_slug'], IFIXIT)

    def test_question_blends_both_rankings_without_repeats(self):
        a, b, c = ((WIKI, name, name) for name in 'ABC')
        self.use(searches={'Which wild mushrooms are safe?': [a, b], 'wild mushrooms safe': [c, a]})
        value = self.call('search', query='Which wild mushrooms are safe?')
        self.assertEqual([r['article_path'] for r in value['results']], ['A', 'C', 'B'])

    def test_plain_keywords_run_once_when_they_match(self):
        fake = self.use(searches={'burn first aid': [(WIKI, f'Burn{n}', 'Burn') for n in range(3)]})
        self.call('search', query='burn first aid')
        self.assertEqual((fake.queries, fake.counted), (['burn first aid'], []))

    def test_dead_end_keeps_the_rarest_words_and_discloses_the_rest(self):
        # 'hand' is absent from the guide, so both full queries find nothing useful.
        fake = self.use(searches={'pump rod Afridev': [self.GUIDE],
                                  'replace pump rod Afridev hand': [(WIKI, 'India_Mark_II', 'India Mark II')]},
                        counts={'replace': 900_000, 'pump': 80_000, 'rod': 60_000, 'Afridev': 12, 'hand': 2_000_000})
        value = self.call('search', query=self.QUESTION)
        self.assertEqual(fake.queries[-1], 'pump rod Afridev')
        self.assertEqual(value['results'][0]['article_path'], self.GUIDE[1])
        self.assertIn('ignore: replace, hand.', value['note'])

    def test_page_matching_every_word_outranks_a_relaxed_match(self):
        self.use(searches={'solar battery polarity fuse': [(WIKI, 'Exact', 'Exact')],
                           'solar polarity fuse': [(WIKI, 'Loose', 'Loose')]},
                 counts={'solar': 5, 'battery': 900, 'polarity': 3, 'fuse': 4})
        value = self.call('search', query='solar battery polarity fuse')
        self.assertEqual([r['article_path'] for r in value['results']], ['Exact', 'Loose'])

    def test_no_match_stops_after_bounded_attempts(self):
        fake = self.use()
        value = self.call('search', query='one1 two2 three3 four4 five5 six6 seven7')
        self.assertEqual(value['results'], [])
        self.assertLessEqual(len(fake.queries), 4)
        self.assertLessEqual(len(fake.counted), kiwix.MAX_RANKED_TERMS)
        self.assertIn('NOT FOUND', value['note'])

    def unrenderable(self, broken, total=40):
        """A Kiwix that answers 500 whenever a listed result is in broken."""
        def fetch(path, params=None, limit=0):
            values = dict(params)
            first, size = int(values['start']), int(values['pageLength'])
            shown = range(first, min(first + size, total + 1))
            if broken & set(shown):
                raise HTTPError(path, 500, 'Unclosed tag', None, None)
            rows = results_page([(IFIXIT, f'Page_{n}', f'Page {n}') for n in shown])
            return f'<div class="header">Results {first}-9 of {total}</div>'.encode() + rows
        patcher = mock.patch.object(kiwix, 'fetch', fetch)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_one_unrenderable_result_does_not_lose_the_others(self):
        self.use()
        self.unrenderable({7})
        rows = kiwix.run_query('pump', [BOOKS[2]])
        self.assertEqual([r['article_path'] for r in rows], [f'Page_{n}' for n in range(1, 41) if n != 7])

    def test_count_survives_an_unrenderable_first_result(self):
        self.use()
        self.unrenderable({1})
        self.assertEqual(kiwix.match_count('pump', [BOOKS[2]]), 40)

    def test_a_server_fault_is_not_reported_as_no_match(self):
        self.use()
        self.unrenderable(set(range(1, 100)), total=99)
        with self.assertRaises(HTTPError):
            kiwix.run_query('pump', [BOOKS[2]])

    def test_index_pages_are_not_offered_as_sources(self):
        keep = 'questions/12/how-to-store-water'
        self.use(searches={'store water': [(WIKI, p, p) for p in (
            'questions/tagged/water_page=2', 'questions_page=5', 'tags_page=3', 'users/9/x', keep)]})
        self.assertEqual([r['article_path'] for r in self.call('search', query='store water')['results']], [keep])

    def test_negation_is_kept(self):
        self.assertEqual(kiwix.keyword_query("Why won't my generator start without fuel?"),
                         "won't generator start without fuel")

    def test_language_names_and_book_aliases(self):
        self.use(searches={'bleach': [(WIKI, 'Bleach', 'Bleach')]})
        for args in ({'language': 'en'}, {'language': 'English'}, {'language': 'eng'}, {'book': 'wikipedia_en_all'}):
            with self.subTest(args=args):
                self.assertEqual(len(self.call('search', query='bleach', **args)['results']), 1)

    def test_result_has_a_link_a_person_can_open_locally(self):
        self.use(searches={'pump': [self.GUIDE]})
        self.assertEqual(self.call('search', query='pump')['results'][0]['view_url'],
                         f'http://127.0.0.1:8080/viewer#{IFIXIT}/Guide/Afridev%2BPump%2BRod%2BReplacement/16183')

    def test_largest_result_list_fits_the_agent_limit(self):
        rows = [(WIKI, f'{n}-' + 'long-path' * 20, 'Title ' * 120) for n in range(20)]
        self.use(searches={'water': rows})
        value = self.call('search', query='water', limit=10)
        self.assertEqual(len(value['results']), 10)


class TitleTests(ToolCase):
    TITLES = [(MAP, 'search/City of Madison, Wisconsin', 'City of Madison, Wisconsin'),
              (MAP, 'search/Water Island', 'Water Island'),
              (PHET, 'circuit-dc_en.html', 'Circuit Construction Kit: DC'),
              (TALKS, 'water-safe', 'When is water safe to drink?'),
              (TALKS, 'earth-water', 'Where did Earth&apos;s water come from?')]

    def test_a_named_book_without_word_search_is_matched_by_title(self):
        fake = self.use(titles=self.TITLES)
        for book, query, path in ((MAP, 'map of Madison Wisconsin', 'search/City of Madison, Wisconsin'),
                                  (MAP, 'Where is Madison, Wisconsin?', 'search/City of Madison, Wisconsin'),
                                  (PHET, 'circuit', 'circuit-dc_en.html'), (TALKS, 'water safe', 'water-safe')):
            with self.subTest(query=query):
                value = self.call('search', query=query, book_slug=book)
                self.assertEqual([r['article_path'] for r in value['results']], [path])
                self.assertIn('do not cite', value['note'])
        self.assertEqual(fake.queries, [])
        rows = self.call('search', query='Earth water', book_slug=TALKS)['results']
        self.assertEqual(rows[0]['article_title'], "Where did Earth's water come from?")
        self.assertEqual(rows[0]['view_url'], f'http://127.0.0.1:8080/viewer#{TALKS}/earth-water')

    def test_words_are_tried_singly_only_in_a_named_book(self):
        self.use(titles=self.TITLES)
        value = self.call('search', query='circuit resistance simulation', book_slug=PHET)
        self.assertEqual([r['article_path'] for r in value['results']], ['circuit-dc_en.html'])
        self.assertIn('No title held every word', value['note'])
        self.assertNotIn('title_matches', self.call('search', query='circuit resistance simulation'))

    def test_a_named_book_with_no_match_says_where_to_browse(self):
        self.use(titles=self.TITLES)
        value = self.call('search', query='tourniquet', book_slug=PHET)
        self.assertEqual(value['results'], [])
        self.assertIn(f'/viewer#{PHET}', value['note'])

    def test_general_search_lists_titles_apart_from_the_sources(self):
        found = [(WIKI, f'Water_{n}', 'Water') for n in range(5)]
        self.use(searches={'water': found}, titles=self.TITLES)
        value = self.call('search', query='water')
        self.assertEqual([r['article_path'] for r in value['results']], [p for _, p, _ in found])
        self.assertEqual([r['article_path'] for r in value['title_matches']], ['water-safe', 'earth-water'])
        self.assertIn('do not cite', value['title_matches_note'])

    def test_places_are_listed_only_when_a_map_is_asked_for(self):
        fake = self.use(titles=self.TITLES)
        self.assertNotIn('title_matches', self.call('search', query='Madison Wisconsin'))
        self.assertNotIn(MAP, [book for book, _ in fake.title_queries])
        value = self.call('search', query='street map of Madison Wisconsin')
        self.assertEqual([r['book_slug'] for r in value['title_matches']], [MAP])

    def test_other_languages_and_word_searches_in_one_book_get_no_titles(self):
        self.use(searches={'water': [(WIKI, 'Water', 'Water')]}, titles=self.TITLES)
        self.assertNotIn('title_matches', self.call('search', query='water', book_slug=WIKI))

    def test_a_title_fault_never_costs_the_word_results(self):
        self.use(searches={'water': [(WIKI, 'Water', 'Water')]}, titles=BROKEN)
        value = self.call('search', query='water')
        self.assertEqual(len(value['results']), 1)
        self.assertNotIn('title_matches', value)

    def test_missing_page_in_such_a_book_names_the_closest_path(self):
        self.use(titles=self.TITLES)
        with self.assertRaisesRegex(ValueError, 'Closest article_path values: water-safe'):
            self.call('read', article_path='water safe', book_slug=TALKS)


class CoreGuideTests(ToolCase):
    def setUp(self):
        self.use()
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / 'core/water').mkdir(parents=True)
        (self.root / 'core/water/safe.md').write_text('# Safe water\nBoil it.\n## Storage\nCover it.\n', encoding='utf-8')
        (self.root / 'secret.md').write_text('private', encoding='utf-8')
        (self.root / 'core/notes.txt').write_text('not a guide', encoding='utf-8')
        patcher = mock.patch.object(kiwix, 'ROOT', self.root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_every_path_form_seen_in_transcripts_opens_the_guide(self):
        for path in ('core/water/safe.md', '/archive/core/water/safe.md', '../../../../core/water/safe.md',
                     f'{self.root.as_posix()}/core/water/safe.md'):
            with self.subTest(path=path):
                value = self.call('read', article_path=path)
                self.assertIn('Boil it.', value['text'])
                self.assertEqual(value['source_citation'], '/archive/core/water/safe.md')
                self.assertEqual(value['article_title'], 'Safe water')

    def test_section_and_line_start_points(self):
        for args in ({'section': 'Storage'}, {'line': 3}, {'from': 3}):
            with self.subTest(args=args):
                self.assertTrue(self.call('read', article_path='core/water/safe.md', **args)['text'].startswith('## Storage'))
        with self.assertRaisesRegex(ValueError, 'line must be'):
            self.call('read', article_path='core/water/safe.md', line=99)

    def test_nothing_outside_core_markdown_can_be_read(self):
        for path in ('core/../secret.md', '/archive/core/../secret.md', '/archive/secret.md', '../secret.md',
                     f'{self.root.as_posix()}/secret.md', 'core/notes.txt', 'core//water/safe.md',
                     'core/..\\secret.md', '/etc/passwd', 'core/water/missing.md'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.call('read', article_path=path)

    def test_link_out_of_core_is_refused(self):
        try:
            (self.root / 'core/link.md').symlink_to(self.root / 'secret.md')
        except OSError:
            self.skipTest('symbolic links are unavailable')
        with self.assertRaisesRegex(ValueError, 'not safe'):
            self.call('read', article_path='core/link.md')


if __name__ == '__main__':
    unittest.main()
