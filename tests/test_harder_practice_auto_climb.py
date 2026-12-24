"""Offline tests for opt-in autonomous harder practice inside Auto Climb."""

from __future__ import annotations

import ast
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = REPO_ROOT / "runtime"
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_harder_practice_fixture as gen_fixture
from harder_pilot.extension_tasks import EXTENSION_TASKS, extension_tasks_sha256
from harder_pilot.extension_verify import verify_all_extension_tasks
from harder_pilot.verify import score_response as pilot_score_response
from argoslive import auto_climb, harder_practice
from argoslive.assistant_trial import TrialTurnError
from argoslive.web.server import DashboardServer


class FakeStartup:
    def __init__(self, home: Path, model: str = "test-model"):
        self.home = home
        self.lock = threading.RLock()
        self.lab_active = False
        self.active = True
        self.model = model

    def snapshot(self):
        return {
            "active": self.active,
            "phase": "ready" if self.active else "stopped",
            "model": self.model,
            "model_reply_verified": True,
            "gateway_ready": self.active,
        }

    def stop(self):
        self.active = False

    def start(self, *, _reserved=False):
        self.active = True


class MockHarderRunner:
    """Deterministic tool-free mock runner for the 30 public extension questions."""

    def __init__(self, fixture: dict, answers: dict, *, choice_reply: str | None = None,
                 on_turn=None, mismatch_on_turn: int | None = None, PERFECT_ALL: bool = False):
        self.fixture = fixture
        self.answers = answers
        self.by_prompt = {t["prompt"]: t for t in fixture["tasks"]}
        self.choice_reply = choice_reply
        self.on_turn = on_turn
        self.mismatch_on_turn = mismatch_on_turn
        self.perfect_all = PERFECT_ALL
        self.expected_model = "test-model"
        self.cancel_event = None
        self.calls: list[str] = []
        self.turn_count = 0

    def _find_task(self, prompt: str) -> tuple[dict, bool]:
        if prompt in self.by_prompt:
            return self.by_prompt[prompt], False
        for base_prompt, task in self.by_prompt.items():
            if prompt.endswith("\n\n" + base_prompt):
                return task, True
        raise AssertionError(f"unexpected prompt received: {prompt[:80]!r}")

    def turn(self, prompt: str):
        self.turn_count += 1
        self.calls.append(prompt)
        if self.on_turn:
            self.on_turn(self.turn_count, prompt)
        if self.cancel_event and self.cancel_event.is_set():
            raise TrialTurnError("cancelled")
        if self.mismatch_on_turn == self.turn_count:
            return {"text": "{}", "model": "wrong-model", "session_id": f"s-{self.turn_count}"}

        if "ALLOWED STRATEGIES:" in prompt and "BASELINE FAILURE SUMMARY:" in prompt:
            text = self.choice_reply if self.choice_reply is not None else json.dumps({
                "strategy_id": "step-by-step-arithmetic",
                "rationale": "Arithmetic verification tasks accounted for several baseline misses.",
                "prediction": "Rechecking unit conversions and revised balances should lift exact and partial scores.",
            })
            return {"text": text, "session_id": f"sel-{self.turn_count}"}

        task, is_retest = self._find_task(prompt)
        tid = task["id"]
        ans = copy.deepcopy(self.answers[tid])

        if self.perfect_all:
            return {"text": json.dumps(ans), "session_id": f"sess-{self.turn_count}"}

        # Deterministic baseline vs retest outcomes exercising exact gain, regression, partial gain/regression.
        if not is_retest:
            if tid in ("ex-md-01", "ex-md-02", "ex-rp-02"):
                # Miss one field in baseline -> gain on retest
                first_key = sorted(task["response_fields"])[0]
                ans[first_key] = 999999 if task["response_fields"][first_key] == "int" else "wrong"
                return {"text": json.dumps(ans), "session_id": f"base-{tid}"}
            if tid == "ex-ar-02":
                # Wrong on baseline, partial on retest
                return {"text": '{"c1":9,"c2":9,"c3":9}', "session_id": f"base-{tid}"}
            if tid == "ex-ar-04":
                # Correct on baseline, partial regression on retest
                return {"text": json.dumps(ans), "session_id": f"base-{tid}"}
            if tid == "ex-ar-01":
                # Partial on baseline, worse partial on retest
                ans["slot_1"] = "Wrong"
                return {"text": json.dumps(ans), "session_id": f"base-{tid}"}
            return {"text": json.dumps(ans), "session_id": f"base-{tid}"}
        else:
            if tid in ("ex-md-01", "ex-md-02", "ex-rp-02"):
                return {"text": json.dumps(ans), "session_id": f"ret-{tid}"}
            if tid == "ex-ar-02":
                ans["c1"] = 9  # 2/3 partial gain (was 0/3)
                return {"text": json.dumps(ans), "session_id": f"ret-{tid}"}
            if tid == "ex-ar-04":
                ans["frame_1"] = "Wrong"  # exact regression
                return {"text": json.dumps(ans), "session_id": f"ret-{tid}"}
            if tid == "ex-ar-01":
                ans["slot_1"] = "Wrong"
                ans["slot_2"] = "Wrong"  # partial regression (was 4/5, now 3/5)
                return {"text": json.dumps(ans), "session_id": f"ret-{tid}"}
            return {"text": json.dumps(ans), "session_id": f"ret-{tid}"}


