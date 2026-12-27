from pathlib import Path
import copy
import re
import sys
import tempfile
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import bench_openclaw, workload
from argoslive.shakedown import lap
from argoslive.shakedown.controller import LapController


class LapTests(unittest.TestCase):
    def test_slices_are_fixed_nested_and_plan_starts_with_speed(self):
        for suite in lap.DEFAULT_FORMS:
            quick = lap.slice_item_ids(suite, 'quick')
            standard = lap.slice_item_ids(suite, 'standard')
            full = lap.slice_item_ids(suite, 'full')
            self.assertTrue(set(quick) <= set(standard), suite)
            self.assertTrue(set(standard) <= set(full), suite)
        plan = lap.build('quick', ('quick', 'tool-schema'))
        self.assertEqual(plan['steps'][0], {'kind': 'speed', 'suite_version': 'speed/1'})
        self.assertEqual([step['suite'] for step in plan['steps'][1:]], ['quick', 'tool-schema'])
        self.assertTrue(lap.validate(plan))

    def test_plan_rejects_changed_slice_ids_and_unknown_or_duplicate_forms(self):
        plan = lap.build('quick', ('quick',))
        tampered = copy.deepcopy(plan)
        tampered['steps'][1]['item_ids'][0] = 'invented-item'
        with self.assertRaisesRegex(ValueError, 'fixed form slice'):
            lap.validate(tampered)
        with self.assertRaisesRegex(ValueError, 'supported'):
            lap.build('quick', ('owner-recovery-decision',))
        with self.assertRaisesRegex(ValueError, 'unique'):
            lap.build('quick', ('quick', 'quick'))

    def test_long_tests_run_whole_or_not_at_all(self):
        for suite in lap.WHOLE_FORMS:
            plan = lap.build('full', (suite,))
            self.assertTrue(lap.validate(plan))
            items = bench_openclaw.suite_content(suite)[1]
            self.assertEqual(plan['steps'][1]['item_ids'], [item['id'] for item in items])
            for size in ('quick', 'standard'):
                with self.assertRaisesRegex(ValueError, 'only runs whole'):
                    lap.build(size, (suite,))
        self.assertFalse(set(lap.WHOLE_FORMS) & set(lap.DEFAULT_FORMS))

    def test_a_running_lap_names_its_tests_before_it_reaches_them(self):
        release = threading.Event()

        class Jobs:
            def __init__(self, home):
                pass

            def start(self, suite, **options):
                release.wait(10)
                raise workload.Busy()

        with tempfile.TemporaryDirectory() as home:
            controller = LapController(home, jobs_factory=Jobs)
            record = controller.start('full', ['long-jobs'])
            self.assertEqual((record['state'], record['suites']), ('running', ['long-jobs']))
            release.set()
            controller.worker.join(10)
            self.assertEqual((controller.snapshot()['state'], controller.snapshot()['error_category']), ('failed', 'Busy'))

    def test_the_page_lists_the_long_tests_as_they_are(self):
        script = (Path(lap.__file__).parents[1] / 'web/static/workspace.js').read_text(encoding='utf-8')
        listed = re.findall(r"\{ id: '([a-z-]+)', title: '[^']+', questions: (\d+),", script)
        self.assertEqual(sorted(listed), sorted(
            (suite, str(len(lap.slice_item_ids(suite, 'full')))) for suite in lap.WHOLE_FORMS))

    def test_estimate_is_unknown_without_both_prior_measurements(self):
        plan = lap.build('quick', ('quick',))
        self.assertEqual(lap.estimate(plan, {})['label'], 'unknown until the first lap')
        self.assertEqual(lap.estimate(plan, {'latest_speed': {'elapsed_seconds': 300}})['known'], False)

    def test_estimate_uses_speed_elapsed_and_last_run_median(self):
        plan = lap.build('quick', ('quick', 'tool-schema'))
        loadout = {'latest_speed': {'elapsed_seconds': 180},
                   'last_run': {'items': [{'latency_seconds': 2}, {'latency_seconds': 4},
                                          {'latency_seconds': 6}]}}
        result = lap.estimate(plan, loadout)
        expected = 180 + (10 + 10) * 4
        self.assertEqual(result['expected_seconds'], expected)
        self.assertIn('about', result['label'])
        self.assertLess(result['minimum_seconds'], result['expected_seconds'])
        self.assertGreater(result['maximum_seconds'], result['expected_seconds'])

    def test_execution_runs_speed_then_each_form_one_at_a_time(self):
        class JobsFixture:
            def __init__(self):
                self.calls = []
                self.active = False

            def start(self, suite, **options):
                if self.active:
                    raise AssertionError('overlapping evaluation jobs')
                self.active = True
                self.calls.append((suite, options))
                return {'status': 'running', 'job_id': str(len(self.calls))}

            def wait(self, job_id, **_options):
                self.active = False
                return {'status': 'completed', 'job_id': job_id,
                        'result': {'id': 'f' * 32, 'state': 'completed'}}

            def cancel_owner(self, _job_id):
                raise AssertionError('unexpected cancellation')

        jobs = JobsFixture()
        plan = lap.build('quick', ('quick', 'tool-schema'))
        result = lap.execute(plan, jobs, poll_seconds=.1)
        self.assertTrue(result['complete'])
        self.assertEqual([call[0] for call in jobs.calls], ['speed', 'quick', 'tool-schema'])
        self.assertEqual(jobs.calls[0][1]['lap_id'], result['lap_id'])
        self.assertEqual(jobs.calls[1][1]['slice_name'], 'quick')
        self.assertEqual(jobs.calls[2][1]['slice_version'], lap.SLICE_VERSION)


if __name__ == '__main__':
    unittest.main()
