import hashlib
from http.client import HTTPConnection
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'runtime'), str(ROOT / 'scripts')]
from argoslive.web import play, server
from harder_pilot import extension_tasks, extension_verify


def solved():
    found = {}
    for name in dir(extension_tasks):
        group = getattr(extension_tasks, name)
        if isinstance(group, (list, tuple)) and group and isinstance(group[0], dict):
            for task in group:
                key = task.get('task_id') or task.get('id') or ''
                if key.startswith('ex-'):
                    found[key] = extension_verify.expected_for_extension_task(task)
    return found


def digest(kind, value):
    if kind == 'str_set':
        text = json.dumps(sorted(value), separators=(',', ':'))
    else:
        text = str(value).lower() if kind == 'bool' else str(value)
    return hashlib.sha256(f'{kind}:{text}'.encode()).hexdigest()


class PuzzleTests(unittest.TestCase):
    def test_every_answer_can_be_entered_and_is_accepted(self):
        answers, puzzles = solved(), play.puzzles()
        self.assertEqual({p['id'] for p in puzzles}, set(answers))
        self.assertEqual(len(puzzles), 30)
        for puzzle in puzzles:
            self.assertEqual({f['key'] for f in puzzle['fields']}, set(puzzle['expected']), puzzle['id'])
            for field in puzzle['fields']:
                value = answers[puzzle['id']][field['key']]
                where = f"{puzzle['id']} {field['key']}"
                # Compare without printing, so a failure does not give a puzzle away.
                self.assertTrue(digest(field['type'], value) == puzzle['expected'][field['key']], where)
                if field['options']:
                    self.assertTrue(value in field['options'], where)
                if puzzle['kind'] == 'code':
                    self.assertTrue(str(value) in puzzle['symbols'], where)
                if field['type'] == 'str_set':
                    self.assertTrue(set(value) <= {doc['id'] for doc in puzzle['docs']}, where)

    def test_wording_is_plain_and_keeps_every_rule(self):
        tasks = {task['task_id']: task for task in play._source()['tasks']}
        for puzzle in play.puzzles():
            text = ' '.join(row['text'] for row in puzzle['text'])
            for key in puzzle['expected']:
                if '_' in key:
                    self.assertNotRegex(text, rf'\b{key}\b', puzzle['id'])
            prompt = tasks[puzzle['id']]['prompt'].partition('\nReturn ONLY')[0]
            kept = len(puzzle['docs']) + len(puzzle['guesses']) + sum(row['rule'] for row in puzzle['text'])
            listed = [line for line in prompt.splitlines() if line.strip().startswith(('- ', '[DOC-')) or line.strip()[:1].isdigit()]
            self.assertEqual(kept, len(listed), puzzle['id'])
        self.assertIn('true rear wheel', str(next(p for p in play.puzzles() if p['id'] == 'ex-ar-10')))

    def test_model_results_match_the_source(self):
        tasks = {task['task_id']: task for task in play._source()['tasks']}
        for puzzle in play.puzzles():
            self.assertEqual(puzzle['beat_all'], all(m['missed'] for m in puzzle['models']), puzzle['id'])
            for model in puzzle['models']:
                self.assertEqual(model['right'], len(puzzle['fields']) - len(model['missed']), puzzle['id'])
            self.assertEqual(len(puzzle['models']), len(tasks[puzzle['id']]['results']))


