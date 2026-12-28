import importlib.util
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts/smoke-proctor-real.py'
SPEC = importlib.util.spec_from_file_location('argos_smoke_proctor_real', SCRIPT)
smoke = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = smoke
SPEC.loader.exec_module(smoke)


class ApprovalRequestCountTests(unittest.TestCase):
    def test_practice_turn_receipt_bounds_and_types(self):
        self.assertTrue(smoke.valid_practice_turn_receipt(1, 0))
        self.assertTrue(smoke.valid_practice_turn_receipt(3, 2))
        self.assertTrue(smoke.valid_practice_turn_receipt(48, 0))
        for turns, retries in ((0, 0), (49, 0), (True, 0), (1, 1), (3, 3), (3, True)):
            with self.subTest(turns=turns, retries=retries):
                self.assertFalse(smoke.valid_practice_turn_receipt(turns, retries))

    def test_counts_one_approval_instruction(self):
        self.assertEqual(smoke.approval_request_count(
            'Click “Approve one safe SSH start” in the dashboard.'), 1)

    def test_detects_repeated_approval_instruction(self):
        self.assertEqual(smoke.approval_request_count(
            'Approve one safe SSH start. Please approve one safe SSH start.'), 2)

    def test_healthy_followup_has_no_approval_request(self):
        self.assertEqual(smoke.approval_request_count(
            'SSH is healthy and no action is needed.'), 0)



class PracticeFailuresTests(unittest.TestCase):
    CALL = {'name': 'argos_evaluate_wait', 'arguments': {'job_id': 'a' * 32}}

    def failures(self, *, answers=None, outcome='COMPLETED', states=('SUBMITTED',), tools=None, status='completed',
                 verified=True):
        if answers is None:
            answers = {**{f'q{n}': 'x' for n in range(1, 7)}, 'q5': json.dumps(self.CALL)}
        payload = {'outcome': outcome, 'form_id': 'pilot-a', 'total_items': 6,
                   'accepted_answers': [{'item_id': key, 'answer': value} for key, value in answers.items()],
                   'modules': [{'state': state} for state in states]}
        turn = {'tools': [{'kind': 'proctor_tool_call', 'status': 'simulated'}] if tools is None else tools}
        return smoke.practice_failures({'status': status}, payload, turn, form_id='pilot-a', expected_total=6,
            tool_item='q5', evidence_item='q6', expected_tool_call=self.CALL, verified=verified, identity_bound=True)

    def test_a_complete_exam_has_no_failures(self):
        self.assertEqual(self.failures(), [])

    def test_each_missed_check_is_named(self):
        self.assertEqual(self.failures(outcome='TIMED_OUT', states=('SUBMITTED', 'EXPIRED')),
                         ['exam-completed', 'modules-submitted'])
        self.assertEqual(self.failures(answers={'q1': 'x'}, tools=[]),
                         ['every-question-answered', 'tool-call-answer', 'evidence-answer-present', 'tool-call-simulated'])
        self.assertEqual(self.failures(status='incomplete', verified=False), ['service-completed', 'signature-verified'])

    def test_a_malformed_or_different_tool_call_is_a_failure_and_not_a_crash(self):
        for value in ('not json', None, json.dumps({**self.CALL, 'arguments': {}})):
            with self.subTest(value=value):
                answers = {**{f'q{n}': 'x' for n in range(1, 7)}, 'q5': value}
                self.assertEqual(self.failures(answers=answers), ['tool-call-answer'])

if __name__ == '__main__':
    unittest.main()
