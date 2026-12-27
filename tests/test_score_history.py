import http.client
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
sys.path.insert(0, str(ROOT / 'tests'))
from argoslive import score_history
from argoslive.bench_ability import summaries
from argoslive.results import Store
from argoslive.web.benchmarks import View as BenchmarkView
from argoslive.web.server import DashboardServer
from test_headroom import saved_run


def settings(limit=4096, think=True, extra=None):
    return {'configured_generation': {'model_params': {'maxTokens': limit, 'temperature': 0, 'think': think},
                                      'defaults': {'thinkingDefault': 'off'}},
            'model': {'metadata': {'contextTokens': 65536, 'maxTokens': 4096}, 'primary': 'fixture:8b'},
            **({'execution_path': extra} if extra else {})}


class ScoreHistoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'results')

    def save(self, *args, **kwargs):
        self.store.save(saved_run('quick', *args, **kwargs))

    def line(self):
        lines = score_history.report(self.store)['lines']
        self.assertEqual(len(lines), 1)
        return lines[0]

    def test_names_the_changed_setting_and_says_only_what_the_runs_show(self):
        for day, (passed, limit) in enumerate([(5, 4096), (6, 4096), (8, 8192), (9, 8192)]):
            self.save(passed, day=day, settings=settings(limit), instructions='a')
        line = self.line()
        self.assertEqual([point['correct'] for point in line['points']], [5, 6, 8, 9])
        first, second = line['stretches']
        self.assertEqual((first['runs'], first['verdict'], first['changes']), (2, 'first', []))
        self.assertEqual(second['changes'], [{'setting': 'answer_limit', 'from': 4096, 'to': 8192}])
        self.assertEqual((second['lowest'], second['highest'], second['verdict']), (8, 9, 'every-run-higher'))

    def test_one_run_is_never_compared_and_overlap_is_not_a_gain(self):
        for day, (passed, limit) in enumerate([(5, 1), (7, 1), (7, 2), (9, 2), (2, 3), (3, 4), (1, 4)]):
            self.save(passed, day=day, settings=settings(limit))
        self.assertEqual([stretch['verdict'] for stretch in self.line()['stretches']],
                         ['first', 'overlaps', 'too-few-runs', 'too-few-runs'])

    def test_lower_scores_are_reported_as_plainly_as_higher_ones(self):
        for day, (passed, think) in enumerate([(9, True), (8, True), (4, False), (3, False)]):
            self.save(passed, day=day, settings=settings(think=think))
        second = self.line()['stretches'][1]
        self.assertEqual(second['verdict'], 'every-run-lower')
        self.assertEqual(second['changes'], [{'setting': 'thinking', 'from': True, 'to': False}])

    def test_instructions_and_unnamed_settings_are_never_hidden_behind_a_known_one(self):
        self.save(5, day=0, settings=settings(4096), instructions='a')
        self.save(5, day=1, settings=settings(8192, extra='v2'), instructions='b')
        self.assertEqual([change['setting'] for change in self.line()['stretches'][1]['changes']],
                         ['answer_limit', 'instructions', 'other'])

    def test_says_how_long_a_run_took_and_whether_the_app_can_start_it_again(self):
        from argoslive.shakedown import lap
        current = lap.form_version('long-jobs').rpartition('/')[2]
        self.assertTrue(score_history._startable('assistant', 'long-jobs', current))
        for path, test, version in (('assistant', 'long-jobs', '0.0.1'), ('model-only', 'long-jobs', current),
                                    ('assistant', 'owner-recovery-decision', '0.5.0')):
            self.assertFalse(score_history._startable(path, test, version))
        self.assertEqual(score_history._seconds({'elapsed_seconds': 1571.6}), 1572)
        for value in (None, 0, True, 'soon'):
            self.assertIsNone(score_history._seconds({'elapsed_seconds': value}))
        self.save(5, day=0, settings=settings())
        line = self.line()
        self.assertIn('seconds', line['points'][0])
        self.assertIn(line['can_start'], (True, False))

    def test_two_changes_point_to_the_earlier_setup_that_differs_in_one(self):
        runs = [(5, 4096, 'a'), (6, 4096, 'a'), (7, 4096, 'b'), (7, 4096, 'b'), (4, 4096, 'a'), (3, 4096, 'c'),
                (9, 8192, 'a'), (8, 8192, 'a')]
        for day, (passed, limit, agents) in enumerate(runs):
            self.save(passed, day=day, settings=settings(limit), instructions=agents)
        stretches = self.line()['stretches']
        self.assertEqual([stretch['closest'] for stretch in stretches[:-1]], [None] * (len(stretches) - 1))
        self.assertEqual(stretches[-1]['verdict'], 'too-few-runs')
        self.assertEqual(stretches[-1]['closest'], {
            'stretch': 2, 'change': {'setting': 'answer_limit', 'from': 4096, 'to': 8192},
            'runs': 3, 'lowest': 4, 'highest': 6, 'verdict': 'every-run-higher'})

    def test_no_earlier_setup_differs_in_one_thing(self):
        self.save(5, day=0, settings=settings(4096), instructions='a')
        self.save(5, day=1, settings=settings(8192), instructions='b')
        self.assertIsNone(self.line()['stretches'][1]['closest'])

    def test_models_versions_and_partial_runs_stay_apart(self):
        self.save(5, day=0)
        self.save(5, day=1, model='other:4b')
        self.save(5, day=2, version='0.0.1')
        self.save(5, day=3, drop_items=3)
        self.save(5, day=4, state='cancelled')
        result = score_history.report(self.store)
        self.assertEqual(len(result['lines']), 3)
        self.assertEqual([line['runs'] for line in result['lines']], [1, 1, 1])
        self.assertEqual((result['left_out']['incomplete'], result['left_out']['other_question_set']), (1, 1))

    def test_no_questions_or_answers_leave_the_store(self):
        self.save(5, day=0, instructions='a')
        point = self.line()['points'][0]
        self.assertEqual(set(point), {'run_id', 'created', 'correct', 'seconds', 'setup'})
        self.assertEqual(point['setup']['instructions'], 'a' * 8)

    def test_empty_store_is_an_empty_history(self):
        self.assertEqual(score_history.report(self.store)['lines'], [])

    def test_route_needs_the_token_and_takes_no_parameters(self):
        self.save(5, day=0)
        with DashboardServer(port=0, benchmarks=BenchmarkView(self.store)) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def get(path, token=server.token):
                    connection = http.client.HTTPConnection('127.0.0.1', server.server_address[1], timeout=10)
                    try:
                        connection.request('GET', path, headers={'X-Argos-Token': token})
                        reply = connection.getresponse()
                        return reply.status, reply.read()
                    finally:
                        connection.close()
                status, body = get('/api/score-history')
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body)['schema'], 'argos-score-history/1')
                self.assertEqual(get('/api/score-history?model=x')[0], 400)
                self.assertNotEqual(get('/api/score-history', token='wrong')[0], 200)
                self.assertEqual(get('/api/score-history/compare')[0], 400)
                self.assertEqual(get('/api/score-history/compare?before=x&after=../y')[0], 400)
            finally:
                server.shutdown()



class CompareTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = Store(Path(folder.name) / 'results')

    def save(self, *args, right=None, **kwargs):
        run = saved_run(*args, **kwargs)
        if right is not None:
            for index, item in enumerate(run['items']):
                item.update(score=int(index in right), outcome='pass' if index in right else 'wrong_answer')
            run['summary'] = summaries(run['items'])
        self.store.save(run)
        return run['id']

    def test_names_what_flipped_and_how_often_each_setup_gets_it_right(self):
        old = [self.save('quick', 0, right=right, day=day, settings=settings(4096))
               for day, right in enumerate(({0, 1}, {0, 2}))]
        new = self.save('quick', 0, right={0, 3}, day=2, settings=settings(8192))
        found = score_history.compare(self.store, old[1], new)
        self.assertEqual((found['before']['correct'], found['after']['correct']), (2, 2))
        self.assertEqual(found['changes'], [{'setting': 'answer_limit', 'from': 4096, 'to': 8192}])
        flipped = [(index, row['before'], row['after'], row['runs']) for index, row in enumerate(found['questions'])
                   if row['before'] != row['after']]
        self.assertEqual(flipped, [
            (2, 1, 0, {'before': {'right': 1, 'of': 2}, 'after': {'right': 0, 'of': 1}}),
            (3, 0, 1, {'before': {'right': 0, 'of': 2}, 'after': {'right': 1, 'of': 1}})])
        self.assertEqual(sum(row['total'] for row in found['categories']), found['before']['total'])
        self.assertEqual(found['heldout']['total'], 0)

    def test_held_out_questions_are_totals_only(self):
        first = self.save('long-jobs', 3, day=0, heldout_passes=1)
        second = self.save('long-jobs', 4, day=1, heldout_passes=3)
        found = score_history.compare(self.store, first, second)
        run = self.store.load(first)
        secret = [item['item_id'] for item in run['items'] if item.get('partition') == 'heldout']
        self.assertTrue(secret)
        self.assertEqual(found['heldout'], {'total': len(secret), 'before': 1, 'after': 3, 'gained': 2, 'lost': 0})
        text = json.dumps(found)
        self.assertEqual([key for key in secret if json.dumps(key) in text], [])
        self.assertEqual(len(found['questions']) + len(secret), len(run['items']))

    def test_runs_that_do_not_belong_together_are_refused(self):
        first = self.save('quick', 3, day=0)
        part = self.save('quick', 3, day=1, drop_items=2)
        failed = self.save('quick', 3, day=2, state='failed')
        other = self.save('standard', 3, day=3)
        for second in (first, part, failed, other, 'f' * 32, '../x', ''):
            status, body = score_history.compare_reply(self.store, f'before={first}&after={second}')
            self.assertEqual(status, 400, second)
            self.assertNotIn(str(self.store.root), body['error'])
        self.assertEqual(score_history.compare_reply(None, f'before={first}&after={part}')[0], 503)
        for query in ('', f'before={first}', f'before={first}&after={part}&after={other}', f'before={first}&after={part}&x=1'):
            self.assertEqual(score_history.compare_reply(self.store, query)[0], 400)

    def test_two_models_can_be_compared_on_the_same_questions(self):
        first = self.save('quick', 3, day=0, model='one:8b')
        second = self.save('quick', 5, day=1, model='two:8b')
        found = score_history.compare(self.store, first, second)
        self.assertFalse(found['same_model'])
        self.assertEqual({row['runs']['after']['of'] for row in found['questions']}, {1})


if __name__ == '__main__':
    unittest.main()