class ProgressTests(unittest.TestCase):
    def test_a_solved_puzzle_stays_solved(self):
        with tempfile.TemporaryDirectory() as home:
            self.assertEqual(play.progress(home), {})
            play.record(home, 'ex-ar-02', solved=False, hint=True)
            row = play.record(home, 'ex-ar-02', solved=True, hint=False)['ex-ar-02']
            self.assertEqual((row['tries'], row['first'], row['hint']), (2, False, True))
            self.assertEqual(play.record(home, 'ex-ar-02', solved=False, hint=False)['ex-ar-02'], row)
            self.assertEqual(play.progress(home)['ex-ar-02'], row)

    def test_damaged_or_unknown_records_are_dropped(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / play.SAVED
            path.parent.mkdir(parents=True)
            path.write_text('{"ex-ar-01": {"tries": 1, "solved": "<b>"}, "other": {"tries": 1}, "ex-ar-03": {"tries": 2}}')
            self.assertEqual(play.progress(home), {'ex-ar-03': dict(tries=2, solved=None, first=False, hint=False)})
            path.write_text('not json')
            self.assertEqual(play.progress(home), {})
            with self.assertRaises(ValueError):
                play.record(home, '../x', solved=True, hint=False)


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = server.DashboardServer(port=0)
        self.app.owner_home = Path(self.temp.name)
        thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.app.server_close)
        self.addCleanup(self.app.shutdown)

    def call(self, method, path, body=None, headers=None):
        conn = HTTPConnection('127.0.0.1', self.app.server_port, timeout=5)
        conn.request(method, path, body=body, headers=headers or {})
        response = conn.getresponse()
        raw = response.read()
        conn.close()
        return response, raw

    def test_saving_a_try_needs_the_session_and_a_valid_result(self):
        good = json.dumps(dict(task='ex-ar-01', solved=True, hint=False))
        kind = {'Content-Type': 'application/json'}
        session = dict(kind, **{'X-Argos-Token': self.app.token})
        self.assertEqual(self.call('POST', '/api/play', good, kind)[0].status, 403)
        for bad in ('{}', '[]', 'x', json.dumps(dict(task='nope', solved=True, hint=False)),
                    json.dumps(dict(task='ex-ar-01', solved=1, hint=False))):
            self.assertEqual(self.call('POST', '/api/play', bad, session)[0].status, 400, bad)
        response, raw = self.call('POST', '/api/play', good, session)
        self.assertEqual(response.status, 200)
        self.assertTrue(json.loads(raw)['progress']['ex-ar-01']['first'])
        response, raw = self.call('GET', '/api/play', headers=session)
        self.assertEqual(len(json.loads(raw)['puzzles']), 30)

    def test_library_link_opens_argos_library_only_when_it_answers(self):
        path = '/library?token=' + self.app.token
        with patch.object(server, 'library_answers', return_value=True):
            response, _ = self.call('GET', path)
            self.assertEqual((response.status, response.getheader('Location')), (302, server.LIBRARY))
        with patch.object(server, 'library_answers', return_value=False):
            self.assertTrue(self.call('GET', path)[0].getheader('Location').startswith('/archive?token='))
        self.assertEqual(self.call('GET', '/library')[0].status, 403)

    def test_settings_page_shows_only_the_controls(self):
        response, raw = self.call('GET', '/settings?token=' + self.app.token)
        self.assertEqual(response.status, 200)
        self.assertIn(b'data-view="settings"', raw)
        self.assertIn(b'id="workbench" open', raw)
        self.assertNotIn(b'data-view="settings"', self.call('GET', '/?token=' + self.app.token)[1])
        self.assertIn(b'id="settings-remote-section"', raw)

    def test_the_main_address_is_home_and_old_parts_have_their_own(self):
        token = 'token=' + self.app.token
        home = self.call('GET', '/home?' + token)[1]
        for path in ('/?' + token, '/?view=anything&' + token):
            self.assertEqual(self.call('GET', path)[1], home)
        self.assertNotIn(b'id="command-center"', home)
        for path, view in (('/improve?' + token, b'improve'), ('/?view=lab&' + token, b'lab')):
            response, raw = self.call('GET', path)
            self.assertEqual(response.status, 200)
            self.assertIn(b'data-view="' + view + b'"', raw)
            self.assertIn(b'id="workbench" open', raw)
            self.assertNotIn(b'__SESSION_TOKEN__', raw)
        # The right title is there before any script runs. The image's start-up check needs the old one on Model Lab.
        for path, title in (('/improve?', 'Self-improvement'), ('/settings?', 'Settings'), ('/?view=lab&', 'Mission control')):
            self.assertIn(f'<title>{title} · Argos Live</title>'.encode(), self.call('GET', path + token)[1])


if __name__ == '__main__':
    unittest.main()
