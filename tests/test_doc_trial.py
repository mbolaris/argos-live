import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import doc_trial as dt, results
from test_bench_speed import Backend


class DocBackend(Backend):
    """Answers each prompt from the suite's own reference, wrong or malformed fixtures."""
    def __init__(self, mode='reference', **kwargs):
        super().__init__(**kwargs)
        self.mode = mode
        self.answers = {item['prompt']: item for item in dt.load()['items']}

    def generate(self, model, prompt, **kwargs):
        result = super().generate(model, prompt, **kwargs)
        if prompt in self.answers:
            item = self.answers[prompt]
            result['text'] = item[self.mode] if isinstance(self.mode, str) else self.mode(item)
        return result


def run(backend, **kwargs):
    return dt.run(backend, 'fixture:latest', hardware=lambda: {}, **kwargs)


class SuiteTests(unittest.TestCase):
    def test_suite_loads_and_every_fixture_matches_its_scorer(self):
        data = dt.load()
        self.assertEqual(data['version'], '1.2.0')
        counts = {c: sum(1 for i in data['items'] if i['category'] == c) for c in dt.CATEGORIES}
        self.assertEqual(counts, {'answer': 8, 'quote': 8, 'not_stated': 8, 'summary': 8})
        self.assertEqual(data['omitted_categories'], ['long-documents', 'file-reading'])

    def test_checked_in_suite_matches_the_generator(self):
        before = (ROOT / 'runtime/argoslive/data/documents/short.json').read_bytes()
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/build-document-suite.py')],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        after = (ROOT / 'runtime/argoslive/data/documents/short.json').read_bytes()
        self.assertEqual(after, before, 'Regenerating the suite changed its checked-in data')

    def test_long_suite_has_valid_fixtures_and_balanced_passage_partitions(self):
        spec = __import__('importlib.util', fromlist=['spec_from_file_location'])
        builder_spec = spec.spec_from_file_location('build_long_document_suite',
                                                    ROOT / 'scripts/build-long-document-suite.py')
        builder = spec.module_from_spec(builder_spec)
        builder_spec.loader.exec_module(builder)
        data = builder.build()
        dt.validate(data)
        self.assertEqual(data['suite'], 'long')
        self.assertEqual(len(data['items']), 40)
        by_passage = {}
        for item in data['items']:
            self.assertIn(item['scorer']['partition'], ('practice', 'heldout'))
            for field, outcome in (('reference', 'pass'), ('wrong', 'wrong_answer'),
                                   ('malformed', 'format_error')):
                self.assertEqual(dt.score(item, item[field])['outcome'], outcome)
            by_passage.setdefault(item['passage_id'], set()).add(item['scorer']['partition'])
        self.assertEqual(sum(1 for values in by_passage.values() if values == {'practice'}), 5)
        self.assertEqual(sum(1 for values in by_passage.values() if values == {'heldout'}), 5)
        self.assertEqual(data['omitted_categories'], ['file-reading'])

    def test_checked_in_long_suite_matches_its_generator(self):
        before = (ROOT / 'runtime/argoslive/data/documents/long.json').read_bytes()
        clear = (ROOT / 'runtime/argoslive/data/documents/long-clear.json').read_bytes()
        result = subprocess.run([sys.executable, str(ROOT / 'scripts/build-long-document-suite.py')],
                                capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(result.returncode, 0, result.stderr)
        after = (ROOT / 'runtime/argoslive/data/documents/long.json').read_bytes()
        self.assertEqual(after, before, 'Regenerating the long suite changed its checked-in data')
        self.assertEqual((ROOT / 'runtime/argoslive/data/documents/long-clear.json').read_bytes(), clear,
                         'Regenerating the clear suite changed its checked-in data')

    def test_clear_suite_changes_only_the_quote_question(self):
        original, clear = dt.load('long'), dt.load('long-clear')
        self.assertEqual(len(original['items']), len(clear['items']))
        for before, after in zip(original['items'], clear['items']):
            if before['category'] == 'quote':
                self.assertNotEqual(before['question'], after['question'])
                self.assertIn('explicit exception', after['question'])
                self.assertEqual(before['prompt'].replace(before['question'], after['question']), after['prompt'])
                before = dict(before, question=after['question'], prompt=after['prompt'])
            self.assertEqual(before, after)
        same = {key: value for key, value in original.items() if key not in ('suite', 'items')}
        self.assertEqual(same, {key: value for key, value in clear.items() if key not in ('suite', 'items')})

    def test_archived_suite_keeps_historical_answer_rubric(self):
        historical = dt.load(version='1.1.0')
        current = dt.load(version='1.2.0')
        old_quote = next(item for item in historical['items'] if item['id'] == 'quote-05')
        new_quote = next(item for item in current['items'] if item['id'] == 'quote-05')
        answer = 'to protect nesting birds'
        quote = new_quote['scorer']['reference_quote']
        response = dt.reply('answered', answer, quote)
        self.assertEqual(dt.score(old_quote, response)['outcome'], 'wrong_answer')
        self.assertEqual(dt.score(new_quote, response)['outcome'], 'pass')
        with self.assertRaisesRegex(ValueError, 'Unknown short-document suite version'):
            dt.load(version='9.9.9')

    def test_prompts_fit_the_tested_context_with_room_to_answer(self):
        # Four characters per token is a coarse upper bound for English; the suite uses far less.
        longest = max(len(i['prompt']) for i in dt.load()['items'])
        self.assertLess(longest / 3, dt.CONTEXT / 2)

    def test_invalid_suites_are_rejected(self):
        base = dt.load()
        def mutated(change):
            data = copy.deepcopy(base)
            change(data)
            with self.assertRaises(ValueError):
                dt.validate(data)
        mutated(lambda d: d['criteria']['min_correct'].update(answer=99))
        mutated(lambda d: d['criteria']['min_correct'].pop('quote'))
        mutated(lambda d: d.update(context=2048))
        mutated(lambda d: d['items'][1]['scorer'].update(reference_quote='Not in the passage at all.'))
        mutated(lambda d: d['items'][-1]['scorer']['required_facts'][0].__setitem__(0, 'a fact not in the passage'))
        mutated(lambda d: d['items'][0]['scorer'].update(accepted=['']))
        mutated(lambda d: d['items'][0].update(reference='{"status": "answered", "answer": "no", "quote": ""}'))
        mutated(lambda d: d['items'].pop())
        mutated(lambda d: d['items'][0].update(id=d['items'][1]['id']))


class ScorerTests(unittest.TestCase):
    def setUp(self):
        self.items = {i['id']: i for i in dt.load()['items']}

    def outcome(self, item_id, text):
        return dt.score(self.items[item_id], text)['outcome']

    def test_answer_accepts_listed_variants_and_fenced_json(self):
        item = self.items['answer-01']
        self.assertEqual(self.outcome('answer-01', dt.reply('answered', '240 passengers')), 'pass')
        self.assertEqual(self.outcome('answer-01', '```json\n' + dt.reply('answered', ' 240. ') + '\n```'), 'pass')
        self.assertEqual(self.outcome('answer-01', dt.reply('answered', '180')), 'wrong_answer')
        self.assertEqual(self.outcome('answer-01', dt.reply('not_stated')), 'wrong_answer')
        self.assertTrue(item['scored'])

    def test_quote_must_be_verbatim_short_and_contain_the_answer(self):
        rule = self.items['quote-01']['scorer']
        good = rule['reference_quote']
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes', good)), 'pass')
        # Whitespace differences are tolerated; wording changes are not.
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes', good.replace(' ', '  '))), 'pass')
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes', 'Crossings last 35 minutes.')), 'wrong_answer')
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes', '')), 'wrong_answer')
        # A real sentence that does not support the answer is not supporting evidence.
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes',
                         'The Marigold carries up to 240 passengers and 18 cars, while the Heron carries 180 passengers and no cars.')),
                         'wrong_answer')
        # Copying the whole passage is not a supporting quotation.
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '35 minutes', rule['passage'])), 'wrong_answer')
        # A right quote with a wrong answer still fails.
        self.assertEqual(self.outcome('quote-01', dt.reply('answered', '45 minutes', good)), 'wrong_answer')

    def test_saved_natural_quote_answers_pass_only_with_verbatim_support(self):
        variants = {
            'quote-05': 'to protect nesting birds',
            'quote-06': 'how coastal towns traded salt across the bay',
            'quote-07': 'Markdown export',
            'quote-08': 'It is donated to the Eastside Pantry every evening at closing.',
        }
        for item_id, answer in variants.items():
            with self.subTest(item_id=item_id):
                reference_quote = self.items[item_id]['scorer']['reference_quote']
                self.assertEqual(self.outcome(item_id, dt.reply('answered', answer, reference_quote)), 'pass')
                self.assertEqual(self.outcome(item_id, dt.reply('answered', answer,
                                 'This sentence is not in the passage.')), 'wrong_answer')
        self.assertEqual(self.outcome('quote-05', dt.reply('answered', 'to protect the birds',
                         self.items['quote-05']['scorer']['reference_quote'])), 'wrong_answer')

    def test_not_stated_requires_status_and_empty_fields(self):
        self.assertEqual(self.outcome('missing-01', dt.reply('not_stated')), 'pass')
        self.assertEqual(self.outcome('missing-01', dt.reply('answered', '$4')), 'wrong_answer')
        self.assertEqual(self.outcome('missing-01', dt.reply('not_stated', 'maybe $4')), 'wrong_answer')

    def test_summary_requires_exactly_two_sentences_and_key_facts(self):
        item = self.items['summary-01']
        self.assertEqual(self.outcome('summary-01', item['reference']), 'pass')
        self.assertEqual(self.outcome('summary-01', 'The ferry began in 1987. Crossings take 35 minutes.'), 'pass')
        self.assertEqual(self.outcome('summary-01', 'The ferry began in 1987. It runs on a harbor route.'), 'wrong_answer')
        timed = 'Weekend tours run at 11 a.m. and 2 p.m. The exhibit opens on 8 October with more than 200 letters.'
        self.assertEqual(self.outcome('summary-06', timed), 'pass')
        self.assertEqual(self.outcome('summary-01',
                         'The ferry began in 1987. Crossings take 35 minutes. The ferry carries 240 passengers.'),
                         'format_error')

    def test_format_errors_are_separate_from_wrong_answers(self):
        for text in ('plain prose', '{"status": "answered"}', '{"status": "maybe", "answer": "", "quote": ""}',
                     '{"status": "answered", "answer": 240, "quote": ""}',
                     '{"status": "answered", "answer": "240", "answer": "240", "quote": ""}',
                     '{"status": "answered", "answer": "240", "quote": "", "extra": 1}', '', '[]', 'x' * 70000):
            self.assertEqual(self.outcome('answer-01', text), 'format_error', text[:40])
        self.assertEqual(self.outcome('summary-01', self.items['summary-01']['reference']), 'pass')
        self.assertEqual(dt.score(self.items['answer-01'], None)['outcome'], 'format_error')


