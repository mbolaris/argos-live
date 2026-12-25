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
from argoslive import auto_climb, evaluation_context, harder_practice
from argoslive.assistant_trial import OpenClawRunner, TrialTurnError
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

    def _new_env(self) -> tuple[Path, FakeStartup]:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        home = _make_home(Path(td.name))
        return home, FakeStartup(home)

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
            srv.server_close()
            ctrl.close()

    def test_skip_and_invalid_choice_stops_and_perfect_baseline_not_saturation(self) -> None:
        # 1. Invalid JSON Argos choice -> stops cleanly as blocked with NO retest and NO fallback.
        h1, s1 = self._new_env()
        runner = MockHarderRunner(self.fixture, self.answers, choice_reply="not json at all")
        ctrl = auto_climb.Controller(s1, home=h1, runner=runner, sleep_fn=lambda _: None)
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "blocked")
        snap = ctrl.snapshot()
        self.assertEqual(snap["failure_code"], "invalid-argos-choice")
        self.assertIsNone(ctrl.session["harder_practice"]["choice"])
        self.assertEqual(ctrl.session["harder_practice"]["choice_error"], "invalid_json")
        self.assertEqual(len(runner.calls), 31)  # 30 baseline + 1 choice, NO retest
        self.assertEqual(snap["history"][-1]["verdict"], "no-strategy-chosen")
        self.assertFalse(snap["history"][-1]["promoted"])
        ctrl.close()

        # 2. Unknown strategy ID -> stops cleanly with NO retest and NO fallback.
        h2, s2 = self._new_env()
        bad_strat = json.dumps({
            "strategy_id": "invented-strategy",
            "rationale": "Try something unlisted.",
            "prediction": "Maybe better.",
        })
        runner_u = MockHarderRunner(self.fixture, self.answers, choice_reply=bad_strat)
        ctrl_u = auto_climb.Controller(s2, home=h2, runner=runner_u, sleep_fn=lambda _: None)
        ctrl_u.start_harder_practice()
        _wait_until(lambda: ctrl_u.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_u.snapshot()["failure_code"], "invalid-argos-choice")
        self.assertEqual(ctrl_u.session["harder_practice"]["choice_error"], "unknown_strategy")
        self.assertEqual(len(runner_u.calls), 31)
        self.assertEqual(ctrl_u.snapshot()["history"][-1]["verdict"], "no-strategy-chosen")
        ctrl_u.close()

        # Missing rationale / prediction rejected strictly by parse_choice_reply.
        no_rat = json.dumps({"strategy_id": "verify-constraints", "rationale": "", "prediction": "Better."})
        self.assertEqual(harder_practice.parse_choice_reply("p", no_rat), (None, "missing_rationale_or_prediction"))

        # 3. Valid Argos choice + owner Skip stops before retest.
        h3, s3 = self._new_env()
        runner_s = MockHarderRunner(self.fixture, self.answers)
        ctrl_s = auto_climb.Controller(s3, home=h3, runner=runner_s, sleep_fn=lambda _: None)
        ctrl_s.start_harder_practice()
        _wait_until(lambda: ctrl_s.snapshot()["phase"] == "countdown")
        prop = ctrl_s.snapshot()["proposal"]
        self.assertEqual(prop["chosen_by"], "argos")
        self.assertEqual(prop["selection_status"], "argos-selected")
        ctrl_s.skip(ctrl_s.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl_s.snapshot()["phase"] == "stopped")
        self.assertEqual(len(runner_s.calls), 31)  # baseline + choice, NO retest
        self.assertEqual(ctrl_s.snapshot()["history"][0]["verdict"], "skipped")
        self.assertFalse(ctrl_s.snapshot()["history"][0]["promoted"])
        ctrl_s.close()

        # 4. Perfect 30/30 baseline -> stops cleanly, does NOT count as tier saturation.
        h4, s4 = self._new_env()
        runner2 = MockHarderRunner(self.fixture, self.answers, PERFECT_ALL=True)
        ctrl2 = auto_climb.Controller(s4, home=h4, runner=runner2, sleep_fn=lambda _: None)
        ctrl2.start_harder_practice()
        _wait_until(lambda: ctrl2.snapshot()["phase"] == "options-exhausted")
        self.assertEqual(len(runner2.calls), 30)
        self.assertFalse(ctrl2.session.get("saturated_curricula"))
        self.assertIn("does not count as Auto Climb tier saturation", ctrl2.snapshot()["stopping_reason"])
        ctrl2.close()

    def test_saved_fallback_or_tampered_choice_rejected_on_resume(self) -> None:
        for mutate_name, mutator in (
            ("fallback_actor", lambda c: c.update({"chosen_by": "controller-fallback", "selection_status": "fallback-invalid-choice"})),
            ("bad_prefix_sha", lambda c: c.update({"prefix_sha256": "0" * 64})),
            ("missing_reply_sha", lambda c: c.pop("selection_reply_sha256", None)),
            ("empty_rationale", lambda c: c.update({"rationale": "   "})),
        ):
            with self.subTest(mutate_name=mutate_name):
                home_c, startup_c = self._new_env()
                runner = MockHarderRunner(self.fixture, self.answers)
                ctrl = auto_climb.Controller(startup_c, home=home_c, runner=runner, sleep_fn=lambda _: None)
                ctrl.start_harder_practice()
                _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
                ctrl.pause()
                self.assertEqual(ctrl.snapshot()["phase"], "paused")
                mutator(ctrl.session["harder_practice"]["choice"])
                calls_before = len(runner.calls)
                with self.assertRaisesRegex(auto_climb.Refused, "verified Argos selection"):
                    ctrl.resume()
                self.assertEqual(ctrl.snapshot()["phase"], "blocked")
                self.assertEqual(ctrl.snapshot()["failure_code"], "invalid-saved-choice")
                self.assertEqual(len(runner.calls), calls_before)
                ctrl.close()

    def test_real_openclaw_runner_requires_verified_digest_and_model_identity(self) -> None:
        digest_a = "sha256:" + "a" * 64
        digest_b = "sha256:" + "b" * 64

        class MockOpenClawRunner(OpenClawRunner):
            def __init__(self, inner: MockHarderRunner, *, report_model: str | None = "test-model",
                         return_str_on_turn: int | None = None):
                self._inner = inner
                self.expected_model = "test-model"
                self.expected_provider = "ollama"
                self.model_tag = None
                self.cancel_event = None
                self.report_model = report_model
                self.return_str_on_turn = return_str_on_turn

            def turn(self, prompt: str, timeout: float | None = None):
                self._inner.cancel_event = self.cancel_event
                res = self._inner.turn(prompt)
                if self.return_str_on_turn == self._inner.turn_count:
                    return res["text"]
                if self.report_model is not None and "model" not in res:
                    res["model"] = self.report_model
                return res

        # 1. Start refused when live digest is missing or malformed.
        for bad_digest in (None, "not-a-digest"):
            h, s = self._new_env()
            runner = MockOpenClawRunner(MockHarderRunner(self.fixture, self.answers))
            ctrl = auto_climb.Controller(s, home=h, runner=runner, sleep_fn=lambda _: None)
            ctrl._live_model_digest = lambda _tag, d=bad_digest: d
            with self.assertRaisesRegex(auto_climb.Refused, "digest could not be verified"):
                ctrl.start_harder_practice()
            ctrl.close()

        # 2. Start refused when openclaw.json lacks configured model identity.
        h_nc, s_nc = self._new_env()
        oc_path = h_nc / ".openclaw" / "openclaw.json"
        oc_path.write_text(json.dumps({"agents": {"defaults": {"workspace": str(h_nc / ".openclaw" / "workspace")}}}), encoding="utf-8")
        runner_nc = MockOpenClawRunner(MockHarderRunner(self.fixture, self.answers))
        ctrl_nc = auto_climb.Controller(s_nc, home=h_nc, runner=runner_nc, sleep_fn=lambda _: None)
        ctrl_nc._live_model_digest = lambda _tag: digest_a
        with self.assertRaisesRegex(auto_climb.Refused, "Configured model mismatch"):
            ctrl_nc.start_harder_practice()
        # Non-OpenClaw runner must also fail closed on missing configured_model (config mismatch).
        ctrl_plain_nc = auto_climb.Controller(s_nc, home=h_nc, runner=MockHarderRunner(self.fixture, self.answers), sleep_fn=lambda _: None)
        with self.assertRaisesRegex(auto_climb.Refused, "Configured model mismatch"):
            ctrl_plain_nc.start_harder_practice()
        ctrl_plain_nc.close()
        ctrl_nc.close()

        # 2b. Missing configured_model mid-run fails closed with config-drift even on non-OpenClaw runner.
        home_cfg, startup_cfg = self._new_env()
        oc_cfg = home_cfg / ".openclaw" / "openclaw.json"
        def drop_cfg(turn_num, _prompt):
            if turn_num == 2:
                oc_cfg.write_text(json.dumps({"agents": {"defaults": {"workspace": str(home_cfg / ".openclaw" / "workspace")}}}), encoding="utf-8")
        ctrl_cfg = auto_climb.Controller(startup_cfg, home=home_cfg, runner=MockHarderRunner(self.fixture, self.answers, on_turn=drop_cfg), sleep_fn=lambda _: None)
        ctrl_cfg.start_harder_practice()
        _wait_until(lambda: ctrl_cfg.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_cfg.snapshot()["failure_code"], "config-drift")
        ctrl_cfg.close()

        # 3. Missing turn_res['model'] and bare str reply fail closed as model-mismatch.
        for kwargs in ({"report_model": None}, {"return_str_on_turn": 1}):
            h_m, s_m = self._new_env()
            inner = MockHarderRunner(self.fixture, self.answers)
            ctrl_m = auto_climb.Controller(s_m, home=h_m, runner=MockOpenClawRunner(inner, **kwargs), sleep_fn=lambda _: None)
            ctrl_m._live_model_digest = lambda _tag: digest_a
            ctrl_m.start_harder_practice()
            _wait_until(lambda: ctrl_m.snapshot()["phase"] == "blocked")
            self.assertEqual(ctrl_m.snapshot()["failure_code"], "model-mismatch")
            ctrl_m.close()

        # 4. Mid-run live digest disappearance fails closed as model-drift.
        h_dr, s_dr = self._new_env()
        inner_dr = MockHarderRunner(self.fixture, self.answers)
        ctrl_dr = auto_climb.Controller(s_dr, home=h_dr, runner=MockOpenClawRunner(inner_dr), sleep_fn=lambda _: None)
        ctrl_dr._live_model_digest = lambda _tag: (digest_a if inner_dr.turn_count < 3 else None)
        ctrl_dr.start_harder_practice()
        _wait_until(lambda: ctrl_dr.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_dr.snapshot()["failure_code"], "model-drift")
        ctrl_dr.close()

        # 5. End-of-suite digest drift fails closed as model-mismatch.
        h_ed, s_ed = self._new_env()
        inner_ed = MockHarderRunner(self.fixture, self.answers)
        ctrl_ed = auto_climb.Controller(s_ed, home=h_ed, runner=MockOpenClawRunner(inner_ed), sleep_fn=lambda _: None)
        ctrl_ed._live_model_digest = lambda _tag: (digest_b if inner_ed.turn_count >= 30 else digest_a)
        ctrl_ed.start_harder_practice()
        _wait_until(lambda: ctrl_ed.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_ed.snapshot()["failure_code"], "model-mismatch")
        ctrl_ed.close()

        # 6. Happy path saves verified_model_digest on both baseline and retest.
        h_ok, s_ok = self._new_env()
        inner_ok = MockHarderRunner(self.fixture, self.answers)
        ctrl_ok = auto_climb.Controller(s_ok, home=h_ok, runner=MockOpenClawRunner(inner_ok), sleep_fn=lambda _: None)
        ctrl_ok._live_model_digest = lambda _tag: digest_a
        ctrl_ok.start_harder_practice()
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "countdown")
        ctrl_ok.try_now(ctrl_ok.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "options-exhausted")
        hp = ctrl_ok.session["harder_practice"]
        base_rec = ctrl_ok.session["suite_runs"][hp["baseline_run_id"]]
        retest_rec = ctrl_ok.session["suite_runs"][hp["retest_run_id"]]
        self.assertEqual(base_rec.get("verified_model_digest"), digest_a)
        self.assertEqual(retest_rec.get("verified_model_digest"), digest_a)
        ctrl_ok.close()

        # 7. Saved baseline lacking verified_model_digest fails closed on resume.
        h_rv, s_rv = self._new_env()
        inner_rv = MockHarderRunner(self.fixture, self.answers)
        ctrl_rv = auto_climb.Controller(s_rv, home=h_rv, runner=MockOpenClawRunner(inner_rv), sleep_fn=lambda _: None)
        ctrl_rv._live_model_digest = lambda _tag: digest_a
        ctrl_rv.start_harder_practice()
        _wait_until(lambda: ctrl_rv.snapshot()["phase"] == "countdown")
        ctrl_rv.pause()
        b_id = ctrl_rv.session["harder_practice"]["baseline_run_id"]
        b_rec = ctrl_rv.session["suite_runs"][b_id]
        b_rec.pop("verified_model_digest", None)
        b_rec["record_sha256"] = auto_climb._suite_run_digest(b_rec)
        with self.assertRaisesRegex(auto_climb.Refused, "failed verification"):
            ctrl_rv.resume()
        self.assertEqual(ctrl_rv.snapshot()["phase"], "blocked")
        self.assertEqual(ctrl_rv.snapshot()["failure_code"], "invalid-suite-run-ledger")
        ctrl_rv.close()

        # 8. Mismatched verified_model_digest between baseline and retest blocks paired comparison.
        home_mm, startup_mm = self._new_env()
        inner_mm = MockHarderRunner(self.fixture, self.answers)
        ctrl_mm = auto_climb.Controller(startup_mm, home=home_mm, runner=MockOpenClawRunner(inner_mm), sleep_fn=lambda _: None)
        ctrl_mm._live_model_digest = lambda _tag: digest_a
        ctrl_mm.start_harder_practice()
        _wait_until(lambda: ctrl_mm.snapshot()["phase"] == "countdown")
        ctrl_mm.pause()
        b_id = ctrl_mm.session["harder_practice"]["baseline_run_id"]
        b_rec = ctrl_mm.session["suite_runs"][b_id]
        b_rec["verified_model_digest"] = digest_b
        b_rec["record_sha256"] = auto_climb._suite_run_digest(b_rec)
        ctrl_mm.session["active_model"]["digest"] = digest_b
        with self.assertRaisesRegex(auto_climb.Refused, "digest"):
            ctrl_mm.resume()
        self.assertEqual(ctrl_mm.snapshot()["phase"], "blocked")
        self.assertEqual(ctrl_mm.snapshot()["failure_code"], "model-drift")
        ctrl_mm.close()

        # 9. Even if active_model matches live digest at step 5, differing baseline vs retest digests are rejected.
        home_s5, startup_s5 = self._new_env()
        inner_s5 = MockHarderRunner(self.fixture, self.answers)
        ctrl_s5 = auto_climb.Controller(startup_s5, home=home_s5, runner=MockOpenClawRunner(inner_s5), sleep_fn=lambda _: None)
        ctrl_s5._live_model_digest = lambda _tag: digest_a
        ctrl_s5.start_harder_practice()
        _wait_until(lambda: ctrl_s5.snapshot()["phase"] == "countdown")
        ctrl_s5.try_now(ctrl_s5.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl_s5.snapshot()["phase"] == "options-exhausted")
        # Now tamper baseline digest & verify _harder_run_is_complete + step 5 comparison guard reject it.
        b_id = ctrl_s5.session["harder_practice"]["baseline_run_id"]
        b_rec = ctrl_s5.session["suite_runs"][b_id]
        b_rec["verified_model_digest"] = digest_b
        b_rec["record_sha256"] = auto_climb._suite_run_digest(b_rec)
        self.assertFalse(ctrl_s5._harder_run_is_complete(
            b_rec, self.fixture, comparison_role="harder_practice_baseline",
            require_verified_digest=True,
        ))
        ctrl_s5.close()

    def test_harder_session_scopes_openclaw_model_tag_and_restores_on_all_paths(self) -> None:
        digest_a = "sha256:" + "a" * 64
        active_tag = "qwen3.8:27b"

        def write_archive_main_config(home: Path) -> None:
            ws = home / ".openclaw" / "workspace"
            (home / ".config" / "argos-live" / "state.json").write_text(
                json.dumps({"model": active_tag}), encoding="utf-8",
            )
            (home / ".openclaw" / "openclaw.json").write_text(json.dumps({
                "agents": {
                    "defaults": {
                        "workspace": str(ws),
                        "model": {"primary": f"ollama/{active_tag}"},
                    },
                    "list": [{
                        "id": "main",
                        "model": {"primary": "ollama-archive/muse-override"},
                    }],
                },
                "models": {
                    "providers": {
                        "ollama": {
                            "baseUrl": "http://127.0.0.1:11434",
                            "api": "ollama",
                            "models": [{"id": active_tag, "name": active_tag}],
                        },
                        "ollama-archive": {
                            "baseUrl": "http://127.0.0.1:11436",
                            "api": "ollama",
                            "models": [{"id": "muse-override", "name": "muse-override"}],
                        },
                    },
                },
            }), encoding="utf-8")

        class TrackingStartup(FakeStartup):
            def __init__(self, home: Path, model: str, runner_ref):
                self._runner_ref = None
                self.release_observations: list[tuple[bool, object, object]] = []
                super().__init__(home, model=model)
                self._runner_ref = runner_ref

            @property
            def lab_active(self):
                return self._lab_active

            @lab_active.setter
            def lab_active(self, val):
                self._lab_active = val
                if not val and self._runner_ref is not None:
                    self.release_observations.append((
                        val,
                        getattr(self._runner_ref, "model_tag", "<absent>"),
                        getattr(self._runner_ref, "expected_model", "<absent>"),
                    ))

        class ConfigCheckingOpenClawRunner(OpenClawRunner):
            def __init__(self, home: Path, inner: MockHarderRunner, *,
                         initial_tag="sentinel-tag", initial_expected="sentinel-expected",
                         provider="ollama", reply_provider="ollama", fail_on_turn=None):
                super().__init__(home)
                self._inner = inner
                self.model_tag = initial_tag
                self.expected_model = initial_expected
                self.expected_provider = provider
                self.reply_provider = reply_provider
                self.fail_on_turn = fail_on_turn
                self.seen_tags: list[object] = []

            def turn(self, prompt: str, timeout: float | None = None):
                self._inner.cancel_event = self.cancel_event
                # Reproduce live evaluation_context.configuration() resolution on every turn (baseline, choice, retest).
                evaluation_context.configuration(self.home, model_tag=self.model_tag)
                self.seen_tags.append(self.model_tag)
                if self.fail_on_turn == self._inner.turn_count + 1:
                    raise RuntimeError("boom during turn")
                res = self._inner.turn(prompt)
                if "model" not in res:
                    res["model"] = active_tag
                res["provider"] = self.reply_provider
                return res

        # 1. The archive override on main belongs to chat only.
        h_ok, _ = self._new_env()
        write_archive_main_config(h_ok)
        # Without a tag the default model is tested, never the chat override.
        self.assertEqual(evaluation_context.configuration(h_ok, model_tag=None)["agents"]["defaults"]["model"],
                         {"primary": f"ollama/{active_tag}"})

        def _wait_worker_done(ctrl: auto_climb.Controller, timeout: float = 10.0) -> None:
            worker = ctrl.worker
            if worker is not None:
                worker.join(timeout=timeout)
                self.assertFalse(worker.is_alive(), "Auto Climb worker did not finish before timeout")

        # 2. Full baseline -> choice -> pause -> resume -> retest succeeds with explicit model_tag on all 61 turns,
        #    and restores prior model_tag & expected_model BEFORE releasing lab_active.
        inner_ok = MockHarderRunner(self.fixture, self.answers)
        runner_ok = ConfigCheckingOpenClawRunner(h_ok, inner_ok)
        startup_ok = TrackingStartup(h_ok, active_tag, runner_ok)
        ctrl_ok = auto_climb.Controller(startup_ok, home=h_ok, runner=runner_ok, sleep_fn=lambda _: None)
        ctrl_ok._live_model_digest = lambda _tag: digest_a
        ctrl_ok.start_harder_practice()
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "countdown")
        ctrl_ok.pause()
        # Restored on pause before releasing lab_active.
        self.assertEqual(runner_ok.model_tag, "sentinel-tag")
        self.assertEqual(startup_ok.release_observations[-1], (False, "sentinel-tag", active_tag))
        ctrl_ok.resume()
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "countdown")
        ctrl_ok.try_now(ctrl_ok.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "options-exhausted")
        _wait_worker_done(ctrl_ok)
        self.assertEqual(len(runner_ok.seen_tags), 61)
        self.assertTrue(all(t == active_tag for t in runner_ok.seen_tags))
        self.assertEqual(runner_ok.model_tag, "sentinel-tag")
        self.assertEqual(startup_ok.release_observations[-1], (False, "sentinel-tag", active_tag))
        ctrl_ok.close()

        # 3. Exception cleanup restores prior model_tag BEFORE releasing lab_active.
        h_fail, _ = self._new_env()
        write_archive_main_config(h_fail)
        runner_fail = ConfigCheckingOpenClawRunner(h_fail, MockHarderRunner(self.fixture, self.answers), fail_on_turn=2)
        startup_fail = TrackingStartup(h_fail, active_tag, runner_fail)
        ctrl_fail = auto_climb.Controller(startup_fail, home=h_fail, runner=runner_fail, sleep_fn=lambda _: None)
        ctrl_fail._live_model_digest = lambda _tag: digest_a
        ctrl_fail.start_harder_practice()
        _wait_until(lambda: ctrl_fail.snapshot()["phase"] == "blocked")
        _wait_worker_done(ctrl_fail)
        self.assertEqual(runner_fail.model_tag, "sentinel-tag")
        self.assertEqual(startup_fail.release_observations[-1], (False, "sentinel-tag", active_tag))
        ctrl_fail.close()

        # 4. Provider mismatch (runner expected_provider != 'ollama' AND reply provider != 'ollama') fails closed.
        for label, r_kwargs in (
            ("expected_provider", {"provider": "ollama-archive"}),
            ("reply_provider", {"reply_provider": "ollama-archive"}),
        ):
            with self.subTest(label=label):
                h_pm, _ = self._new_env()
                write_archive_main_config(h_pm)
                runner_pm = ConfigCheckingOpenClawRunner(h_pm, MockHarderRunner(self.fixture, self.answers), **r_kwargs)
                startup_pm = TrackingStartup(h_pm, active_tag, runner_pm)
                ctrl_pm = auto_climb.Controller(startup_pm, home=h_pm, runner=runner_pm, sleep_fn=lambda _: None)
                ctrl_pm._live_model_digest = lambda _tag: digest_a
                ctrl_pm.start_harder_practice()
                _wait_until(lambda: ctrl_pm.snapshot()["phase"] == "blocked")
                _wait_worker_done(ctrl_pm)
                self.assertEqual(ctrl_pm.snapshot()["failure_code"], "model-mismatch")
                self.assertEqual(runner_pm.model_tag, "sentinel-tag")
                self.assertEqual(startup_pm.release_observations[-1], (False, "sentinel-tag", active_tag))
                ctrl_pm.close()

        # 5. Normal Auto Climb controller initialization does not alter runner.model_tag.
        h_n, s_n = self._new_env()
        runner_n = ConfigCheckingOpenClawRunner(h_n, MockHarderRunner(self.fixture, self.answers), initial_tag="untouched-tag")
        ctrl_n = auto_climb.Controller(s_n, home=h_n, runner=runner_n, sleep_fn=lambda _: None)
        self.assertEqual(runner_n.model_tag, "untouched-tag")
        ctrl_n.close()

    def test_verified_empty_reply_scored_as_zero_and_unverified_fails_closed(self) -> None:
        digest_a = "sha256:" + "a" * 64
        empty_sha = hashlib.sha256(b"").hexdigest()

        def make_usage(session_id: str, *, model: str = "test-model", provider: str = "ollama",
                       output_tokens: int = 4096, incomplete: bool = True, no_reply: bool = True,
                       replay_invalid: bool = True, extra: dict | None = None) -> dict:
            val = {
                "session_id": session_id,
                "provider": provider,
                "model": model,
                "output_tokens": output_tokens,
                "total_output_tokens": output_tokens,
                "assistant_turns": 1,
                "incomplete_turn": incomplete,
                "no_visible_reply": no_reply,
                "replay_invalid": replay_invalid,
            }
            if extra:
                val.update(extra)
            return val

        class EmptyTurnOpenClawRunner(OpenClawRunner):
            def __init__(self, home: Path, inner: MockHarderRunner, *,
                         raise_map: dict[int, TrialTurnError], on_call=None):
                super().__init__(home)
                self._inner = inner
                self.expected_model = "test-model"
                self.expected_provider = "ollama"
                self.model_tag = None
                self.raise_map = raise_map
                self.on_call = on_call
                self.call_count = 0

            def turn(self, prompt: str, timeout: float | None = None):
                self._inner.cancel_event = self.cancel_event
                self.call_count += 1
                if self.on_call:
                    self.on_call(self.call_count, prompt)
                if self.call_count in self.raise_map:
                    raise self.raise_map[self.call_count]
                res = self._inner.turn(prompt)
                if "model" not in res:
                    res["model"] = "test-model"
                res["provider"] = "ollama"
                return res

        def join_worker(ctrl: auto_climb.Controller) -> None:
            w = ctrl.worker
            if w is not None:
                w.join(timeout=10.0)
                self.assertFalse(w.is_alive())

        # 1. Positive: verified empty-reply on baseline turn #8 and retest turn #3 (call #34) ->
        #    scored as empty_response zero in denominator with genuine session_id & usage, no retry.
        h_ok, s_ok = self._new_env()
        u_base = make_usage("sess-empty-base-08")
        u_ret = make_usage("sess-empty-ret-03")
        inner_ok = MockHarderRunner(self.fixture, self.answers)
        runner_ok = EmptyTurnOpenClawRunner(
            h_ok, inner_ok,
            raise_map={
                8: TrialTurnError("empty-reply", usage=u_base),
                34: TrialTurnError("empty-reply", usage=u_ret),
            },
        )
        ctrl_ok = auto_climb.Controller(s_ok, home=h_ok, runner=runner_ok, sleep_fn=lambda _: None)
        ctrl_ok._live_model_digest = lambda _tag: digest_a
        ctrl_ok.start_harder_practice()
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "countdown")
        ctrl_ok.try_now(ctrl_ok.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl_ok.snapshot()["phase"] == "options-exhausted")
        join_worker(ctrl_ok)

        self.assertEqual(runner_ok.call_count, 61)  # 30 + 1 + 30, ZERO retries
        hp = ctrl_ok.session["harder_practice"]
        base_rec = ctrl_ok.session["suite_runs"][hp["baseline_run_id"]]
        ret_rec = ctrl_ok.session["suite_runs"][hp["retest_run_id"]]
        b8 = base_rec["items"][7]
        r3 = ret_rec["items"][2]
        for item, exp_u in ((b8, u_base), (r3, u_ret)):
            self.assertFalse(item["passed"])
            self.assertEqual(item["fields_passed"], 0)
            self.assertEqual(item["field_score"], 0.0)
            self.assertEqual(item["parse_status"], "empty_response")
            self.assertEqual(item["failure_reason"], "empty_response")
            self.assertEqual(item["answer_sha256"], empty_sha)
            self.assertEqual(item["assistant_session_id"], exp_u["session_id"])
            self.assertEqual(item["empty_turn_usage"], exp_u)
        cmp = ctrl_ok.snapshot()["history"][0]["comparison"]
        self.assertEqual(cmp["baseline"]["overall"]["total_tasks"], 30)
        self.assertEqual(cmp["retest"]["overall"]["total_tasks"], 30)
        self.assertGreaterEqual(cmp["baseline"]["overall"]["parse_errors"], 1)
        self.assertGreaterEqual(cmp["retest"]["overall"]["parse_errors"], 1)
        ctrl_ok.close()

        # 2. Tampered saved empty_response item (dropped or mutated empty_turn_usage) fails closed on resume.
        for tamper_name, tamper in (
            ("drop_usage", lambda it: it.pop("empty_turn_usage", None)),
            ("mutate_model", lambda it: it["empty_turn_usage"].update({"model": "other-model"})),
            ("mutate_session", lambda it: it["empty_turn_usage"].update({"session_id": "different-session"})),
        ):
            with self.subTest(tamper_name=tamper_name):
                ht, st = self._new_env()
                rt = EmptyTurnOpenClawRunner(
                    ht, MockHarderRunner(self.fixture, self.answers),
                    raise_map={8: TrialTurnError("empty-reply", usage=make_usage("sess-empty-t"))},
                )
                ct = auto_climb.Controller(st, home=ht, runner=rt, sleep_fn=lambda _: None)
                ct._live_model_digest = lambda _tag: digest_a
                ct.start_harder_practice()
                _wait_until(lambda: ct.snapshot()["phase"] == "countdown")
                ct.pause()
                b_rec = ct.session["suite_runs"][ct.session["harder_practice"]["baseline_run_id"]]
                tamper(b_rec["items"][7])
                b_rec["record_sha256"] = auto_climb._suite_run_digest(b_rec)
                with self.assertRaises(auto_climb.Refused):
                    ct.resume()
                self.assertEqual(ct.snapshot()["phase"], "blocked")
                self.assertEqual(ct.snapshot()["failure_code"], "invalid-suite-run-ledger")
                ct.close()

        # 3. Negatives: unverified usage, wrong model/provider, selector empty-reply -> ALL fail closed.
        bad_cases = [
            ("missing_usage", 8, TrialTurnError("empty-reply")),
            ("incomplete_false", 8, TrialTurnError("empty-reply", usage=make_usage("s1", incomplete=False))),
            ("no_reply_false", 8, TrialTurnError("empty-reply", usage=make_usage("s2", no_reply=False))),
            ("zero_tokens", 8, TrialTurnError("empty-reply", usage=make_usage("s3", output_tokens=0))),
            ("extra_key", 8, TrialTurnError("empty-reply", usage=make_usage("s4", extra={"raw": "nope"}))),
            ("wrong_model", 8, TrialTurnError("empty-reply", usage=make_usage("s5", model="wrong-model"))),
            ("wrong_provider", 8, TrialTurnError("empty-reply", usage=make_usage("s6", provider="ollama-archive"))),
            ("selector_empty", 31, TrialTurnError("empty-reply", usage=make_usage("s7"))),
        ]
        for label, call_num, exc in bad_cases:
            with self.subTest(label=label):
                hb, sb = self._new_env()
                rb = EmptyTurnOpenClawRunner(hb, MockHarderRunner(self.fixture, self.answers), raise_map={call_num: exc})
                cb = auto_climb.Controller(sb, home=hb, runner=rb, sleep_fn=lambda _: None)
                cb._live_model_digest = lambda _tag: digest_a
                cb.start_harder_practice()
                _wait_until(lambda: cb.snapshot()["phase"] == "blocked")
                join_worker(cb)
                self.assertEqual(cb.snapshot()["failure_code"], "empty-reply")
                self.assertIsNone(cb.session["harder_practice"]["comparison"])
                cb.close()

        # 4. Non-OpenClawRunner mock raising empty-reply even with valid usage still fails closed.
        hn, sn = self._new_env()
        class NonOpenClawEmpty(MockHarderRunner):
            def turn(self, prompt: str):
                if len(self.calls) == 1:
                    self.calls.append(prompt)
                    raise TrialTurnError("empty-reply", usage=make_usage("s-mock"))
                return super().turn(prompt)
        rn = NonOpenClawEmpty(self.fixture, self.answers)
        cn = auto_climb.Controller(sn, home=hn, runner=rn, sleep_fn=lambda _: None)
        cn.start_harder_practice()
        _wait_until(lambda: cn.snapshot()["phase"] == "blocked")
        join_worker(cn)
        self.assertEqual(cn.snapshot()["failure_code"], "empty-reply")
        cn.close()

        # 5. Live digest drift on verified empty-reply fails closed (model-drift, item NOT scored).
        hd, sd = self._new_env()
        rd = EmptyTurnOpenClawRunner(
            hd, MockHarderRunner(self.fixture, self.answers),
            raise_map={3: TrialTurnError("empty-reply", usage=make_usage("s-drift"))},
        )
        cd = auto_climb.Controller(sd, home=hd, runner=rd, sleep_fn=lambda _: None)
        cd._live_model_digest = lambda _tag: (digest_a if rd.call_count < 3 else None)
        cd.start_harder_practice()
        _wait_until(lambda: cd.snapshot()["phase"] == "blocked")
        join_worker(cd)
        self.assertEqual(cd.snapshot()["failure_code"], "model-drift")
        run_rec = next(iter(cd.session["suite_runs"].values()))
        self.assertEqual(len(run_rec["items"]), 2)
        cd.close()

        # 6. Cancel during verified empty-reply does NOT score the cancelled attempt.
        hc, sc = self._new_env()
        cancel_ev = threading.Event()
        rc = EmptyTurnOpenClawRunner(
            hc, MockHarderRunner(self.fixture, self.answers),
            raise_map={3: TrialTurnError("empty-reply", usage=make_usage("s-cancel"))},
        )
        cc = auto_climb.Controller(sc, home=hc, runner=rc, sleep_fn=lambda _: None)
        cc._live_model_digest = lambda _tag: digest_a
        def trigger_cancel(n, _p):
            if n == 3 and not cancel_ev.is_set():
                cancel_ev.set()
                cc.pause_event.set()
                cc.cancel_event.set()
        rc.on_call = trigger_cancel
        cc.start_harder_practice()
        _wait_until(lambda: cancel_ev.is_set())
        cc.pause()
        run_rec = next(iter(cc.session["suite_runs"].values()))
        self.assertEqual(len(run_rec["items"]), 2)
        cc.close()

        # 7. Budget exhausted on turn #30 verified empty-reply -> budget-exhausted, no choice/comparison.
        hbu, sbu = self._new_env()
        now = [0.0]
        rbu = EmptyTurnOpenClawRunner(
            hbu, MockHarderRunner(self.fixture, self.answers),
            raise_map={30: TrialTurnError("empty-reply", usage=make_usage("s-b30"))},
            on_call=lambda n, _p: now.__setitem__(0, 3601.0) if n == 30 else None,
        )
        cbu = auto_climb.Controller(sbu, home=hbu, runner=rbu, clock=lambda: now[0], sleep_fn=lambda _: None)
        cbu._live_model_digest = lambda _tag: digest_a
        cbu.start_harder_practice({"max_duration_seconds": 3600})
        _wait_until(lambda: cbu.snapshot()["phase"] == "budget-exhausted")
        join_worker(cbu)
        self.assertEqual(rbu.call_count, 30)
        self.assertIsNone(cbu.session["harder_practice"]["choice"])
        self.assertIsNone(cbu.session["harder_practice"]["comparison"])
        run_rec = next(iter(cbu.session["suite_runs"].values()))
        self.assertEqual(len(run_rec["items"]), 30)
        self.assertEqual(run_rec["items"][29]["parse_status"], "empty_response")
        cbu.close()

    def test_validate_scored_item_and_tampered_resume_ledger(self) -> None:
        task = self.fixture["tasks"][0]
        sc = harder_practice.score_task_reply(task, json.dumps(self.answers[task["id"]]))
        good_item = {
            "task_id": task["id"],
            "passed": sc["exact_pass"],
            "checks": dict(sc["checks"]),
            "fields_passed": sc["fields_passed"],
            "fields_total": sc["fields_total"],
            "field_score": sc["field_score"],
            "parse_status": sc["parse_status"],
            "failure_reason": sc["failure_reason"],
        }
        self.assertTrue(harder_practice.validate_scored_item(good_item, task))

        bad_variants = [
            lambda it: it.update({"fields_passed": it["fields_passed"] - 1}),
            lambda it: it.update({"fields_total": it["fields_total"] + 1}),
            lambda it: it.update({"passed": False}),
            lambda it: it.update({"field_score": 0.5}),
            lambda it: it.update({"failure_reason": "partial"}),
            lambda it: it.update({"parse_status": "invalid_json"}),
            lambda it: it.update({"parse_status": "invalid_json", "fields_passed": 0, "passed": False, "failure_reason": "wrong_answer"}),
            lambda it: it["checks"].update({next(iter(it["checks"])): 1}),
            lambda it: it["checks"].pop(next(iter(it["checks"]))),
            lambda it: it["checks"].update({"extra_key": True}),
        ]
        for idx, mutate in enumerate(bad_variants):
            cand = copy.deepcopy(good_item)
            mutate(cand)
            self.assertFalse(harder_practice.validate_scored_item(cand, task), f"variant {idx} should fail")

        # Tampered fields_passed with recomputed record_sha256 is still rejected on resume.
        runner = MockHarderRunner(self.fixture, self.answers)
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=runner, sleep_fn=lambda _: None)
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        ctrl.pause()
        base_id = ctrl.session["harder_practice"]["baseline_run_id"]
        base_rec = ctrl.session["suite_runs"][base_id]
        base_rec["items"][0]["fields_passed"] = max(0, base_rec["items"][0]["fields_passed"] - 1)
        base_rec["record_sha256"] = auto_climb._suite_run_digest(base_rec)
        with self.assertRaisesRegex(auto_climb.Refused, "failed verification"):
            ctrl.resume()
        self.assertEqual(ctrl.snapshot()["phase"], "blocked")
        self.assertEqual(ctrl.snapshot()["failure_code"], "invalid-suite-run-ledger")
        ctrl.close()

    def test_interrupted_retest_pause_resume_corrupt_and_stop(self) -> None:
        # 1. Pause during retest after exactly 5 scored retest turns (30 base + 1 choice + 5 retest = 36).
        paused_trigger = threading.Event()
        runner = MockHarderRunner(self.fixture, self.answers)
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=runner, sleep_fn=lambda _: None)

        def pause_after_five_retest(turn_num, _prompt):
            if turn_num == 37 and not paused_trigger.is_set():
                paused_trigger.set()
                ctrl.pause_event.set()
                ctrl.cancel_event.set()

        runner.on_turn = pause_after_five_retest
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        ctrl.try_now(ctrl.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: paused_trigger.is_set())
        ctrl.pause()

        hp = ctrl.session["harder_practice"]
        self.assertTrue(hp["retest_approved"])
        self.assertTrue(hp["retest_reserved"])
        self.assertIsNotNone(hp["retest_run_id"])
        self.assertEqual(ctrl.session["budgets_used"]["completed_experiments"], 1)
        partial_rec = ctrl.session["suite_runs"][hp["retest_run_id"]]
        self.assertEqual(partial_rec["status"], "partial")
        self.assertEqual(len(partial_rec["items"]), 5)
        self.assertEqual(len(runner.calls), 37)  # 36 scored + cancelled turn 37

        # Resume continues from item index 5: only the remaining 25 retest turns run (no redo, no budget-exhausted!).
        runner.calls.clear()
        runner.on_turn = None
        ctrl.resume()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
        self.assertEqual(len(runner.calls), 25)
        self.assertEqual(ctrl.session["budgets_used"]["completed_experiments"], 1)
        cmp = ctrl.snapshot()["history"][0]["comparison"]
        self.assertEqual(sorted(cmp["gains"]), ["ex-md-01", "ex-md-02", "ex-rp-02"])
        self.assertEqual(cmp["regressions"], ["ex-ar-04"])
        self.assertEqual(cmp["delta"]["exact_passed"], 2)
        ctrl.close()

        # 2. Corrupt interrupted retest record refuses resume fail-closed (no comparison).
        for mode_label, tamper_fn, expected_code in (
            ("bad_item", lambda r: r["items"][0].update({"fields_passed": 99}), "incomplete-retest"),
            ("suite_mismatch", lambda r: r.update({"instructions_sha256": "f" * 64}), "evidence-mismatch"),
        ):
            with self.subTest(mode_label=mode_label):
                h2, s2 = self._new_env()
                trig = threading.Event()
                r2 = MockHarderRunner(self.fixture, self.answers)
                c2 = auto_climb.Controller(s2, home=h2, runner=r2, sleep_fn=lambda _: None)

                def on_t(n, _p, ev=trig, cc=c2):
                    if n == 34 and not ev.is_set():
                        ev.set()
                        cc.pause_event.set()
                        cc.cancel_event.set()

                r2.on_turn = on_t
                c2.start_harder_practice()
                _wait_until(lambda: c2.snapshot()["phase"] == "countdown")
                c2.try_now(c2.snapshot()["countdown"]["action_id"])
                _wait_until(lambda: trig.is_set())
                c2.pause()
                ret_rec = c2.session["suite_runs"][c2.session["harder_practice"]["retest_run_id"]]
                tamper_fn(ret_rec)
                ret_rec["record_sha256"] = auto_climb._suite_run_digest(ret_rec)
                with self.assertRaises(auto_climb.Refused):
                    c2.resume()
                self.assertEqual(c2.snapshot()["phase"], "blocked")
                self.assertEqual(c2.snapshot()["failure_code"], expected_code)
                self.assertIsNone(c2.session["harder_practice"]["comparison"])
                c2.close()

        # 3. Stop mid-retest ends incomplete with explicit explanation and NO paired comparison.
        h3, s3 = self._new_env()
        trig3 = threading.Event()
        r3 = MockHarderRunner(self.fixture, self.answers)
        c3 = auto_climb.Controller(s3, home=h3, runner=r3, sleep_fn=lambda _: None)

        def pause_for_stop(n, _p):
            if n == 34 and not trig3.is_set():
                trig3.set()
                c3.pause_event.set()
                c3.cancel_event.set()

        r3.on_turn = pause_for_stop
        c3.start_harder_practice()
        _wait_until(lambda: c3.snapshot()["phase"] == "countdown")
        c3.try_now(c3.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: trig3.is_set())
        c3.pause()
        c3.stop()
        snap3 = c3.snapshot()
        self.assertEqual(snap3["phase"], "stopped")
        self.assertEqual(
            snap3["stopping_reason"],
            "Harder practice stopped during retest. Attempt ended incomplete with no paired comparison.",
        )
        self.assertIsNone(c3.session["harder_practice"]["comparison"])
        self.assertEqual(snap3["history"], [])
        c3.close()

    def test_normal_start_refused_while_harder_practice_paused(self) -> None:
        runner = MockHarderRunner(self.fixture, self.answers)
        ctrl = auto_climb.Controller(self.startup, home=self.home, runner=runner, sleep_fn=lambda _: None)
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        ctrl.pause()
        self.assertEqual(ctrl.snapshot()["phase"], "paused")
        with self.assertRaisesRegex(auto_climb.Refused, "paused harder practice"):
            ctrl.start()
        self.assertEqual(ctrl.snapshot()["phase"], "paused")
        self.assertEqual(ctrl.snapshot()["mode"], "harder-practice")
        ctrl.close()

    def test_last_turn_budget_expiry_stops_without_next_phase_or_comparison(self) -> None:
        for expire_after_call, expected_calls, label in (
            (30, 30, "baseline_last_turn"),
            (31, 31, "choice_turn"),
            (61, 61, "retest_last_turn"),
        ):
            with self.subTest(label=label):
                hb, sb = self._new_env()
                now = [0.0]
                runner = MockHarderRunner(self.fixture, self.answers)

                def advance_on_call(turn_num, _prompt, target=expire_after_call, clk=now):
                    # Bump clock past 3600s envelope right after the target turn finishes scoring.
                    # Calling clock() during turn_num sets elapsed; check after turn uses clock().
                    if turn_num == target:
                        clk[0] = 3601.0

                runner.on_turn = advance_on_call
                ctrl = auto_climb.Controller(
                    sb, home=hb, runner=runner,
                    clock=lambda clk=now: clk[0], sleep_fn=lambda _: None,
                )
                ctrl.start_harder_practice({"max_duration_seconds": 3600})
                if expire_after_call == 61:
                    _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
                    ctrl.try_now(ctrl.snapshot()["countdown"]["action_id"])
                _wait_until(lambda: ctrl.snapshot()["phase"] == "budget-exhausted")
                snap = ctrl.snapshot()
                self.assertEqual(len(runner.calls), expected_calls)
                self.assertIsNone(ctrl.session["harder_practice"]["comparison"])
                self.assertEqual(snap["history"], [])
                if expire_after_call <= 31:
                    self.assertIsNone(ctrl.session["harder_practice"]["choice"])
                ctrl.close()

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
        h_mm, s_mm = self._new_env()
        mm_runner = MockHarderRunner(self.fixture, self.answers, mismatch_on_turn=2)
        ctrl_mm = auto_climb.Controller(s_mm, home=h_mm, runner=mm_runner, sleep_fn=lambda _: None)
        ctrl_mm.start_harder_practice()
        _wait_until(lambda: ctrl_mm.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_mm.snapshot()["failure_code"], "model-mismatch")
        ctrl_mm.close()

        # AGENTS.md edit mid-run fails closed and preserves owner edit
        h_ag, s_ag = self._new_env()
        agents = h_ag / ".openclaw" / "workspace" / "AGENTS.md"
        def edit_agents(turn_num, _prompt):
            if turn_num == 3:
                agents.write_text("# Owner edited mid-run!\n", encoding="utf-8")
        drift_runner = MockHarderRunner(self.fixture, self.answers, on_turn=edit_agents)
        ctrl_d = auto_climb.Controller(s_ag, home=h_ag, runner=drift_runner, sleep_fn=lambda _: None)
        ctrl_d.start_harder_practice()
        _wait_until(lambda: ctrl_d.snapshot()["phase"] == "blocked")
        self.assertEqual(ctrl_d.snapshot()["failure_code"], "config-drift")
        self.assertEqual(agents.read_text(encoding="utf-8"), "# Owner edited mid-run!\n")
        ctrl_d.close()

        # Pause during countdown + drift on resume refused cleanly
        h_pr, s_pr = self._new_env()
        pr_runner = MockHarderRunner(self.fixture, self.answers)
        ctrl_pr = auto_climb.Controller(s_pr, home=h_pr, runner=pr_runner, sleep_fn=lambda _: None)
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
