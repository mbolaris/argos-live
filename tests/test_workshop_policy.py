import unittest
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import workshop_policy


class WorkshopPolicyTests(unittest.TestCase):
    def test_2026_11_3_uses_legacy_skills_setting(self):
        config = {}
        workshop_policy.apply(config, '2026.11.3')
        self.assertEqual(workshop_policy.schema_id('2026.11.3'), 'skills-workshop-v1')
        self.assertEqual(config['skills']['workshop']['autonomous']['mode'], 'off')
        self.assertTrue(workshop_policy.is_safe(config, '2026.11.3'))
        self.assertFalse(workshop_policy.is_safe(
            {'plugins': {'entries': {'skill-workshop': {'config': {'autonomous': {'mode': 'off'}}}}}},
            '2026.11.3'))

    def test_2026_12_5_uses_plugin_setting_and_disables_plugin(self):
        config = {}
        workshop_policy.apply(config, '2026.12.5')
        entry = config['plugins']['entries']['skill-workshop']
        self.assertEqual(workshop_policy.schema_id('2026.12.5'), 'skill-workshop-plugin-v1')
        self.assertIs(entry['enabled'], False)
        self.assertEqual(entry['config']['autonomous']['mode'], 'off')
        self.assertNotIn('workshop', config['skills'])
        self.assertTrue(workshop_policy.is_safe(config, '2026.12.5'))

    def test_migrated_profile_with_off_mode_passes_but_legacy_only_does_not(self):
        migrated = {'plugins': {'entries': {'skill-workshop': {
            'config': {'autonomous': {'mode': 'off'}}}}}}
        self.assertTrue(workshop_policy.is_safe(migrated, '2026.12.5'))
        self.assertFalse(workshop_policy.is_safe(
            {'skills': {'workshop': {'autonomous': {'mode': 'off'}}}}, '2026.12.5'))

    def test_active_mode_fails_and_explicit_plugin_disable_is_safe(self):
        active = {'plugins': {'entries': {'skill-workshop': {
            'enabled': True, 'config': {'autonomous': {'mode': 'auto'}}}}}}
        disabled = {'plugins': {'entries': {'skill-workshop': {'enabled': False}}}}
        self.assertFalse(workshop_policy.is_safe(active, '2026.12.5'))
        self.assertTrue(workshop_policy.is_safe(disabled, '2026.12.5'))

    def test_rewritten_profile_requires_restricted_allowlist(self):
        config = {'plugins': {'enabled': True, 'allow': ['argos-improve'],
                              'entries': {'argos-improve': {'enabled': True}}},
                  'skills': {'allowBundled': [], 'load': {'watch': False}}}
        self.assertTrue(workshop_policy.is_safe(config, '2026.12.5'))
        config['plugins']['allow'].append('skill-workshop')
        self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))

    def test_explicit_deny_survives_host_allowlist_rewrite(self):
        config = {'plugins': {'enabled': True, 'allow': ['argos-improve', 'skill-workshop'],
                              'deny': ['skill-workshop'], 'entries': {'argos-improve': {'enabled': True}}}}
        self.assertTrue(workshop_policy.is_safe(config, '2026.12.5'))
        config['plugins']['deny'] = []
        self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))

    def test_unrecognized_version_fails_closed(self):
        with self.assertRaises(ValueError):
            workshop_policy.is_safe({}, '2026.12')

    def test_malformed_config_shapes_fail_closed(self):
        for config in (None, [], {'plugins': []},
                       {'plugins': {'entries': {'skill-workshop': {'config': []}}}},
                       {'skills': {'workshop': []}}):
            with self.subTest(config=config):
                self.assertFalse(workshop_policy.is_safe(config, '2026.12.5'))
                self.assertFalse(workshop_policy.is_safe(config, '2026.11.3'))


if __name__ == '__main__':
    unittest.main()
