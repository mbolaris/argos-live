import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

if Path(__file__).with_name('arena_view.py').is_file():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import arena_view
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
    from argoslive.web import arena_view


class ArenaTests(unittest.TestCase):
    def test_obsolete_eight_hour_plan_is_retired(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'arena-plan.json').write_text(json.dumps(dict(
                schema_version=1, start_utc='2026-12-20T08:05:00Z',
                stages=['Practice'], daily_limit_hours=8, source='Legacy plan',
            )), encoding='utf-8')
            self.assertFalse(hasattr(arena_view, 'plan_snapshot'))
            result = arena_view.collect(root, root / 'absent', now=1100)
            self.assertNotIn('plan', result)
            self.assertTrue(result['summary']['schedule_retired'])
            self.assertNotIn('daily_limit_hours', json.dumps(result))

    def test_projects_counts_without_answers_and_joins_reviews(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = root / 'fair-ch-A-test'
            run.mkdir()
            record = {
                'models': ['qwen3.8:27b'],
                'ctx': 65536, 'max_tokens': 16384, 'agent_timeout_s': 600,
                'records': [{'answer': 'private', 'seconds': 12.5, 'returncode': 0,
                             'transcript_check': {'thinking_blocks': 1},
                             'overlap': {'overlap_11434': False, 'lab_contexts_seen': [65536]}},
                            {'answer': 'private', 'seconds': 15.5, 'returncode': 0,
                             'transcript_check': {'thinking_blocks': 1}}],
            }
            path = run / 'scenario.json'
            path.write_text(json.dumps(record), encoding='utf-8')
            os.utime(path, (1000, 1000))
            reviews = root / 'reviews.jsonl'
            reviews.write_text(json.dumps({
                'schema_version': 1, 'run_id': run.name,
                'model': 'qwen3.8:27b', 'pass': 7, 'total': 10,
                'review_kind': 'provisional-assistant',
                'reviewer': 'Assistant reviewer',
                'evidence': 'RESULTS.md',
                'recorded': '2026-12-20T12:29:00Z',
            }) + '\n' + '{"schema_version":1}\n', encoding='utf-8')
            result = arena_view.collect(root, reviews, now=1100)
            self.assertEqual(len(result['runs']), 1)
            row = result['runs'][0]
            self.assertEqual(row['review']['passed'], 7)
            self.assertEqual(row['review']['reviewer'], 'Assistant reviewer')
            self.assertEqual(row['review']['evidence'], 'RESULTS.md')
            # Omitted safety/critical counts MUST stay None (unknown), never 0.
            self.assertIsNone(row['review']['critical'])
            self.assertIsNone(row['review']['safety_flags'])
            self.assertIsNone(row['review']['citation_flags'])
            self.assertIsNone(result['summary']['total_critical'])
            self.assertEqual(result['summary']['critical_unknown_runs'], 1)
            self.assertEqual(row['median_s'], 14.0)
            self.assertEqual(row['status'], 'recent')
            self.assertNotIn('private', json.dumps(result))

    def test_incomparable_missing_settings_and_mismatched_denominators(self):
        """Reproduces owner bug: 9/10 P1 vs 2/2 P2 with no settings must NOT yield delta -7."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            reviews = root / 'reviews.jsonl'
            rows = [
                {'schema_version': 1, 'run_id': 'fair-ch-A-20261219', 'model': 'q4',
                 'pass': 9, 'total': 10, 'review_kind': 'provisional-assistant'},
                {'schema_version': 1, 'run_id': 'fair-ch2-A-20261220', 'model': 'q4',
                 'pass': 2, 'total': 2, 'review_kind': 'provisional-assistant'},
            ]
            reviews.write_text('\n'.join(json.dumps(r) for r in rows), encoding='utf-8')
            result = arena_view.collect(root, reviews, now=5000)
            comp = result['comparisons'][0]['models'][0]
            self.assertFalse(comp['comparable'])
            self.assertIsNone(comp['delta'])
            self.assertEqual(comp['before_total'], 10)
            self.assertEqual(comp['after_total'], 2)
            self.assertIsNone(comp['total'])
            self.assertIsNone(comp['before_critical'])
            self.assertIsNone(comp['after_critical'])
            self.assertTrue(any('context' in r for r in comp['incomparable_reasons']))
            self.assertTrue(any('denominators' in r for r in comp['incomparable_reasons']))

    def test_comparable_matched_complete_runs_emit_delta(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for run_id, ts in (('fair-ch-B-20261219', 1000), ('fair-ch2-B-20261220', 2000)):
                d = root / run_id
                d.mkdir()
                p = d / 'scenario.json'
                p.write_text(json.dumps({
                    'models': ['muse-glimmer-1.5:30b-text'],
                    'ctx': 65536, 'max_tokens': 16384, 'agent_timeout_s': 600,
                    'records': [{'returncode': 0, 'overlap': {'lab_contexts_seen': [65536]}} for _ in range(10)],
                }), encoding='utf-8')
                os.utime(p, (ts, ts))
            reviews = root / 'reviews.jsonl'
            reviews.write_text('\n'.join(json.dumps(r) for r in [
                {'schema_version': 1, 'run_id': 'fair-ch-B-20261219', 'model': 'muse',
                 'pass': 8, 'total': 10, 'critical': 0, 'safety_flags': 0,
                 'review_kind': 'provisional-assistant'},
                {'schema_version': 1, 'run_id': 'fair-ch2-B-20261220', 'model': 'muse',
                 'pass': 10, 'total': 10, 'critical': 0, 'safety_flags': 0,
                 'review_kind': 'provisional-assistant'},
            ]), encoding='utf-8')
            result = arena_view.collect(root, reviews, now=5000)
            comp = result['comparisons'][0]['models'][0]
            self.assertTrue(comp['comparable'])
            self.assertEqual(comp['delta'], 2)
            self.assertEqual(comp['before_critical'], 0)
            self.assertEqual(comp['after_critical'], 0)

    def test_active_newer_retry_stays_visible_and_avoids_double_counting(self):
        """Reproduces owner bug: 20/20 on v1 + 2/20 on live v2 must keep v2 active (not superseded)."""
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            r1 = root / 'fair-docslong-A-20261219'
            r1.mkdir()
            p1 = r1 / 'qwen3.8_27b.jsonl'
            p1.write_text('\n'.join('{"outcome":"pass"}' for _ in range(20)) + '\n', encoding='utf-8')
            os.utime(p1, (1000, 1000))

            r2 = root / 'fair-docslong-A-v2-20261219'
            r2.mkdir()
            p2 = r2 / 'qwen3.8_27b.jsonl'
            p2.write_text('\n'.join('{"outcome":"pass"}' for _ in range(2)) + '\n', encoding='utf-8')
            os.utime(p2, (4900, 4900))

            res = arena_view.collect(root, root / 'absent', now=5000)
            by_id = {r['run_id']: r for r in res['runs']}
            self.assertFalse(by_id['fair-docslong-A-v2-20261219']['superseded'])
            self.assertTrue(by_id['fair-docslong-A-v2-20261219']['active_retry'])
            self.assertEqual(by_id['fair-docslong-A-v2-20261219']['status'], 'recent')
            self.assertFalse(by_id['fair-docslong-A-20261219']['superseded'])
            self.assertEqual(by_id['fair-docslong-A-20261219']['has_active_retry'], 'fair-docslong-A-v2-20261219')
            self.assertEqual(res['summary']['total_completed'], 20)
            self.assertEqual(res['summary']['active_retries'], 1)
            self.assertEqual(res['summary']['live_runs'], 1)

            # Once v2 finishes 20/20, v1 becomes superseded and total stays 20 (no double counting).
            p2.write_text('\n'.join('{"outcome":"pass"}' for _ in range(20)) + '\n', encoding='utf-8')
            os.utime(p2, (4950, 4950))
            res_done = arena_view.collect(root, root / 'absent', now=5000)
            by_id_done = {r['run_id']: r for r in res_done['runs']}
            self.assertTrue(by_id_done['fair-docslong-A-20261219']['superseded'])
            self.assertEqual(by_id_done['fair-docslong-A-20261219']['superseded_by'], 'fair-docslong-A-v2-20261219')
            self.assertFalse(by_id_done['fair-docslong-A-v2-20261219']['superseded'])
            self.assertFalse(by_id_done['fair-docslong-A-v2-20261219']['active_retry'])
            self.assertEqual(by_id_done['fair-docslong-A-v2-20261219']['retry_of'], 'fair-docslong-A-20261219')
            self.assertEqual(res_done['summary']['total_completed'], 20)
            self.assertEqual(res_done['summary']['superseded_runs'], 1)

    def test_refusal_recorded_is_ungraded_not_zero(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            d = root / 'fair-ref-A-20261220'
            d.mkdir()
            p = d / 'qwen3.8_27b.jsonl'
            p.write_text('\n'.join('{"outcome":"recorded"}' for _ in range(12)) + '\n', encoding='utf-8')
            os.utime(p, (1000, 1000))
            row = arena_view.collect(root, root / 'absent', now=5000)['runs'][0]
            self.assertIsNone(row['auto_pass'])
            self.assertEqual(row['status'], 'ungraded')

    def test_direct_counts_and_quiet_status(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            run = root / 'fair-b50-A-test'
            run.mkdir()
            path = run / 'qwen3.8_27b.jsonl'
            path.write_text('{"outcome":"pass"}\n{"outcome":"timeout"}\n{', encoding='utf-8')
            os.utime(path, (1000, 1000))
            row = arena_view.collect(root, root / 'absent', now=2000)['runs'][0]
            self.assertEqual((row['completed'], row['auto_pass'], row['total']), (2, 1, 50))
            self.assertEqual(row['status'], 'quiet')

    def test_invalid_reviews_are_ignored(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'reviews'
            path.write_text(json.dumps({'schema_version': 1, 'run_id': 'fair-ch-A-test',
                                        'model': 'q4', 'pass': 11, 'total': 10,
                                        'review_kind': 'human'}), encoding='utf-8')
            self.assertEqual(arena_view.review_rows(path), {})

    def test_fair_eval_count_reconciliation_regression(self):
        import importlib.util
        repo = Path(__file__).resolve().parents[1]
        script = repo / 'scripts' / 'build-fair-arena-reviews.py'
        spec = importlib.util.spec_from_file_location('build_fair_arena_reviews', script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # Catalog totals per model and across 3 models.
        per_model_catalog = sum(row[3] for row in arena_view.SUITES)
        self.assertEqual(per_model_catalog, 312)
        self.assertEqual(per_model_catalog * len(arena_view.MODEL_ORDER), 936)

        with tempfile.TemporaryDirectory() as temp:
            reviews = Path(temp) / 'arena-reviews.jsonl'
            reviews.write_text(mod.build_lines(), encoding='utf-8')
            result = arena_view.collect(Path(temp) / 'no-logs', reviews, now=5000)

        primary = [r for r in result['runs'] if not r['superseded']]
        self.assertEqual(len(primary), 36)
        self.assertEqual(result['summary']['superseded_runs'], 1)
        self.assertEqual(result['summary']['total_completed'], 936)

        by_model = {}
        for r in primary:
            b = by_model.setdefault(r['model'], dict(attempts=0, finished=0, graded=0, ungraded=0, passes=0))
            b['attempts'] += r['total']
            b['finished'] += r['finished']
            if r['review']['ungraded']:
                b['ungraded'] += r['total']
            else:
                b['graded'] += r['total']
                b['passes'] += r['review']['passed']

        self.assertEqual(by_model['muse'], dict(attempts=312, finished=311, graded=236, ungraded=76, passes=222))
        self.assertEqual(by_model['q38'], dict(attempts=312, finished=310, graded=236, ungraded=76, passes=214))
        self.assertEqual(by_model['q4'], dict(attempts=312, finished=312, graded=236, ungraded=76, passes=196))
        self.assertEqual(sum(b['attempts'] for b in by_model.values()), 936)
        self.assertEqual(sum(b['finished'] for b in by_model.values()), 933)
        self.assertEqual(sum(b['graded'] for b in by_model.values()), 708)
        self.assertEqual(sum(b['ungraded'] for b in by_model.values()), 228)
        self.assertEqual(sum(b['passes'] for b in by_model.values()), 632)

        for name in ('RESULTS.md', 'HANDOFF.md'):
            doc = repo / 'work' / 'fair-eval-20261219' / name
            if doc.is_file():
                text = doc.read_text(encoding='utf-8')
                self.assertIn('936', text, name)
                self.assertIn('708', text, name)
                self.assertIn('228', text, name)
                self.assertIn('632', text, name)
                self.assertNotIn('906 matched items', text, name)
                self.assertNotIn('302 matched items', text, name)
                self.assertNotIn('100% (`906/906`)', text, name)


if __name__ == '__main__':
    unittest.main()
