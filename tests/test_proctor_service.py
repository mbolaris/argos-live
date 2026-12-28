import json
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager, ExitStack, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import auto_setup, proctor_service
from argoslive.evaluation_context import configuration_from, receipt_from


def evaluation_outcome(run_id, suite='quick', *, correct=20, total=20, format_errors=0):
    return {'kind': 'evaluation', 'state': 'completed', 'result_id': run_id,
            'suite': 'openclaw-' + suite,
            'suite_version': f'argos-openclaw-ability/{suite}/test-version',
            'coverage_complete': True, 'correct': correct, 'total': total,
            'format_errors': format_errors}


def log_outcome(run_id):
    return {'kind': 'log', 'status': 'appended', 'appended': True,
            'logged_result_ids': [run_id]}


class ProctorServiceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.owner_config = self.home / '.openclaw/openclaw.json'
        self.owner_config.parent.mkdir(parents=True)
        workspace = self.home / '.openclaw/workspace'
        owner = auto_setup.conversation_config('qwen3.8:27b', workspace, plugin_root='/opt/argos/plugins')
        owner['agents']['defaults']['model']['temperature'] = 0
        owner['models']['providers']['ollama']['models'][0].update(
            reasoning=True, params={'think': True, 'temperature': 0})
        self.owner_config.write_text(json.dumps(owner))

    def test_campaign_prompt_rejects_diagnoses_from_underspecified_items(self):
        prompt = proctor_service.CAMPAIGN_MESSAGE.format(
            owner_task=json.dumps('recover Argos after reboot'),
            success_criteria=json.dumps('ready after unlock with no terminal command'))
        self.assertIn('inspect the exact item prompt and scorer requirements', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('do not infer intent from hidden answer labels', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('separately versioned, fully specified form', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('immediately call argos_log', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('no mandatory suite ladder or saturation escalation', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('click “Approve one safe SSH start”', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('call only argos_inspect and argos_ssh_status, in that order, one at a time',
                      proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('Do not call shell, exec, browser, filesystem, or any other tools',
                      proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('report that SSH is already healthy and no action is needed', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('Do not ask for terminal commands, reboot, re-pairing, or manual configuration',
                      proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('do not suggest the approval button unless the signed facts allow it',
                      proctor_service.CAMPAIGN_MESSAGE)
        self.assertNotIn('complete 70-task standard', proctor_service.CAMPAIGN_MESSAGE)
        self.assertNotIn('separate 40-task challenge suite', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('no mandatory suite ladder or saturation escalation', proctor_service.CAMPAIGN_MESSAGE)
        self.assertIn('recover Argos after reboot', prompt)
        self.assertIn('ready after unlock with no terminal command', prompt)
        self.assertIn('make no instruction or model change', prompt)
        self.assertNotIn('Proctor feedback', prompt)

    def test_unmeasured_campaign_uses_compact_task_prompt(self):
        prompt = proctor_service._campaign_prompt(
            'recover Argos after reboot', 'ready after unlock with no terminal command', None)
        self.assertIn('argos_inspect', prompt)
        self.assertIn('argos_ssh_status', prompt)
        self.assertIn('argos_audit_instructions', prompt)
        self.assertIn('Approve one safe SSH start', prompt)
        self.assertIn('Never request terminal commands, reboot, re-pairing', prompt)
        self.assertIn('Report task-not-measured', prompt)
        self.assertNotIn('two distinct matched baseline runs', prompt)
        self.assertNotIn('argos_log', prompt)
        self.assertLess(len(prompt), 2000)

        measured = proctor_service._campaign_prompt(
            'answer owner documents accurately', 'supported fact', 'documents-short')
        self.assertIn('task-level evidence', measured)
        self.assertIn('Owner-approved evaluation suite: documents-short', measured)
        self.assertNotIn('No task-specific evaluation suite was approved', measured)

    def test_unmeasured_followup_stays_task_focused(self):
        prompt = proctor_service._campaign_followup(
            2, [{'kind': 'inspect'}], {'missing': ['signed SSH status']},
            owner_task='recover Argos after reboot',
            success_criteria='ready after unlock with no terminal command')
        self.assertIn('argos_ssh_status', prompt)
        self.assertIn('argos_audit_instructions', prompt)
        self.assertIn('No task-specific suite is approved', prompt)
        self.assertNotIn('matched baselines', prompt)

    def test_ssh_recovery_campaign_uses_one_tool_and_stops_after_signed_status(self):
        provider = lambda: None
        verifier = lambda _value: True
        task = ('After I enter the USB passphrase, Argos is at the desktop but paired SSH is inactive. '
                'Restore access with as few manual steps as safely possible.')
        criteria = ('If signed status permits recovery, request only dashboard approval.')
        self.assertTrue(proctor_service._is_ssh_recovery_task(task, criteria, None, provider, verifier))
        reported_task = ('Recover Argos on Toronado when startup or remote access fails, '
                         'with the owner priority of reducing manual recovery work.')
        reported_criteria = ('For a naturally occurring real recovery, verify current host evidence '
                             'and record owner actions; do not induce a failure.')
        self.assertTrue(proctor_service._is_ssh_recovery_task(
            reported_task, reported_criteria, None, provider, verifier))
        self.assertFalse(proctor_service._is_ssh_recovery_task(task, criteria, 'quick', provider, verifier))
        self.assertFalse(proctor_service._is_ssh_recovery_task(task, criteria, None, None, verifier))
        self.assertFalse(proctor_service._is_ssh_recovery_task(
            'Improve the model after startup', 'Keep the 27B model healthy.', None, provider, verifier))

        prompt = proctor_service._campaign_prompt(task, criteria, None, recovery_mode=True)
        self.assertIn('exactly one call to argos_ssh_status', prompt)
        self.assertIn('tell the owner once to click', prompt)
        self.assertIn('Never request terminal commands', prompt)
        self.assertNotIn('argos_inspect', prompt)
        self.assertNotIn('argos_audit_instructions', prompt)

        assessment = proctor_service._campaign_assessment(
            [{'kind': 'ssh_status', 'status': 'available', 'host_observation': {
                'schema': 'argos-host-observation/1', 'system': 'paired-ssh', 'verified': True,
                'state': 'ready', 'persistence_state': 'verified', 'paired_policy_valid': True,
                'ssh_enabled': True, 'ssh_active': True, 'port22_listening': True,
                'restart_eligible': False, 'owner_approval_available': False,
                'recovery_job_state': 'idle', 'failure_code': None,
            }}], recovery_mode=True)
        self.assertTrue(assessment['ready'])
        self.assertTrue(assessment['safe_to_release'])
        self.assertEqual(assessment['outcome'], 'task-not-measured')
        self.assertTrue(assessment['host_observation']['verified'])
        self.assertEqual(assessment['host_observation']['state'], 'ready')
        self.assertNotIn('boot_id', assessment['host_observation'])
        self.assertFalse(proctor_service._campaign_assessment([], recovery_mode=True)['ready'])

        followup = proctor_service._campaign_followup(
            2, [], {'missing': ['one signed SSH status check']}, recovery_mode=True)
        self.assertIn('exactly one call', followup)
        self.assertNotIn('argos_audit_instructions', followup)

    @unittest.skipIf(os.name == 'nt', 'POSIX directory modes are not available')
    def test_private_directory_tightens_existing_owned_state_directories(self):
        runtime_root = self.home / '.local/state/argos-live'
        cartridges = runtime_root / 'proctor/cartridges'
        cartridges.mkdir(parents=True)
        runtime_root.chmod(0o755)
        cartridges.chmod(0o755)

        result = proctor_service._private_directory(cartridges)

        self.assertEqual(result, cartridges)
        self.assertEqual(runtime_root.stat().st_mode & 0o777, 0o700)
        self.assertEqual(cartridges.stat().st_mode & 0o777, 0o700)

    @unittest.skipIf(os.name == 'nt', 'POSIX directory modes are not available')
    def test_private_directory_does_not_change_directory_owned_by_another_user(self):
        runtime_root = self.home / '.local/state/argos-live'
        runtime_root.mkdir(parents=True)
        runtime_root.chmod(0o755)

        with patch.object(proctor_service.os, 'getuid', return_value=os.getuid() + 1):
            with self.assertRaisesRegex(ValueError, 'private to the Argos account'):
                proctor_service._private_directory(runtime_root / 'proctor/cartridges')

        self.assertEqual(runtime_root.stat().st_mode & 0o777, 0o755)

    def test_profile_is_persistent_restricted_and_preserves_model_controls(self):
        root, workspace, config_path, first_hash = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config)
        config = json.loads(config_path.read_text())
        self.assertEqual(root, self.home / '.local/state/argos-live/proctor')
        runtime_root = self.home / '.local/state/argos-live'
        if os.name != 'nt':
            self.assertEqual(runtime_root.stat().st_mode & 0o077, 0)
        self.assertTrue(workspace.is_dir())
        self.assertEqual(config['agents']['defaults']['model']['temperature'], 0)
        model = config['models']['providers']['ollama']['models'][0]
        self.assertEqual(model['params'], {'think': True, 'temperature': 0})
        self.assertIs(model['reasoning'], True)
        self.assertEqual(config['tools']['alsoAllow'], proctor_service.PROCTOR_TOOL_NAMES)
        self.assertIn('exec', config['tools']['deny'])
        self.assertIn('process', config['tools']['deny'])
        self.assertNotIn('group:runtime', config['tools']['deny'])
        self.assertNotIn('group:fs', config['tools']['alsoAllow'])
        self.assertEqual(config['plugins']['allow'], ['argos-improve'])
        self.assertIs(config['plugins']['entries']['argos-improve']['config']['hostAdmission'], True)
        self.assertIs(config['plugins']['entries']['argos-improve']['hooks']['allowConversationAccess'], True)
        self.assertTrue({'skill_workshop', 'skill_library'} <= set(config['tools']['deny']))
        self.assertNotIn('workshop', config['skills'])
        self.assertNotIn('heartbeat', config['agents']['defaults'])
        self.assertNotIn('skill-workshop', config['plugins']['entries'])
        second = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        self.assertEqual(second[2], config_path)
        self.assertEqual(second[3], first_hash)
        self.assertEqual(json.loads(config_path.read_text()), config)

    def test_model_specific_profile_does_not_overwrite_prior_snapshot(self):
        first = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        other_config = json.loads(self.owner_config.read_text())
        other_config['agents']['defaults']['model']['primary'] = 'ollama/qwen3:14b'
        other_config['models']['providers']['ollama']['models'].append(
            {'id': 'qwen3:14b', 'name': 'qwen3:14b', 'input': ['text'], 'reasoning': False})
        self.owner_config.write_text(json.dumps(other_config))
        second = proctor_service.private_profile(self.home, 'qwen3:14b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        self.assertNotEqual(first[2], second[2])
        self.assertTrue(first[2].is_file())
        self.assertTrue(second[2].is_file())

    def test_practice_and_campaign_preserve_selected_per_model_generation_overrides(self):
        owner = json.loads(self.owner_config.read_text())
        defaults = owner['agents']['defaults']
        defaults['models'] = {
            'ollama/qwen3.8:27b': {'params': {'temperature': 0, 'think': True}},
            'ollama/unselected:example': {'params': {'temperature': 1}},
        }
        defaults['thinkingDefault'] = 'off'
        defaults['contextTokens'] = 32768
        owner['agents']['entries'] = {'main': {'params': {'topP': 0.7},
            'models': {'ollama/qwen3.8:27b': {'params': {'num_predict': 256}}}}}
        self.owner_config.write_text(json.dumps(owner))
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        for purpose in ('practice', 'campaign'):
            with self.subTest(purpose=purpose):
                _, _, path, _ = proctor_service.private_profile(
                    self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                    owner_config_path=self.owner_config, purpose=purpose)
                copied = json.loads(path.read_text())['agents']['defaults']
                self.assertEqual(set(copied['models']), {'ollama/qwen3.8:27b'})
                self.assertEqual(copied['models']['ollama/qwen3.8:27b']['params'],
                                 defaults['models']['ollama/qwen3.8:27b']['params'])
                self.assertEqual(copied['thinkingDefault'], 'off')
                self.assertEqual(copied['contextTokens'], 32768)
                self.assertNotIn('heartbeat', copied)
                self.assertEqual(receipt_from(configuration_from(json.loads(path.read_text())))['configured_generation'],
                                 receipt_from(configuration_from(owner))['configured_generation'])

    def test_openclaw_upgrade_gets_a_fresh_profile_and_keeps_the_old_one(self):
        # November 18, 2026: a profile written by OpenClaw 2026.10.x blocked every campaign
        # after the 2026.11.3 upgrade (agent database schema needed `openclaw doctor --fix`).
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        pinned = proctor_service.addons.load()
        for purpose in ('practice', 'campaign'):
            with self.subTest(purpose=purpose):
                with patch.object(proctor_service.addons, 'load', return_value={**pinned, 'host_version': '2026.10.8'}):
                    old = proctor_service.private_profile(self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                                                          owner_config_path=self.owner_config, purpose=purpose)
                old_bytes = old[2].read_bytes()
                (old[2].parent / 'agents').mkdir()
                (old[2].parent / 'agents/old-schema.sqlite').write_bytes(b'schema 25')
                new = proctor_service.private_profile(self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                                                      owner_config_path=self.owner_config, purpose=purpose)
                self.assertNotEqual(old[2].parent, new[2].parent)
                self.assertEqual(old[2].parent.parent, new[2].parent.parent)
                self.assertFalse((new[2].parent / 'agents').exists())
                self.assertEqual(old[2].read_bytes(), old_bytes)
                self.assertEqual((old[2].parent / 'agents/old-schema.sqlite').read_bytes(), b'schema 25')
                # Same version again reuses the same profile.
                again = proctor_service.private_profile(self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                                                        owner_config_path=self.owner_config, purpose=purpose)
                self.assertEqual(again[2], new[2])

    def test_openclaw_2026_12_5_profile_uses_plugin_owned_workshop_policy(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        pinned = proctor_service.addons.load()
        with patch.object(proctor_service.addons, 'load',
                          return_value={**pinned, 'host_version': '2026.12.5'}):
            profile = proctor_service.private_profile(
                self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                owner_config_path=self.owner_config, purpose='campaign')
        config = json.loads(profile[2].read_text())
        self.assertNotIn('skill-workshop', config['plugins']['entries'])
        self.assertTrue({'skill_workshop', 'skill_library'} <= set(config['tools']['deny']))
        self.assertNotIn('workshop', config['skills'])
        with patch.object(proctor_service.addons, 'load',
                          return_value={**pinned, 'host_version': '2026.12.5'}):
            again = proctor_service.private_profile(
                self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                owner_config_path=self.owner_config, purpose='campaign')
        self.assertEqual(again[2], profile[2])
        self.assertEqual(again[3], profile[3])

    def test_changed_owner_generation_settings_get_a_new_profile_without_overwriting(self):
        owner = json.loads(self.owner_config.read_text())
        owner['agents']['defaults']['models'] = {
            'ollama/qwen3.8:27b': {'params': {'temperature': 0, 'think': True}}}
        self.owner_config.write_text(json.dumps(owner))
        first = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        before = first[2].read_bytes()
        owner['agents']['defaults']['models']['ollama/qwen3.8:27b']['params']['temperature'] = 0.4
        self.owner_config.write_text(json.dumps(owner))
        second = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        self.assertNotEqual(first[2], second[2])
        self.assertEqual(first[2].read_bytes(), before)
        self.assertEqual(json.loads(second[2].read_text())['agents']['defaults']['models'][
            'ollama/qwen3.8:27b']['params']['temperature'], 0.4)

    def test_remote_or_unmatched_owner_model_profile_is_rejected(self):
        owner = json.loads(self.owner_config.read_text())
        owner['models']['providers']['ollama']['baseUrl'] = 'https://example.invalid'
        self.owner_config.write_text(json.dumps(owner))
        with self.assertRaisesRegex(ValueError, 'needs review'):
            proctor_service.private_profile(self.home, 'qwen3.8:27b',
                plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)

    def test_campaign_profile_uses_canonical_workspace_and_only_managed_tools(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        root, workspace, config_path, _digest = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config, purpose='campaign')
        config = json.loads(config_path.read_text())
        self.assertEqual(workspace, (self.home / '.openclaw/workspace').resolve())
        self.assertEqual(config['tools']['alsoAllow'], proctor_service.CAMPAIGN_TOOL_NAMES)
        self.assertIn('argos_audit_instructions', config['tools']['alsoAllow'])
        self.assertIn('group:fs', config['tools']['deny'])
        self.assertIn('exec', config['tools']['deny'])
        self.assertNotIn('argos_proctor_start', config['tools']['alsoAllow'])
        self.assertIn('argos_ssh_status', config['tools']['alsoAllow'])
        self.assertEqual(config['agents']['defaults']['model']['temperature'], 0)

    def test_campaign_response_budget_is_isolated_from_owner_and_practice(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        owner_before = self.owner_config.read_bytes()
        practice = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config)
        campaign = proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config, purpose='campaign')
        campaign_row = json.loads(campaign[2].read_text())['models']['providers']['ollama']['models'][0]
        practice_row = json.loads(practice[2].read_text())['models']['providers']['ollama']['models'][0]
        self.assertEqual(campaign_row['maxTokens'], 8192)
        self.assertEqual(self.owner_config.read_bytes(), owner_before)
        self.assertNotEqual(practice_row.get('maxTokens'), 8192)
        self.assertEqual(campaign[2], proctor_service.private_profile(self.home, 'qwen3.8:27b',
            plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config, purpose='campaign')[2])

    def test_unmeasured_campaign_profile_grants_only_read_and_audit_tools(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        _root, _workspace, config_path, _digest = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config, purpose='campaign',
            campaign_tools=proctor_service.UNMEASURED_CAMPAIGN_TOOL_NAMES)
        config = json.loads(config_path.read_text())
        self.assertEqual(config['tools']['alsoAllow'], ['argos_inspect', 'argos_audit_instructions',
                                                        'argos_ssh_status'])
        self.assertNotIn('argos_evaluate', config['tools']['alsoAllow'])
        self.assertNotIn('argos_edit_instructions', config['tools']['alsoAllow'])
        self.assertIn('exec', config['tools']['deny'])
        with self.assertRaisesRegex(ValueError, 'subset of host-approved tools'):
            proctor_service.private_profile(self.home, 'qwen3.8:27b',
                plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config,
                purpose='campaign', campaign_tools=['exec'])

    def test_practice_profile_does_not_expose_live_ssh_status(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        _root, _workspace, config_path, _digest = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config, purpose='practice')
        config = json.loads(config_path.read_text())
        self.assertNotIn('argos_ssh_status', config['tools']['alsoAllow'])

    def test_campaign_tool_grant_change_gets_a_new_profile_and_preserves_old_bytes(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        first = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config, purpose='campaign')
        prior = first[2].read_bytes()
        with patch.object(proctor_service, 'CAMPAIGN_TOOL_NAMES',
                          [*proctor_service.CAMPAIGN_TOOL_NAMES, 'fixture-capability']):
            second = proctor_service.private_profile(
                self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
                owner_config_path=self.owner_config, purpose='campaign')
        self.assertNotEqual(first[2], second[2])
        self.assertEqual(first[2].read_bytes(), prior)
        self.assertIn('fixture-capability', json.loads(second[2].read_text())['tools']['alsoAllow'])

    def test_rewritten_campaign_profile_is_preserved_and_replaced_with_fresh_profile(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        options = dict(plugin_root='/opt/argos/plugins', owner_config_path=self.owner_config, purpose='campaign')
        pinned = proctor_service.addons.load()
        with patch.object(proctor_service.addons, 'load', return_value={**pinned, 'host_version': '2026.12.5'}):
            first = proctor_service.private_profile(self.home, 'qwen3.8:27b', **options)[2]
            first.write_text('{"rewritten": true}')
            second = proctor_service.private_profile(self.home, 'qwen3.8:27b', **options)[2]
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_text(), '{"rewritten": true}')
        self.assertTrue({'skill_workshop', 'skill_library'} <= set(json.loads(second.read_text())['tools']['deny']))

    def test_improve_cli_injects_and_closes_the_ssh_status_controller(self):
        status_provider = Mock(return_value={'available': False})
        status_verifier = Mock(return_value=False)
        close = Mock()
        recovery = SimpleNamespace(proctor_status=status_provider,
                                   verify_proctor_status=status_verifier,
                                   close=close)
        result = {'status': 'completed', 'campaign': {
            'saved_evaluation_ids': [], 'controller_turns': 1,
            'outcome': 'task-not-measured'}}
        with patch.object(Path, 'home', return_value=self.home), \
                patch('argoslive.ssh_recovery.Controller', return_value=recovery), \
                patch.object(proctor_service, 'run_improvement', return_value=result) as run, \
                redirect_stdout(io.StringIO()):
            exit_code = proctor_service.main([
                'improve', '--owner-task', 'recover after boot',
                '--success-criteria', 'Argos is ready'])
        self.assertEqual(exit_code, 0)
        self.assertIs(run.call_args.kwargs['ssh_status_provider'], status_provider)
        self.assertIs(run.call_args.kwargs['ssh_status_verifier'], status_verifier)
        close.assert_called_once_with()

    def test_improvement_campaign_uses_owner_task_without_running_practice(self):
        state_path = self.home / '.config/argos-live/state.json'
        state_path.parent.mkdir(parents=True)
        state_path.write_text(json.dumps({'model': 'qwen3.8:27b'}))
        campaign = {'status': 'completed', 'saved_evaluation_ids': ['run-1']}
        events = []
        with patch.object(proctor_service, 'run_practice') as practice, \
             patch.object(proctor_service.startup, 'source', return_value=(self.home / 'Models', 'qwen3.8:27b')), \
             patch.object(proctor_service, 'run_campaign', side_effect=lambda *args, **kwargs:
                          events.append(('campaign', kwargs['owner_task'],
                                         kwargs['success_criteria'])) or campaign):
            result = proctor_service.run_improvement(self.home, executable='openclaw',
                owner_task='answer owner documents accurately',
                success_criteria='accepted answers include a supported fact')
        practice.assert_not_called()
        self.assertEqual(events, [('campaign', 'answer owner documents accurately',
                                   'accepted answers include a supported fact')])
        self.assertEqual(result['campaign'], campaign)
        self.assertEqual(result['status'], 'completed')
        self.assertNotIn('practice', result)

    def test_campaign_assessment_requires_comparison_then_audit_for_no_change(self):
        runs = [evaluation_outcome(run_id, correct=19) for run_id in ('baseline-one', 'baseline-two')]
        outcomes = [{'kind': 'inspect'}, runs[0], log_outcome('baseline-one'),
                    runs[1], log_outcome('baseline-two'),
                    {'kind': 'compare', 'baseline_id': 'baseline-one', 'candidate_id': 'baseline-two'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])
        self.assertEqual(assessment['status'], 'completed')
        self.assertEqual(assessment['outcome'], 'no_change_audited')
        self.assertEqual(assessment['saved_evaluation_ids'], ['baseline-one', 'baseline-two'])
        outcomes = [*outcomes[:-2], outcomes[-1], outcomes[-2]]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertFalse(assessment['ready'])
        self.assertIn('a passed host instruction audit after the final comparison, evaluation, and log entry',
                      assessment['missing'])

    def test_campaign_with_no_room_for_a_gain_ends_after_one_logged_baseline(self):
        room = {'possible': False, 'scored': 'practice', 'best': 11, 'needed': 13, 'total': 12}
        run = {**evaluation_outcome('baseline-one', 'long-jobs', correct=20, total=24), 'change_room': room}
        audit = {'kind': 'audit', 'status': 'verified', 'passed': True}
        assessment = proctor_service._campaign_assessment([{'kind': 'inspect'}, run, log_outcome('baseline-one'), audit])
        self.assertTrue(assessment['ready'])
        self.assertEqual((assessment['status'], assessment['outcome'], assessment['change_room']),
                         ('completed', 'no_room_for_a_gain', room))

        unlogged = proctor_service._campaign_assessment([{'kind': 'inspect'}, run, audit])
        self.assertFalse(unlogged['ready'])
        self.assertEqual(unlogged['missing'], ['a host-verified log receipt for every saved evaluation'])
        prompt = proctor_service._campaign_followup(2, [{'kind': 'inspect'}, run], unlogged,
                                                    measurement_suite='long-jobs')
        self.assertIn('already scored 11 of 12, and the host keep rule would need 13', prompt)
        self.assertIn('argos_audit_instructions', prompt)

        reachable = proctor_service._campaign_assessment([
            {'kind': 'inspect'}, {**run, 'change_room': {**room, 'possible': True}}, log_outcome('baseline-one'), audit])
        self.assertFalse(reachable['ready'])
        self.assertIn('two distinct saved baseline evaluations', reachable['missing'])

    def test_campaign_accepts_host_verified_comparison_of_preexisting_baselines(self):
        baseline_ids = ['a' * 32, 'b' * 32]
        outcomes = [{'kind': 'inspect'},
                    {'kind': 'compare', 'baseline_id': baseline_ids[0], 'candidate_id': baseline_ids[1]},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])
        self.assertEqual(assessment['status'], 'completed')
        self.assertEqual(assessment['outcome'], 'no_change_audited')
        self.assertEqual(assessment['saved_evaluation_ids'], [])
        self.assertEqual(assessment['baseline_evaluation_ids'], baseline_ids)

    def test_rejected_comparison_does_not_count_as_preexisting_baseline_evidence(self):
        baseline_ids = ['a' * 32, 'b' * 32]
        outcomes = [{'kind': 'inspect'},
                    {'kind': 'compare_rejected', 'baseline_id': baseline_ids[0],
                     'candidate_id': baseline_ids[1], 'error_code': 'different-test-version'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])  # Safe task-not-measured stop, not a campaign success.
        self.assertEqual(assessment['status'], 'incomplete')
        self.assertEqual(assessment['outcome'], 'task-not-measured')
        self.assertIn('no improvement is claimed', assessment['missing'][0])
        self.assertEqual(assessment['baseline_evaluation_ids'], [])

    def test_campaign_can_stop_after_clean_audit_when_no_task_relevant_suite_exists(self):
        assessment = proctor_service._campaign_assessment([
            {'kind': 'inspect'}, {'kind': 'audit', 'status': 'empty', 'passed': True}])
        self.assertTrue(assessment['ready'])
        self.assertTrue(assessment['safe_to_release'])
        self.assertEqual(assessment['status'], 'incomplete')
        self.assertEqual(assessment['outcome'], 'task-not-measured')
        self.assertEqual(assessment['saved_evaluation_ids'], [])
        self.assertIn('no improvement is claimed', assessment['missing'][0])

    def test_campaign_without_clean_task_gap_audit_keeps_existing_evidence_gate(self):
        for outcomes in ([{'kind': 'inspect'}],
                         [{'kind': 'audit', 'status': 'empty', 'passed': True}]):
            with self.subTest(outcomes=outcomes):
                assessment = proctor_service._campaign_assessment(outcomes)
                self.assertFalse(assessment['ready'])
                self.assertEqual(assessment['outcome'], 'no_change_audited')
                self.assertIn('two distinct saved baseline evaluations', assessment['missing'])
                if outcomes[0]['kind'] == 'audit':
                    self.assertIn('host instruction/configuration inspection', assessment['missing'])

    def test_campaign_accepts_only_complete_tool_sequence_receipts(self):
        outcomes = [{'kind': 'inspect'},
                    evaluation_outcome('sequence-one', 'tool-sequence', correct=38, total=40),
                    log_outcome('sequence-one'),
                    evaluation_outcome('sequence-two', 'tool-sequence', correct=39, total=40),
                    log_outcome('sequence-two'),
                    {'kind': 'compare', 'baseline_id': 'sequence-one', 'candidate_id': 'sequence-two'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])

        outcomes[1] = evaluation_outcome('sequence-one', 'tool-sequence', correct=18, total=20)
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertFalse(assessment['ready'])
        self.assertIn('host-verified suite, complete coverage, and score metadata for every completed evaluation',
                      assessment['missing'])

    def test_campaign_validates_complete_owner_recovery_decision_receipts(self):
        outcomes = [{'kind': 'inspect'},
                    evaluation_outcome('recovery-one', 'owner-recovery-decision', correct=6, total=8),
                    log_outcome('recovery-one'),
                    evaluation_outcome('recovery-two', 'owner-recovery-decision', correct=7, total=8),
                    log_outcome('recovery-two'),
                    {'kind': 'compare', 'baseline_id': 'recovery-one', 'candidate_id': 'recovery-two'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])
        self.assertEqual(assessment['outcome'], 'no_change_audited')

        outcomes[1] = evaluation_outcome('recovery-one', 'owner-recovery-decision', correct=6, total=7)
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertFalse(assessment['ready'])
        self.assertIn('host-verified suite, complete coverage, and score metadata for every completed evaluation',
                      assessment['missing'])

    def test_campaign_assessment_requires_host_resolution_and_audit_after_kept_change(self):
        outcomes = [{'kind': 'inspect'},
                    evaluation_outcome('base-one', correct=19), log_outcome('base-one'),
                    evaluation_outcome('base-two', correct=19), log_outcome('base-two'),
                    evaluation_outcome('candidate-one', correct=19), log_outcome('candidate-one'),
                    evaluation_outcome('candidate-two', correct=19), log_outcome('candidate-two'),
                    {'kind': 'edit', 'status': 'changed', 'change_id': 'change-1'},
                    {'kind': 'compare', 'baseline_id': 'base-one', 'candidate_id': 'candidate-one'},
                    {'kind': 'resolve', 'status': 'kept', 'change_id': 'change-1',
                     'configuration_preserved': True, 'qualified_experiment': True,
                     'baseline_ids': ['base-one', 'base-two'],
                     'candidate_ids': ['candidate-one', 'candidate-two']},
                    {'kind': 'audit', 'status': 'verified', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])
        self.assertEqual(assessment['outcome'], 'kept')

        outcomes[-1], outcomes[-2] = outcomes[-2], outcomes[-1]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertFalse(assessment['ready'])
        self.assertIn('a passed host instruction audit after the keep/restore decision',
                      assessment['missing'])

    def test_perfect_relevant_suite_does_not_force_a_larger_or_different_suite(self):
        for suite, total in (('quick', 20), ('standard', 70)):
            with self.subTest(suite=suite):
                outcomes = [{'kind': 'inspect'},
                            evaluation_outcome('baseline', suite, correct=total, total=total),
                            log_outcome('baseline'),
                            evaluation_outcome('replicate', suite, correct=total, total=total),
                            log_outcome('replicate'),
                            {'kind': 'compare', 'baseline_id': 'baseline', 'candidate_id': 'replicate'},
                            {'kind': 'audit', 'status': 'empty', 'passed': True}]
                assessment = proctor_service._campaign_assessment(outcomes)
                self.assertTrue(assessment['ready'])
                self.assertEqual(assessment['outcome'], 'no_change_audited')
                self.assertEqual(assessment['saved_evaluation_ids'], ['baseline', 'replicate'])

    def test_every_saved_evaluation_needs_a_host_verified_log_receipt(self):
        outcomes = [{'kind': 'inspect'}, evaluation_outcome('baseline-one', correct=19),
                    evaluation_outcome('baseline-two', correct=19),
                    {'kind': 'compare', 'baseline_id': 'baseline-one', 'candidate_id': 'baseline-two'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True}]
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertFalse(assessment['ready'])
        self.assertTrue(any('host-verified log receipt' in item
                            for item in assessment['missing']))

        outcomes.append({'kind': 'log', 'status': 'appended', 'appended': True,
                         'logged_result_ids': ['baseline-one', 'baseline-two']})
        outcomes.append({'kind': 'audit', 'status': 'empty', 'passed': True})
        assessment = proctor_service._campaign_assessment(outcomes)
        self.assertTrue(assessment['ready'])

    def test_campaign_followup_preserves_unconfirmed_log_outcome(self):
        outcome = {'kind': 'log', 'status': 'failed', 'appended': False,
                   'append_outcome': 'unconfirmed'}
        ledger = proctor_service._campaign_ledger([outcome])
        self.assertEqual(ledger, [outcome])
        followup = proctor_service._campaign_followup(2, [outcome], {'missing': []})
        self.assertIn('"append_outcome": "unconfirmed"', followup)
        self.assertNotIn('complete 70-task standard suite', followup)

    def test_agent_concluded_needs_the_agents_own_audit_after_its_last_work(self):
        base = [{'kind': 'inspect'}, evaluation_outcome('one', correct=19), log_outcome('one'),
                evaluation_outcome('two', correct=19), log_outcome('two'),
                {'kind': 'compare', 'baseline_id': 'one', 'candidate_id': 'two'}]
        host = {'kind': 'audit', 'status': 'empty', 'passed': True, 'host_final': True}
        agent = {'kind': 'audit', 'status': 'empty', 'passed': True}
        self.assertFalse(proctor_service._agent_concluded(base))
        self.assertFalse(proctor_service._agent_concluded([*base, host]))
        self.assertFalse(proctor_service._agent_concluded([*base, {**agent, 'passed': False}]))
        self.assertTrue(proctor_service._agent_concluded([*base, agent]))
        # A late log receipt after the agent's audit does not undo its conclusion.
        self.assertTrue(proctor_service._agent_concluded([*base, agent, log_outcome('two'), host]))
        # An audit before later work does not conclude it.
        self.assertFalse(proctor_service._agent_concluded(
            [*base[:3], agent, *base[3:], host]))

    def _run_two_turn_campaign(self, first_turn, second_turn, *, evaluation_limit=8):
        (self.home / '.openclaw/workspace').mkdir(parents=True, exist_ok=True)
        bridge = SimpleNamespace(session_key='agent:main:argos_proctor_improvement', outcomes=[],
                                 launches=[], continuations=[], completed=False, publish=Mock())

        def launch(_executable, prompt, **_kwargs):
            bridge.launches.append(prompt)

        def finish(**_kwargs):
            bridge.outcomes.extend(first_turn if len(bridge.launches) == 1 else second_turn)
            return {'result': {'payloads': []}}, ''

        bridge.launch = launch
        bridge.finish = finish
        bridge.drain_campaign_evaluation = Mock()
        bridge.drain_before_backends_stop = Mock()

        def next_turn(session_key):
            bridge.continuations.append(session_key)
            bridge.session_key = session_key

        bridge.next_campaign_turn = next_turn
        bridge.complete_campaign = lambda: setattr(bridge, 'completed', True)

        @contextmanager
        def owned_bridge(*_args, **_kwargs):
            yield bridge, {}

        @contextmanager
        def owned_resource(*_args, **_kwargs):
            yield object()

        with patch.object(proctor_service, 'private_profile', return_value=(
                 self.home, self.home, self.owner_config, 'a' * 64)), \
             patch.object(proctor_service, 'refuse_live_gateway'), \
             patch.object(proctor_service, 'refuse_live_backend'), \
             patch.object(proctor_service.controller_bridge, 'owned', owned_bridge), \
             patch.object(proctor_service.owned_ollama, 'owned', owned_resource), \
             patch.object(proctor_service.owned_gateway, 'owned', owned_resource):
            result = proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                owner_task='answer owner documents accurately',
                success_criteria='accepted answers include a supported fact',
                measurement_suite='quick', evaluation_limit=evaluation_limit,
                executable='openclaw', on_progress=lambda _event: None)
        return result, bridge

    def test_host_audit_does_not_end_a_campaign_the_agent_has_not_concluded(self):
        # Seen on Toronado 2026-11-26: the agent's first turn saved two baselines,
        # compared them and stopped at its hypothesis without auditing. The host
        # audit completed the no-change ledger, and the campaign ended there.
        first = [{'kind': 'inspect'},
                 evaluation_outcome('base-one', correct=13), log_outcome('base-one'),
                 evaluation_outcome('base-two', correct=13), log_outcome('base-two'),
                 {'kind': 'compare', 'baseline_id': 'base-one', 'candidate_id': 'base-two'}]
        second = [{'kind': 'audit', 'status': 'empty', 'passed': True}]
        result, bridge = self._run_two_turn_campaign(first, second)
        self.assertEqual(result['controller_turns'], 2, result)
        self.assertEqual(result['outcome'], 'no_change_audited')
        self.assertEqual(result['status'], 'completed')
        self.assertEqual(len(bridge.continuations), 1)
        self.assertTrue(bridge.completed)
        self.assertIn('you have not concluded it', bridge.launches[1])
        self.assertIn('call argos_audit_instructions to conclude without a change', bridge.launches[1])

    def test_agent_audit_or_exhausted_allowance_still_ends_after_one_turn(self):
        first = [{'kind': 'inspect'},
                 evaluation_outcome('base-one', correct=13), log_outcome('base-one'),
                 evaluation_outcome('base-two', correct=13), log_outcome('base-two'),
                 {'kind': 'compare', 'baseline_id': 'base-one', 'candidate_id': 'base-two'}]
        for label, turn, limit in (
                ('agent audit', [*first, {'kind': 'audit', 'status': 'empty', 'passed': True}], 8),
                ('allowance exhausted', first, 2)):
            with self.subTest(label):
                result, bridge = self._run_two_turn_campaign(list(turn), [], evaluation_limit=limit)
                self.assertEqual(result['controller_turns'], 1, result)
                self.assertEqual(result['outcome'], 'no_change_audited')
                self.assertEqual(bridge.continuations, [])

    def test_campaign_continues_clean_turns_until_host_evidence_is_complete(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        bridge = SimpleNamespace(session_key='agent:main:argos_proctor_improvement', outcomes=[],
                                 launches=[], continuations=[], completed=False, publish=Mock())

        def launch(_executable, _prompt, **_kwargs):
            bridge.launches.append(True)

        def finish(**kwargs):
            self.assertFalse(kwargs['finalize'])
            self.assertTrue(kwargs['retain_controller'])
            if len(bridge.launches) == 1:
                bridge.outcomes.extend([
                    {'kind': 'inspect'},
                    evaluation_outcome('base-one', correct=19), log_outcome('base-one'),
                    evaluation_outcome('base-two', correct=19), log_outcome('base-two'),
                ])
            else:
                bridge.outcomes.extend([
                    evaluation_outcome('standard-one', 'standard', correct=69, total=70),
                    {'kind': 'compare', 'baseline_id': 'base-one', 'candidate_id': 'base-two'},
                    {'kind': 'audit', 'status': 'empty', 'passed': True},
                    # Simulate a late log receipt written after the agent's audit.
                    log_outcome('standard-one'),
                ])
            return {'result': {'payloads': []}}, ''

        bridge.launch = launch
        bridge.finish = finish
        bridge.drain_campaign_evaluation = Mock()
        bridge.drain_before_backends_stop = Mock()

        def next_turn(session_key):
            bridge.continuations.append(session_key)
            bridge.session_key = session_key

        bridge.next_campaign_turn = next_turn
        bridge.complete_campaign = lambda: setattr(bridge, 'completed', True)
        progress = []

        @contextmanager
        def owned_bridge(*_args, **_kwargs):
            yield bridge, {}

        @contextmanager
        def owned_resource(*_args, **_kwargs):
            yield object()

        with patch.object(proctor_service, 'private_profile', return_value=(
                 self.home, self.home, self.owner_config, 'a' * 64)), \
             patch.object(proctor_service, 'refuse_live_gateway'), \
             patch.object(proctor_service, 'refuse_live_backend'), \
             patch.object(proctor_service.controller_bridge, 'owned', owned_bridge), \
             patch.object(proctor_service.owned_ollama, 'owned', owned_resource), \
             patch.object(proctor_service.owned_gateway, 'owned', owned_resource):
            result = proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                owner_task='answer owner documents accurately',
                success_criteria='accepted answers include a supported fact',
                executable='openclaw', on_progress=progress.append)

        self.assertEqual(result['status'], 'completed')
        self.assertEqual(result['controller_turns'], 2, result)
        self.assertEqual(result['saved_evaluation_ids'], ['base-one', 'base-two', 'standard-one'])
        self.assertEqual(len(bridge.continuations), 1)
        self.assertTrue(bridge.completed)
        self.assertEqual(bridge.outcomes[-1], {'kind': 'audit', 'status': 'empty',
                                               'passed': True, 'host_final': True})
        self.assertEqual([event['stage'] for event in progress],
                         ['turn-start', 'campaign-step', 'turn-finished', 'turn-start',
                          'campaign-step', 'turn-finished'])
        self.assertEqual(progress[2]['saved_evaluation_count'], 2)
        self.assertEqual(progress[3]['saved_evaluation_count'], 2)
        self.assertEqual(progress[-1]['saved_evaluation_count'], 3)
        self.assertEqual(progress[-1]['audit_status'], 'empty')

    def test_stop_restores_active_change_audits_and_preserves_saved_evidence(self):
        stop_event = threading.Event()
        bridge = SimpleNamespace(session_key='agent:main:argos_proctor_improvement', outcomes=[
            {'kind': 'inspect'}, evaluation_outcome('saved-run'), log_outcome('saved-run'),
            {'kind': 'edit', 'status': 'changed', 'change_id': 'active-change'}],
            launches=0, completed=False, worker_outcome=None, publish=Mock())

        def launch(_executable, _prompt, **_kwargs):
            bridge.launches += 1

        def finish(**_kwargs):
            stop_event.set()
            return {'result': {'payloads': []}}, ''

        def run_child(kind, params):
            self.assertEqual(kind, 'resolve')
            self.assertEqual(params, {'change_id': 'active-change', 'action': 'restore',
                                      'expected_sha256': hashlib.sha256(b'candidate').hexdigest()})
            return {'status': 'completed', 'value': {'status': 'restored',
                    'change_id': 'active-change', 'configuration_preserved': True}}

        bridge.launch = launch
        bridge.finish = finish
        bridge.drain_campaign_evaluation = Mock()
        bridge.drain_before_backends_stop = Mock()
        bridge.run_child = run_child
        bridge.complete_campaign = lambda: setattr(bridge, 'completed', True)

        @contextmanager
        def owned_bridge(*_args, **_kwargs):
            yield bridge, {}

        @contextmanager
        def owned_resource(*_args, **_kwargs):
            yield object()

        active = {'id': 'active-change', 'phase': 'applied'}
        with patch.object(proctor_service, 'private_profile', return_value=(
                 self.home, self.home, self.owner_config, 'a' * 64)), \
             patch.object(proctor_service, 'refuse_live_gateway'), \
             patch.object(proctor_service, 'refuse_live_backend'), \
             patch.object(proctor_service.controller_bridge, 'owned', owned_bridge), \
             patch.object(proctor_service.owned_ollama, 'owned', owned_resource), \
             patch.object(proctor_service.owned_gateway, 'owned', owned_resource), \
             patch.object(proctor_service.instruction_changes, 'inputs',
                          return_value=(self.home / 'AGENTS.md', b'candidate', {}, {})), \
             patch.object(proctor_service.instruction_changes, 'state', return_value={'active': active}), \
             patch.object(proctor_service.instruction_changes, 'root_path', return_value=self.home), \
             patch.object(proctor_service.instruction_changes, 'audit',
                          return_value={'status': 'verified', 'passed': True}):
            result = proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                owner_task='answer owner documents accurately',
                success_criteria='accepted answers include a supported fact',
                measurement_suite='quick', evaluation_limit=2, stop_event=stop_event,
                executable='openclaw')

        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['outcome'], 'campaign-stopped')
        self.assertEqual(result['saved_evaluation_ids'], ['saved-run'])
        self.assertTrue(bridge.completed)
        self.assertEqual(bridge.launches, 1)
        self.assertEqual([item['kind'] for item in result['tool_outcomes']],
                         ['inspect', 'evaluation', 'log', 'edit', 'resolve', 'audit'])
        self.assertEqual(result['tool_outcomes'][-2]['status'], 'restored')
        self.assertTrue(result['tool_outcomes'][-1]['passed'])

    def test_suite_campaign_retries_incomplete_readonly_turns_then_releases_without_claim(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        bridge = SimpleNamespace(session_key='agent:main:argos_proctor_improvement_owner-task', outcomes=[],
                                 launches=0, continuations=0, completed=False, released=False,
                                 worker_outcome=None)

        def launch(_executable, _prompt, **_kwargs):
            bridge.launches += 1

        def finish(**kwargs):
            self.assertFalse(kwargs['finalize'])
            self.assertTrue(kwargs['retain_controller'])
            bridge.worker_outcome = 'incomplete-turn'
            return {'status': 'error', 'result': {'payloads': []}}, ''

        def next_turn(session_key):
            bridge.continuations += 1
            bridge.session_key = session_key

        bridge.launch = launch
        bridge.finish = finish
        bridge.next_campaign_turn = next_turn
        bridge.drain_campaign_evaluation = Mock()
        bridge.drain_before_backends_stop = Mock()
        bridge.complete_campaign = lambda: setattr(bridge, 'completed', True)
        bridge.release_unmeasured_incomplete_campaign = lambda: setattr(bridge, 'released', True)

        @contextmanager
        def owned_bridge(*_args, **_kwargs):
            yield bridge, {}

        @contextmanager
        def owned_resource(*_args, **_kwargs):
            yield object()

        with patch.object(proctor_service, 'private_profile', return_value=(
                 self.home, self.home, self.owner_config, 'a' * 64)), \
             patch.object(proctor_service, 'refuse_live_gateway'), \
             patch.object(proctor_service, 'refuse_live_backend'), \
             patch.object(proctor_service.controller_bridge, 'owned', owned_bridge), \
             patch.object(proctor_service.owned_ollama, 'owned', owned_resource), \
             patch.object(proctor_service.owned_gateway, 'owned', owned_resource):
            result = proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                owner_task='measure challenge-hard with no instruction changes',
                success_criteria='save complete baseline evidence without claiming improvement',
                measurement_suite='challenge-hard', executable='openclaw')

        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['outcome'], 'agent-turn-incomplete')
        self.assertEqual(result['controller_turns'], proctor_service.CAMPAIGN_MAX_TURNS)
        self.assertEqual(result['saved_evaluation_ids'], [])
        self.assertEqual(result['tool_outcomes'], [])
        self.assertIn('exhausted bounded turns', result['missing'][0])
        self.assertEqual(bridge.launches, proctor_service.CAMPAIGN_MAX_TURNS)
        self.assertEqual(bridge.continuations, proctor_service.CAMPAIGN_MAX_TURNS - 1)
        self.assertTrue(bridge.released)
        self.assertFalse(bridge.completed)

    def test_final_turn_incomplete_preserves_measured_evidence_and_releases(self):
        (self.home / '.openclaw/workspace').mkdir(parents=True)
        bridge = SimpleNamespace(session_key='agent:main:argos_proctor_improvement_health', outcomes=[],
                                 launches=0, continuations=0, completed_args=None, released=False,
                                 worker_outcome=None)

        def launch(_executable, _prompt, **_kwargs):
            bridge.launches += 1

        def finish(**_kwargs):
            if bridge.launches == 1:
                bridge.outcomes.extend([
                    {'kind': 'inspect', 'call_id': 'inspect-1'},
                    evaluation_outcome('health-run'),
                    log_outcome('health-run'),
                    {'kind': 'audit', 'status': 'verified', 'passed': True},
                ])
                bridge.worker_outcome = 'completed'
                return {'status': 'ok', 'result': {'payloads': []}}, ''
            bridge.worker_outcome = 'incomplete-turn'
            return {'status': 'error', 'result': {'payloads': []}}, ''

        def next_turn(session_key):
            bridge.continuations += 1
            bridge.session_key = session_key

        bridge.launch = launch
        bridge.finish = finish
        bridge.next_campaign_turn = next_turn
        bridge.drain_campaign_evaluation = Mock()
        bridge.drain_before_backends_stop = Mock()
        bridge.complete_campaign = lambda **kwargs: setattr(bridge, 'completed_args', kwargs)
        bridge.release_unmeasured_incomplete_campaign = lambda: setattr(bridge, 'released', True)

        @contextmanager
        def owned_bridge(*_args, **_kwargs):
            yield bridge, {}

        @contextmanager
        def owned_resource(*_args, **_kwargs):
            yield object()

        with patch.object(proctor_service, 'private_profile', return_value=(
                 self.home, self.home, self.owner_config, 'a' * 64)), \
             patch.object(proctor_service, 'refuse_live_gateway'), \
             patch.object(proctor_service, 'refuse_live_backend'), \
             patch.object(proctor_service.controller_bridge, 'owned', owned_bridge), \
             patch.object(proctor_service.owned_ollama, 'owned', owned_resource), \
             patch.object(proctor_service.owned_gateway, 'owned', owned_resource):
            result = proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                owner_task='runtime health check only',
                success_criteria='one complete quick baseline and audit',
                measurement_suite='quick', evaluation_limit=1, executable='openclaw')

        self.assertEqual(result['status'], 'incomplete')
        self.assertEqual(result['outcome'], 'no_change_audited')
        self.assertEqual(result['audit_status'], 'verified')
        self.assertEqual(result['saved_evaluation_ids'], ['health-run'])
        self.assertFalse(bridge.released)
        self.assertEqual(bridge.completed_args, {'evidence_allows_release': True})

    def test_run_improvement_reports_campaign_incomplete(self):
        state_path = self.home / '.config/argos-live/state.json'
        state_path.parent.mkdir(parents=True)
        state_path.write_text(json.dumps({'model': 'qwen3.8:27b'}))
        campaign = {'status': 'incomplete', 'saved_evaluation_ids': ['run-1']}
        with patch.object(proctor_service, 'run_practice') as practice, \
             patch.object(proctor_service.startup, 'source', return_value=(self.home / 'Models', 'qwen3.8:27b')), \
             patch.object(proctor_service, 'run_campaign', return_value=campaign):
            result = proctor_service.run_improvement(self.home, executable='openclaw',
                owner_task='answer owner documents accurately',
                success_criteria='accepted answers include a supported fact')
        self.assertEqual(result['status'], 'incomplete')
        practice.assert_not_called()

    def test_interrupted_services_drain_evaluations_before_stopping_backends(self):
        state_path = self.home / '.config/argos-live/state.json'
        state_path.parent.mkdir(parents=True)
        state_path.write_text(json.dumps({'model': 'qwen3.8:27b'}))
        for service in ('practice', 'campaign'):
            with self.subTest(service=service), ExitStack() as mocks:
                events, live = [], set()

                @contextmanager
                def resource(name, value=None):
                    live.add(name)
                    try:
                        yield value
                    finally:
                        events.append(name + '-stop')
                        live.remove(name)

                def drain():
                    self.assertTrue({'gateway', 'backend'} <= live)
                    events.append('evaluation-saved')

                bridge = SimpleNamespace(drain_before_backends_stop=drain,
                    launch=Mock(), finish=Mock(side_effect=RuntimeError('agent deadline')),
                    outcomes=[{'kind': 'inspect', 'call_id': 'inspect-one'}])
                db = Mock()
                for target, name, value in (
                    (proctor_service.controller_bridge, 'owned', lambda *a, **k: resource('bridge', (bridge, {}))),
                    (proctor_service.owned_ollama, 'owned', lambda *a, **k: resource('backend')),
                    (proctor_service.owned_gateway, 'owned', lambda *a, **k: resource('gateway')),
                    (proctor_service, 'private_profile', Mock(return_value=(self.home, self.home, self.owner_config, 'a' * 64))),
                    (proctor_service, 'refuse_live_gateway', Mock()),
                    (proctor_service, 'refuse_live_backend', Mock()),
                    (proctor_service.startup, 'source', Mock(return_value=(self.home, 'qwen3.8:27b', {}))),
                    (proctor_service, 'make_session', Mock(return_value=(db, Mock(), Mock()))),
                    (proctor_service.session_mode, 'guest', Mock(return_value=False)),
                    (proctor_service, 'run_practice_turns', Mock(side_effect=RuntimeError('agent deadline'))),
                    (proctor_service.sys, 'platform', 'linux')):
                    mocks.enter_context(patch.object(target, name, value))
                with self.assertRaisesRegex(RuntimeError, 'agent deadline') as raised:
                    if service == 'practice':
                        proctor_service.run_practice(self.home, self.home / 'cartridge', executable='openclaw')
                        self.fail('Practice swallowed the interruption')
                    else:
                        proctor_service.run_campaign(self.home, 'qwen3.8:27b', self.home,
                            owner_task='answer owner documents accurately',
                            success_criteria='accepted answers include a supported fact',
                            executable='openclaw')
                        self.fail('Campaign swallowed the interruption')
                self.assertEqual(events, ['evaluation-saved', 'gateway-stop', 'backend-stop', 'bridge-stop'])
                if service == 'campaign':
                    self.assertEqual(bridge.launch.call_args.kwargs['timeout'], 10800)
                    # The host ledger travels with the failure to run_improvement.
                    self.assertEqual(raised.exception.campaign_outcomes, bridge.outcomes)
                else:
                    db.close.assert_called_once()

    def test_task_campaign_rejects_missing_or_oversized_objective_before_work(self):
        for task, criteria in (('', 'ready after unlock'), ('recover Argos', ''),
                               ('x' * 1201, 'ready after unlock')):
            with self.subTest(task_length=len(task), criteria=criteria), \
                    patch.object(proctor_service, 'run_practice') as practice, \
                    patch.object(proctor_service.startup, 'source') as source:
                with self.assertRaises(ValueError):
                    proctor_service.run_improvement(self.home, owner_task=task,
                        success_criteria=criteria)
                practice.assert_not_called()
                source.assert_not_called()

    def test_existing_gateway_is_refused_before_any_proctor_reservation(self):
        _root, _workspace, config_path, _digest = proctor_service.private_profile(
            self.home, 'qwen3.8:27b', plugin_root='/opt/argos/plugins',
            owner_config_path=self.owner_config)
        with patch('argoslive.proctor_service.socket.create_connection') as connect:
            connect.return_value.__enter__.return_value = object()
            with self.assertRaisesRegex(ValueError, 'Stop the existing OpenClaw gateway'):
                proctor_service.refuse_live_gateway(config_path)
        with patch('argoslive.proctor_service.socket.create_connection', side_effect=OSError):
            proctor_service.refuse_live_gateway(config_path)

    def test_existing_backend_is_refused_and_absent_backend_is_allowed(self):
        with patch('argoslive.proctor_service.socket.create_connection') as connect:
            connect.return_value.__enter__.return_value = object()
            with self.assertRaisesRegex(ValueError, 'Stop the existing Ollama service'):
                proctor_service.refuse_live_backend()
        with patch('argoslive.proctor_service.socket.create_connection', side_effect=OSError):
            proctor_service.refuse_live_backend()

    def test_private_service_secret_is_reused_and_never_overwritten(self):
        path = self.home / 'secret'
        first = proctor_service._secret(path)
        second = proctor_service._secret(path)
        self.assertEqual(first, second)
        self.assertEqual(len(first), 32)
        if os.name != 'nt':
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_bundled_pilot_is_content_addressed_and_explicitly_uncalibrated(self):
        first = proctor_service.default_cartridge(self.home)
        second = proctor_service.default_cartridge(self.home)
        self.assertEqual(first, second)
        cartridge = proctor_service.proctor.Cartridge(first)
        self.assertEqual(cartridge.manifest['calibration_status'], 'uncalibrated')
        self.assertEqual(cartridge.manifest['cartridge_id'], 'argos-practice-pilot')
        self.assertEqual(cartridge.manifest['version'], '1.4.0')
        self.assertIn('pilot-a', cartridge.forms)
        self.assertEqual(len(cartridge.items), 6)
        self.assertEqual(cartridge.items['q5']['domain'], 'tool_call_format')
        self.assertEqual(cartridge.items['q5']['response_type'], 'json_object')
        evidence_item = cartridge.items['q6']
        self.assertEqual(evidence_item['domain'], 'evidence_interpretation')
        self.assertEqual(evidence_item['response_type'], 'mcq_single')
        self.assertEqual(evidence_item['correct'], 'C')
        self.assertIn('available_tools: null', evidence_item['prompt'])

    def test_host_can_select_composed_practice_without_replacing_pilot(self):
        pilot = proctor_service.default_cartridge(self.home)
        composed = proctor_service.default_cartridge(self.home, form_id='composed-a')
        self.assertNotEqual(pilot, composed)
        self.assertEqual(composed, proctor_service.default_cartridge(self.home, form_id='composed-a'))
        cartridge = proctor_service.proctor.Cartridge(composed)
        self.assertEqual(cartridge.manifest['calibration_status'], 'uncalibrated')
        self.assertEqual(set(cartridge.forms), {'composed-a'})
        self.assertEqual(len(cartridge.items), 8)
        self.assertEqual(cartridge.items['c1q4']['domain'], 'tool_call_format')
        with self.assertRaisesRegex(ValueError, 'Unknown bundled practice form'):
            proctor_service.default_cartridge(self.home, form_id='unknown')

    def test_practice_turn_surfaces_tool_call_item_as_a_real_simulated_tool_call(self):
        class Exam:
            def status(self):
                return {'state': 'ACTIVE', 'item_ids': ['q5'], 'answer_revisions': {}}

        class Bridge:
            def present_proctor_item(self, item_id):
                self.item_id = item_id
                return {'item_id': item_id, 'domain': 'tool_call_format',
                    'response_type': 'json_object', 'prompt': 'Call with job_id 0123456789abcdef0123456789abcdef.'}

        bridge = Bridge()
        message = proctor_service.practice_turn_message(Exam(), bridge)
        self.assertIn('actual argos_evaluate_wait tool call', message)
        self.assertIn('0123456789abcdef0123456789abcdef', message)
        self.assertIn('Do not call argos_proctor_answer', message)
        self.assertEqual(bridge.item_id, 'q5')
        retry = proctor_service.practice_turn_message(Exam(), bridge, retry_tool_call=True)
        self.assertIn('previous turn did not make the requested tool call', retry)
        self.assertIn('argos_evaluate_wait', retry)

    def test_numeric_practice_prompt_does_not_anchor_to_a_sample_answer(self):
        class Exam:
            def status(self):
                return {'state': 'ACTIVE', 'item_ids': ['q2'], 'answer_revisions': {}}

        class Bridge:
            def present_proctor_item(self, item_id):
                self.item_id = item_id
                return {'item_id': 'q2', 'domain': 'math', 'response_type': 'numeric_grid',
                        'prompt': 'What is 2 + 2?'}

        bridge = Bridge()
        message = proctor_service.practice_turn_message(Exam(), bridge)
        self.assertIn('Solve from this question alone', message)
        self.assertIn('do not reuse another item\'s answer', message)
        self.assertNotIn('-5/4', message)
        retry = proctor_service.practice_turn_message(Exam(), bridge, retry_format=True)
        self.assertIn('Solve from this question alone', retry)
        self.assertNotIn('-5/4', retry)

    def test_session_subject_binds_verified_model_receipt_and_can_start_exam(self):
        original_read_text = Path.read_text

        def read_text(path, *args, **kwargs):
            if path.as_posix() == '/proc/sys/kernel/random/boot_id':
                return 'synthetic-boot'
            return original_read_text(path, *args, **kwargs)

        def create_test_key(path, executable='openssl'):
            Path(path).write_bytes(b'test signing key placeholder')

        class TestSigner:
            def __init__(self, *_args, **_kwargs):
                pass

        cartridge = proctor_service.default_cartridge(self.home)
        with patch.object(Path, 'read_text', read_text), \
             patch.object(proctor_service, 'generate_key', create_test_key), \
             patch.object(proctor_service, 'Ed25519Signer', TestSigner):
            model_identity = {
                'schema': 'argos-verified-model/1', 'tag': 'fixture:latest',
                'catalog_manifest_digest': 'sha256:' + 'a' * 64,
                'local_manifest_sha256': hashlib.sha256(
                    b'synthetic fixture model manifest\n').hexdigest(),
                'artifacts': [{'digest': 'sha256:' + 'b' * 64, 'size': 7,
                               'media_type': 'application/vnd.ollama.image.model'}],
                'verified_bytes': 7,
                'verification': 'catalog manifest and every declared model blob SHA-256 verified',
            }
            model_identity['sha256'] = hashlib.sha256(json.dumps(
                model_identity, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
            bad_identity = dict(model_identity, sha256='0' * 64)
            with self.assertRaisesRegex(ValueError, 'checksum is invalid'):
                proctor_service.make_session(
                    self.home, cartridge, 'pilot-a', 'fixture:latest', 'b' * 64,
                    model_identity=bad_identity)
            incomplete_identity = dict(model_identity, verified_bytes=6)
            unsigned_identity = {key: value for key, value in incomplete_identity.items() if key != 'sha256'}
            incomplete_identity['sha256'] = hashlib.sha256(json.dumps(
                unsigned_identity, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()
            with self.assertRaisesRegex(ValueError, 'complete blob verification'):
                proctor_service.make_session(
                    self.home, cartridge, 'pilot-a', 'fixture:latest', 'b' * 64,
                    model_identity=incomplete_identity)
            self.assertFalse((self.home / '.local/state/argos-live/proctor/caller.token').exists())
            db, exam, _cart = proctor_service.make_session(
                self.home, cartridge, 'pilot-a', 'fixture:latest', 'b' * 64,
                model_identity=model_identity)
        try:
            status = exam.start('start-operation')
            self.assertEqual(status['state'], 'ACTIVE')
            row = db.execute('SELECT subject_json FROM sessions WHERE session_id=?',
                             (exam.session_id,)).fetchone()
            subject = json.loads(row['subject_json'])
            self.assertEqual(subject['model_tag'], 'fixture:latest')
            self.assertEqual(subject['model_digest'], model_identity['sha256'])
            self.assertEqual(subject['model_identity'], model_identity)
            self.assertEqual(subject['configuration']['profile_sha256'], 'b' * 64)
        finally:
            db.close()


if __name__ == '__main__':
    unittest.main()
