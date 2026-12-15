import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import workshop_policy


class WorkshopPolicyTests(unittest.TestCase):
    def test_legacy_policy(self):
        config = {}
        workshop_policy.apply(config, '2026.11.3')
        self.assertEqual(workshop_policy.schema_id('2026.11.3'), 'skills-workshop-v1')
        self.assertTrue(workshop_policy.is_safe(config, '2026.11.3'))
        self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))

    def test_modern_policy_requires_both_tool_denials(self):
        config = {'tools': {'deny': ['exec']}}
        workshop_policy.apply(config, '2026.12.5')
        self.assertEqual(workshop_policy.schema_id('2026.12.5'), 'skill-library-tools-v1')
        self.assertEqual(config['tools']['deny'], ['exec', 'skill_workshop', 'skill_library'])
        config['plugins'] = {'allow': ['argos-improve', 'skill-workshop']}
        self.assertTrue(workshop_policy.is_safe(config, '2026.12.5'))
        config['tools']['deny'].remove('skill_library')
        self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))

    def test_malformed_and_unknown_versions_fail_closed(self):
        for config in (None, [], {'tools': []}, {'tools': {'deny': [{}]}},
                       {'skills': {'workshop': {'autonomous': {'mode': 'off'}}}}):
            self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))
        with self.assertRaises(ValueError):
            workshop_policy.is_safe({}, '2026.12')


if __name__ == '__main__':
    unittest.main()
