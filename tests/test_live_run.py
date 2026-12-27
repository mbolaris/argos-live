from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import bench_openclaw
from argoslive.web import live_run, remote_monitor, workspace

NOW = datetime(2026, 12, 27, 16, 0, tzinfo=timezone.utc)


def ago(seconds):
    return (NOW - timedelta(seconds=seconds)).isoformat()


class LiveRunTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.path = self.home / live_run.FILE
        self.path.parent.mkdir(parents=True)

    def save(self, **changes):
        self.path.write_text(json.dumps({
            'schema': 'argos-assistant-bench-live/1', 'suite': 'openclaw-long-jobs', 'phase': 'running', 'started': ago(900),
            'updated': ago(40), 'model': 'ollama/fixture:8b', 'completed': 3, 'total': 24,
            'current': {'item_id': 'secret-item', 'category': 'plan'},
            'items': [{'item_id': 'secret-item-0', 'correct': False, 'answer': 'secret answer'},
                      {'item_id': 'secret-item-1', 'correct': True, 'answer': 'secret answer'},
                      {'item_id': 'secret-item-2', 'correct': True, 'answer': 'secret answer'}], **changes}))

    def current(self):
        return live_run.current(self.home, now=NOW)

    def test_shows_counts_and_never_a_question_or_answer(self):
        self.save()
        run = self.current()
        self.assertEqual((run['title'], run['model'], run['completed'], run['total'], run['correct'], run['scored_total']),
                         ('long-jobs', 'ollama/fixture:8b', 3, 24, 2, 3))
        self.assertEqual((run['elapsed_seconds'], run['pass_streak'], run['miss_streak']), (900, 2, 0))
        self.assertEqual(run['current'], {'category': 'plan', 'state': 'asking'})
        self.assertNotIn('secret', json.dumps(run))
        match = {}
        self.save(run_id='a' * 32, suite_version='argos-openclaw-ability/long-jobs/1.1.0')
        run = live_run.current(self.home, match, now=NOW)
        self.assertEqual((match['run_id'], match['scored_ids'][0]), ('a' * 32, 'secret-item-0'))
        self.assertNotIn('secret', json.dumps(run))

    def test_a_finished_silent_or_damaged_file_is_not_a_running_test(self):
        for changes in ({'phase': 'completed'}, {'phase': 'interrupted'}, {'updated': ago(601)}, {'updated': ago(-3600)},
                        {'started': None}, {'updated': 7}):
            self.save(**changes)
            self.assertIsNone(self.current(), changes)
        for text in ('', '[]', '{"phase": "running"}', '[' * 5000):
            self.path.write_text(text)
            self.assertIsNone(self.current())
        self.path.unlink()
        self.assertIsNone(self.current())

    def test_an_unexpected_name_is_not_passed_on(self):
        self.save(suite='openclaw-<b>x</b>', items=None, current=None)
        self.assertEqual((self.current()['title'], self.current()['current']), ('Test', {}))

    def test_the_real_writer_is_readable_before_and_after_the_first_answer(self):
        board = bench_openclaw.LiveBoard(self.home, 'pc-admin')
        self.assertEqual(live_run.current(self.home)['state'], 'starting')
        board.update({'phase': 'asking', 'completed': 0, 'total': 25, 'run_id': 'a', 'item_id': 'x', 'category': 'storage', 'suite_version': 'argos-openclaw-ability/pc-admin/1.0.0',
                      'model': 'ollama/fixture:8b'})
        run = live_run.current(self.home)
        self.assertEqual((run['title'], run['model'], run['completed'], run['total'], run['scored_total']),
                         ('pc-admin', 'ollama/fixture:8b', 0, 25, 0))
        self.assertEqual(remote_monitor.running_now(self.server({'state': 'idle'}))[0]['run_id'], 'a')
        board.finish({'state': 'completed', 'id': 'a'})
        self.assertIsNone(live_run.current(self.home))

    def server(self, lap):
        idle = SimpleNamespace(snapshot=lambda: {'state': 'idle'})
        return SimpleNamespace(owner_home=self.home, proctor_campaign=None, auto_climb=None, queue_controller=idle, lab=None,
                               startup=None, lap_controller=SimpleNamespace(snapshot=lambda: lap),
                               benchmarks=SimpleNamespace(listing=lambda: {'runs': []}))

    def test_the_apps_own_work_comes_first(self):
        bench_openclaw.LiveBoard(self.home, 'pc-admin')
        run = remote_monitor.running_now(self.server({'state': 'idle'}))[0]
        self.assertEqual((run['kind'], 'run_id' in run), ('command-run', False))  # No question asked yet, so no id.
        lap = {'state': 'running', 'stage': 'ability:long-jobs', 'progress': {'completed': 1, 'total': 24, 'run_id': 'b' * 32}}
        run = remote_monitor.running_now(self.server(lap))[0]
        self.assertEqual((run['kind'], run['run_id']), ('lap', 'b' * 32))

    def test_home_on_the_desktop_shows_both_kinds(self):
        def running(lap):
            return [row for row in workspace.snapshot(self.server(lap))['runs'] if row['status'] == 'running']
        self.assertEqual(running({'state': 'idle'}), [])
        lap = {'state': 'running', 'stage': 'ability:long-jobs', 'progress': {'completed': 1, 'total': 24}}
        self.assertEqual([(row['completed'], row['total']) for row in running(lap)], [(1, 24)])
        bench_openclaw.LiveBoard(self.home, 'pc-admin')
        self.assertEqual([row['title'] for row in running({'state': 'idle'})], ['pc-admin'])


if __name__ == '__main__':
    unittest.main()
