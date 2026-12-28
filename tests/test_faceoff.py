import json
from http.client import HTTPConnection
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.ollama import Cancelled, NotRunning
from argoslive.web import faceoff, server

SECRETS = ('model', 'seconds', 'tokens', 'rate', 'size', 'context', 'room')


class Models:
    def __init__(self, replies=None):
        self.replies, self.asked, self.gate = replies or {}, [], threading.Event()
        self.gate.set()

    def list(self):
        return {'models': [dict(name=name, size=9) for name in ('one:7b', 'two:7b', 'embed:1')]}

    def chat(self, model, messages, *, callback, cancel, **options):
        self.asked.append((model, messages[0]['content'], options))
        while not self.gate.wait(.005):
            if cancel.is_set():
                raise Cancelled('stopped')
        reply = self.replies.get(model, ('hello from it', 'stop'))
        if isinstance(reply, Exception):
            raise reply
        callback({'message': {'content': reply[0]}})
        return {'text': reply[0], 'final': dict(done_reason=reply[1], eval_count=20, eval_duration=10**9)}


class FaceOffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        (self.home / '.openclaw').mkdir()
        (self.home / '.openclaw/openclaw.json').write_text(json.dumps({
            'agents': {'defaults': {'model': {'primary': 'ollama/two:7b'}}, 'entries': {'main': {'model': 'ollama/one:7b'}}},
            'models': {'providers': {'ollama': {'models': [
                dict(id='two:7b', reasoning=True, contextWindow=4096), dict(id='one:7b', params={'num_ctx': 8192}),
                dict(id='not-installed:1b')]}}}}), encoding='utf-8')

    def game(self, flip=False, **replies):
        self.models = Models({name + ':7b': reply for name, reply in replies.items()})
        return faceoff.FaceOff(self.home, client=self.models, flip=lambda: flip)

    def finish(self, game, question='Why?', models=('one:7b', 'two:7b')):
        started = game.start(question, list(models))
        game.worker.join(10)
        self.assertFalse(game.worker.is_alive())
        return started, game.snapshot()['round']

    def test_names_and_speed_stay_secret_until_the_vote(self):
        game = self.game()
        self.models.gate.clear()
        started = game.start(' Why? ', ['one:7b', 'two:7b'])
        during = game.snapshot()
        self.models.gate.set()
        game.worker.join(10)
        ready = game.snapshot()
        self.assertGreaterEqual(during['round']['elapsed'], 0)
        self.assertNotIn('elapsed', ready['round'])
        for view in (dict(round=started), during, ready):
            self.assertNotIn('one:7b', json.dumps(view))
            self.assertNotIn('two:7b', json.dumps(view))
            for answer in view['round']['answers']:
                self.assertFalse(set(SECRETS) & set(answer))
        self.assertEqual((ready['round']['phase'], ready['round']['question']), ('ready', 'Why?'))
        voted = game.vote(started['id'], 'b')
        self.assertEqual([row['model'] for row in voted['answers']], ['one:7b', 'two:7b'])
        self.assertEqual(voted['answers'][0]['rate'], 20)

    def test_order_is_shuffled_and_each_model_runs_as_it_does_in_chat(self):
        game = self.game(flip=True)
        self.finish(game)
        self.assertEqual([row[0] for row in self.models.asked], ['two:7b', 'one:7b'])
        two, one = (row[2] for row in self.models.asked)
        self.assertEqual((two['think'], two['options']['num_ctx']), (True, 4096))
        self.assertEqual((one['think'], one['options']['num_ctx']), (None, 8192))
        self.assertEqual(two['options']['num_predict'], one['options']['num_predict'])

    def test_both_models_get_the_room_the_roomier_one_has_in_chat(self):
        path = self.home / '.openclaw/openclaw.json'
        config = json.loads(path.read_text(encoding='utf-8'))
        config['agents']['defaults']['models'] = {'ollama/one:7b': {'params': {'maxTokens': 16384}}, 'ollama/two:7b': {'params': {'maxTokens': 512}}}
        path.write_text(json.dumps(config), encoding='utf-8')
        self.finish(self.game())
        self.assertEqual([row[2]['options']['num_predict'] for row in self.models.asked], [16384, 16384])

    def test_an_answer_is_sent_only_when_it_is_complete(self):
        game = self.game()
        real = self.models.chat

        def slow(model, messages, *, callback, cancel, **options):
            callback({'message': {'content': 'half a'}})
            return real(model, messages, callback=callback, cancel=cancel, **options)
        self.models.chat = slow
        self.models.gate.clear()
        game.start('Why?', ['one:7b', 'two:7b'])
        for _ in range(200):
            first = game.snapshot()['round']['answers'][0]
            if first['state'] == 'writing':
                break
            threading.Event().wait(.005)
        self.assertEqual(first, dict(text='', state='writing'))
        self.models.gate.set()
        game.worker.join(10)
        self.assertEqual(game.snapshot()['round']['answers'][0]['text'], 'hello from it')

    def test_each_pair_is_counted_on_its_own(self):
        rows = [dict(a='x', b='y', pick='a', when='2026-12-01'), dict(a='y', b='x', pick='b', when='2026-12-02'),
                dict(a='x', b='y', pick='tie', when='2026-12-03'), dict(a='z', b='x', pick='a')]
        self.assertEqual(faceoff.matches(rows), [dict(models=['x', 'y'], won=[2, 0], tied=1, last='2026-12-03'),
                                                 dict(models=['x', 'z'], won=[0, 1], tied=0, last=None)])
        self.assertEqual([row['winner'] for row in faceoff.recent(rows)], ['z', None, 'x', 'x'])
        self.assertEqual(len(faceoff.recent(rows * 5)), faceoff.RECENT)
        self.assertEqual(faceoff.recent([]), [])

    def test_votes_are_counted_once_and_no_question_is_saved(self):
        game = self.game()
        for pick in ('a', 'a', 'tie'):
            started, _ = self.finish(game, 'private words')
            game.vote(started['id'], pick)
            with self.assertRaises(faceoff.Refused):
                game.vote(started['id'], pick)
        self.assertEqual(game.snapshot()['scores'], [dict(model='one:7b', won=2, lost=0, tied=1),
                                                     dict(model='two:7b', won=0, lost=2, tied=1)])
        self.assertNotIn('private words', (self.home / faceoff.SAVED).read_text())

    def test_a_failed_or_stopped_round_names_nobody_and_does_not_count(self):
        game = self.game(two=NotRunning('two:7b fell over'))
        started, view = self.finish(game)
        self.assertEqual(view['phase'], 'failed')
        self.assertNotIn('two', view['problem'])
        with self.assertRaises(faceoff.Refused):
            game.vote(started['id'], 'a')
        game = self.game()
        self.models.gate.clear()
        game.start('Why?', ['one:7b', 'two:7b'])
        with self.assertRaisesRegex(faceoff.Refused, 'still finishing'):
            game.start('Again?', ['one:7b', 'two:7b'])
        game.stop()
        game.worker.join(10)
        self.assertEqual(game.snapshot()['round']['problem'], 'You stopped this round.')
        self.assertEqual(game.snapshot()['scores'], [])

    def test_running_out_of_room_is_said_and_can_still_be_judged(self):
        _, view = self.finish(self.game(one=('', 'length'), two=('half an ans', 'length')))
        self.assertEqual(([row['state'] for row in view['answers']], view['phase']), (['empty', 'cut'], 'ready'))

    def test_a_running_test_is_left_alone(self):
        game = self.game()
        with patch.object(faceoff.workload, 'held', return_value=True), self.assertRaisesRegex(faceoff.Refused, 'test is running'):
            game.start('Why?', ['one:7b', 'two:7b'])
        with patch.object(faceoff.workload, 'held', side_effect=[False, False, True]):
            _, view = self.finish(game)
        self.assertIn('A test is running', view['problem'])
        self.assertEqual(len(self.models.asked), 1)

    def test_setup_offers_installed_models_and_refuses_the_rest(self):
        game = self.game()
        view = game.snapshot()
        self.assertEqual({row['tag'] for row in view['models']}, {'one:7b', 'two:7b'})
        self.assertEqual(view['suggested'], ['one:7b', 'two:7b'])
        for question, models in (('', ['one:7b', 'two:7b']), ('x' * 2001, ['one:7b', 'two:7b']), ('Why?', ['one:7b', 'one:7b']),
                                 ('Why?', ['one:7b', 'not-installed:1b']), ('Why?', ['one:7b', 'embed:1']), ('Why?', 'one'), (3, [])):
            with self.assertRaises(faceoff.Refused):
                game.start(question, models)
        self.models.list = lambda: (_ for _ in ()).throw(NotRunning('off'))
        self.assertTrue(game.snapshot()['offline'])
        (self.home / faceoff.SAVED).parent.mkdir(parents=True, exist_ok=True)
        (self.home / faceoff.SAVED).write_text('{"rounds": [{"a": 1, "pick": "a"}, 7]}')
        self.assertEqual(game.snapshot()['scores'], [])

    def test_the_page_and_its_actions_need_the_session(self):
        app = server.DashboardServer(port=0)
        app.face_off = self.game()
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
        good = dict(question='Why?', models=['one:7b', 'two:7b'])
        self.assertEqual(call('POST', '/api/faceoff/start', good, token='no')[0], 403)
        for bad in ({}, [], dict(good, extra=1)):
            self.assertEqual(call('POST', '/api/faceoff/start', bad)[0], 400)
        self.assertEqual(call('POST', '/api/faceoff/start', dict(good, models=['one:7b', 'nope']))[0], 409)
        status, raw = call('POST', '/api/faceoff/start', good)
        self.assertEqual(status, 200)
        app.face_off.worker.join(10)
        status, raw = call('POST', '/api/faceoff/vote', dict(round=json.loads(raw)['round']['id'], pick='tie'))
        self.assertEqual((status, len(json.loads(raw)['scores'])), (200, 2))
        self.assertEqual(call('POST', '/api/faceoff/stop', {})[0], 200)
        self.assertEqual(json.loads(call('GET', '/api/faceoff')[1])['round']['phase'], 'voted')
        for asset in ('/faceoff', '/faceoff.js'):
            self.assertEqual(call('GET', asset)[0], 200)
        self.assertIn(app.token.encode(), call('GET', '/faceoff')[1])


if __name__ == '__main__':
    unittest.main()
