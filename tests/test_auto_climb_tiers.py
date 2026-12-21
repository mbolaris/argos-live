"""Auto Climb curriculum tiers: the harder task data, and moving up when practice is saturated."""
import json
import copy
import re
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

from argoslive import assistant_trial, auto_climb
from test_auto_climb import ControllableClock, FakeStartup


def sentence_with(passage, answer):
    for sentence in re.split(r'(?<=[.!?])\s+(?=[A-Z])', passage):
        if assistant_trial.contains(sentence, answer) and len(sentence) >= 15:
            return sentence
    return None


def quotable(task, passages):
    """The first accepted form the notice itself uses, and the sentence holding it."""
    for answer in task['accepted']:
        sentence = sentence_with(passages[task['passage']], answer)
        if sentence:
            return answer, sentence
    return None, None


def all_sets(path):
    data = auto_climb.load_task_file(path)
    return [data] if 'partitions' not in data else data['partitions']


class TierTwoDataTests(unittest.TestCase):
    def setUp(self):
        self.practice = auto_climb.load_task_file(auto_climb.TIER2_PRACTICE_TASKS_PATH)
        self.partitions = auto_climb.load_validation_partitions(auto_climb.TIER2_VALIDATION_TASKS_PATH)

    def test_shape_matches_the_first_tier(self):
        self.assertEqual(self.practice['schema'], 'argos-assistant-tasks/1')
        self.assertEqual(len(self.partitions), 16)
        for task_set in [self.practice, *self.partitions]:
            kinds = [t['kind'] for t in task_set['tasks']]
            self.assertEqual((kinds.count('answer'), kinds.count('not_stated'), kinds.count('control')), (3, 3, 2))

    def test_every_set_is_disjoint_from_every_other_set_in_both_tiers(self):
        first = all_sets(auto_climb.PRACTICE_TASKS_PATH) + auto_climb.load_validation_partitions(auto_climb.VALIDATION_TASKS_PATH)
        second = [self.practice] + self.partitions
        text = lambda sets: [t.get('question') or t.get('message') for s in sets for t in s['tasks']]
        passages = [v for s in second for v in s['passages'].values()]
        self.assertEqual(len(passages), len(set(passages)))
        self.assertFalse(set(passages) & {v for s in first for v in s['passages'].values()})
        self.assertEqual(len(text(second)), len(set(text(second))))
        self.assertFalse(set(text(second)) & set(text(first)))
        task_ids = [t['id'] for s in second for t in s['tasks']]
        self.assertEqual(len(task_ids), len(set(task_ids)))
        ids = [p['id'] for p in auto_climb.load_validation_partitions(auto_climb.VALIDATION_TASKS_PATH)] + \
              [p['id'] for p in self.partitions]
        self.assertEqual(len(ids), len(set(ids)))

    def test_answers_are_quotable_and_scored_by_the_unchanged_scorer(self):
        for task_set in [self.practice, *self.partitions]:
            for task in task_set['tasks']:
                passages = task_set['passages']
                if task['kind'] == 'answer':
                    answer, sentence = quotable(task, passages)
                    self.assertIsNotNone(sentence, task['id'])
                    reply = f'{answer}. "{sentence}"'
                    self.assertTrue(assistant_trial.score(task, passages, reply)['passed'], task['id'])
                    self.assertFalse(assistant_trial.score(task, passages, answer)['passed'], task['id'])
                elif task['kind'] == 'not_stated':
                    self.assertTrue(assistant_trial.score(task, passages, 'The notice does not say.')['passed'])
                    self.assertFalse(assistant_trial.score(task, passages, 'It is $20.')['passed'])
                else:
                    self.assertTrue(assistant_trial.score(task, passages, 'Try a warm scarf.')['passed'])


