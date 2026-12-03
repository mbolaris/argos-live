import copy
import json
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import proctor_service
from argoslive.proctor import Cartridge, compile_cartridge, reasoning_forms

real_smoke = runpy.run_path(str(ROOT / 'scripts/smoke-reasoning-real.py'))


class ReasoningFormTests(unittest.TestCase):
    def setUp(self):
        self.definition = json.loads(reasoning_forms.DEFINITION.read_text(encoding='utf-8'))
        self.sidecar = json.loads(reasoning_forms.SIDECAR.read_text(encoding='utf-8'))

    def test_shipped_battery_has_two_original_twenty_item_forms_and_three_sections(self):
        summary = reasoning_forms.validate(self.definition, self.sidecar)
        self.assertEqual(summary, {
            'forms': 2, 'practice_items': 20, 'sealed_items': 20,
            'sections': ['patterns', 'series', 'relations'],
        })
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'reasoning.sqlite3'
            compile_cartridge(self.definition, path)
            cartridge = Cartridge(path)
        self.assertEqual(cartridge.manifest['title'], 'Reasoning battery (IQ-test style)')
        self.assertIn('human norms', cartridge.manifest['disclaimer'])
        self.assertEqual(set(cartridge.forms), {'reasoning-practice-v1', 'reasoning-heldout-v1'})
        self.assertEqual(len(cartridge.items), 40)

    def test_checker_rejects_iq_claims_wrong_section_shape_and_duplicate_prompts(self):
        invalid = copy.deepcopy(self.definition)
        invalid['manifest']['disclaimer'] = 'This form reports an IQ score.'
        with self.assertRaisesRegex(ValueError, 'human-norm disclaimer'):
            reasoning_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][0]['modules'][0]['items'].pop()
        with self.assertRaisesRegex(ValueError, 'question count or section'):
            reasoning_forms.validate(invalid, self.sidecar)
        invalid = copy.deepcopy(self.definition)
        invalid['forms'][1]['modules'][0]['items'][0]['prompt'] = \
            invalid['forms'][0]['modules'][0]['items'][0]['prompt']
        with self.assertRaisesRegex(ValueError, 'repeated prompt'):
            reasoning_forms.validate(invalid, self.sidecar)

    def test_every_distractor_has_a_taxonomy_owned_code_and_explanation(self):
        invalid = copy.deepcopy(self.sidecar)
        invalid['cards'][0]['wrong_options'].pop(next(iter(invalid['cards'][0]['wrong_options'])))
        with self.assertRaisesRegex(ValueError, 'Every wrong option'):
            reasoning_forms.validate(self.definition, invalid)
        invalid = copy.deepcopy(self.sidecar)
        invalid['cards'][0]['wrong_options']['B']['code'] = 'logic.unknown'
        with self.assertRaisesRegex(ValueError, 'Invalid distractor diagnosis'):
            reasoning_forms.validate(self.definition, invalid)

    def test_assessment_stops_before_heldout_if_practice_is_incomplete(self):
        incomplete = {'status': 'incomplete', 'modelled_on': 'style', 'disclaimer': 'raw only',
                      'result': {'domains': {'patterns': {'correct': 2, 'total': 7}}}}
        with patch.object(proctor_service, 'default_cartridge', return_value=Path('private.sqlite3')):
            with patch.object(proctor_service, '_run_hosted_form', return_value=incomplete) as run:
                result = proctor_service.run_reasoning_assessment(Path('.'))
        self.assertEqual(result['status'], 'incomplete')
        self.assertIsNone(result['held_out'])
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[2], 'reasoning-practice-v1')
        self.assertEqual(set(result['practice']), {'status', 'sections'})

    def test_assessment_projects_only_section_counts_and_uses_separate_sessions(self):
        practice = {'status': 'completed', 'modelled_on': 'style', 'disclaimer': 'human norms',
                    'result': {'domains': {
                        'patterns': {'correct': 7, 'total': 7},
                        'series': {'correct': 6, 'total': 7},
                        'relations': {'correct': 5, 'total': 6},
                    }, 'correct': 18, 'total': 20, 'items': ['must not leave host']}}
        held_out = {'status': 'completed', 'result': {'domains': {
            'patterns': {'correct': 6, 'total': 7},
            'series': {'correct': 7, 'total': 7},
            'relations': {'correct': 4, 'total': 6},
        }, 'correct': 17, 'total': 20}}
        with patch.object(proctor_service, 'default_cartridge', return_value=Path('private.sqlite3')):
            with patch.object(proctor_service, '_run_hosted_form', side_effect=[practice, held_out]) as run:
                result = proctor_service.run_reasoning_assessment(Path('.'))
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['practice']['sections']['patterns'], {'correct': 7, 'total': 7})
        self.assertNotIn('total', result['practice'])
        self.assertNotIn('items', result['practice'])
        self.assertEqual([call.args[2] for call in run.call_args_list],
                         ['reasoning-practice-v1', 'reasoning-heldout-v1'])
        self.assertEqual([call.kwargs['tier'] for call in run.call_args_list], ['practice', 'held_out'])
        self.assertNotEqual(run.call_args_list[0].kwargs['session_key'],
                            run.call_args_list[1].kwargs['session_key'])

    def test_text_result_has_only_section_counts_and_human_norm_line(self):
        result = {
            'status': 'completed',
            'practice': {'status': 'completed', 'sections': {
                'patterns': {'correct': 7, 'total': 7}, 'series': {'correct': 6, 'total': 7},
                'relations': {'correct': 5, 'total': 6}}},
            'held_out': {'status': 'completed', 'sections': {
                'patterns': {'correct': 6, 'total': 7}, 'series': {'correct': 7, 'total': 7},
                'relations': {'correct': 4, 'total': 6}}},
        }
        output = StringIO()
        with patch.object(proctor_service, 'run_reasoning_assessment', return_value=result):
            with redirect_stdout(output):
                proctor_service.main(['reasoning'])
        value = output.getvalue()
        self.assertIn('Patterns and grids 7/7', value)
        self.assertIn('Sequences 6/7', value)
        self.assertIn('Analogies and spatial rules 5/6', value)
        self.assertIn('An IQ score would require human norms', value)
        self.assertNotIn('percentile', value.casefold())
        self.assertNotIn('18/20', value)

    def test_hosted_acceptance_requires_section_only_public_result(self):
        result = {
            'status': 'completed', 'modelled_on': 'Original matrix-pattern and series questions.',
            'disclaimer': 'This is not an IQ test and is not calibrated to human norms.',
        }
        for label in ('practice', 'held_out'):
            result[label] = {'status': 'completed', 'sections': {
                'patterns': {'correct': 5, 'total': 7},
                'series': {'correct': 6, 'total': 7},
                'relations': {'correct': 4, 'total': 6},
            }}
        real_smoke['validate_public_result'](result)
        invalid = copy.deepcopy(result)
        invalid['practice']['aggregate'] = {'correct': 15, 'total': 20}
        with self.assertRaisesRegex(ValueError, 'section-only public projection'):
            real_smoke['validate_public_result'](invalid)
        invalid = copy.deepcopy(result)
        invalid['held_out']['sections']['relations']['total'] = 7
        with self.assertRaisesRegex(ValueError, 'section raw count is invalid'):
            real_smoke['validate_public_result'](invalid)

    def test_hosted_failure_receipt_filters_worker_text_and_turn_identifiers(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'controller-failure.json'
            path.write_text(json.dumps({
                'schema': 'argos-controller-failure/1',
                'failure': {
                    'code': 'worker-exit', 'exception_class': 'RuntimeError', 'returncode': 1,
                    'stdout_bytes': 42, 'stderr_bytes': 17,
                    'worker_response': {
                        'json_valid': True, 'status': 'error', 'error_code': 'MODEL_TIMEOUT',
                        'session_id': 'private-session-id', 'raw_text': 'private model output',
                    },
                    'stderr': 'private stderr and token',
                },
            }), encoding='utf-8')
            safe = real_smoke['safe_failure'](path)
        encoded = json.dumps(safe)
        self.assertEqual(safe['code'], 'worker-exit')
        self.assertEqual(safe['worker_response']['error_code'], 'MODEL_TIMEOUT')
        self.assertNotIn('private-session-id', encoded)
        self.assertNotIn('private model output', encoded)
        self.assertNotIn('private stderr', encoded)

    def test_hosted_progress_exports_only_bounded_turn_facts(self):
        event = {
            'phase': 'practice', 'stage': 'turn-finished', 'turn': 3, 'total': 48,
            'state': 'ACTIVE', 'session_id': 'private-session-id', 'model_text': 'private output',
        }
        safe = real_smoke['safe_progress'](event, 12.3)
        self.assertEqual(safe, {
            'elapsed_seconds': 12.3, 'phase': 'practice', 'stage': 'turn-finished',
            'state': 'ACTIVE', 'turn': 3, 'total': 48,
        })


if __name__ == '__main__':
    unittest.main()
