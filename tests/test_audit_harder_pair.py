"""Exercise the paired report against synthetic offline controller records."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_harder_practice_auto_climb as harness
import audit_harder_pair as pair


class PairAuditTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            home = harness._make_home(Path(tmp))
            runner = harness.MockHarderRunner(pair.hp.load_fixture(), harness.verify_all_extension_tasks())
            ctrl = pair.auto_climb.Controller(harness.FakeStartup(home), home=home,
                                              runner=runner, sleep_fn=lambda _: None)
            try:
                ctrl.start_harder_practice()
                harness._wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
                ctrl.try_now(ctrl.snapshot()["countdown"]["action_id"])
                harness._wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
                cls.session = deepcopy(ctrl.session)
            finally:
                ctrl.close()
        # Simulate the digest stamped by the verified model runner.
        digest = "sha256:" + "a" * 64
        cls.session["active_model"]["digest"] = digest
        for run in cls.session["suite_runs"].values():
            run["model_identity"]["session_active_model"]["digest"] = digest
            run["verified_model_digest"] = digest
            run["record_sha256"] = pair.auto_climb._suite_run_digest(run)

    def test_compare_fresh_baselines(self):
        repeat = deepcopy(self.session)
        repeat["session_id"] = "new"
        hp = repeat["harder_practice"]
        run = repeat["suite_runs"].pop(hp["baseline_run_id"])
        hp.update(baseline_run_id="fresh", retest_run_id=None, comparison=None, choice=None)
        repeat["suite_runs"] = {"fresh": run}
        run.update(run_id="fresh", campaign_session_id="new")
        for item in run["items"]:
            item["assistant_session_id"] += "-fresh"
        run["record_sha256"] = pair.auto_climb._suite_run_digest(run)
        result = pair.audit(self.session, repeat)
        self.assertEqual(result["unchanged_count"], 30)
        self.assertEqual(result["strategy"], "unchanged-baseline")
        self.assertEqual(result["baseline"]["fields"], result["repeat"]["fields"])
        with self.assertRaises(ValueError):
            pair.audit(self.session, self.session)
        run["strategy_prefix_sha256"] = "d" * 64
        run["record_sha256"] = pair.auto_climb._suite_run_digest(run)
        with self.assertRaises(ValueError):
            pair.audit(self.session, repeat)

    def saved(self, *, old_code=True, usage=False, recovery=False, project=None):
        """Return a rechecked session as another code version could have saved it."""
        session = deepcopy(self.session)
        data = session["harder_practice"]
        runs = [session["suite_runs"][data[role + "_run_id"]] for role in ("baseline", "retest")]
        for run in runs:
            if old_code:
                run["harder_practice_code_sha256"] = "b" * 64
            for item in run["items"]:
                if usage and item["parse_status"] != "empty_response":
                    item["generation_usage"] = {"last_output_tokens": 40, "total_output_tokens": 90,
                                                "assistant_turns": 2}
                    if recovery:
                        item["recovery"] = {"retries": 1, "reason": "reasoning_only", "recovery_ms": None}
            run["record_sha256"] = pair.auto_climb._suite_run_digest(run)
        tasks = {task["id"]: task for task in pair.hp.load_fixture()["tasks"]}
        comparison = pair.hp.compare_harder_runs(runs[0]["items"], runs[1]["items"], tasks)
        data["comparison"] = project(comparison) if project else comparison
        return session

    def refuse(self, session):
        with self.assertRaisesRegex(ValueError, "Saved comparison mismatch"):
            pair.audit(session)

    def test_each_saved_schema_is_accepted_and_named(self):
        cases = (
            ("current", dict(old_code=False, usage=True, recovery=True)),
            ("current", dict(usage=True)),
            ("before-turn-diagnostics", dict(project=pair.without_turn_diagnostics)),
            ("before-turn-diagnostics", dict(usage=True, project=pair.without_turn_diagnostics)),
            ("before-token-diagnostics", dict(project=pair.legacy_comparison)),
        )
        for schema, options in cases:
            with self.subTest(schema=schema, **{k: str(v) for k, v in options.items()}):
                report = pair.audit(self.saved(**options))
                self.assertEqual(report.pop("saved_comparison_schema"), schema)
                full = pair.audit(self.saved(**{**options, "project": None}))
                self.assertEqual(full.pop("saved_comparison_schema"), "current")
                self.assertEqual(report, full)

    def test_older_schema_needs_older_code_and_no_newer_evidence(self):
        for project in (pair.without_turn_diagnostics, pair.legacy_comparison):
            with self.subTest(project=project.__name__):
                self.refuse(self.saved(old_code=False, project=project))
                self.refuse(self.saved(usage=True, recovery=True, project=project))
        self.refuse(self.saved(usage=True, project=pair.legacy_comparison))

    def test_running_code_is_recognised_with_either_line_ending(self):
        data = self.session["harder_practice"]
        recorded = self.session["suite_runs"][data["baseline_run_id"]]["harder_practice_code_sha256"]
        self.assertIn(recorded, pair.current_code_digests())
        self.assertEqual(len(pair.current_code_digests()), 2)

    def test_altered_or_partly_removed_measurements_are_refused(self):
        def change(*path, value):
            def apply(comparison):
                target = comparison
                for key in path[:-1]:
                    target = target[key]
                self.assertNotEqual(json.dumps(target[path[-1]]), json.dumps(value))
                target[path[-1]] = value
            return apply

        def remove(*path):
            def apply(comparison):
                target = comparison
                for key in path[:-1]:
                    target = target[key]
                del target[path[-1]]
            return apply

        rows = ("baseline", "overall", "turn_diagnostics")
        tokens = ("baseline", "overall", "observed_tokens")
        score = change("baseline", "overall", "fields_passed", value=0)
        cases = [(None, edit) for edit in (
            score, change(*rows, 0, "calls", value=9), change(*rows, 0, "calls", value=2.0),
            change(*rows, 0, "exhausted", value=True), change(*rows, value=[]), change(*rows, value=None),
            remove(*rows), remove(*rows, 3), remove(*rows, 0, "retries"),
            change(*tokens, "observed_turns", value=0), remove(*tokens))]
        cases += [(pair.without_turn_diagnostics, edit) for edit in (
            score, change(*rows[:2], "observed_tokens", value=None), remove(*tokens),
            change("retest", "by_focus", "constraints", "observed_tokens", value={}),
            remove("retest", "by_category", "advanced_reasoning", "wrong_replies"))]
        cases += [(pair.legacy_comparison, edit) for edit in (
            score, remove("retest", "overall", "parse_errors"), change("gains", value=[]))]
        for number, (project, edit) in enumerate(cases):
            with self.subTest(case=number):
                session = self.saved(usage=project is not pair.legacy_comparison, project=project)
                pair.audit(session)
                edit(session["harder_practice"]["comparison"])
                self.refuse(session)

    def test_projections_do_not_change_their_input(self):
        comparison = self.session["harder_practice"]["comparison"]
        before = json.dumps(comparison)
        for project in (pair.without_turn_diagnostics, pair.legacy_comparison):
            self.assertNotIn("turn_diagnostics", json.dumps(project(comparison)))
        self.assertEqual(json.dumps(comparison), before)

    def test_report(self):
        report = pair.audit(self.session)
        self.assertEqual(report["baseline"]["tasks"], 30)
        self.assertEqual(report["retest"]["possible"], 123)
        self.assertTrue(report["regressions"])
        self.assertTrue(report["gains"])
        self.assertNotIn("assistant_session_id", json.dumps(report))

    def test_reject_inconsistent_evidence(self):
        for key in ("status", "config_fingerprint", "reused_session", "comparison", "checksum"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                s = deepcopy(self.session)
                data = s["harder_practice"]
                run = s["suite_runs"][data["retest_run_id"]]
                if key == "status":
                    run["status"] = "partial"
                elif key == "config_fingerprint":
                    run[key] = {"other": "changed"}
                elif key == "reused_session":
                    run["items"][0]["assistant_session_id"] = run["items"][1]["assistant_session_id"]
                elif key == "comparison":
                    data["comparison"]["gains"] = []
                run["record_sha256"] = ("0" * 64 if key == "checksum"
                                        else pair.auto_climb._suite_run_digest(run))
                pair.audit(s)
