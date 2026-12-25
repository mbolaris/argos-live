"""The one attention light: it must come on for real failures and go out again."""
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
from argoslive import workload
from argoslive.web import health

NOW = datetime(2026, 12, 25, 14, tzinfo=timezone.utc)


def ago(**delta):
    return (NOW - timedelta(**delta)).isoformat()


def run(status, title='Broad 50', **delta):
    return dict(title=title, status=status, updated=ago(**delta), completed=11, total=50)


def experiment(state='complete', verdict='rejected', restored=None, **extra):
    return dict(title='Check options', state=state, verdict=verdict, restore_verified=restored,
                last_event_at=ago(hours=2)) | extra


def check(**kwargs):
    return health.check(now=NOW, **kwargs)


class HealthTests(unittest.TestCase):
    def kinds(self, **kwargs):
        return [item['kind'] for item in check(**kwargs)['items']]

    def test_quiet_when_nothing_failed(self):
        result = check(startup={'phase': 'ready'}, campaign={'phase': 'idle'}, rows=[run('complete', hours=1)],
                       evolution={'experiments': [experiment(), experiment(verdict='inconclusive')], 'corrupt_lines': 0})
        self.assertEqual((result['state'], result['count']), ('ok', 0))

    def test_an_owner_stopped_assistant_is_not_a_failure(self):
        self.assertEqual(check(startup={'phase': 'stopped'})['state'], 'ok')
        self.assertEqual(self.kinds(startup={'phase': 'failed'}), ['assistant'])

    def test_a_stopped_run_shows_until_the_same_kind_finishes_or_a_week_passes(self):
        self.assertEqual(self.kinds(rows=[run('stale', hours=3)]), ['run'])
        self.assertEqual(self.kinds(rows=[run('incomplete', hours=3)]), ['run'])
        self.assertEqual(self.kinds(rows=[run('complete', hours=1), run('stale', hours=3)]), [])
        self.assertEqual(self.kinds(rows=[run('complete', hours=9), run('stale', hours=3)]), ['run'])
        self.assertEqual(self.kinds(rows=[run('complete', title='Field math', hours=1), run('stale', hours=3)]), ['run'])
        self.assertEqual(self.kinds(rows=[run('stale', days=8)]), [])
        self.assertEqual(self.kinds(rows=[run('complete', title='Model comparison', hours=1),
                                          run('stale', title='Model comparison · challenge', hours=3)]), [])

    def test_unrestored_settings_stay_until_a_newer_clean_experiment(self):
        bad = experiment(state='interrupted', verdict='restore_failed', restored=False, last_event_at=ago(days=30))
        shown = check(evolution={'experiments': [bad]})
        self.assertIn('settings back', shown['items'][0]['title'])
        self.assertEqual(self.kinds(evolution={'experiments': [bad, experiment()]}), [])
        self.assertEqual(self.kinds(evolution={'experiments': [bad, experiment(restored=False)]}),
                         ['experiment', 'experiment'])

    def test_interrupted_experiment_shows_and_rehearsals_never_do(self):
        cut = experiment(state='interrupted', verdict='interrupted')
        self.assertEqual(self.kinds(evolution={'experiments': [cut]}), ['experiment'])
        self.assertEqual(self.kinds(evolution={'experiments': [cut | {'synthetic_rehearsal': True}]}), [])

    def test_campaign_states(self):
        self.assertEqual(self.kinds(campaign={'recovery_required': True}), ['campaign'])
        self.assertEqual(self.kinds(campaign={'can_recover': True}), ['campaign'])
        self.assertEqual(self.kinds(campaign={'cross_boot_recovery_pending': True}), ['campaign'])
        self.assertEqual(check(campaign={'phase': 'failed'})['items'][0]['title'], 'The last test round failed')
        # A test that is simply running also holds the reservation.
        self.assertEqual(self.kinds(campaign={'recovery_required': True}, rows=[run('running', minutes=1)]), [])
        self.assertEqual(self.kinds(campaign={'recovery_required': True, 'active': True}), [])
        # One started outside this app has no row here, only a live process.
        self.assertEqual(self.kinds(campaign={'recovery_required': True, 'workload_running': True}), [])
        self.assertEqual(self.kinds(campaign={'recovery_required': True, 'workload_running': False}), ['campaign'])

    def test_a_reservation_counts_as_running_only_while_its_process_lives(self):
        mine = {'state': 'active', 'pid': os.getpid(), 'worker_identity': workload.worker_identity(os.getpid())}
        self.assertTrue(workload.running(mine))
        for change in ({'state': 'quarantined'}, {'state': 'released'}, {'worker_identity': {'boot_id': 'earlier'}},
                       {'worker_identity': None}, {'pid': 2 ** 30}, {'pid': None}):
            self.assertFalse(workload.running(mine | change), change)
        self.assertFalse(workload.running({}))

    def test_a_check_that_could_not_run_is_never_reported_as_fine(self):
        self.assertEqual(check(gaps=['Evolution summary unavailable.'])['state'], 'unknown')
        self.assertEqual(check(gaps=['x'], startup={'phase': 'failed'})['state'], 'attention')

    def test_damaged_records_do_not_break_the_check(self):
        rows = [run('stale', hours=1) | {'updated': None}, run('stale', hours=1) | {'updated': 'yesterday'}, {}]
        self.assertEqual(check(rows=rows, evolution={'experiments': [{}], 'corrupt_lines': 2})['count'], 1)


if __name__ == '__main__':
    unittest.main()
