import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import bench_openclaw, evaluation_context, instruction_changes as changes, workload
from test_bench_openclaw import FakeLongDocumentOpenClaw, FakeOpenClaw, configure_fake


class InstructionChangeTests(unittest.TestCase):
    def test_challenge_requires_a_meaningful_repeatable_gain(self):
        self.assertEqual(changes.POLICY['minimum_correct_delta']['openclaw-challenge'], 3)
        self.assertEqual(changes.POLICY['minimum_correct_delta']['openclaw-tool-plan'], 3)
        self.assertEqual(changes.POLICY['minimum_correct_delta']['openclaw-tool-sequence'], 3)
        self.assertEqual(changes.POLICY['minimum_correct_delta']['openclaw-challenge-hard'], 4)
        self.assertEqual(changes.POLICY['minimum_correct_delta']['openclaw-documents-long'], 3)
        self.assertTrue(changes.POLICY['partition_keep_rules'][
            'argos-openclaw-ability/challenge-hard/1.0.0']['heldout_nonregression'])

    def test_tool_schema_keep_gate_requires_repeated_heldout_nonregression(self):
        def run(score):
            return {'summary': {'partitions': {'heldout': {'correct': score}}}}
        observed, passed = changes.tool_schema_transfer(
            [run(12), run(13)], [run(13), run(13)])
        self.assertTrue(passed)
        self.assertEqual(observed['maximum_baseline'], 13)
        observed, passed = changes.tool_schema_transfer(
            [run(12), run(13)], [run(14), run(12)])
        self.assertFalse(passed)
        self.assertFalse(observed['nonregression_met'])
        with self.assertRaisesRegex(changes.Refused, 'missing-partition-scores'):
            changes.tool_schema_transfer([run(12)], [run(13), run(13)])

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        workspace = self.home / '.openclaw/workspace'
        workspace.mkdir(parents=True)
        configure_fake(self.home, workspace)
        self.path = workspace / 'AGENTS.md'
        self.original = b'Owner rule.\nStay concise.\n'
        self.path.write_bytes(self.original)
        self.context = workload.reserve(self.home, 'controller')
        self.parent = self.context.__enter__()
        self.addCleanup(lambda: self.context.__exit__(None, None, None))
        hardware = patch.object(bench_openclaw.hw, 'snapshot', return_value={
            'cpu': {'model': 'fixture CPU', 'cores': 2, 'threads': 2},
            'ram': {'total_bytes': 1024**3}, 'gpus': []})
        hardware.start()
        self.addCleanup(hardware.stop)

    def op(self, operation, params=None):
        cap = self.parent.delegate('maintenance')
        result = changes.perform(self.home, operation, params or {}, delegation=cap)
        self.parent.resume(cap, worker_drained=True)
        return result

    def evaluate(self, misses=0, suite='quick', wrong_categories=(), wrong_partitions=()):
        base = FakeLongDocumentOpenClaw() if suite == 'documents-long' else FakeOpenClaw(suite=suite)
        class Answers(type(base)):
            def turn(self, prompt):
                value = super().turn(prompt)
                item = self.tasks[prompt]
                if self.calls <= misses:
                    value['text'] = '__wrong_fixture_answer__'
                elif item.get('scorer', {}).get('partition') in wrong_partitions:
                    value['text'] = item['wrong']
                elif item['scorer']['kind'] in wrong_categories:
                    value['text'] = item['wrong']
                return value
        cap = self.parent.delegate('evaluation')
        runner = Answers() if suite == 'documents-long' else Answers(suite=suite)
        result = bench_openclaw.run(home=self.home, suite=suite, runner=runner, delegation=cap)
        self.parent.resume(cap, worker_drained=True)
        return result

    def edit(self, baseline, **extra):
        return self.op('edit', {'baseline_id': baseline['id'], 'expected_sha256': changes.digest(self.path.read_bytes()),
            'find': 'Stay concise.', 'replace': 'Stay concise. Answer first.',
            'hypothesis': 'An agent-chosen directness rule may help.', **extra})

    def resolve(self, edit, action='restore', **extra):
        return self.op('resolve', {'change_id': edit['change_id'], 'action': action,
            'expected_sha256': changes.digest(self.path.read_bytes()), **extra})

    def test_inspection_excludes_credentials_and_cannot_read_an_arbitrary_path(self):
        token = json.loads((self.home / '.openclaw/openclaw.json').read_bytes())['gateway']['auth']['token']
        observed = self.op('inspect')
        self.assertEqual(observed['instructions'], self.original.decode())
        self.assertNotIn(token, json.dumps(observed))
        self.assertEqual(self.op('inspect', {'path': '/private/evaluator'})['status'], 'rejected')

    def test_empty_audit_is_explicit_and_does_not_claim_gain_or_log_verification(self):
        report = self.op('audit')
        self.assertEqual(report['schema'], 'argos-instruction-audit/1')
        self.assertEqual(report['status'], 'empty')
        self.assertTrue(report['passed'])
        self.assertEqual(report['qualified_experiments'], 0)
        self.assertFalse(report['full_log_claims_verified'])
        self.assertFalse(report['independent_gain_verified'])
        changes.root_path(self.home)  # A first inspection creates the empty journal directory.
        self.assertEqual(self.op('audit')['status'], 'empty')

    def test_patch_snapshot_restore_and_audit_match_actual_bytes(self):
        baseline = self.evaluate()
        edited = self.edit(baseline)
        self.assertEqual(edited['status'], 'changed')
        root = self.home / '.local/state/argos-live/instruction-changes'
        self.assertEqual((root / edited['change_id'] / 'before.bin').read_bytes(), self.original)
        self.assertIn(b'Answer first.', self.path.read_bytes())
        self.assertEqual(self.edit(baseline)['status'], 'rejected')
        candidate = self.evaluate()
        restored = self.resolve(edited, candidate_ids=[candidate['id']])
        self.assertEqual(restored['status'], 'restored')
        self.assertTrue(restored['qualified_experiment'])
        self.assertEqual(self.path.read_bytes(), self.original)
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['status'], 'verified')
        self.assertEqual(audit['qualified_experiments'], 1)
        self.assertFalse(audit['full_log_claims_verified'])

    def test_adopt_external_edit_records_exact_bytes_without_claiming_a_managed_keep(self):
        anchor = self.evaluate()
        managed = self.edit(anchor)
        self.resolve(managed)
        baselines = [self.evaluate(suite='challenge'), self.evaluate(suite='challenge')]
        edited = b'Owner rule.\nStay concise.\nAnswer one-letter requests with only the letter.\n'
        self.path.write_bytes(edited)
        candidates = [self.evaluate(suite='challenge'), self.evaluate(suite='challenge')]
        inspected = self.op('inspect')
        self.assertTrue(inspected['untracked_edit_detected'])
        self.assertEqual(inspected['last_journal_sha256'], changes.digest(self.original))
        recorded = self.op('adopt', {'expected_sha256': changes.digest(edited),
            'previous_sha256': changes.digest(self.original),
            'reason': 'The agent kept its already-tested instruction edit.',
            'baseline_ids': [run['id'] for run in baselines],
            'candidate_ids': [run['id'] for run in candidates]})
        self.assertEqual(recorded['status'], 'adopted', recorded)
        self.assertFalse(recorded['qualified_experiment'])
        self.assertTrue(recorded['host_controller_receipts_complete'])
        self.assertEqual(recorded['evidence_provenance'], 'host-controller-evaluations')
        self.assertEqual(self.path.read_bytes(), edited)
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['adopted_external_edits'], 1)
        self.assertEqual(audit['qualified_experiments'], 0)
        adopted = audit['changes'][1]
        self.assertEqual(adopted['action'], 'adopted-external')
        self.assertEqual(adopted['baseline']['run_ids'],
                         [run['id'] for run in baselines])
        self.assertEqual(adopted['candidate']['run_ids'],
                         [run['id'] for run in candidates])
        # The journal now recognizes the adopted bytes as the current baseline,
        # so later controlled experiments can proceed without touching them.
        baseline = self.evaluate(suite='challenge')
        next_edit = self.edit(baseline)
        self.assertEqual(next_edit['status'], 'changed')
        self.resolve(next_edit)
        self.assertEqual(self.path.read_bytes(), edited)
        self.assertTrue(self.op('audit')['passed'])

    def test_external_adoption_preserves_runs_without_controller_admission_as_unqualified(self):
        anchor = self.evaluate()
        managed = self.edit(anchor)
        self.resolve(managed)
        baselines = [self.evaluate(suite='challenge'), self.evaluate(suite='challenge')]
        edited = b'Owner rule.\nAn already applied agent note.\n'
        self.path.write_bytes(edited)
        candidates = [self.evaluate(suite='challenge'), self.evaluate(suite='challenge')]
        child_root = self.home / '.local/state/argos-live/workload/child'
        run_ids = {run['id'] for run in (*baselines, *candidates)}
        for child in child_root.glob('*.json'):
            if json.loads(child.read_text()).get('result_id') in run_ids:
                child.unlink()
        recorded = self.op('adopt', {'expected_sha256': changes.digest(edited),
            'previous_sha256': changes.digest(self.original), 'reason': 'Preserve a tested external edit.',
            'baseline_ids': [run['id'] for run in baselines],
            'candidate_ids': [run['id'] for run in candidates]})
        self.assertEqual(recorded['status'], 'adopted', recorded)
        self.assertFalse(recorded['host_controller_receipts_complete'])
        self.assertEqual(recorded['evidence_provenance'], 'saved-run-records-only')
        self.assertFalse(recorded['qualified_experiment'])
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)
        self.assertFalse(audit['changes'][1]['host_controller_receipts_complete'])
        self.assertEqual(audit['changes'][1]['evidence_provenance'], 'saved-run-records-only')
        self.assertFalse(audit['changes'][1]['qualified_experiment'])

    def test_external_adoption_rejects_missing_or_wrong_hash_run_receipts(self):
        anchor = self.evaluate()
        managed = self.edit(anchor)
        self.resolve(managed)
        baseline = self.evaluate(suite='challenge')
        self.path.write_bytes(b'Owner rule.\nChanged outside the host.\n')
        candidate = self.evaluate(suite='challenge')
        params = {'expected_sha256': changes.digest(self.path.read_bytes()),
                  'previous_sha256': changes.digest(self.original),
                  'reason': 'Record a tested external instruction edit.',
                  'baseline_ids': [baseline['id'], baseline['id']],
                  'candidate_ids': [candidate['id'], candidate['id']]}
        self.assertEqual(self.op('adopt', params)['status'], 'rejected')
        params['baseline_ids'] = [baseline['id'], 'a' * 32]
        self.assertEqual(self.op('adopt', params)['status'], 'rejected')
        self.assertEqual(self.path.read_bytes(), b'Owner rule.\nChanged outside the host.\n')
        audit = changes.audit(self.home)
        self.assertFalse(audit['passed'])
        self.assertEqual(audit['error_code'], 'current-instructions-or-index-mismatch')
        self.assertNotIn(str(self.path), json.dumps(audit))

    def test_stale_hash_ambiguous_patch_and_unsupported_path_do_not_mutate(self):
        baseline = self.evaluate()
        for extra in ({'expected_sha256': '0' * 64}, {'find': 'missing'}, {'path': '../evaluator.py'}):
            with self.subTest(extra=extra):
                self.assertEqual(self.edit(baseline, **extra)['status'], 'rejected')
                self.assertEqual(self.path.read_bytes(), self.original)
        self.path.write_text('repeat repeat')
        self.assertEqual(self.edit(baseline, find='repeat')['status'], 'rejected')

    def test_restore_preserves_concurrent_owner_edit(self):
        baseline = self.evaluate()
        edited = self.edit(baseline)
        self.path.write_bytes(b'New owner bytes\n')
        self.assertEqual(self.resolve(edited)['status'], 'rejected')
        self.assertEqual(self.path.read_bytes(), b'New owner bytes\n')
        self.assertFalse(changes.audit(self.home)['passed'])

    def test_unmeasured_restore_is_safe_but_does_not_count_as_an_experiment(self):
        baseline = self.evaluate()
        edited = self.edit(baseline)
        restored = self.resolve(edited, candidate_ids=['a' * 32])
        self.assertEqual(restored['status'], 'restored')
        self.assertFalse(restored['qualified_experiment'])
        self.assertEqual(self.path.read_bytes(), self.original)
        self.assertTrue(changes.audit(self.home)['passed'])

    def test_keep_requires_repeated_matched_gain_and_records_noise(self):
        baselines = [self.evaluate(misses=5), self.evaluate(misses=4)]
        edited = self.edit(baselines[0])
        candidates = [self.evaluate(misses=1), self.evaluate(misses=0)]
        kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                            candidate_ids=[run['id'] for run in candidates])
        self.assertEqual(kept['status'], 'kept', kept)
        self.assertEqual(kept['minimum_correct_gain'], 3)
        self.assertFalse(kept['independent_gain_verified'])
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['status'], 'verified')
        observed = audit['changes'][0]
        self.assertEqual(observed['action'], 'keep')
        self.assertEqual(observed['worst_case_correct_delta'], 3)
        self.assertEqual(observed['baseline']['scores'], [
            {'correct': 15, 'total': 20, 'format_errors': 5},
            {'correct': 16, 'total': 20, 'format_errors': 4}])
        self.assertEqual(observed['candidate']['scores'], [
            {'correct': 19, 'total': 20, 'format_errors': 1},
            {'correct': 20, 'total': 20, 'format_errors': 0}])
        self.assertEqual(len(observed['baseline']['run_ids']), 2)
        self.assertEqual(len(observed['candidate']['run_ids']), 2)
        self.assertFalse(audit['full_log_claims_verified'])
        self.assertFalse(audit['independent_gain_verified'])

    def test_tool_plan_keep_gate_checks_repeated_bundled_heldout_scores(self):
        baselines = [self.evaluate(misses=5, suite='tool-plan'), self.evaluate(misses=4, suite='tool-plan')]
        edited = self.edit(baselines[0])
        candidates = [self.evaluate(misses=1, suite='tool-plan'), self.evaluate(misses=0, suite='tool-plan')]
        kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                            candidate_ids=[run['id'] for run in candidates])
        self.assertEqual(kept['status'], 'kept', kept)
        self.assertEqual(kept['minimum_correct_gain'], 3)
        self.assertTrue(kept['heldout_validation']['nonregression_met'])

    def test_ev2_keep_rules_require_repeated_practice_gain_and_no_heldout_regression(self):
        for suite, baseline_misses, expected_delta in (
                ('challenge-hard', 4, 4), ('documents-long', 3, 3),
                ('pc-admin', 2, 2)):
            with self.subTest(suite=suite):
                baselines = [self.evaluate(misses=baseline_misses, suite=suite) for _ in range(2)]
                edited = self.edit(baselines[0])
                candidates = [self.evaluate(suite=suite), self.evaluate(suite=suite)]
                kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                                    candidate_ids=[run['id'] for run in candidates])
                self.assertEqual(kept['status'], 'kept', kept)
                self.assertEqual(kept['minimum_correct_gain'], expected_delta)
                self.assertTrue(kept['heldout_validation']['nonregression_met'])
                self.assertEqual(kept['policy']['id'], 'argos-practice-keep/10')

    def long_jobs(self, before, after, *, take=None):
        baselines = [self.evaluate(misses=misses, suite='long-jobs') for misses in before]
        edited = self.edit(baselines[0])
        candidates = [self.evaluate(misses=misses, suite='long-jobs') for misses in after]
        return edited, self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines][:take],
                                    candidate_ids=[run['id'] for run in candidates][:take])

    def test_long_jobs_adds_up_three_runs_on_each_side(self):
        # One candidate run scores below the best baseline, and the total still gains eight.
        edited, kept = self.long_jobs((4, 1, 6), (2, 1, 0))
        self.assertEqual(kept['status'], 'kept', kept)
        self.assertEqual((kept['minimum_correct_gain'], kept['gain_kind']), (8, 'practice_total_with_heldout_guard'))
        self.assertEqual(kept['heldout_validation'], {'baseline_total_correct': 24, 'candidate_total_correct': 24,
                                                      'allowed_drop': 1, 'nonregression_met': True})
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)

    def test_long_jobs_refuses_a_smaller_total_or_fewer_runs(self):
        edited, short = self.long_jobs((4, 1, 6), (2, 1, 1))
        self.assertEqual((short['status'], short['code']), ('rejected', 'repeated-practice-gain-rule-not-met'))
        self.assertEqual(self.resolve(edited)['status'], 'restored')
        _edited, two = self.long_jobs((5, 5, 5), (0, 0, 0), take=2)
        self.assertEqual((two['status'], two['code']), ('rejected', 'keep-needs-the-exact-number-of-runs'))

    def test_long_jobs_total_rule_guards_heldout_and_format(self):
        rule = changes.POLICY['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.3.0']
        part = lambda practice, heldout, errors: {'practice': practice, 'heldout': heldout, 'format_errors': errors}
        before = [part(12, 6, 0), part(11, 4, 1), part(12, 5, 0)]
        self.assertEqual(changes.totals_keep(rule, before, [part(14, 5, 1), part(14, 5, 1), part(15, 5, 1)])['minimum_correct_gain'], 8)
        for after, code in (([part(16, 4, 0)] * 3, 'heldout-partition-regression'),
                            ([part(16, 6, 2)] * 3, 'repeated-format-nonregression-rule-not-met')):
            with self.assertRaisesRegex(changes.Refused, code):
                changes.totals_keep(rule, before, after)
        self.assertEqual(changes.totals_keep(rule, before, [part(16, 5, 0), part(16, 5, 0), part(16, 4, 3)])[
            'maximum_candidate_format_errors'], 3)

    def test_only_long_jobs_adds_up_its_runs_and_old_decisions_keep_their_rule(self):
        self.assertEqual({suite: changes.required_repeats(suite) for suite in ('long-jobs', 'pc-admin', 'quick')},
                         {'long-jobs': 3, 'pc-admin': None, 'quick': None})
        old = changes.keep_policy(changes._POLICY_V8)['partition_keep_rules']['argos-openclaw-ability/long-jobs/1.2.0']
        self.assertEqual(old['practice_minimum_delta'], 2)
        self.assertNotIn('compare', old)

    def test_ev2_practice_gain_cannot_keep_a_heldout_regression(self):
        for suite in ('challenge-hard', 'pc-admin'):
            with self.subTest(suite=suite):
                baselines = [self.evaluate(misses=4, suite=suite) for _ in range(2)]
                edited = self.edit(baselines[0])
                candidates = [self.evaluate(suite=suite, wrong_partitions=('heldout',)) for _ in range(2)]
                rejected = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                                        candidate_ids=[run['id'] for run in candidates])
                self.assertEqual(rejected['status'], 'rejected')
                self.assertEqual(rejected['code'], 'heldout-partition-regression')
                self.resolve(edited)

    def test_challenge_v10_tool_call_gain_is_excluded_from_qualification(self):
        baseline = self.evaluate(suite='challenge', wrong_categories=('tool-call',))
        candidate = self.evaluate(suite='challenge')
        # Reinterpret the otherwise identical category summary under the archived
        # v1.0.0 suite identity, whose tool-call tasks had no provided schemas.
        baseline['suite_version'] = candidate['suite_version'] = 'argos-openclaw-ability/challenge/1.0.0'
        before = changes.qualification_metrics(baseline, changes.POLICY)
        after = changes.qualification_metrics(candidate, changes.POLICY)
        self.assertEqual(before['correct'], 32)
        self.assertEqual(after['correct'], 32)
        self.assertEqual(before['basis']['excluded_categories'], ['tool-call'])

    def test_challenge_v12_grounded_tool_call_gain_can_qualify(self):
        baselines = [self.evaluate(suite='challenge', wrong_categories=('tool-call',)) for _ in range(2)]
        edited = self.edit(baselines[0])
        candidates = [self.evaluate(suite='challenge') for _ in range(2)]
        self.assertEqual([run['summary']['correct'] for run in baselines], [32, 32])
        self.assertEqual([run['summary']['correct'] for run in candidates], [40, 40])
        kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                            candidate_ids=[run['id'] for run in candidates])
        self.assertEqual(kept['status'], 'kept', kept)
        self.assertEqual(kept['minimum_correct_gain'], 8)
        self.assertEqual(kept['qualification_basis']['excluded_categories'], [])
        self.assertIn('tool-call', kept['qualification_basis']['included_categories'])
        self.assertTrue(self.op('audit')['passed'])

    def test_challenge_v10_qualification_fails_closed_on_missing_or_inconsistent_categories(self):
        run = self.evaluate(suite='challenge')
        run['suite_version'] = 'argos-openclaw-ability/challenge/1.0.0'
        missing = dict(run)
        missing['summary'] = dict(run['summary'])
        missing['summary']['categories'] = dict(run['summary']['categories'])
        del missing['summary']['categories']['tool-call']
        with self.assertRaisesRegex(changes.Refused, 'qualification-category-evidence-missing'):
            changes.qualification_metrics(missing, changes.POLICY)
        inconsistent = dict(run)
        inconsistent['summary'] = dict(run['summary'])
        inconsistent['summary']['categories'] = dict(run['summary']['categories'])
        inconsistent['summary']['categories']['choice'] = dict(
            inconsistent['summary']['categories']['choice'])
        inconsistent['summary']['categories']['choice']['correct'] += 1
        with self.assertRaisesRegex(changes.Refused, 'qualification-category-evidence-invalid'):
            changes.qualification_metrics(inconsistent, changes.POLICY)

    def test_challenge_v12_non_tool_gain_qualifies_and_audit_reports_its_basis(self):
        baselines = [self.evaluate(suite='challenge', wrong_categories=('choice',)) for _ in range(2)]
        edited = self.edit(baselines[0])
        candidates = [self.evaluate(suite='challenge') for _ in range(2)]
        kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                            candidate_ids=[run['id'] for run in candidates])
        self.assertEqual(kept['status'], 'kept', kept)
        self.assertEqual(kept['minimum_correct_gain'], 8)
        self.assertEqual(kept['full_suite_minimum_correct_gain'], 8)
        self.assertEqual(kept['qualification_basis']['excluded_categories'], [])
        self.assertIn('tool-call', kept['qualification_basis']['included_categories'])
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)
        observed = audit['changes'][0]
        self.assertEqual(observed['worst_case_qualification_correct_delta'], 8)
        self.assertEqual(observed['qualification_basis']['excluded_categories'], [])

    def test_challenge_v11_ambiguous_tool_category_is_excluded_only_by_new_policy(self):
        baseline = self.evaluate(suite='challenge', wrong_categories=('tool-call',))
        candidate = self.evaluate(suite='challenge')
        baseline['suite_version'] = candidate['suite_version'] = 'argos-openclaw-ability/challenge/1.1.0'
        before = changes.qualification_metrics(baseline, changes.POLICY)
        after = changes.qualification_metrics(candidate, changes.POLICY)
        self.assertEqual(before['correct'], 32)
        self.assertEqual(after['correct'], 32)
        self.assertEqual(after['basis']['excluded_categories'], ['tool-call'])
        historic = changes.qualification_metrics(candidate, changes._POLICY_V2)
        self.assertEqual(historic['correct'], 40)
        self.assertEqual(historic['basis']['excluded_categories'], [])

    def test_challenge_v130_ambiguous_categories_are_excluded_only_by_v4(self):
        baseline = self.evaluate(suite='challenge', wrong_categories=('choice', 'json', 'tool-call'))
        candidate = self.evaluate(suite='challenge')
        baseline['suite_version'] = candidate['suite_version'] = 'argos-openclaw-ability/challenge/1.3.0'
        before = changes.qualification_metrics(baseline, changes.POLICY)
        current = changes.qualification_metrics(candidate, changes.POLICY)
        historic = changes.qualification_metrics(candidate, changes._POLICY_V3)
        self.assertEqual(before['correct'], 16)
        self.assertEqual(current['correct'], 16)
        self.assertEqual(current['basis']['excluded_categories'], ['choice', 'json', 'tool-call'])
        self.assertEqual(historic['correct'], 40)
        self.assertEqual(historic['basis']['excluded_categories'], [])

    def test_v2_keep_journal_remains_auditable_after_policy_upgrade(self):
        with patch.object(changes, 'POLICY', changes._POLICY_V2):
            baselines = [self.evaluate(misses=5), self.evaluate(misses=4)]
            edited = self.edit(baselines[0])
            candidates = [self.evaluate(misses=1), self.evaluate(misses=0)]
            kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                                candidate_ids=[run['id'] for run in candidates])
            self.assertEqual(kept['status'], 'kept', kept)
            self.assertEqual(kept['policy']['id'], 'argos-practice-keep/2')
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)

    def test_v3_keep_journal_remains_auditable_after_policy_upgrade(self):
        with patch.object(changes, 'POLICY', changes._POLICY_V3):
            baselines = [self.evaluate(misses=5), self.evaluate(misses=4)]
            edited = self.edit(baselines[0])
            candidates = [self.evaluate(misses=1), self.evaluate(misses=0)]
            kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                                candidate_ids=[run['id'] for run in candidates])
            self.assertEqual(kept['status'], 'kept', kept)
            self.assertEqual(kept['policy']['id'], 'argos-practice-keep/3')
        audit = self.op('audit')
        self.assertTrue(audit['passed'], audit)

    def test_v1_keep_journal_remains_auditable_after_policy_upgrade(self):
        # Existing journals carry policy v1. Replay one under its stored policy
        # after the service's current keep policy has moved to v2.
        with patch.object(changes, 'POLICY', changes._POLICY_V1):
            baselines = [self.evaluate(misses=5), self.evaluate(misses=4)]
            edited = self.edit(baselines[0])
            candidates = [self.evaluate(misses=1), self.evaluate(misses=0)]
            kept = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                                candidate_ids=[run['id'] for run in candidates])
            self.assertEqual(kept['status'], 'kept', kept)
            self.assertEqual(kept['policy']['id'], 'argos-practice-keep/1')
            audit = self.op('audit')
            self.assertTrue(audit['passed'], audit)
            self.assertNotIn('qualification_basis', audit['changes'][0])

    def test_single_run_or_noisy_non_gain_cannot_be_kept(self):
        baselines = [self.evaluate(), self.evaluate()]
        edited = self.edit(baselines[0])
        candidate = self.evaluate()
        one = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines], candidate_ids=[candidate['id']])
        self.assertEqual(one['status'], 'rejected')
        second = self.evaluate()
        two = self.resolve(edited, 'keep', baseline_ids=[run['id'] for run in baselines],
                           candidate_ids=[candidate['id'], second['id']])
        self.assertEqual(two['code'], 'repeated-practice-gain-rule-not-met')
        self.assertEqual(self.resolve(edited, candidate_ids=[candidate['id']])['status'], 'restored')

    def set_think(self, value):
        path = self.home / '.openclaw/openclaw.json'
        config = json.loads(path.read_bytes())
        defaults = config['agents']['defaults']
        primary = defaults['model'] if isinstance(defaults['model'], str) else defaults['model']['primary']
        defaults.setdefault('models', {}).setdefault(primary, {}).setdefault('params', {})['think'] = value
        path.write_text(json.dumps(config, indent=2) + '\n')

    def journaled_change(self):
        baseline = self.evaluate()
        edited = self.edit(baseline)
        self.resolve(edited)
        return edited

    def test_historical_heartbeat_replay_preserves_live_mismatch(self):
        original = changes.configuration_from

        def historical(raw, **options):
            projected = original(raw, **options)
            projected['agents']['defaults']['heartbeat'] = {'every': '0m'}
            return projected

        # Journals written before OpenClaw 2026.12 recorded the disabled heartbeat.
        with patch.object(changes, 'configuration_from', historical), patch.object(
                evaluation_context, 'configuration_from', historical):
            self.journaled_change()
        report = changes.audit(self.home)
        self.assertEqual(report.get('error_code'), 'current-configuration-mismatch', report)
        self.assertFalse(report['passed'])
        self.assertEqual(len(report['changes']), 1)
        self.set_think(True)
        self.assertEqual(changes.audit(self.home)['error_code'], 'current-configuration-mismatch')

    def test_replay_rejects_other_heartbeat_values_and_unknown_hashes(self):
        raw = (self.home / '.openclaw/openclaw.json').read_bytes()
        projected = changes.configuration_from(json.loads(raw))
        projected['agents']['defaults']['heartbeat'] = {'every': '1m'}
        other = changes.receipt_from(projected)['sha256']
        self.assertFalse(changes._snapshot_receipt_matches(raw, other))
        self.assertFalse(changes._snapshot_receipt_matches(raw, '0' * 64))

    def test_unmediated_settings_edit_fails_the_audit_with_the_changed_setting(self):
        self.journaled_change()
        audit = changes.audit(self.home)
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['configuration']['status'], 'matches')
        self.set_think(True)
        audit = changes.audit(self.home)
        self.assertFalse(audit['passed'])
        self.assertEqual(audit['error_code'], 'current-configuration-mismatch')
        self.assertEqual(audit['configuration']['status'], 'changed-outside-journal')
        self.assertEqual(audit['configuration']['changed_settings'],
                         [{'setting': 'generation.model_params.think', 'journaled': None, 'live': True}])
        token = json.loads((self.home / '.openclaw/openclaw.json').read_bytes())['gateway']['auth']['token']
        self.assertNotIn(token, json.dumps(audit))
        # The agent-facing audit tool reports the same failure.
        self.assertEqual(self.op('audit')['error_code'], 'current-configuration-mismatch')

    def test_owner_acknowledgement_restores_the_audit_and_is_verified(self):
        self.journaled_change()
        self.set_think(True)
        recorded = changes.acknowledge_configuration(self.home, 'Owner kept thinking on.')
        self.assertEqual(recorded['status'], 'acknowledged')
        self.assertEqual(recorded['changed_settings'][0]['setting'], 'generation.model_params.think')
        audit = changes.audit(self.home)
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['configuration'], {
            'journaled_sha256': recorded['sha256'], 'live_sha256': recorded['sha256'],
            'acknowledgements': 1, 'status': 'matches'})
        self.assertEqual(changes.acknowledge_configuration(self.home, 'Again.')['status'], 'unchanged')
        # A second intended change extends the chain.
        self.set_think(False)
        self.assertEqual(changes.acknowledge_configuration(self.home, 'Owner turned it off.')['status'], 'acknowledged')
        self.assertEqual(changes.audit(self.home)['configuration']['acknowledgements'], 2)
        snapshot = next((changes.root_path(self.home) / 'configuration').glob(f"{recorded['id']}/openclaw.json"))
        snapshot.write_bytes(snapshot.read_bytes() + b' ')
        self.assertEqual(changes.audit(self.home)['error_code'], 'configuration-acknowledgement-mismatch')

    def test_a_later_instruction_change_supersedes_earlier_acknowledgements(self):
        self.journaled_change()
        self.set_think(True)
        changes.acknowledge_configuration(self.home, 'Owner kept thinking on.')
        self.journaled_change()
        audit = changes.audit(self.home)
        self.assertTrue(audit['passed'], audit)
        self.assertEqual(audit['configuration']['acknowledgements'], 0)

    def test_acknowledgement_needs_a_journal_and_no_active_change(self):
        self.assertEqual(changes.acknowledge_configuration(self.home, 'Nothing yet.'), {'status': 'no-journal'})
        self.assertFalse((self.home / '.local/state/argos-live/instruction-changes/configuration').exists())
        self.assertEqual(changes.audit(self.home)['status'], 'empty')
        self.edit(self.evaluate())
        self.set_think(True)
        with self.assertRaisesRegex(changes.Refused, 'instruction-change-active'):
            changes.acknowledge_configuration(self.home, 'Mid-experiment.')
        with self.assertRaisesRegex(changes.Refused, 'invalid-acknowledgement-source'):
            changes.acknowledge_configuration(self.home, 'Agent.', source='agent')

    def test_agents_cannot_acknowledge_and_the_command_refuses_during_a_campaign(self):
        self.journaled_change()
        self.set_think(True)
        self.assertEqual(self.op('acknowledge-configuration', {'reason': 'Agent says so.'})['status'], 'rejected')
        with patch('builtins.print') as printed:
            # setUp holds a controller reservation, as a running campaign does.
            self.assertEqual(changes.main(['--home', str(self.home), 'acknowledge-configuration',
                                           '--reason', 'Owner kept thinking on.']), 1)
        self.assertEqual(json.loads(printed.call_args.args[0])['code'], 'host-busy')
        self.assertFalse((changes.root_path(self.home) / 'configuration').exists())
        with patch('builtins.print'):
            self.assertEqual(changes.main(['--home', str(self.home), 'audit']), 1)

    def test_snapshot_tampering_is_detected_by_the_audit(self):
        baseline = self.evaluate()
        edited = self.edit(baseline)
        self.resolve(edited)
        snapshot = self.home / '.local/state/argos-live/instruction-changes' / edited['change_id'] / 'after.bin'
        snapshot.write_bytes(b'tampered')
        self.assertFalse(changes.audit(self.home)['passed'])

    def test_failure_after_workspace_write_quarantines_instead_of_claiming_success(self):
        baseline = self.evaluate()
        immutable = changes.immutable
        def fail_applied(path, value):
            if path.name == 'applied.json':
                raise OSError('fixture journal publication failure')
            return immutable(path, value)
        with patch.object(changes, 'immutable', side_effect=fail_applied):
            with self.assertRaises(OSError):
                self.edit(baseline)
        self.assertIn(b'Answer first.', self.path.read_bytes())
        self.assertFalse(changes.audit(self.home)['passed'])
        with self.assertRaises(workload.Busy):
            with workload.reserve(self.home, 'proctor'):
                self.fail('Uncertain mutation reopened admission')

    def test_saved_result_without_this_controller_receipt_cannot_authorize_change(self):
        import copy
        from argoslive.results import Store
        baseline = self.evaluate()
        copied = copy.deepcopy(baseline)
        copied['id'] = 'b' * 32
        Store(self.home / '.local/share/argos-live/results').save(copied)
        self.assertEqual(self.edit(copied)['code'], 'run-is-not-from-this-host-controller')
        self.assertEqual(self.path.read_bytes(), self.original)

    def test_admission_prevents_instruction_writes_during_an_evaluation(self):
        cap = self.parent.delegate('evaluation')
        with self.assertRaises(workload.Busy):
            changes.perform(self.home, 'inspect', {}, delegation=cap)
        self.assertEqual(self.path.read_bytes(), self.original)
        self.parent.cancel_unstarted(cap)
        self.parent.resume(cap, worker_drained=True)


