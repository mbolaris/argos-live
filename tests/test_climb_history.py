import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.web.climb_history import active_proposal, capture, timeline, SESSION


class DecisionHistory(unittest.TestCase):
    def test_rollover_and_metadata(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root).resolve()
            path = home / SESSION
            path.parent.mkdir(parents=True)
            for index, verdict in enumerate(('failed', 'restored', 'practice-only', 'kept')):
                row = dict(
                    verdict=verdict,
                    timestamp=f'2026-12-1{index}T12:00:00Z',
                    proposed_by='Argos',
                    candidate=dict(
                        title='Try a change',
                        kind='instruction',
                        model='qwen4:35b',
                        instructions='private',
                    ),
                    reason='Download failed for private' if not index else 'private',
                    practice_comparison=dict(gains=['private'], regressions=[]),
                )
                path.write_text(json.dumps(dict(session_id=str(index), history=[row])))
                capture(path)
                capture(path)
            rows = timeline(home)
            self.assertEqual(len(rows), 4)
            self.assertEqual(rows[0]['lesson'], 'Model download failed before evaluation.')
            self.assertEqual(rows[-1]['practice']['gains'], 1)
            self.assertEqual(rows[-1]['change_kind'], 'prompt')
            self.assertEqual(rows[-1]['proposed_by'], 'Argos')
            self.assertEqual(rows[-1]['target'], 'qwen4:35b')
            self.assertNotIn('private', str(rows))
            path.write_text('{')
            self.assertEqual(timeline(home), rows)

    def test_a_finished_session_no_longer_has_an_open_proposal(self):
        with tempfile.TemporaryDirectory() as home:
            path = Path(home) / SESSION
            path.parent.mkdir(parents=True)
            for phase, expected in (('countdown', True), ('stage', True), ('paused', True), ('stopped', False),
                                    ('plateau', False), ('blocked', False), (None, False)):
                path.write_text(json.dumps({'phase': phase, 'proposal': {'title': 'Example'}}), encoding='utf-8')
                self.assertIs(active_proposal(home)['open'], expected, phase)

    def test_active_proposal_hides_instructions(self):
        with tempfile.TemporaryDirectory() as root:
            home = Path(root).resolve()
            path = home / SESSION
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps({
                'phase': 'evaluating',
                'active_model': 'qwen3.8:27b',
                'created_at': '2026-12-20T12:00:00Z',
                'stopping_reason': 'Testing retrieval prompt revision',
                'proposal': {
                    'title': 'Tighten archive citation rule',
                    'kind': 'prompt',
                    'proposed_by': 'Argos',
                    'model': 'qwen3.8:27b',
                    'instructions': 'SECRET PROMPT BODY',
                },
            }), encoding='utf-8')
            info = active_proposal(home)
            self.assertTrue(info['has_proposal'])
            self.assertEqual(info['title'], 'Tighten archive citation rule')
            self.assertEqual(info['change_kind'], 'prompt')
            self.assertEqual(info['proposed_by'], 'Argos')
            self.assertNotIn('SECRET', json.dumps(info))