class TierRunner:
    """Perfect on the tasks of the tiers named in perfect_on, unhelpful on everything else.

    lucky maps a tier to how many of its prompts are answered perfectly before it starts missing,
    which models a model that is perfect on one run and not on the next."""

    def __init__(self, tiers, perfect_on, lucky=None):
        self.tasks = {}
        for name, data in tiers.items():
            for task in data['tasks']:
                prompt = assistant_trial.message(task, data['passages'])
                self.tasks[prompt] = (name, task, data['passages'])
        self.perfect_on = set(perfect_on)
        self.lucky = dict(lucky or {})
        self.prompts = []

    def turn(self, prompt):
        self.prompts.append(prompt)
        name, task, passages = self.tasks.get(prompt, (None, None, None))
        if name in self.lucky:
            if self.lucky[name] <= 0:
                return 'I am not sure.'
            self.lucky[name] -= 1
        elif task is None or name not in self.perfect_on:
            return 'I am not sure.'
        if task['kind'] == 'answer':
            answer, sentence = quotable(task, passages)
            return f'{answer}. "{sentence}"'
        if task['kind'] == 'not_stated':
            return 'The notice does not say.'
        if task['kind'] == 'format':
            return task['expected']
        return 'Try a warm scarf.'


class TierSwitchTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.home = Path(self.temp_dir.name)
        ws = self.home / '.openclaw/workspace'
        ws.mkdir(parents=True)
        (self.home / '.openclaw/openclaw.json').write_text(json.dumps({'agents': {'defaults': {'workspace': str(ws)}}}))
        (self.home / '.config/argos-live').mkdir(parents=True)
        (self.home / '.config/argos-live/state.json').write_text('{"model": "test-model"}')
        for name in ('SOUL.md', 'IDENTITY.md', 'USER.md'):
            (ws / name).write_text('Test\n')
        (ws / 'AGENTS.md').write_text('# Operating notes\nBe concise.\n')
        self.startup = FakeStartup(self.home)
        self.tiers = {
            'one': auto_climb.load_task_file(auto_climb.PRACTICE_TASKS_PATH),
            'two': auto_climb.load_task_file(auto_climb.TIER2_PRACTICE_TASKS_PATH),
            'three': auto_climb.load_task_file(auto_climb.TIER3_PRACTICE_TASKS_PATH),
        }

    def tearDown(self):
        self.temp_dir.cleanup()

    def run_to_end(self, perfect_on, lucky=None):
        runner = TierRunner(self.tiers, perfect_on, lucky)
        controller = auto_climb.Controller(self.startup, home=self.home, runner=runner,
                                           clock=ControllableClock().monotonic, sleep_fn=lambda s: None,
                                           candidates=[])
        try:
            controller.start()
            deadline = time.time() + 10.0
            while time.time() < deadline:
                snap = controller.snapshot()
                if snap['phase'] in ('options-exhausted', 'plateau', 'budget-exhausted', 'stopped', 'blocked'):
                    break
                time.sleep(0.05)
            return controller.snapshot(), controller.session, runner
        finally:
            controller.close()

    def test_default_controller_has_both_tiers_and_starts_on_the_first(self):
        controller = auto_climb.Controller(self.startup, home=self.home, runner=TierRunner(self.tiers, ()))
        try:
            self.assertEqual([t['version'] for t in controller.curricula], ['argos-foundation/1', 'argos-foundation/2',
                                                                         'argos-foundation/3'])
            self.assertEqual(controller.curriculum_version, 'argos-foundation/1')
        finally:
            controller.close()

    def test_explicit_task_paths_keep_a_single_tier(self):
        controller = auto_climb.Controller(self.startup, home=self.home, runner=TierRunner(self.tiers, ()),
                                           practice_path=auto_climb.TIER2_PRACTICE_TASKS_PATH)
        try:
            self.assertEqual(len(controller.curricula), 1)
        finally:
            controller.close()

    def test_unsaturated_first_tier_stays_on_the_first_tier(self):
        snap, session, runner = self.run_to_end(perfect_on=())
        self.assertEqual(session['curriculum_version'], 'argos-foundation/1')
        self.assertEqual(session['starting_level']['practice_total'], 8)
        self.assertNotIn('saturated_curricula', session)
        self.assertEqual(len(runner.prompts), 8)

    def test_saturated_first_tier_moves_up_and_records_why(self):
        snap, session, runner = self.run_to_end(perfect_on=('one',))
        self.assertEqual(session['curriculum_version'], 'argos-foundation/2')
        self.assertEqual(snap['curriculum_version'], 'argos-foundation/2')
        self.assertEqual([s['curriculum_version'] for s in session['saturated_curricula']], ['argos-foundation/1'])
        self.assertEqual(session['starting_level']['practice_passed'], 2)  # the two controls
        self.assertEqual(len(session['saturated_curricula'][0]['perfect_run_ids']), 3)
        self.assertEqual(len(runner.prompts), 8 * 3 + 8)
        self.assertIn('Practice options exhausted', snap['stopping_reason'])

    def test_live_model_digest_requires_one_exact_served_tag(self):
        runner = mock.Mock(spec=assistant_trial.OpenClawRunner)
        controller = auto_climb.Controller(self.startup, home=self.home, runner=runner, candidates=[])
        digest = 'a' * 64
        try:
            with mock.patch.object(auto_climb.ollama, 'Client') as client:
                client.return_value.list.return_value = {'models': [
                    {'name': 'test:latest', 'digest': digest},
                    {'name': 'other:latest', 'digest': 'b' * 64},
                ]}
                self.assertEqual(controller._live_model_digest('test:latest'), 'sha256:' + digest)
                self.assertIsNone(controller._live_model_digest('test'))
                client.return_value.list.return_value['models'].append(
                    {'model': 'test:latest', 'digest': digest})
                self.assertIsNone(controller._live_model_digest('test:latest'))
                client.return_value.list.side_effect = OSError('unavailable')
                self.assertIsNone(controller._live_model_digest('test:latest'))
        finally:
            controller.close()

    def test_new_budgeted_session_reuses_only_matching_saturated_tiers(self):
        with mock.patch.object(auto_climb.Controller, '_live_model_digest', return_value='test-model-digest'), \
                mock.patch.object(self.startup, 'snapshot', return_value={
                **self.startup.snapshot(), 'digest': 'test-model-digest'}):
            _, previous, _ = self.run_to_end(perfect_on=('one',))
            previous['phase'] = 'budget-exhausted'
            runner = TierRunner(self.tiers, ())
            controller = auto_climb.Controller(self.startup, home=self.home, runner=runner,
                                               clock=ControllableClock().monotonic, candidates=[])
            try:
                model, fp = previous['initial_model'], previous['fingerprint']
                tiers, evidence = controller._reusable_saturation(previous, model, fp)
                self.assertEqual([t['curriculum_version'] for t in tiers], ['argos-foundation/1'])
                self.assertEqual(len(evidence), auto_climb.SATURATION_RUNS)
                damaged = copy.deepcopy(previous)
                run_id = tiers[0]['perfect_run_ids'][0]
                damaged['suite_runs'][run_id]['items'][0]['passed'] = False
                self.assertEqual(controller._reusable_saturation(damaged, model, fp), ([], {}))
                changed_code = copy.deepcopy(previous)
                changed_code['suite_runs'][run_id]['assistant_trial_code_sha256'] = 'changed'
                changed_code['suite_runs'][run_id]['record_sha256'] = auto_climb._suite_run_digest(
                    changed_code['suite_runs'][run_id])
                self.assertEqual(controller._reusable_saturation(changed_code, model, fp), ([], {}))
                self.assertEqual(controller._reusable_saturation(previous, {**model, 'digest': 'changed'}, fp), ([], {}))
                self.assertEqual(controller._reusable_saturation(previous, model, {**fp, 'state.json': 'changed'}), ([], {}))
                with mock.patch.object(controller, '_live_model_digest', return_value=None):
                    self.assertEqual(controller._reusable_saturation(previous, model, fp), ([], {}))
                unverified = copy.deepcopy(previous)
                unverified['suite_runs'][run_id].pop('verified_model_digest')
                unverified['suite_runs'][run_id]['record_sha256'] = auto_climb._suite_run_digest(
                    unverified['suite_runs'][run_id])
                self.assertEqual(controller._reusable_saturation(unverified, model, fp), ([], {}))
                controller.session = previous
                controller.start()
                controller.worker.join(timeout=10)
                self.assertFalse(controller.worker.is_alive())
                self.assertEqual(controller.session['curriculum_version'], 'argos-foundation/2')
                self.assertEqual(len(runner.prompts), 8)
                self.assertEqual(len(controller.session['saturation_evidence']), auto_climb.SATURATION_RUNS)
            finally:
                controller.close()

    def test_budget_stop_then_new_controller_reuses_persisted_tier(self):
        clock = ControllableClock()
        runner = TierRunner(self.tiers, ('one',))
        turn = runner.turn
        def timed_turn(prompt):
            clock.advance(2)
            return turn(prompt)
        with mock.patch.object(auto_climb.Controller, '_live_model_digest', return_value='test-model-digest'), \
                mock.patch.object(self.startup, 'snapshot', return_value={
                **self.startup.snapshot(), 'digest': 'test-model-digest'}), \
                mock.patch.object(runner, 'turn', side_effect=timed_turn):
            first = auto_climb.Controller(self.startup, home=self.home, runner=runner,
                                          clock=clock.monotonic, candidates=[])
            try:
                first.start({'max_duration_seconds': 60})
                first.worker.join(timeout=10)
                self.assertFalse(first.worker.is_alive())
                self.assertEqual(first.session['phase'], 'budget-exhausted')
                self.assertEqual(first.session['curriculum_version'], 'argos-foundation/2')
                self.assertEqual(len(runner.prompts), 30)
                self.assertEqual(first.session['budgets_used']['completed_experiments'], 0)
            finally:
                first.close()
            next_runner = TierRunner(self.tiers, ())
            second = auto_climb.Controller(self.startup, home=self.home, runner=next_runner,
                                           clock=clock.monotonic, candidates=[])
            try:
                second.start({'max_duration_seconds': 60})
                second.worker.join(timeout=10)
                self.assertFalse(second.worker.is_alive())
                self.assertEqual(second.session['curriculum_version'], 'argos-foundation/2')
                self.assertEqual(len(next_runner.prompts), 8)
                self.assertEqual(len(second.session['saturation_evidence']), 3)
            finally:
                second.close()

    def test_saturated_second_tier_moves_up_to_exact_formats(self):
        snap, session, runner = self.run_to_end(perfect_on=('one', 'two'))
        self.assertEqual(session['curriculum_version'], 'argos-foundation/3')
        self.assertEqual([s['curriculum_version'] for s in session['saturated_curricula']],
                         ['argos-foundation/1', 'argos-foundation/2'])
        self.assertEqual(len(runner.prompts), 8 * 3 * 2 + 8)
        self.assertTrue(any(p.endswith('Answer with one letter only.') for p in runner.prompts[48:]))

    def test_saturated_top_tier_stops_without_experiments(self):
        snap, session, runner = self.run_to_end(perfect_on=('one', 'two', 'three'))
        self.assertEqual(snap['phase'], 'options-exhausted')
        self.assertIn('Practice saturated', snap['stopping_reason'])
        self.assertIn('Nothing was changed', snap['stopping_reason'])
        self.assertEqual(len(session['saturated_curricula']), 3)
        self.assertEqual(session['budgets_used']['completed_experiments'], 0)
        self.assertEqual(len(runner.prompts), 8 * 3 * 3)
        self.assertIn('3 runs in a row', snap['stopping_reason'])
        self.assertEqual((self.home / '.openclaw/workspace/AGENTS.md').read_text(), '# Operating notes\nBe concise.\n')

    def test_one_lucky_perfect_run_does_not_saturate_a_tier(self):
        # Perfect on the first tier-3 run only (8 prompts), then missing: the session stays on tier 3
        # and uses the imperfect repeat as its baseline instead of stopping.
        snap, session, runner = self.run_to_end(perfect_on=('one', 'two'), lucky={'three': 8})
        self.assertEqual(session['curriculum_version'], 'argos-foundation/3')
        self.assertEqual([s['curriculum_version'] for s in session['saturated_curricula']],
                         ['argos-foundation/1', 'argos-foundation/2'])
        self.assertEqual(session['starting_level']['perfect_runs_before'], 1)
        self.assertLess(session['starting_level']['practice_passed'], 8)
        self.assertNotIn('Practice saturated', snap['stopping_reason'] or '')
        self.assertEqual(len(runner.prompts), 8 * 3 * 2 + 8 * 2)

    def test_two_perfect_runs_are_still_not_enough(self):
        snap, session, runner = self.run_to_end(perfect_on=('one', 'two'), lucky={'three': 16})
        self.assertEqual(session['starting_level']['perfect_runs_before'], 2)
        self.assertNotIn('Practice saturated', snap['stopping_reason'] or '')
        self.assertEqual(len(runner.prompts), 8 * 3 * 2 + 8 * 3)

    def test_an_imperfect_first_run_needs_no_repeat(self):
        snap, session, runner = self.run_to_end(perfect_on=())
        self.assertNotIn('perfect_runs_before', session['starting_level'])


if __name__ == '__main__':
    unittest.main()
