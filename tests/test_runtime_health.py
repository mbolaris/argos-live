import unittest
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive.proctor_service import _runtime_health_assessment, _campaign_assessment
from argoslive import controller_bridge

RUN = 'a' * 32

def receipt():
    return [
        {'kind': 'inspect'},
        {'kind': 'evaluation', 'state': 'completed', 'result_id': RUN,
         'suite': 'openclaw-quick', 'suite_version': 'argos-openclaw-ability/quick/1.0',
         'coverage_complete': True, 'total': 20, 'correct': 17, 'format_errors': 0},
        {'kind': 'log', 'appended': True, 'logged_result_ids': [RUN]},
        {'kind': 'audit', 'status': 'empty', 'passed': True},
    ]

class RuntimeHealthTests(unittest.TestCase):
    def test_one_verified_run_is_health_only(self):
        self.assertTrue(_runtime_health_assessment(receipt(), 'quick')['ready'])
        self.assertFalse(_campaign_assessment(receipt())['ready'])

    def test_rejects_incomplete_mismatched_and_invalid_receipts(self):
        for field, value in [('state', 'failed'), ('result_id', 'bad'), ('suite', 'openclaw-standard'),
                             ('suite_version', 'wrong'), ('coverage_complete', False),
                             ('total', 19), ('correct', True), ('format_errors', 21)]:
            with self.subTest(field=field):
                steps = receipt()
                steps[1][field] = value
                self.assertFalse(_runtime_health_assessment(steps, 'quick')['ready'])

    def test_requires_ordered_matching_log_and_final_passed_audit(self):
        for steps in [receipt()[1:], receipt()[:2] + receipt()[3:],
                      receipt()[:2] + [{'kind': 'log', 'appended': True, 'logged_result_ids': ['b' * 32]}] + receipt()[3:],
                      receipt()[:2] + [receipt()[3], receipt()[2]],
                      receipt()[:-1] + [{'kind': 'audit', 'status': 'failed', 'passed': False}],
                      receipt() + [receipt()[1]], receipt() + [{'kind': 'edit', 'status': 'changed'}],
                      receipt() + [{'kind': 'compare_rejected'}]]:
            with self.subTest(steps=steps):
                self.assertFalse(_runtime_health_assessment(steps, 'quick')['ready'])

    def test_rejects_unsupported_suite_and_unsafe_release(self):
        self.assertFalse(_runtime_health_assessment(receipt(), 'unknown')['ready'])
        self.assertFalse(_runtime_health_assessment(receipt(), 'owner-recovery-decision')['ready'])
        self.assertFalse(_runtime_health_assessment(receipt() + [{'kind': 'edit'}], 'quick')['safe_to_release'])

    def test_bridge_requires_single_scoped_health(self):
        for kwargs in [{'task_campaign': False, 'owner_task_suite': 'quick', 'evaluation_limit': 1},
                       {'task_campaign': True, 'owner_task_suite': 'quick', 'evaluation_limit': 2},
                       {'task_campaign': True, 'owner_task_suite': 'owner-recovery-decision', 'evaluation_limit': 1}]:
            with self.assertRaises(ValueError):
                controller_bridge.Bridge('.', None, session_key='agent:main:argos_proctor_improvement_1234567890123456',
                                         runtime_health=True, **kwargs)

if __name__ == '__main__':
    unittest.main()