def _wait_until(pred, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("timed out waiting for controller state")


def _make_home(td: Path, model: str = "test-model") -> Path:
    ws = td / ".openclaw" / "workspace"
    ws.mkdir(parents=True)
    (td / ".openclaw" / "openclaw.json").write_text(
        json.dumps({"agents": {"defaults": {"workspace": str(ws), "model": {"primary": f"ollama/{model}"}}}}),
        encoding="utf-8",
    )
    (td / ".config" / "argos-live").mkdir(parents=True)
    (td / ".config" / "argos-live" / "state.json").write_text(
        json.dumps({"model": model}), encoding="utf-8",
    )
    (ws / "AGENTS.md").write_text("# Owner baseline instructions\n", encoding="utf-8")
    for name in ("SOUL.md", "IDENTITY.md", "USER.md"):
        (ws / name).write_text(f"{name} original\n", encoding="utf-8")
    return td


def _snapshot_protected_files(home: Path) -> dict[str, bytes | None]:
    ws = home / ".openclaw" / "workspace"
    paths = {
        "state.json": home / ".config" / "argos-live" / "state.json",
        "openclaw.json": home / ".openclaw" / "openclaw.json",
        "AGENTS.md": ws / "AGENTS.md",
        "SOUL.md": ws / "SOUL.md",
        "IDENTITY.md": ws / "IDENTITY.md",
        "USER.md": ws / "USER.md",
    }
    return {k: (p.read_bytes() if p.exists() else None) for k, p in paths.items()}


class HarderPracticeFixtureAndScoringTests(unittest.TestCase):
    def test_fixture_integrity_and_generation_parity(self) -> None:
        fixture = harder_practice.load_fixture()
        built = gen_fixture.build_fixture()
        self.assertEqual(fixture, built)
        self.assertEqual(fixture["tasks_sha256"], extension_tasks_sha256())
        self.assertEqual(fixture["partition"], "practice")
        self.assertEqual(len(fixture["tasks"]), 30)
        raw = json.dumps(fixture)
        self.assertNotIn('"answer"', raw)
        self.assertNotIn("heldout", raw.lower())
        self.assertEqual(gen_fixture.main(["--check"]), 0)

        # Tampered fixture fails closed.
        with tempfile.TemporaryDirectory() as td:
            bad = Path(td) / "bad.json"
            tampered = copy.deepcopy(fixture)
            tampered["tasks"][0]["title"] = "Tampered title"
            bad.write_text(json.dumps(tampered), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "integrity"):
                harder_practice.load_fixture(bad)

            wrong_part = copy.deepcopy(fixture)
            wrong_part["partition"] = "heldout"
            bad.write_text(json.dumps(wrong_part), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "practice-only"):
                harder_practice.load_fixture(bad)

    def test_runtime_scorer_parity_with_extension_verify(self) -> None:
        fixture = harder_practice.load_fixture()
        fix_map = {t["id"]: t for t in fixture["tasks"]}
        ext_map = {t["task_id"]: t for t in EXTENSION_TASKS}
        answers = verify_all_extension_tasks()

        cases = [
            ("ar02_float", "ex-ar-02", '{"c1":2.0,"c2":5,"c3":3}'),
            ("ar02_exp", "ex-ar-02", '{"c1":2e0,"c2":5,"c3":3}'),
            ("rp04_neg_zero_int", "ex-rp-04", '{"feasible":false,"roll_trays":-0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("rp04_neg_zero_float", "ex-rp-04", '{"feasible":false,"roll_trays":-0.0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("ar02_big_int", "ex-ar-02", '{"c1":99999999999999999999999,"c2":5,"c3":3}'),
            ("rp01_bool_as_int", "ex-rp-01", json.dumps({**answers["ex-rp-01"], "herb_cycles": True})),
            ("rp01_str_as_bool", "ex-rp-01", json.dumps({**answers["ex-rp-01"], "feasible": "true"})),
            ("ar02_empty", "ex-ar-02", "   "),
            ("ar02_invalid", "ex-ar-02", "{bad"),
            ("ar02_dup_key", "ex-ar-02", '{"c1":2,"c1":2,"c2":5,"c3":3}'),
            ("ar02_multi_fence", "ex-ar-02", '```json\n{"c1":2}\n```\n```json\n{"c2":5}\n```'),
            ("ar02_fenced_ok", "ex-ar-02", "Here:\n```json\n" + json.dumps(answers["ex-ar-02"]) + "\n```"),
            ("ar02_missing", "ex-ar-02", json.dumps({"c1": 2, "c2": 5})),
            ("md01_reordered", "ex-md-01", json.dumps({**answers["ex-md-01"], "evidence_ids": list(reversed(answers["ex-md-01"]["evidence_ids"]))})),
            ("md01_dup_set", "ex-md-01", json.dumps({**answers["ex-md-01"], "evidence_ids": answers["ex-md-01"]["evidence_ids"] + ["DOC-01"]})),
        ]
        for tid, ans in answers.items():
            cases.append((f"golden_{tid}", tid, json.dumps(ans)))

        for name, tid, text in cases:
            py_sc = pilot_score_response(ext_map[tid], answers[tid], text)
            rt_sc = harder_practice.score_task_reply(fix_map[tid], text)
            self.assertEqual(rt_sc["parse_status"], py_sc["parse_status"], name)
            self.assertEqual(rt_sc["exact_pass"], py_sc["exact_pass"], name)
            self.assertEqual(rt_sc["fields_passed"], py_sc["fields_passed"], name)
            self.assertEqual(rt_sc["fields_total"], py_sc["fields_total"], name)
            for key, ok in rt_sc["checks"].items():
                self.assertEqual(ok, py_sc["field_results"][key]["passed"], f"{name}.{key}")


class HarderPracticeAutoClimbTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = harder_practice.load_fixture()
        self.answers = verify_all_extension_tasks()
        self.tmp = tempfile.TemporaryDirectory()
        self.home = _make_home(Path(self.tmp.name))
        self.before_files = _snapshot_protected_files(self.home)
        self.startup = FakeStartup(self.home)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def _api(self, server: DashboardServer, path: str, method: str = "GET",
             raw_body: bytes | None = None, headers: dict | None = None):
        hdrs = {"X-Argos-Token": server.token}
        if headers:
            hdrs.update(headers)
        req = Request(f"{server.origin}{path}", data=raw_body, headers=hdrs, method=method)
        try:
            with urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except HTTPError as err:
            try:
                return err.code, json.loads(err.read().decode("utf-8"))
            finally:
                err.close()

    def test_full_opt_in_flow_via_api_no_promotion_no_mutations(self) -> None:
        runner = MockHarderRunner(self.fixture, self.answers)
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=runner, sleep_fn=lambda _: None)
        srv = DashboardServer(port=0, auto_climb=ctrl)
        th = threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        th.start()
        try:
            # Strict request body checks on /api/auto-climb/start-harder-practice
            st, _ = self._api(srv, "/api/auto-climb/start-harder-practice", "POST", b"{bad", {"Content-Type": "application/json"})
            self.assertEqual(st, 400)
            st, _ = self._api(srv, "/api/auto-climb/start-harder-practice", "POST", b'{"extra":1}', {"Content-Type": "application/json"})
            self.assertEqual(st, 400)

            # Opt-in start
            st, body = self._api(srv, "/api/auto-climb/start-harder-practice", "POST")
            self.assertEqual(st, 200)
            self.assertEqual(body["mode"], "harder-practice")

            # Wait for Argos choice countdown preview
            _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
            snap_cd = ctrl.snapshot()
            self.assertEqual(snap_cd["proposal"]["chosen_by"], "argos")
            self.assertEqual(snap_cd["proposal"]["id"], "step-by-step-arithmetic")
            self.assertTrue(snap_cd["proposal"]["rationale"])
            self.assertTrue(snap_cd["proposal"]["prediction"])
            action_id = snap_cd["countdown"]["action_id"]

            # Approve immediately via existing try-now endpoint
            st, _ = self._api(srv, "/api/auto-climb/try-now", "POST", json.dumps({"action_id": action_id}).encode(), {"Content-Type": "application/json"})
            self.assertEqual(st, 200)

            _wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
            final = ctrl.snapshot()
            self.assertEqual(final["mode"], "harder-practice")
            self.assertFalse(final["can_undo"])
            self.assertEqual(len(runner.calls), 61)  # 30 baseline + 1 choice + 30 retest
            # Retest prompts start with the chosen prefix; baseline prompts do not.
            prefix = harder_practice.STRATEGIES_BY_ID["step-by-step-arithmetic"]["prefix"]
            self.assertFalse(runner.calls[0].startswith(prefix))
            self.assertTrue(runner.calls[31].startswith(prefix))

            hist = final["history"][0]
            self.assertEqual(hist["verdict"], "practice-only")
            self.assertFalse(hist["promoted"])
            self.assertEqual(hist["candidate"]["chosen_by"], "argos")
            cmp = hist["comparison"]
            self.assertEqual(sorted(cmp["gains"]), ["ex-md-01", "ex-md-02", "ex-rp-02"])
            self.assertEqual(cmp["regressions"], ["ex-ar-04"])
            self.assertEqual(cmp["partial_gains"], ["ex-ar-02"])
            self.assertEqual(cmp["partial_regressions"], ["ex-ar-01"])
            self.assertEqual(cmp["delta"]["exact_passed"], 2)  # 3 gains - 1 regression

            # Verify zero persistent mutations, zero validation exposure, zero tier saturation!
            self.assertEqual(_snapshot_protected_files(self.home), self.before_files)
            self.assertFalse(ctrl.inventory_path.exists())
            self.assertFalse(ctrl.session.get("saturated_curricula"))
        finally:
            srv.shutdown()
            ctrl.close()

    def test_skip_and_invalid_choice_fallback_and_perfect_baseline_not_saturation(self) -> None:
        # 1. Invalid Argos choice -> honest controller-fallback + owner Skip stops before retest.
        runner = MockHarderRunner(self.fixture, self.answers, choice_reply="not json at all")
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=runner, sleep_fn=lambda _: None)
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        prop = ctrl.snapshot()["proposal"]
        self.assertEqual(prop["chosen_by"], "controller-fallback")
        self.assertEqual(prop["selection_status"], "fallback-invalid-choice")
        self.assertEqual(prop["fallback_reason"], "invalid_json")
        ctrl.skip(ctrl.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl.snapshot()["phase"] == "stopped")
        self.assertEqual(len(runner.calls), 31)  # baseline + choice, NO retest
        self.assertEqual(ctrl.snapshot()["history"][0]["verdict"], "skipped")
        self.assertFalse(ctrl.snapshot()["history"][0]["promoted"])
        ctrl.close()

        # 2. Perfect 30/30 baseline -> stops cleanly, does NOT count as tier saturation.
        runner2 = MockHarderRunner(self.fixture, self.answers, PERFECT_ALL=True)
        ctrl2 = auto_climb.Controller(self.startup, home=self.home, runner=runner2, sleep_fn=lambda _: None)
        ctrl2.start_harder_practice()
        _wait_until(lambda: ctrl2.snapshot()["phase"] == "options-exhausted")
        self.assertEqual(len(runner2.calls), 30)
        self.assertFalse(ctrl2.session.get("saturated_curricula"))
        self.assertIn("does not count as Auto Climb tier saturation", ctrl2.snapshot()["stopping_reason"])
        ctrl2.close()

    def test_negative_controls_protections_drift_mismatch_and_pause_resume(self) -> None:
        # Active workload refused
        self.startup.lab_active = True
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=MockHarderRunner(self.fixture, self.answers))
        with self.assertRaisesRegex(auto_climb.Refused, "workload"):
            ctrl.start_harder_practice()
        self.startup.lab_active = False

        # Envelope download budget refused
        with self.assertRaisesRegex(auto_climb.Refused, "never downloads"):
            ctrl.start_harder_practice({"max_model_downloads": 1})

        # Prior paused session protected
        ctrl.session = {
            "schema": auto_climb.SCHEMA, "mode": auto_climb.MODE_STANDARD,
            "phase": "paused", "initial_raw_before": "# x\n", "current_kept_raw": "# x\n",
        }
        with self.assertRaisesRegex(auto_climb.Refused, "paused"):
            ctrl.start_harder_practice()

        # Prior kept un-undone change protected
        ctrl.session = {
            "schema": auto_climb.SCHEMA, "mode": auto_climb.MODE_STANDARD,
            "phase": "stopped", "initial_raw_before": "# old\n", "current_kept_raw": "# new\n",
        }
        with self.assertRaisesRegex(auto_climb.Refused, "undo"):
            ctrl.start_harder_practice()
        ctrl.session = None

        # Model mismatch fails closed
        mm_runner = MockHarderRunner(self.fixture, self.answers, mismatch_on_turn=2)
        ctrl_mm = auto_climb.Controller(self.startup, home=self.home, runner=mm_runner, sleep_fn=lambda _: None)
        ctrl_mm.start_harder_practice()
        _wait_until(lambda: ctrl_mm.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_mm.snapshot()["failure_code"], "model-mismatch")
        ctrl_mm.close()

        # AGENTS.md edit mid-run fails closed and preserves owner edit
        agents = self.home / ".openclaw" / "workspace" / "AGENTS.md"
        def edit_agents(turn_num, _prompt):
            if turn_num == 3:
                agents.write_text("# Owner edited mid-run!\n", encoding="utf-8")
        drift_runner = MockHarderRunner(self.fixture, self.answers, on_turn=edit_agents)
        ctrl_d = auto_climb.Controller(self.startup, home=self.home, runner=drift_runner, sleep_fn=lambda _: None)
        ctrl_d.start_harder_practice()
        _wait_until(lambda: ctrl_d.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_d.snapshot()["failure_code"], "config-drift")
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Owner edited mid-run!\n")
        ctrl_d.close()

        # Pause during countdown + drift on resume refused cleanly
        agents.write_text("# Owner baseline instructions\n", encoding="utf-8")
        pr_runner = MockHarderRunner(self.fixture, self.answers)
        ctrl_pr = auto_climb.Controller(self.startup, home=self.home, runner=pr_runner, sleep_fn=lambda _: None)
        ctrl_pr.start_harder_practice()
        _wait_until(lambda: ctrl_pr.snapshot()["phase"] == "countdown")
        ctrl_pr.pause()
        self.assertEqual(ctrl_pr.snapshot()["phase"], "paused")
        # Tamper baseline record -> resume refuses fail-closed!
        base_id = ctrl_pr.session["harder_practice"]["baseline_run_id"]
        ctrl_pr.session["suite_runs"][base_id]["items"].pop()
        with self.assertRaisesRegex(auto_climb.Refused, "incomplete|verification"):
            ctrl_pr.resume()
        self.assertEqual(ctrl_pr.snapshot()["phase"], "blocked")
        self.assertEqual(ctrl_pr.snapshot()["failure_code"], "invalid-suite-run-ledger")
        ctrl_pr.close()

    def test_python_311_syntax_compatible(self) -> None:
        for path in (
            RUNTIME_DIR / "argoslive" / "harder_practice.py",
            RUNTIME_DIR / "argoslive" / "auto_climb.py",
            RUNTIME_DIR / "argoslive" / "web" / "server.py",
            SCRIPTS_DIR / "generate_harder_practice_fixture.py",
            REPO_ROOT / "tests" / "test_harder_practice_auto_climb.py",
        ):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
