import json
import re
from http.client import HTTPConnection
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import evaluation_context, instruction_changes
from argoslive.ollama import Cancelled, NotRunning
from argoslive.web import faceoff, server, tuneup, tuneup_puzzles as puzzles

TAG = 'one:7b'
KEYS = [*tuneup.MEDIUM, *tuneup.PUZZLES, *('-'.join(map(str, row)) for row in tuneup.HARD)]


def run(right, seconds=1):
    return dict(items=[dict(id=str(i), right=bool(value), seconds=seconds) for i, value in enumerate(right)])


class Models:
    """Answers "right" to as many questions as the settings under test deserve."""
    def __init__(self, deserve):
        self.deserve, self.asked, self.gate, self.error = deserve, [], threading.Event(), None
        self.gate.set()

    def list(self):
        return {'models': [dict(name=name, size=9, digest='d-' + name) for name in (TAG, 'plain:1b')]}

    def chat(self, model, messages, *, think, options, cancel, **_rest):
        while not self.gate.wait(.005):
            if cancel.is_set():
                raise Cancelled('stopped')
        if self.error:
            raise self.error
        self.asked.append((model, think, options))
        position = KEYS.index(messages[0]['content'])
        return {'text': 'right' if position < self.deserve(think, options) else 'no',
                'final': dict(done_reason='stop', eval_duration=2 * 10**9 if think else 10**9)}


class VerdictTests(unittest.TestCase):
    def test_only_a_gap_bigger_than_luck_gets_a_verdict(self):
        for before, after, call in (([0] * 20, [1] * 5 + [0] * 15, 'better'), ([0] * 20, [1] * 4 + [0] * 16, 'close'),
                                    ([1] * 20, [0] * 5 + [1] * 15, 'worse'), ([1] * 20, [1] * 20, 'close'),
                                    ([1] + [0] * 19, [0] + [1] * 7 + [0] * 12, 'better'),
                                    ([1, 1] + [0] * 18, [0, 0] + [1] * 6 + [0] * 12, 'close')):
            self.assertEqual(tuneup.verdict(run(before), run(after))['call'], call, (before, after))

    def test_it_counts_changes_and_speed(self):
        result = tuneup.verdict(run([1, 0, 0, 1], 3), run([0, 1, 1, 1], 1))
        self.assertEqual({key: result[key] for key in ('gained', 'lost', 'before', 'after', 'total', 'seconds', 'speed')},
                         dict(gained=2, lost=1, before=2, after=3, total=4, seconds=[12, 4], speed=3))


    def test_it_admits_when_better_is_out_of_reach(self):
        for right, full in ((15, False), (16, True)):
            before = [1] * right + [0] * (20 - right)
            best = tuneup.verdict(run(before), run([1] * 20))
            self.assertEqual((best['full'], best['call']), (full, 'close' if full else 'better'))


class QuestionTests(unittest.TestCase):
    def test_the_real_questions_are_public_practice_and_can_be_marked(self):
        questions = tuneup.questions()
        self.assertEqual([row['id'] for row in questions], KEYS)
        self.assertEqual(len(set(KEYS)), 20)
        items = {item['id']: item for item in tuneup.ability.load('challenge-hard')['items']}
        for row in questions:
            self.assertTrue(row['prompt'])
            self.assertFalse(row['right'](''))
            if row['id'] in items:  # Never the half kept back for campaigns.
                self.assertEqual(items[row['id']]['scorer']['partition'], 'practice')
                self.assertTrue(row['right'](items[row['id']]['reference']) is True, row['id'])


