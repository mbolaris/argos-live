import json
from http.client import HTTPConnection
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import game_mode, workload
from argoslive.ollama import NotRunning
from argoslive.shakedown import lap
from argoslive.web import server


class Card:
    """A model server that remembers what is loaded."""
    def __init__(self, *loaded):
        self.loaded, self.unloaded, self.down = list(loaded), [], False

    def ps(self):
        if self.down:
            raise NotRunning('down')
        return {'models': [{'name': name} for name in self.loaded]}

    def unload(self, name):
        self.unloaded.append(name)
        self.loaded.remove(name)


class GameModeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)

    def game(self, card, **options):
        game = game_mode.GameMode(self.home, client=card, seconds=.01, **options)

        def stop():
            keeper = game.keeper
            game.switch(False)
            if keeper:
                keeper.join(5)
        self.addCleanup(stop)
        return game

    def until(self, game, phase):
        deadline = time.monotonic() + 5
        while game.snapshot()['phase'] != phase:
            self.assertLess(time.monotonic(), deadline, game.snapshot())
            time.sleep(.005)

    def test_new_tests_are_refused_and_other_work_is_not(self):
        game = self.game(Card())
        game.switch(True)
        for kind in ('evaluation', 'proctor', 'controller'):
            with self.assertRaises(workload.Busy) as refused, workload.reserve(self.home, kind):
                pass
            self.assertFalse(refused.exception.recovery)
            self.assertIn('Game mode is on', str(refused.exception))
        with workload.reserve(self.home, 'log') as slot:
            slot.complete()
        game.switch(False)
        with workload.reserve(self.home, 'evaluation') as slot:
            slot.complete()

    def test_models_are_unloaded_and_kept_off_until_it_ends(self):
        card = Card('big:27b')
        game = self.game(card)
        self.assertEqual(game.snapshot(), {'on': False, 'phase': 'off'})
        self.assertTrue(game.switch(True)['on'])
        self.until(game, 'free')
        card.loaded.append('chat:7b')  # Someone asked Argos a question during the game.
        deadline = time.monotonic() + 5
        while card.loaded and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertEqual(card.unloaded, ['big:27b', 'chat:7b'])
        keeper = game.keeper
        self.assertEqual(game.switch(False), {'on': False, 'phase': 'off'})
        keeper.join(5)
        self.assertFalse(keeper.is_alive())
        card.loaded.append('chat:7b')
        time.sleep(.05)
        self.assertEqual(card.loaded, ['chat:7b'])

    def test_a_running_test_finishes_before_its_model_is_unloaded(self):
        card, busy = Card('big:27b'), threading.Event()
        game = self.game(card, busy=busy.is_set)
        with workload.reserve(self.home, 'evaluation'):
            game.switch(True)
            self.until(game, 'waiting')
            time.sleep(.05)
            self.assertEqual(card.unloaded, [])
            busy.set()
        time.sleep(.05)
        self.assertEqual((card.unloaded, game.snapshot()['phase']), ([], 'waiting'))
        busy.clear()
        self.until(game, 'free')
        self.assertEqual(card.unloaded, ['big:27b'])

    def test_it_says_so_when_the_model_server_does_not_answer(self):
        card = Card()
        card.down = True
        game = self.game(card)
        game.switch(True)
        self.until(game, 'unknown')
        self.assertTrue(game.snapshot()['on'])

    def test_it_survives_a_dashboard_restart_but_not_a_reboot(self):
        with patch.object(workload, 'current_boot_id', return_value='boot-one'):
            self.game(Card()).switch(True)
            again = self.game(Card('big:27b'))
            self.until(again, 'free')
            self.assertTrue(game_mode.on(self.home))
        with patch.object(workload, 'current_boot_id', return_value='boot-two'):
            self.assertFalse(game_mode.on(self.home))
            self.assertFalse(game_mode.GameMode(self.home, client=Card()).snapshot()['on'])

    def test_quick_switching_never_leaves_it_on_without_a_keeper(self):
        card = Card()
        game = self.game(card)
        for _ in range(60):
            game.switch(True)
            game.switch(False)
        game.switch(True)
        card.loaded.append('big:27b')
        self.until(game, 'free')
        deadline = time.monotonic() + 5
        while card.loaded and time.monotonic() < deadline:
            time.sleep(.005)
        self.assertEqual(card.unloaded, ['big:27b'])

    def test_a_longer_run_waits_between_steps_and_then_carries_on(self):
        game, started = self.game(Card()), []

        class Jobs:
            home = self.home
            refused = False

            def start(self, suite, **options):
                if not self.refused:  # Game mode came on just after the check.
                    self.refused = True
                    game.switch(True)
                    threading.Timer(.2, game.switch, [False]).start()
                    raise workload.Paused()
                started.append((suite, game_mode.on(self.home)))
                return {'job_id': 'a', 'status': 'completed', 'result': {'id': 'b', 'state': 'completed'}}

        plan = {'size': 'quick', 'steps': [{'kind': 'speed'}, {'kind': 'speed'}]}
        with patch.object(lap, 'validate'):
            result = lap.execute(plan, Jobs())
        self.assertTrue(result['complete'])
        self.assertEqual(started, [('speed', False), ('speed', False)])

    def test_the_page_can_switch_it_and_test_buttons_are_turned_away(self):
        with server.DashboardServer(port=0) as app:
            app.game_mode = self.game(Card())
            threading.Thread(target=app.serve_forever, kwargs={'poll_interval': .01}, daemon=True).start()
            self.addCleanup(app.shutdown)

            def call(method, path, body=None, token=app.token):
                connection = HTTPConnection('127.0.0.1', app.server_port, timeout=10)
                headers = {'X-Argos-Token': token, 'Content-Type': 'application/json'}
                connection.request(method, path, None if body is None else json.dumps(body), headers)
                reply = connection.getresponse()
                value = reply.status, json.loads(reply.read())
                connection.close()
                return value

            self.assertEqual(call('POST', '/api/game-mode', {'on': True}, token='wrong')[0], 403)
            for bad in ({'on': 'yes'}, {}, {'on': True, 'more': 1}):
                self.assertEqual(call('POST', '/api/game-mode', bad)[0], 400)
            self.assertEqual(call('GET', '/api/game-mode'), (200, {'on': False, 'phase': 'off'}))
            status, value = call('POST', '/api/game-mode', {'on': True})
            self.assertEqual((status, value['on']), (200, True))
            for path in sorted(server.NEEDS_THE_CARD):
                self.assertEqual(call('POST', path, {'size': 'quick'}), (409, {'error': game_mode.MESSAGE}), path)
            self.assertTrue(call('GET', '/api/activity')[1]['gameMode']['on'])
            self.assertEqual(call('POST', '/api/game-mode', {'on': False}), (200, {'on': False, 'phase': 'off'}))
            self.assertNotIn('Game mode', json.dumps(call('POST', '/api/faceoff/start', {'question': '', 'models': []})[1]))

    def test_every_blocked_button_is_a_real_route(self):
        source = (ROOT / 'runtime/argoslive/web/server.py').read_text(encoding='utf-8')
        body = source.split('))\n', 1)[1]
        for path in server.NEEDS_THE_CARD:
            action = path.removeprefix('/api/auto-climb/')
            self.assertTrue(f"'{path}'" in body or (action != path and f"'{action}'" in body), path)


if __name__ == '__main__':
    unittest.main()
