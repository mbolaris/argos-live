import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive.proctor import AgentSession, Cartridge, compile_cartridge
from argoslive.proctor import exam_forms
from argoslive import proctor_service


class ProctorExamFormTests(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads(exam_forms.DEFINITION.read_text(encoding='utf-8'))
        self.sidecar = json.loads(exam_forms.SIDECAR.read_text(encoding='utf-8'))

    def test_shipped_forms_have_full_two_section_routes_and_review_coverage(self):
        summary = exam_forms.validate(self.definition, self.sidecar)
        self.assertEqual((summary['forms'], summary['practice_items'], summary['sealed_items']), (2, 30, 30))
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'sat-style.sqlite3'
            compile_cartridge(self.definition, path)
            cartridge = Cartridge(path)
        self.assertEqual(cartridge.manifest['modelled_on'], self.definition['manifest']['modelled_on'])
        self.assertEqual(cartridge.manifest['disclaimer'], self.definition['manifest']['disclaimer'])
        self.assertEqual(len(cartridge.items), 60)
        self.assertEqual(set(cartridge.forms), {'sat-practice-v1', 'sat-sealed-v1'})

    def test_checker_requires_style_title_disclaimer_and_original_content(self):
        invalid = copy.deepcopy(self.definition)
        invalid['manifest']['title'] = 'SAT Practice Test'
        with self.assertRaisesRegex(ValueError, 'style-form name'):
            exam_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['manifest'].pop('disclaimer')
        with self.assertRaisesRegex(ValueError, 'modelled_on and disclaimer'):
            exam_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['manifest']['content_origin'] = 'published_practice_form'
        with self.assertRaisesRegex(ValueError, 'original, uncalibrated'):
            exam_forms.validate(invalid, self.sidecar)

    def test_checker_rejects_duplicate_forms_and_changed_routing_thresholds(self):
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][1]['form_id'] = invalid['forms'][0]['form_id']
        with self.assertRaisesRegex(ValueError, 'one practice form and one sealed form'):
            exam_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][0]['modules'][0]['routes'][0]['maximum'] = 3
        with self.assertRaisesRegex(ValueError, 'routing threshold'):
            exam_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][0]['modules'][0]['items'][0]['response_type'] = 'essay'
        with self.assertRaisesRegex(ValueError, 'answer contract'):
            exam_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][1]['modules'][0]['items'][0]['prompt'] = invalid['forms'][0]['modules'][0]['items'][0]['prompt']
        with self.assertRaisesRegex(ValueError, 'repeated item prompt'):
            exam_forms.validate(invalid, self.sidecar)

    def test_every_distractor_and_numeric_response_needs_a_reason_and_owned_code(self):
        invalid = copy.deepcopy(self.sidecar)
        first_mcq = next(card for card in invalid['cards'] if card['item_id'] == 'practice-rw1-01')
        first_mcq['wrong_options'].pop('A')
        with self.assertRaisesRegex(ValueError, 'Every wrong option'):
            exam_forms.validate(self.definition, invalid)
        invalid = copy.deepcopy(self.sidecar)
        first_numeric = next(card for card in invalid['cards'] if card['item_id'] == 'practice-math1-05')
        first_numeric['wrong_options']['numeric_response']['why'] = ''
        with self.assertRaisesRegex(ValueError, 'Invalid distractor diagnosis'):
            exam_forms.validate(self.definition, invalid)
        invalid = copy.deepcopy(self.sidecar)
        invalid['cards'].pop()
        with self.assertRaisesRegex(ValueError, 'does not cover every item'):
            exam_forms.validate(self.definition, invalid)

    def test_held_out_session_cannot_request_practice_feedback(self):
        engine = SimpleNamespace(cart=SimpleNamespace(forms={'sat-sealed-v1': {}}))
        exam = AgentSession(engine, caller_id='host', caller_token='host-secret',
                            form_id='sat-sealed-v1', tier='held_out', subject={},
                            policy={'enforcement_level': 'declared', 'assistance_policy': 'closed_book'})
        with self.assertRaisesRegex(ValueError, 'Scores are withheld'):
            exam.practice_feedback()

    def test_live_assessment_does_not_start_sealed_form_after_incomplete_practice(self):
        incomplete = {'status': 'incomplete', 'modelled_on': 'style', 'disclaimer': 'raw only'}
        with patch.object(proctor_service, 'default_cartridge', return_value=Path('private.sqlite3')):
            with patch.object(proctor_service, '_run_hosted_form', return_value=incomplete) as run:
                result = proctor_service.run_sat_assessment(Path('.'))
        self.assertEqual(result['status'], 'incomplete')
        self.assertIsNone(result['held_out'])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[2], 'sat-practice-v1')

    def test_live_assessment_uses_separate_practice_and_held_out_sessions(self):
        practice = {'status': 'completed', 'modelled_on': 'style', 'disclaimer': 'raw only'}
        held_out = {'status': 'completed'}
        with patch.object(proctor_service, 'default_cartridge', return_value=Path('private.sqlite3')):
            with patch.object(proctor_service, '_run_hosted_form', side_effect=[practice, held_out]) as run:
                result = proctor_service.run_sat_assessment(Path('.'))
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(run.call_count, 2)
        self.assertEqual([call.args[2] for call in run.call_args_list],
                         ['sat-practice-v1', 'sat-sealed-v1'])
        self.assertEqual([call.kwargs['tier'] for call in run.call_args_list],
                         ['practice', 'held_out'])
        self.assertNotEqual(run.call_args_list[0].kwargs['session_key'],
                            run.call_args_list[1].kwargs['session_key'])


if __name__ == '__main__':
    unittest.main()
