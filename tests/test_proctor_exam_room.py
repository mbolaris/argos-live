import importlib.util
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.proctor.exam_room import View

SPEC = importlib.util.spec_from_file_location('exam_room_fixture', ROOT / 'scripts/serve-exam-room-fixture.py')
FIXTURE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(FIXTURE)


def keys(value):
    if isinstance(value, dict):
        return [key for key, nested in value.items()] + [key for nested in value.values() for key in keys(nested)]
    if isinstance(value, list):
        return [key for nested in value for key in keys(nested)]
    return []


class ExamRoomTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='argos-exam-room-test-')
        self.server, self.db = FIXTURE.prepare(Path(self.temporary.name))

    def tearDown(self):
        self.server.server_close()
        self.db.close()
        self.temporary.cleanup()

    def test_projects_durable_live_state_and_timeout_without_keys(self):
        data = self.server.exam_room.snapshot()
        self.assertEqual(data['active']['state'], 'ACTIVE')
        self.assertEqual([entry['state'] for entry in data['active']['palette']],
                         ['answered', 'current', 'unanswered', 'unanswered', 'unanswered'])
        self.assertEqual(data['active']['latest_answer']['position'], 1)
        self.assertEqual(data['active']['current']['position'], 2)
        self.assertTrue(data['break']['timed_out'])
        self.assertTrue(data['break']['another_run'])
        self.assertNotIn('correct', data['active']['current'])
        self.assertNotIn('correct_answer', data['active']['current'])
        self.assertFalse({'session_id', 'examinee_token', 'token_hash', 'answer_key', 'correct_answer'} & set(keys(data)))

    def test_practice_and_sealed_counts_and_misses_stay_separate(self):
        data = self.server.exam_room.snapshot()
        self.assertEqual(len(data['practice']), 1)
        self.assertEqual(len(data['sealed']), 1)
        self.assertGreaterEqual(len(data['practice'][0]['sections']), 2)
        self.assertGreaterEqual(len(data['sealed'][0]['sections']), 2)
        self.assertTrue(any(row['partition'] == 'practice' for row in data['misses']))
        self.assertTrue(any(row['partition'] == 'sealed' for row in data['misses']))
        for partition, results in (('practice', data['practice']), ('sealed', data['sealed'])):
            misses = sum(row['count'] for row in data['misses'] if row['partition'] == partition)
            self.assertGreater(misses, 0)
            self.assertIn(f'{misses} recorded misses', results[0]['debrief'])
        visible_copy = ' '.join([data['disclaimer'], data['active']['disclaimer'],
                                 *(result['disclaimer'] for result in data['sealed'])]).casefold()
        self.assertNotIn('scaled score', visible_copy)
        self.assertNotIn('percentile', visible_copy)
        self.assertNotIn('pass/fail', visible_copy)

    def test_form_disclaimers_cannot_add_forbidden_score_language(self):
        cart = SimpleNamespace(manifest={'disclaimer':
            'Original practice. It is not an IQ test and is not calibrated to people. '
            'It reports section counts only; no IQ score or percentile is available.'})
        visible = View._disclaimer(cart).casefold()
        self.assertNotIn('scaled score', visible)
        self.assertNotIn('percentile', visible)
        self.assertNotIn('pass/fail', visible)
        self.assertIn('not an iq test', visible)
        self.assertIn('raw counts only', visible)


if __name__ == '__main__':
    unittest.main()