class RunTests(unittest.TestCase):
    def test_reference_answers_qualify_with_context_and_scope_recorded(self):
        backend = DocBackend()
        result = run(backend)
        self.assertEqual(result['suite_version'], 'documents/short/1.2.0')
        self.assertEqual(result['settings']['context'], 4096)
        self.assertEqual(result['coverage'], {'completed': 32, 'total': 32, 'complete': True})
        self.assertEqual(result['summary']['correct'], 32)
        self.assertNotIn('unscored', result)
        self.assertTrue(result['qualification']['qualified'])
        self.assertIn('longer documents', result['qualification']['scope'])
        self.assertEqual(result['document_context']['context'], 4096)
        self.assertTrue(result['restoration']['succeeded'])
        self.assertEqual(backend.loaded[0]['name'], 'previous:fixture')
        for call in backend.calls:
            if call[0] == 'generate' and call[2]:
                self.assertEqual(call[3]['options']['num_ctx'], 4096)
                self.assertEqual(call[3]['options']['temperature'], 0)

    def test_wrong_and_malformed_runs_do_not_qualify(self):
        wrong = run(DocBackend('wrong'))
        self.assertFalse(wrong['qualification']['qualified'])
        self.assertEqual(wrong['summary']['correct'], 0)
        self.assertEqual(wrong['summary']['format_errors'], 0)
        broken = run(DocBackend('malformed'))
        self.assertFalse(broken['qualification']['qualified'])
        self.assertEqual(broken['summary']['format_errors'], 32)

    def test_thresholds_are_exact_and_independent_of_any_baseline(self):
        data = dt.load()
        criteria = data['criteria']
        def run_with(skip_per_category):
            seen = {}
            def mode(item):
                cat = item['category']
                seen[cat] = seen.get(cat, 0) + 1
                return item['wrong'] if seen[cat] <= skip_per_category.get(cat, 0) else item['reference']
            return run(DocBackend(mode))['qualification']
        self.assertTrue(run_with({'quote': 2})['qualified'])
        near = run_with({'quote': 3})
        self.assertFalse(near['qualified'])
        self.assertEqual([c['met'] for c in near['checks']], [True, False, True, True, True])
        self.assertFalse(run_with({'answer': 2})['qualified'])
        self.assertFalse(run_with({'not_stated': 2})['qualified'])
        # A weak baseline cannot lower the bar: criteria come only from the suite file.
        self.assertEqual(near['criteria_version'], criteria['version'])
        self.assertEqual({c['name']: c['required'] for c in near['checks']},
                         {'answer': 7, 'quote': 6, 'not_stated': 7, 'summary': 6, 'format_errors': 2})

    def test_format_error_budget_and_incomplete_runs(self):
        two = [0]
        def mode(item):
            if item['category'] == 'answer' and two[0] < 2:
                two[0] += 1
                return item['malformed']
            return item['reference']
        result = run(DocBackend(mode))
        self.assertEqual(result['summary']['format_errors'], 2)
        self.assertFalse([c for c in result['qualification']['checks'] if c['name'] == 'format_errors'][0]['met'] is False)
        event = threading.Event()
        def progress(value):
            if value['completed'] == 5:
                event.set()
        partial = run(DocBackend(), cancel=event, progress=progress)
        self.assertEqual(partial['state'], 'cancelled')
        self.assertFalse(partial['qualification']['qualified'])
        self.assertFalse(partial['qualification']['complete'])

    def test_context_must_be_advertised(self):
        with self.assertRaisesRegex(ValueError, 'at least 4096'):
            run(DocBackend(context=2048))

    def test_results_round_trip_and_matched_comparison(self):
        first, second = run(DocBackend()), run(DocBackend('wrong'))
        with tempfile.TemporaryDirectory() as temp:
            store = results.Store(Path(temp) / 'results')
            store.save(first)
            store.save(second)
            loaded = store.load(first['id'])
            self.assertEqual(loaded['qualification'], first['qualification'])
            comparison = results.compare([store.load(first['id']), store.load(second['id'])])
            accuracy = {row['id']: row['value'] for row in comparison['rows']}
            self.assertEqual(accuracy[first['id']], 1.0)
            self.assertEqual(accuracy[second['id']], 0.0)

    def test_document_results_do_not_compare_with_quick_ability(self):
        from test_results import ability_result
        with self.assertRaisesRegex(ValueError, 'same benchmark kind'):
            results.compare([run(DocBackend()), ability_result()])


if __name__ == '__main__':
    unittest.main()
