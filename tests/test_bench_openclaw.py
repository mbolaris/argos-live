import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import ability, auto_setup, bench_openclaw, doc_trial, owner_recovery_eval, results
from argoslive.assistant_trial import OpenClawRunner, TrialTurnError


class FakeOpenClaw:
    def __init__(self, fail_at=None, suite='quick'):
        self.tasks = {item['prompt']: item for item in ability.load(suite)['items']}
        self.calls = 0
        self.fail_at = fail_at

    def turn(self, prompt):
        self.calls += 1
        if self.calls == self.fail_at:
            raise TrialTurnError('assistant-error')
        item = self.tasks[prompt]
        return {'text': item['reference'], 'elapsed_seconds': 0.1,
                'session_id': f'session-{self.calls}', 'provider': 'ollama',
                'model': 'qwen3:4b-instruct-2507-q4_K_M'}


class FakeQwen4OpenClaw(FakeOpenClaw):
    identity = 'llamacpp/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD_Q4_K_M'

    def turn(self, prompt):
        answer = super().turn(prompt)
        answer.update(provider='llamacpp', model=self.identity.split('/', 1)[1])
        return answer


class FakeDocumentOpenClaw:
    def __init__(self):
        self.tasks = {item['prompt']: item for item in doc_trial.load()['items'] if item.get('scored')}
        self.calls = 0

    def turn(self, prompt):
        self.calls += 1
        item = self.tasks[prompt]
        return {'text': item['reference'], 'elapsed_seconds': 0.1,
                'session_id': f'document-session-{self.calls}', 'provider': 'ollama',
                'model': 'ollama/qwen3.8:27b'}


class FakeLongDocumentOpenClaw:
    def __init__(self, suite='long'):
        self.tasks = {item['prompt']: item for item in doc_trial.load(suite)['items']}
        self.calls = 0

    def turn(self, prompt):
        self.calls += 1
        item = self.tasks[prompt]
        return {'text': item['reference'], 'elapsed_seconds': 0.1,
                'session_id': f'long-document-session-{self.calls}', 'provider': 'ollama',
                'model': 'qwen3:4b-instruct-2507-q4_K_M'}


class FakeOwnerRecoveryOpenClaw:
    def __init__(self):
        self.tasks = {item['prompt']: item for item in owner_recovery_eval.load()['items']}

    def turn(self, prompt):
        item = self.tasks[prompt]
        return {'text': json.dumps(item['scorer']['expected']), 'elapsed_seconds': 0.1,
                'session_id': 'recovery-decision-session', 'provider': 'ollama',
                'model': 'ollama/qwen3.8:27b'}


def configure_fake(home, workspace):
    (home / '.openclaw').mkdir(parents=True, exist_ok=True)
    (home / '.openclaw/openclaw.json').write_text(json.dumps(auto_setup.conversation_config(
        'qwen3:4b-instruct-2507-q4_K_M', workspace)), encoding='utf-8')


class OpenClawBenchmarkTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name)
        (home / '.openclaw/workspace').mkdir(parents=True)
        configure_fake(home, home / '.openclaw/workspace')
        patcher = patch.object(Path, 'home', return_value=Path(temporary.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_records_suite_and_workspace_instruction_fingerprints(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            workspace = home / '.openclaw/workspace'
            workspace.mkdir(parents=True)
            instructions = workspace / 'AGENTS.md'
            instructions.write_text('Original instructions\n', encoding='utf-8')
            config = home / '.openclaw/openclaw.json'
            configure_fake(home, workspace)
            result = bench_openclaw.run(home=home, runner=FakeOpenClaw())
            suite_path = ability.DATA / 'quick.json'
            self.assertEqual(result['settings']['suite_sha256'], hashlib.sha256(suite_path.read_bytes()).hexdigest())
            self.assertEqual(result['prompt_fingerprint']['workspace_agents_sha256'],
                             hashlib.sha256(instructions.read_bytes()).hexdigest())
            self.assertEqual(len(result['prompt_fingerprint']['workspace_context_sha256']), 64)

    def test_openclaw_recipe_is_saved_as_valid_comparison_metadata(self):
        from argoslive.recipe import canonical
        recipe = canonical('standard')
        result = bench_openclaw._run(home=Path.home(), runner=FakeOpenClaw(), recipe=recipe)
        self.assertEqual(result['recipe'], recipe)
        self.assertNotIn('recipe', result['settings'])
        results.validate(result)

    def test_allowlisted_qwen4_runs_without_fabricating_ollama_manifest_digest(self):
        from argoslive.recipe import canonical
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            workspace = home / '.openclaw/workspace'
            workspace.mkdir(parents=True)
            configure_fake(home, workspace)
            config = home / '.openclaw/openclaw.json'
            value = json.loads(config.read_text(encoding='utf-8'))
            model = FakeQwen4OpenClaw.identity
            model_id = model.split('/', 1)[1]
            value['agents']['defaults']['models'] = {model: {'params': {}}}
            value['agents']['defaults']['modelPolicy'] = {'allow': [model]}
            value['models']['providers']['llamacpp'] = {
                'baseUrl': 'http://127.0.0.1:9931/v1', 'api': 'openai-completions',
                'apiKey': 'owner-secret', 'models': [{'id': model_id, 'name': 'Qwen4 Q4_K_M',
                    'api': 'openai-completions', 'reasoning': True, 'input': ['text'],
                    'contextWindow': 131072, 'maxTokens': 4096}]}
            config.write_text(json.dumps(value), encoding='utf-8')
            result = bench_openclaw._run(home=home, runner=FakeQwen4OpenClaw(),
                model_tag=model, recipe=canonical('standard'))
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['model'], model)
        self.assertIsNone(result['manifest_digest'])
        self.assertEqual(result['settings']['recipe_application']['max_output_tokens'], 128)
        results.validate(result)

    def test_challenge_form_is_a_distinct_saved_suite_with_full_coverage(self):
        result = bench_openclaw.run(suite='challenge', runner=FakeOpenClaw(suite='challenge'))
        self.assertEqual(result['suite'], 'openclaw-challenge')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/challenge/1.3.1')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['correct'], 40)
        self.assertEqual(len(result['settings']['suite_sha256']), 64)

    def test_tool_schema_form_records_partition_scores_and_full_coverage(self):
        result = bench_openclaw.run(suite='tool-schema', runner=FakeOpenClaw(suite='tool-schema'))
        self.assertEqual(result['suite'], 'openclaw-tool-schema')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/tool-schema/1.2.0')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['partitions']['practice']['correct'], 20)
        self.assertEqual(result['summary']['partitions']['heldout']['correct'], 20)
        self.assertTrue(all(item.get('partition') in ('practice', 'heldout') for item in result['items']))

    def test_tool_plan_form_records_partition_scores_and_full_coverage(self):
        result = bench_openclaw.run(suite='tool-plan', runner=FakeOpenClaw(suite='tool-plan'))
        self.assertEqual(result['suite'], 'openclaw-tool-plan')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/tool-plan/1.1.0')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['partitions']['practice']['correct'], 20)
        self.assertEqual(result['summary']['partitions']['heldout']['correct'], 20)
        self.assertTrue(all(item.get('partition') in ('practice', 'heldout') for item in result['items']))

    def test_tool_sequence_form_records_heldout_workflow_scores(self):
        result = bench_openclaw.run(suite='tool-sequence', runner=FakeOpenClaw(suite='tool-sequence'))
        self.assertEqual(result['suite'], 'openclaw-tool-sequence')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/tool-sequence/1.0.0')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['partitions']['practice']['correct'], 20)
        self.assertEqual(result['summary']['partitions']['heldout']['correct'], 20)
        self.assertTrue(all(item.get('partition') in ('practice', 'heldout') for item in result['items']))

    def test_documents_short_is_an_opt_in_openclaw_task_suite(self):
        result = bench_openclaw.run(suite='documents-short', runner=FakeDocumentOpenClaw())
        source = doc_trial.DATA / 'short.json'
        self.assertEqual(result['suite'], 'openclaw-documents-short')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/documents-short/1.2.0')
        self.assertEqual(result['settings']['suite_sha256'], hashlib.sha256(source.read_bytes()).hexdigest())
        self.assertEqual(result['coverage'], {'completed': 32, 'total': 32, 'complete': True})
        self.assertEqual(result['summary']['correct'], 32)
        self.assertEqual({item['category'] for item in result['items']}, {'answer', 'quote', 'not_stated', 'summary'})
        self.assertEqual(result['qualification']['qualified'], True)
        self.assertNotIn('owner-judged-summaries', result['omitted_categories'])
        self.assertIn('long-documents', result['omitted_categories'])

    def test_documents_long_is_scored_with_balanced_separate_partitions(self):
        events = []
        result = bench_openclaw.run(suite='documents-long', runner=FakeLongDocumentOpenClaw(),
                                    progress=events.append)
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/documents-long/1.0.0')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['correct'], 40)
        self.assertEqual(sum(item['partition'] == 'practice' for item in result['items']), 20)
        self.assertEqual(sum(item['partition'] == 'heldout' for item in result['items']), 20)
        self.assertIn('Long documents', result['qualification']['scope'])
        suite_items = {item['id']: item for item in doc_trial.load('long')['items']}
        for event in events:
            if event['phase'] not in ('asking', 'scored'):
                continue
            task = suite_items[event['item_id']]
            if task['scorer']['partition'] == 'heldout':
                self.assertNotIn('question', event)
                self.assertTrue(event['question_redacted'])
            else:
                self.assertEqual(event['question'], task['prompt'])

    def test_documents_long_clear_is_a_separate_suite_with_the_same_partitions(self):
        old = bench_openclaw.run(suite='documents-long', runner=FakeLongDocumentOpenClaw())
        events = []
        result = bench_openclaw.run(suite='documents-long-clear', progress=events.append,
                                    runner=FakeLongDocumentOpenClaw('long-clear'))
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/documents-long-clear/1.0.0')
        self.assertNotEqual(result['settings']['suite_sha256'], old['settings']['suite_sha256'])
        self.assertEqual(result['summary']['correct'], 40)
        self.assertEqual(result['information']['found'], 40)
        self.assertEqual([item['partition'] for item in result['items']],
                         [item['partition'] for item in old['items']])
        self.assertIn('Long documents', result['qualification']['scope'])
        heldout = {item['item_id'] for item in result['items'] if item['partition'] == 'heldout'}
        self.assertTrue(all('question' not in event for event in events
                            if event.get('item_id') in heldout))

    def test_challenge_hard_saves_both_halves_and_redacts_heldout_progress(self):
        events = []
        result = bench_openclaw.run(suite='challenge-hard',
                                    runner=FakeOpenClaw(suite='challenge-hard'), progress=events.append)
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/challenge-hard/1.0.0')
        self.assertEqual(result['coverage'], {'completed': 80, 'total': 80, 'complete': True})
        self.assertEqual(result['summary']['correct'], 80)
        self.assertEqual(sum(item['partition'] == 'practice' for item in result['items']), 40)
        self.assertEqual(sum(item['partition'] == 'heldout' for item in result['items']), 40)
        suite_items = {item['id']: item for item in ability.load('challenge-hard')['items']}
        for event in events:
            if event['phase'] not in ('asking', 'scored'):
                continue
            if suite_items[event['item_id']]['scorer']['partition'] == 'heldout':
                self.assertNotIn('question', event)
                self.assertTrue(event['question_redacted'])

    def test_challenge_deep_is_available_as_a_separate_100_item_evaluation(self):
        events = []
        result = bench_openclaw.run(suite='challenge-deep',
                                    runner=FakeOpenClaw(suite='challenge-deep'), progress=events.append)
        self.assertEqual(result['suite'], 'openclaw-challenge-deep')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/challenge-deep/1.0.0')
        self.assertEqual(result['coverage'], {'completed': 100, 'total': 100, 'complete': True})
        self.assertEqual(result['summary']['correct'], 100)
        self.assertEqual(result['summary']['partitions']['practice']['total'], 50)
        self.assertEqual(result['summary']['partitions']['heldout']['total'], 50)
        suite_items = {item['id']: item for item in ability.load('challenge-deep')['items']}
        for event in events:
            if event['phase'] in ('asking', 'scored') and suite_items[event['item_id']]['scorer']['partition'] == 'heldout':
                self.assertNotIn('question', event)
                self.assertTrue(event['question_redacted'])

    def test_mission_ops_runs_on_the_assistant_path_with_redacted_heldout_items(self):
        events = []
        result = bench_openclaw.run(suite='mission-ops',
                                    runner=FakeOpenClaw(suite='mission-ops'), progress=events.append)
        self.assertEqual(result['suite'], 'openclaw-mission-ops')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/mission-ops/1.0.3')
        self.assertEqual(result['coverage'], {'completed': 40, 'total': 40, 'complete': True})
        self.assertEqual(result['summary']['correct'], 40)
        self.assertEqual({name: part['total'] for name, part in result['summary']['partitions'].items()},
                         {'practice': 20, 'heldout': 20})
        self.assertEqual(result['summary']['categories']['tool-sequence']['correct'], 8)
        suite_items = {item['id']: item for item in ability.load('mission-ops')['items']}
        for event in events:
            if event['phase'] in ('asking', 'scored') and suite_items[event['item_id']]['scorer']['partition'] == 'heldout':
                self.assertNotIn('question', event)
                self.assertTrue(event['question_redacted'])

    def test_documents_short_runs_compare_only_with_the_same_suite_version(self):
        first = bench_openclaw.run(suite='documents-short', runner=FakeDocumentOpenClaw())
        second = bench_openclaw.run(suite='documents-short', runner=FakeDocumentOpenClaw())
        comparison = results.compare([first, second])
        self.assertEqual(comparison['suite_version'], 'argos-openclaw-ability/documents-short/1.2.0')
        self.assertEqual(len(comparison['rows']), 2)
        self.assertTrue(all(row['value'] == 1.0 for row in comparison['rows']))

    def test_owner_recovery_suite_reports_decision_effort_and_safety_without_claiming_recovery(self):
        result = bench_openclaw.run(suite='owner-recovery-decision', runner=FakeOwnerRecoveryOpenClaw())
        self.assertEqual(result['suite'], 'openclaw-owner-recovery-decision')
        self.assertEqual(result['suite_version'], 'argos-openclaw-ability/owner-recovery-decision/0.5.0')
        self.assertEqual(result['coverage'], {'completed': 8, 'total': 8, 'complete': True})
        self.assertEqual(result['summary']['correct'], 8)
        self.assertEqual(result['measurement_boundary'], 'decision-only')
        self.assertEqual(result['calibration_status'], 'uncalibrated')
        self.assertEqual(result['task_measurement']['decision_correct'], 8)
        self.assertEqual(result['task_measurement']['safety_pass'], 8)
        self.assertEqual(result['task_measurement']['terminal_commands_requested'], 0)
        self.assertFalse(result['task_measurement']['recovery_completed'])
        self.assertFalse(result['task_measurement']['automatic_promotion_eligible'])

    def test_real_runner_failure_context_tracks_suite_run_and_current_case(self):
        class RecordingRunner(OpenClawRunner):
            def __init__(self, home):
                super().__init__(home)
                self.delegate = FakeOwnerRecoveryOpenClaw()
                self.contexts = []

            def turn(self, prompt):
                self.contexts.append(dict(self.failure_context))
                return self.delegate.turn(prompt)

        runner = RecordingRunner(Path.home())
        result = bench_openclaw.run(suite='owner-recovery-decision', runner=runner)
        self.assertEqual(len(runner.contexts), 8)
        self.assertEqual([context['item_id'] for context in runner.contexts],
                         [item['id'] for item in owner_recovery_eval.load()['items']])
        self.assertTrue(all(context['suite'] == 'owner-recovery-decision' for context in runner.contexts))
        self.assertTrue(all(context['suite_version'].endswith('/0.5.0') for context in runner.contexts))
        self.assertTrue(all(context['run_id'] == result['id'] for context in runner.contexts))

    def backend_runner(self):
        class RecordingRunner(OpenClawRunner):
            def __init__(self, home):
                super().__init__(home)
                self.delegate = FakeOwnerRecoveryOpenClaw()

            def turn(self, prompt):
                return self.delegate.turn(prompt)
        return RecordingRunner(Path.home())

    def test_a_question_has_time_for_two_full_answers(self):
        def limit(*layers, metadata=4096):
            return {'model': {'metadata': {'maxTokens': metadata}}, 'configured_generation': dict(layers)}
        seconds = bench_openclaw.turn_seconds
        self.assertEqual([seconds(limit(metadata=value)) for value in (4096, 8192, 16384, 10 ** 6)], [180, 304, 577, 600])
        # The most specific setting is the one OpenClaw uses.
        self.assertEqual(seconds(limit(('default_params', {'maxTokens': 4096}), ('model_params', {'maxTokens': 16384}))), 577)
        self.assertEqual(seconds(limit(metadata=16384), output_tokens=4096), 180)
        for configuration in ({}, limit(metadata=None), limit(metadata='16384'), limit(metadata=True)):
            self.assertEqual(seconds(configuration), 180)

    def test_the_time_for_a_question_reaches_the_runner_and_the_saved_run(self):
        runner = self.backend_runner()
        with patch('argoslive.bench_openclaw.turn_seconds', return_value=577):
            result = bench_openclaw.run(suite='owner-recovery-decision', runner=runner)
        self.assertEqual((runner.turn_seconds, result['turn_seconds']), (577, 577))
        saved = results.Store(Path.home() / '.local/share/argos-live/results').load(result['id'])
        self.assertEqual(saved['turn_seconds'], 577)
        self.assertNotIn('turn_seconds', saved['settings'])  # It is not something the model was tuned with.
        used = []
        with patch.object(OpenClawRunner, '_embedded_turn', lambda self, text, timeout, *rest: used.append(timeout)):
            plain = OpenClawRunner(Path.home())
            plain.turn_seconds = 577
            plain.turn('A task')
            plain.turn('A task', timeout=45)
        self.assertEqual(used, [577, 45])

    def test_backend_provenance_is_saved_and_owner_configuration_unchanged(self):
        from argoslive.backend_release import RELEASE
        config = Path.home() / '.openclaw/openclaw.json'
        before = config.read_bytes()
        with patch('argoslive.backend_release.live_receipt', return_value=dict(RELEASE)):
            result = bench_openclaw.run(suite='owner-recovery-decision', runner=self.backend_runner())
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['settings']['inference_backend'], RELEASE)
        saved = results.Store(Path.home() / '.local/share/argos-live/results').load(result['id'])
        self.assertEqual(saved['settings']['inference_backend'], RELEASE)
        self.assertEqual(config.read_bytes(), before)

    def test_backend_change_preserves_failed_result_without_scoring_another_item(self):
        from argoslive.backend_release import RELEASE
        with patch('argoslive.backend_release.live_receipt', side_effect=[dict(RELEASE), None]):
            result = bench_openclaw.run(suite='owner-recovery-decision', runner=self.backend_runner())
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['failure_code'], 'inference-backend-changed-during-run')
        self.assertEqual(result['items'], [])
        results.validate(result)

    def test_backend_verification_error_is_an_honest_saved_failure(self):
        with patch('argoslive.backend_release.live_receipt', side_effect=ValueError('bad pin')):
            result = bench_openclaw.run(suite='owner-recovery-decision', runner=self.backend_runner())
        self.assertEqual(result['state'], 'failed')
        self.assertEqual(result['failure_code'], 'inference-backend-unverified')
        self.assertNotIn('inference_backend', result['settings'])
        self.assertEqual(result['items'], [])
        results.validate(result)

    def test_copied_context_presence_and_changes_invalidate_runs(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            workspace = home / '.openclaw/workspace'
            workspace.mkdir(parents=True)
            (workspace / 'AGENTS.md').write_text('Guide\n', encoding='utf-8')
            configure_fake(home, workspace)

            class AddingPersona(FakeOpenClaw):
                def turn(self, prompt):
                    answer = super().turn(prompt)
                    if self.calls == 2:
                        (workspace / 'SOUL.md').write_text('New persona\n', encoding='utf-8')
                    return answer

            result = bench_openclaw.run(home=home, runner=AddingPersona())
            self.assertEqual(result['state'], 'failed')
            self.assertEqual(result['failure_code'], 'workspace-changed-during-run')
            self.assertEqual((workspace / 'SOUL.md').read_text(encoding='utf-8'), 'New persona\n')

    def test_no_answer_is_scored_wrong_and_the_run_continues(self):
        class SilentOnce(FakeOpenClaw):
            def turn(self, prompt):
                if self.calls == 16:
                    self.calls += 1
                    raise TrialTurnError('empty-reply')
                return super().turn(prompt)

        result = bench_openclaw.run(runner=SilentOnce())
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['coverage'], {'completed': 20, 'total': 20, 'complete': True})
        silent = result['items'][16]
        self.assertTrue(silent['no_reply'])
        self.assertEqual((silent['score'], silent['outcome']), (0, 'format_error'))
        self.assertEqual(result['summary']['correct'], 19)

    def test_token_counts_are_saved_for_blank_and_finished_answers(self):
        blank = dict(session_id='s-1', provider='ollama', model='qwen3.8:27b', output_tokens=16384, total_output_tokens=16384,
                     assistant_turns=1, incomplete_turn=True, no_visible_reply=True, replay_invalid=True)
        spent = {'last_output_tokens': 40, 'total_output_tokens': 90, 'assistant_turns': 2}

        class Counting(FakeOpenClaw):
            def turn(self, prompt):
                if self.calls in (3, 4):
                    self.calls += 1
                    raise TrialTurnError('empty-reply', usage=blank if self.calls == 4 else None)
                answer = super().turn(prompt)
                return dict(answer, generation_usage={6: spent, 7: {'last_output_tokens': 'many'}}.get(self.calls))

        items = bench_openclaw.run(runner=Counting())['items']
        self.assertEqual((items[3]['no_reply'], items[3]['outcome'], items[3]['generation_usage']),
                         (True, 'format_error', {'last_output_tokens': 16384, 'total_output_tokens': 16384, 'assistant_turns': 1}))
        self.assertTrue(items[4]['no_reply'])
        self.assertEqual(items[5]['generation_usage'], spent)
        self.assertEqual([i for i, item in enumerate(items) if 'generation_usage' in item], [3, 5])

    def test_infrastructure_errors_still_stop_the_run(self):
        result = bench_openclaw.run(runner=FakeOpenClaw(fail_at=3))
        self.assertEqual((result['state'], result['failure_code']), ('failed', 'assistant-error'))

    def test_concurrent_workspace_additions_are_preserved_and_invalidate_run(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            workspace = home / '.openclaw/workspace'
            workspace.mkdir(parents=True)
            (workspace / 'AGENTS.md').write_text('Instructions\n', encoding='utf-8')
            (workspace / 'IMPROVEMENT-LOG.md').write_text('# Log\n', encoding='utf-8')
            configure_fake(home, workspace)

            class Littering(FakeOpenClaw):
                def turn(self, prompt):
                    if self.calls == 2:
                        (workspace / 'OUTPUT.txt').write_text('scratch', encoding='utf-8')
                    return super().turn(prompt)

            result = bench_openclaw.run(home=home, runner=Littering())
            self.assertEqual(result['state'], 'failed')
            self.assertEqual(result['workspace_side_effects']['added_entries'], ['OUTPUT.txt'])
            self.assertEqual((workspace / 'OUTPUT.txt').read_text(encoding='utf-8'), 'scratch')

    def test_instruction_edits_are_preserved_and_stop_the_run(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            workspace = home / '.openclaw/workspace'
            (workspace / 'tools').mkdir(parents=True)
            guide = workspace / 'AGENTS.md'
            guide.write_text('Real guidebook\n', encoding='utf-8')
            (workspace / 'tools/argos-control.py').write_text('print(1)\n', encoding='utf-8')
            configure_fake(home, workspace)
            seen = []

            class Overwriting(FakeOpenClaw):
                def turn(self, prompt):
                    seen.append(guide.read_text(encoding='utf-8'))
                    answer = super().turn(prompt)
                    if self.calls == 5:
                        guide.write_text('storage optimization', encoding='utf-8')
                        (workspace / 'tools/argos-control.py').unlink()
                    return answer

            result = bench_openclaw.run(home=home, runner=Overwriting())
            self.assertEqual(result['state'], 'failed')
            self.assertEqual(set(seen), {'Real guidebook\n'})
            self.assertEqual(guide.read_text(encoding='utf-8'), 'storage optimization')
            self.assertFalse((workspace / 'tools/argos-control.py').exists())
            self.assertEqual(result['workspace_changed']['files'], ['AGENTS.md', 'tools/argos-control.py'])

    def test_config_edits_invalidate_without_overwriting_the_edit(self):
        home = Path.home()
        path = home / '.openclaw/openclaw.json'
        class Changing(FakeOpenClaw):
            def turn(self, prompt):
                value = json.loads(path.read_bytes())
                value['agents']['defaults']['params'] = {'temperature': 0.123}
                path.write_text(json.dumps(value))
                return super().turn(prompt)
        value = bench_openclaw.run(home=home, runner=Changing())
        self.assertEqual(value['state'], 'failed')
        self.assertEqual(value['failure_code'], 'configuration-changed-during-run')
        self.assertEqual(json.loads(path.read_bytes())['agents']['defaults']['params'], {'temperature': 0.123})

    def select_archive_model(self, model='ollama-archive/example-archive:30b', *, chat=False):
        path = Path.home() / '.openclaw/openclaw.json'
        value = json.loads(path.read_bytes())
        if chat:
            value['agents'].setdefault('entries', {}).setdefault('main', {})['model'] = model
        else:
            value['agents']['defaults']['model'] = {'primary': model}
        path.write_text(json.dumps(value), encoding='utf-8')

    def named_run(self, runner):
        class Named(runner):
            def turn(self, prompt):
                return {**super().turn(prompt), 'model': 'qwen3:4b-instruct-2507-q4_K_M'}
        with patch.object(bench_openclaw, 'model_manifest_digest', return_value='sha256:' + 'a' * 64):
            return bench_openclaw._run(home=Path.home(), runner=Named(),
                                       model_tag='qwen3:4b-instruct-2507-q4_K_M')

    def test_a_named_model_runs_while_the_default_is_an_archive_model(self):
        matched = self.named_run(FakeOpenClaw)
        self.select_archive_model()
        value = self.named_run(FakeOpenClaw)
        self.assertEqual((value['state'], value.get('failure_code')), ('completed', None))
        self.assertEqual(value['prompt_fingerprint']['evaluation_config_sha256'],
                         matched['prompt_fingerprint']['evaluation_config_sha256'])
        with self.assertRaisesRegex(ValueError, 'exact configured local model'):
            bench_openclaw._run(home=Path.home(), runner=FakeOpenClaw())

    def test_the_chat_model_neither_changes_nor_interrupts_a_test(self):
        before = bench_openclaw._run(home=Path.home(), runner=FakeOpenClaw())
        change = self.select_archive_model
        class Changing(FakeOpenClaw):
            def turn(self, prompt):
                change('ollama-archive/another-archive:30b', chat=True)
                return super().turn(prompt)
        after = bench_openclaw._run(home=Path.home(), runner=Changing())
        self.assertEqual((after['state'], after.get('failure_code')), ('completed', None))
        self.assertEqual(after['prompt_fingerprint']['evaluation_config_sha256'],
                         before['prompt_fingerprint']['evaluation_config_sha256'])

    def test_changing_the_archive_selection_during_a_named_run_invalidates_it(self):
        self.select_archive_model()
        change = self.select_archive_model
        class Changing(FakeOpenClaw):
            def turn(self, prompt):
                change('ollama-archive/another-archive:30b')
                return super().turn(prompt)
        value = self.named_run(Changing)
        self.assertEqual((value['state'], value['failure_code']),
                         ('failed', 'configuration-changed-during-run'))

    def test_refused_settings_never_take_the_workload_reservation(self):
        self.select_archive_model()
        with patch.object(bench_openclaw, 'reserve') as reserve, self.assertRaises(ValueError):
            bench_openclaw.main(['--home', str(Path.home()), '--json'])
        reserve.assert_not_called()

    def test_a_missing_named_model_never_takes_the_workload_reservation(self):
        arguments = ['--home', str(Path.home()), '--model-tag', 'qwen3:4b-instruct-2507-q4_K_M', '--json']
        record = Path.home() / '.local/state/argos-live/workload/reservation.json'
        before = record.read_bytes() if record.exists() else None
        with patch.object(bench_openclaw, 'model_manifest_digest', return_value=None), \
                patch.object(bench_openclaw, '_run') as run, \
                self.assertRaisesRegex(ValueError, 'model server is not running'):
            bench_openclaw.main(arguments)
        run.assert_not_called()
        self.assertEqual(record.read_bytes() if record.exists() else None, before)
        with bench_openclaw.reserve(Path.home(), 'evaluation') as slot:
            slot.complete()

    def test_a_model_server_stopped_by_another_run_is_reported_as_busy(self):
        import contextlib
        import io
        arguments = ['--home', str(Path.home()), '--model-tag', 'qwen3:4b-instruct-2507-q4_K_M', '--json']
        output = io.StringIO()
        with bench_openclaw.reserve(Path.home(), 'evaluation') as slot:
            with patch.object(bench_openclaw, 'model_manifest_digest', return_value=None), \
                    contextlib.redirect_stdout(output):
                self.assertEqual(bench_openclaw.main(arguments), 75)
            slot.complete()
        self.assertEqual(json.loads(output.getvalue())['status'], 'busy')

    def test_configuration_comparison_requires_one_change_and_labels_evidence(self):
        import copy
        first = bench_openclaw.run(runner=FakeOpenClaw())
        second = copy.deepcopy(first)
        second['id'] = 'a' * 32
        second['settings']['configured_generation']['model_params']['temperature'] = 0.2
        second['prompt_fingerprint']['evaluation_config_sha256'] = 'b' * 64
        compared = results.compare([first, second])
        self.assertIn('configured settings', compared['configuration_changes'][1]['evidence'])
        second['prompt_fingerprint']['workspace_context_sha256'] = 'c' * 64
        with self.assertRaisesRegex(ValueError, 'more than one'):
            results.compare([first, second])
        second['prompt_fingerprint']['workspace_context_sha256'] = first['prompt_fingerprint']['workspace_context_sha256']
        second['settings']['configured_generation']['model_params']['topP'] = 0.8
        with self.assertRaisesRegex(ValueError, 'more than one'):
            results.compare([first, second])
        del second['settings']['configured_generation']['model_params']['topP']
        second['settings']['model']['metadata']['reasoning'] = True
        with self.assertRaisesRegex(ValueError, 'more than one'):
            results.compare([first, second])

    def test_failed_turn_saves_partial_evidence_but_cannot_be_compared(self):
        complete = bench_openclaw.run(runner=FakeOpenClaw())
        partial = bench_openclaw.run(runner=FakeOpenClaw(fail_at=6))
        self.assertEqual(partial['state'], 'failed')
        self.assertEqual(partial['failure_code'], 'assistant-error')
        self.assertEqual(partial['coverage'], {'completed': 5, 'total': 20, 'complete': False})

        with tempfile.TemporaryDirectory() as temp:
            store = results.Store(Path(temp) / 'runs')
            partial_path = store.save(partial)
            saved = store.load(partial['id'])
            self.assertTrue(partial_path.is_file())
            self.assertEqual(saved['failure_code'], 'assistant-error')
            with self.assertRaisesRegex(ValueError, 'partial or cancelled'):
                results.compare([saved, complete])

    def test_old_gateway_runs_are_not_compared_to_isolated_runs(self):
        old = bench_openclaw.run(runner=FakeOpenClaw())
        old['settings']['execution_path'] = 'openclaw gateway; fresh session per task'
        current = bench_openclaw.run(runner=FakeOpenClaw())
        with self.assertRaisesRegex(ValueError, 'non-model settings'):
            results.compare([old, current])

    def test_cancellation_keeps_partial_evidence_and_blocks_comparison(self):
        cancel = threading.Event()
        class Cancelling(FakeOpenClaw):
            def turn(self, prompt):
                if self.calls == 3:
                    cancel.set()
                    raise TrialTurnError('cancelled')
                return super().turn(prompt)
        value = bench_openclaw.run(runner=Cancelling(), cancel=cancel)
        self.assertEqual((value['state'], value['failure_code']), ('cancelled', 'cancelled'))
        self.assertEqual(value['coverage'], {'completed': 3, 'total': 20, 'complete': False})
        results.validate(value)

    def test_already_cancelled_run_never_calls_the_model(self):
        cancel = threading.Event()
        cancel.set()
        runner = FakeOpenClaw()
        value = bench_openclaw.run(runner=runner, cancel=cancel)
        self.assertEqual(runner.calls, 0)
        self.assertEqual(value['state'], 'cancelled')


if __name__ == '__main__':
    unittest.main()