class ChangeRoomTests(unittest.TestCase):
    @staticmethod
    def partitioned(suite, version, practice, heldout, totals):
        correct = practice + heldout
        return {'suite': 'openclaw-' + suite, 'suite_version': f'argos-openclaw-ability/{suite}/{version}',
                'coverage': {'total': sum(totals)},
                'summary': {'correct': correct, 'total': sum(totals), 'format_errors': 0, 'partitions': {
                    'practice': {'correct': practice, 'total': totals[0]},
                    'heldout': {'correct': heldout, 'total': totals[1]}}}}

    def test_long_jobs_room_is_judged_on_all_three_runs_together(self):
        def room(*scores):
            return changes.change_room([self.partitioned('long-jobs', '1.3.0', n, 6, (16, 8)) for n in scores])
        # Two high runs say nothing final, because the third still counts.
        self.assertTrue(room(16, 16)['possible'])
        self.assertEqual(room(14, 13, 13), {'possible': True, 'scored': 'practice', 'best': 40, 'needed': 48, 'total': 48})
        self.assertFalse(room(14, 14, 13)['possible'])

    def test_a_perfect_score_that_would_qualify_still_counts_as_room(self):
        run = self.partitioned('pc-admin', '1.2.0', 13, 8, (15, 10))
        self.assertEqual(changes.change_room([run]), {
            'possible': True, 'scored': 'practice', 'best': 13, 'needed': 15, 'total': 15})
        self.assertFalse(changes.change_room([self.partitioned('pc-admin', '1.2.0', 14, 8, (15, 10))])['possible'])

    def test_the_best_baseline_sets_the_bar(self):
        low, high = (self.partitioned('documents-long', '1.0.0', n, 14, (20, 20)) for n in (14, 18))
        self.assertTrue(changes.change_room([low])['possible'])
        self.assertFalse(changes.change_room([high, low])['possible'])

    def test_fewer_format_errors_can_still_qualify_an_ordinary_suite(self):
        def run(correct, errors):
            return {'suite': 'openclaw-quick', 'suite_version': 'argos-openclaw-ability/quick/x',
                    'summary': {'correct': correct, 'total': 20, 'format_errors': errors, 'categories': {}}}
        self.assertTrue(changes.change_room([run(19, 1)])['possible'])
        self.assertFalse(changes.change_room([run(19, 0)])['possible'])
        self.assertTrue(changes.change_room([run(18, 0)])['possible'])

    def test_unknown_evidence_never_claims_there_is_no_room(self):
        good = self.partitioned('long-jobs', '1.3.0', 16, 8, (16, 8))
        no_rule = {**good, 'suite': 'openclaw-mission-ops', 'suite_version': 'argos-openclaw-ability/mission-ops/1'}
        for runs in ([], [no_rule], [{**good, 'summary': {}}], [{**good, 'coverage': {}}], [good, no_rule]):
            self.assertIsNone(changes.change_room(runs))


if __name__ == '__main__':
    unittest.main()