class HardPuzzleTests(unittest.TestCase):
    def test_each_is_repeatable_and_marked_by_its_own_answer(self):
        for key in tuneup.HARD:
            row = puzzles.make(*key)
            self.assertEqual(row, puzzles.make(*key))
            self.assertNotIn('trial', row['id'])
            self.assertTrue(puzzles.right(row['answer'], 'Working...\n**ANSWER: ' + row['answer'].replace(',', ', ') + '**'))
            self.assertFalse(puzzles.right(row['answer'], 'ANSWER: 99999999'))
            self.assertFalse(puzzles.right(row['answer'], 'I think it is ' + row['answer']))

    def test_marking_reads_the_last_answer_line(self):
        self.assertTrue(puzzles.right('1234', 'ANSWER: 5\nNo, wait.\nANSWER: 1,234 km'))
        self.assertFalse(puzzles.right('5', 'ANSWER: 5\nNo, wait.\nANSWER: 1,234 km'))
        self.assertTrue(puzzles.right('12,3,4', 'ANSWER: 12, 3, 4'))
        self.assertFalse(puzzles.right('12,3,4', 'ANSWER: 12, 3'))
        self.assertFalse(puzzles.right('12', 'ANSWER: 12 or 13'))

    def test_answers_agree_with_a_second_way_of_working_them_out(self):
        numbers = lambda text: [int(n) for n in re.findall(r'\d+', text)]
        for number in range(1, 4):
            row = puzzles.make('product', 5, number)
            a, b, c, d = numbers(row['prompt'])
            self.assertEqual(int(row['answer']), (a % d * (b % d) + c) % d)
            row = puzzles.make('paths', 3, number)
            size = numbers(row['prompt'])[0]
            shut = {tuple(map(int, pair)) for pair in re.findall(r'\((\d+),(\d+)\)', row['prompt'])}

            def routes(r, c):
                if r > size or c > size or (r, c) in shut:
                    return 0
                return 1 if (r, c) == (size, size) else routes(r + 1, c) + routes(r, c + 1)
            self.assertEqual(int(row['answer']), routes(1, 1))
            row = puzzles.make('load', 4, number)
            weight, size = numbers(row['prompt'])[:2]
            best = {(0, 0): 0}
            for w, s, v in ((int(w), int(s), int(v)) for w, s, v in re.findall(r'(\d+) kg, (\d+) litres, value (\d+)', row['prompt'])):
                for (used, full), value in list(best.items()):
                    if used + w <= weight and full + s <= size:
                        best[used + w, full + s] = max(best.get((used + w, full + s), 0), value + v)
            self.assertEqual(int(row['answer']), max(best.values()))


class TuneUpTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.path = self.home / tuneup.CONFIG
        self.path.parent.mkdir()
        self.path.write_text(json.dumps({
            'agents': {'defaults': {'model': {'primary': 'ollama/' + TAG},
                                    'models': {'ollama/' + TAG: {'alias': 'One', 'params': {'think': True, 'temperature': 0}}}},
                       'entries': {'main': {'model': 'ollama/' + TAG}}},
            'models': {'providers': {'ollama': {'baseUrl': 'http://127.0.0.1:11434', 'models': [
                dict(id=TAG, name=TAG, reasoning=True, contextWindow=8192, maxTokens=4096), dict(id='plain:1b', name='plain:1b'),
                dict(id='gone:1b', name='gone:1b')]}}}}, indent=2), encoding='utf-8')
        fake = [dict(id=key, prompt=key, right=lambda text: text == 'right') for key in KEYS]
        patcher = patch.object(tuneup, 'questions', return_value=fake)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tune(self, deserve=lambda think, options: 15 if think else 5):
        self.models = Models(deserve)
        return tuneup.TuneUp(self.home, client=self.models)

    def finish(self, tune, dial='thinking', choice=False, model=TAG):
        tune.start(model, dial, choice)
        tune.worker.join(10)
        self.assertFalse(tune.worker.is_alive())
        return tune.snapshot()['job']

    def test_it_changes_one_thing_and_gives_a_verdict(self):
        tune = self.tune()
        before = self.path.read_bytes()
        job = self.finish(tune)
        self.assertEqual((job['phase'], job['verdict']['call'], job['verdict']['before'], job['verdict']['after']), ('done', 'worse', 15, 5))
        self.assertEqual(job['verdict']['speed'], 2)
        first, last = self.models.asked[0], self.models.asked[-1]
        self.assertEqual((first[1], last[1]), (True, False))
        self.assertEqual(first[2], last[2])
        view = tune.snapshot()['models'][0]
        self.assertEqual((view['right'], view['full'], view['seconds']), (15, False, 20))
        self.assertEqual(first[2], dict(num_ctx=8192, num_predict=4096, temperature=0, seed=1))
        self.assertEqual(self.path.read_bytes(), before)  # Testing alone changes no setting.

    def test_the_same_settings_are_not_tested_twice(self):
        tune = self.tune()
        self.finish(tune)
        job = self.finish(tune, 'room', 8192)
        self.assertTrue(job['reused'])
        self.assertEqual((len(self.models.asked), len(job['before'])), (60, 20))
        self.models.list = lambda: {'models': [dict(name=TAG, size=9, digest='a newer build')]}
        self.assertFalse(self.finish(tune, 'room', 8192)['reused'])

    def test_past_tests_are_compared_only_when_one_setting_differs(self):
        tune = self.tune()
        self.assertEqual(tune.snapshot()['models'][0]['past'], [])
        tune.keep(self.finish(tune)['id'])  # Thinking off is now the present setup.
        self.finish(tune, 'room', 8192)
        past = tune.snapshot()['models'][0]['past']
        self.assertEqual([(row['dial'], row['present'], row['right'], row['total']) for row in past],
                         [('room', False, 5, 20), (None, True, 5, 20), ('thinking', False, 15, 20)])
        self.assertEqual([row['verdict'] and row['verdict']['call'] for row in past], ['close', None, 'better'])
        # Two settings away from the present setup: no single change to name, and no verdict.
        tune.undo()
        past = {json.dumps(row['settings'], sort_keys=True): row for row in tune.snapshot()['models'][0]['past']}
        far = past[json.dumps(dict(room=8192, thinking=False, variety=0), sort_keys=True)]
        self.assertEqual((far['differs'], far['dial'], far['verdict']), (['thinking', 'room'], None, None))
        # Another build of the model, or another context, is not the same model with one change.
        self.models.list = lambda: {'models': [dict(name=TAG, size=9, digest='a newer build')]}
        self.assertEqual(tune.snapshot()['models'][0]['past'], [])

    def test_a_running_test_reports_its_own_time_and_a_finished_one_its_cut_answers(self):
        tune, now = self.tune(), [100.0]
        tune.clock = lambda: now[0]
        ask = self.models.chat

        def chat(*args, **kwargs):
            now[0] += 2
            reply = ask(*args, **kwargs)
            if not kwargs['think']:
                reply['final']['done_reason'] = 'length'
            return reply
        self.models.chat = chat
        self.models.gate.clear()
        started = tune.start(TAG, 'thinking', False)
        self.assertEqual((started['elapsed'], started['spent']), (0, dict(before=0, after=0)))
        now[0] += 30
        self.assertGreaterEqual(tune.snapshot()['job']['elapsed'], 30)
        self.models.gate.set()
        tune.worker.join(10)
        job = tune.snapshot()['job']
        self.assertNotIn('elapsed', job)
        self.assertEqual(job['spent']['after'], 40)
        self.assertEqual(job['verdict']['cut'], [0, 20])

    def test_undo_takes_the_finished_test_off_the_page(self):
        tune = self.tune()
        tune.keep(self.finish(tune)['id'])
        tune.undo()
        self.assertIsNone(tune.snapshot()['job'])
        self.assertEqual(len(tune.snapshot()['models'][0]['past']), 2)

    def test_keep_and_undo_change_only_that_setting(self):
        tune = self.tune()
        original = json.loads(self.path.read_text())
        job = self.finish(tune, 'room', 8192)
        tune.keep(job['id'])
        config = json.loads(self.path.read_text())
        self.assertEqual(config['agents']['defaults']['models']['ollama/' + TAG]['params'], dict(think=True, temperature=0, maxTokens=8192))
        projected = evaluation_context.configuration_from(config)
        self.assertEqual(projected['agents']['defaults']['models']['ollama/' + TAG]['params']['maxTokens'], 8192)
        with self.assertRaises(faceoff.Refused):
            tune.keep(job['id'])
        self.assertEqual(tune.snapshot()['kept'], dict(model=TAG, dial='room', was=4096, now=8192))
        tune.undo()
        self.assertEqual(json.loads(self.path.read_text()), original)
        self.assertIsNone(tune.snapshot()['kept'])
        with self.assertRaises(faceoff.Refused):
            tune.undo()

    def test_undo_leaves_nothing_behind_for_a_model_without_saved_settings(self):
        tune = self.tune()
        config = json.loads(self.path.read_text())
        entry = 'ollama/plain:1b'
        for start in (None, {}, {'alias': 'Plain'}, {'params': {}}):
            config['agents']['defaults']['models'].pop(entry, None)
            if start is not None:
                config['agents']['defaults']['models'][entry] = start
            self.path.write_text(json.dumps(config))
            tune.keep(self.finish(tune, 'variety', 1, 'plain:1b')['id'])
            tune.undo()
            self.assertEqual(json.loads(self.path.read_text()), config, start)
        # A setting made after keeping survives the undo.
        tune.keep(self.finish(tune, 'variety', 1, 'plain:1b')['id'])
        later = json.loads(self.path.read_text())
        later['agents']['defaults']['models'][entry]['params']['seed'] = 7
        self.path.write_text(json.dumps(later))
        tune.undo()
        self.assertEqual(json.loads(self.path.read_text())['agents']['defaults']['models'][entry]['params'], {'seed': 7})

    def test_undo_puts_back_a_value_that_was_set(self):
        tune = self.tune()
        tune.keep(self.finish(tune)['id'])
        self.assertIs(json.loads(self.path.read_text())['agents']['defaults']['models']['ollama/' + TAG]['params']['think'], False)
        tune.undo()
        self.assertIs(json.loads(self.path.read_text())['agents']['defaults']['models']['ollama/' + TAG]['params']['think'], True)

    def test_a_kept_change_is_told_to_the_change_journal_or_not_made(self):
        tune = self.tune()
        job = self.finish(tune)
        before = self.path.read_bytes()
        with patch.object(tuneup.instruction_changes, 'acknowledge_configuration',
                          side_effect=instruction_changes.Refused('instruction-change-active')), \
                self.assertRaisesRegex(faceoff.Refused, 'campaign'):
            tune.keep(job['id'])
        self.assertEqual(self.path.read_bytes(), before)
        self.assertIsNone(tune.snapshot()['kept'])
        with patch.object(tuneup.instruction_changes, 'acknowledge_configuration') as told:
            tune.keep(job['id'])
        self.assertIn('Tune-up', told.call_args.args[1])

    def test_keep_refuses_when_the_setting_moved_or_is_fixed_elsewhere(self):
        tune = self.tune()
        job = self.finish(tune)
        config = json.loads(self.path.read_text())
        config['agents']['entries']['main']['params'] = {'think': True}
        self.path.write_text(json.dumps(config))
        with self.assertRaisesRegex(faceoff.Refused, 'fixed elsewhere'):
            tune.keep(job['id'])
        config['agents']['defaults']['models']['ollama/' + TAG]['params']['think'] = False
        self.path.write_text(json.dumps(config))
        with self.assertRaisesRegex(faceoff.Refused, 'somewhere else'):
            tune.keep(job['id'])

    def test_a_model_without_a_setting_is_not_offered_it(self):
        tune = self.tune(lambda think, options: 5)
        view = {row['tag']: row for row in tune.snapshot()['models']}
        self.assertEqual(set(view), {TAG, 'plain:1b'})
        self.assertEqual(view['plain:1b']['now'], dict(room=4096, variety=None))
        self.finish(tune, 'room', 1024, 'plain:1b')
        self.assertTrue(all(row[1] is None and 'temperature' not in row[2] for row in self.models.asked))
        for model, dial, choice in (('plain:1b', 'thinking', False), (TAG, 'thinking', True), (TAG, 'thinking', 0), (TAG, 'room', 5),
                                    (TAG, 'room', True), ('gone:1b', 'room', 1024), (TAG, 'other', 1), (3, 'room', 1024), (TAG, [], 1)):
            with self.assertRaises(faceoff.Refused, msg=(model, dial, choice)):
                tune.start(model, dial, choice)

    def test_room_goes_up_to_16384_but_never_past_the_context(self):
        config = json.loads(self.path.read_text())
        config['models']['providers']['ollama']['models'][1]['contextWindow'] = 65536
        self.path.write_text(json.dumps(config))
        tune = self.tune(lambda think, options: 5)
        view = tune.snapshot()
        self.assertEqual(view['dials']['room'][-1], 16384)
        self.assertEqual({row['tag']: row['context'] for row in view['models']}, {TAG: 8192, 'plain:1b': 65536})
        with self.assertRaisesRegex(faceoff.Refused, 'more than this model can hold'):
            tune.start(TAG, 'room', 16384)
        self.assertEqual(self.finish(tune, 'room', 16384, 'plain:1b')['phase'], 'done')
        self.assertEqual(self.models.asked[-1][2]['num_predict'], 16384)

    def test_stopping_a_failure_and_other_work(self):
        tune = self.tune()
        self.models.gate.clear()
        tune.start(TAG, 'thinking', False)
        with self.assertRaisesRegex(faceoff.Refused, 'already running'):
            tune.start(TAG, 'thinking', False)
        tune.stop()
        tune.worker.join(10)
        self.assertIn('You stopped', tune.snapshot()['job']['problem'])
        self.models.gate.set()
        self.models.error = NotRunning('off')
        self.assertIn('no verdict', self.finish(tune)['problem'])
        self.assertEqual(tune.saved()['runs'], [])
        self.models.error = None
        with patch.object(tuneup.workload, 'held', return_value=True), self.assertRaisesRegex(faceoff.Refused, 'A test is running'):
            tune.start(TAG, 'thinking', False)
        with patch.object(tuneup.workload, 'held', side_effect=[False] * 4 + [True]):
            self.assertIn('A test is running', self.finish(tune)['problem'])
        tune.busy = lambda: True
        with self.assertRaisesRegex(faceoff.Refused, 'face-off'):
            tune.start(TAG, 'thinking', False)

    def test_the_page_and_its_actions_need_the_session(self):
        app = server.DashboardServer(port=0)
        app.tune_up = self.tune()
        threading.Thread(target=app.serve_forever, daemon=True).start()
        self.addCleanup(app.server_close)
        self.addCleanup(app.shutdown)

        def call(method, path, body=None, token=app.token):
            conn = HTTPConnection('127.0.0.1', app.server_port, timeout=5)
            conn.request(method, path, body=None if body is None else json.dumps(body),
                         headers={'X-Argos-Token': token, 'Content-Type': 'application/json'})
            response = conn.getresponse()
            raw = response.read()
            conn.close()
            return response.status, raw
        good = dict(model=TAG, dial='thinking', choice=False)
        self.assertEqual(call('POST', '/api/tuneup/start', good, token='no')[0], 403)
        self.assertEqual(call('POST', '/api/tuneup/start', {})[0], 400)
        self.assertEqual(call('POST', '/api/tuneup/start', dict(good, choice=True))[0], 409)
        self.models.gate.clear()
        self.assertEqual(call('POST', '/api/tuneup/start', good)[0], 200)
        # The two games share one graphics card.
        with patch.object(app.face_off, 'installed', return_value={'a': dict(context=1, think=None), 'b': dict(context=1, think=None)}):
            status, raw = call('POST', '/api/faceoff/start', dict(question='Why?', models=['a', 'b']))
        self.assertEqual((status, 'tune-up is running' in raw.decode()), (409, True))
        self.models.gate.set()
        app.tune_up.worker.join(10)
        job = json.loads(call('GET', '/api/tuneup')[1])['job']
        self.assertEqual(call('POST', '/api/tuneup/keep', dict(job=job['id']))[0], 200)
        self.assertEqual(call('POST', '/api/tuneup/undo', {})[0], 200)
        self.assertEqual(call('POST', '/api/tuneup/undo', {})[0], 409)
        self.assertEqual(call('POST', '/api/tuneup/stop', {})[0], 200)
        for asset in ('/tuneup', '/tuneup.js'):
            self.assertEqual(call('GET', asset)[0], 200)


if __name__ == '__main__':
    unittest.main()
