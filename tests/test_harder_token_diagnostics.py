"""Offline tests for harder-practice token and failure-mode diagnostics."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = REPO_ROOT / "runtime"
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harder_pilot.extension_verify import verify_all_extension_tasks
from argoslive import auto_climb, harder_practice
from argoslive.assistant_trial import OpenClawRunner, TrialTurnError

DIGEST_A = "sha256:" + "a" * 64
MODEL_TAG = "qwen3.8:27b"
APP_JS_PATH = RUNTIME_DIR / "argoslive" / "web" / "static" / "app.js"


class FakeStartup:
    def __init__(self, home: Path, model: str = MODEL_TAG):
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


def _make_home(td: Path) -> Path:
    ws = td / ".openclaw" / "workspace"
    ws.mkdir(parents=True)
    (td / ".openclaw" / "openclaw.json").write_text(
        json.dumps({"agents": {"defaults": {"workspace": str(ws), "model": {"primary": f"ollama/{MODEL_TAG}"}}}}),
        encoding="utf-8",
    )
    (td / ".config" / "argos-live").mkdir(parents=True)
    (td / ".config" / "argos-live" / "state.json").write_text(json.dumps({"model": MODEL_TAG}), encoding="utf-8")
    (ws / "AGENTS.md").write_text("# Baseline\n", encoding="utf-8")
    return td


def _wait_until(pred, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return
        time.sleep(0.02)
    raise AssertionError("timed out waiting for controller state")


def _wait_worker_done(ctrl: auto_climb.Controller, timeout: float = 10.0) -> None:
    w = ctrl.worker
    if w is not None:
        w.join(timeout=timeout)
        if w.is_alive():
            raise AssertionError("worker did not exit")


def _empty_usage(session_id: str, output_tokens: int, total_tokens: int | None = None) -> dict:
    return {
        "session_id": session_id,
        "provider": "ollama",
        "model": MODEL_TAG,
        "output_tokens": output_tokens,
        "total_output_tokens": output_tokens if total_tokens is None else total_tokens,
        "assistant_turns": 1,
        "incomplete_turn": True,
        "no_visible_reply": True,
        "replay_invalid": True,
    }


def _gen_usage(last_tokens: int, total_tokens: int | None = None, turns: int = 1) -> dict:
    return {
        "last_output_tokens": last_tokens,
        "total_output_tokens": last_tokens if total_tokens is None else total_tokens,
        "assistant_turns": turns,
    }


class DiagnosticOpenClawRunner(OpenClawRunner):
    def __init__(self, home: Path, fixture: dict, answers: dict):
        super().__init__(home)
        self.fixture = fixture
        self.answers = answers
        self.by_prompt = {t["prompt"]: t for t in fixture["tasks"]}
        self.expected_model = MODEL_TAG
        self.expected_provider = "ollama"
        self.model_tag = None
        self.call_count = 0
        self.choice_prompts: list[str] = []

    def _find_task(self, prompt: str) -> dict | None:
        if prompt in self.by_prompt:
            return self.by_prompt[prompt]
        for base_prompt, task in self.by_prompt.items():
            if prompt.endswith("\n\n" + base_prompt):
                return task
        return None

    def turn(self, prompt: str, timeout: float | None = None):
        self.call_count += 1
        if "ALLOWED STRATEGIES:" in prompt and "BASELINE FAILURE SUMMARY:" in prompt:
            self.choice_prompts.append(prompt)
            return {
                "text": json.dumps({
                    "strategy_id": "verify-constraints",
                    "rationale": "Separate counts show one verified empty reply, one malformed JSON, and one partial miss.",
                    "prediction": "Rechecking constraints may improve exact passes on malformed or partial items.",
                }),
                "model": MODEL_TAG,
                "provider": "ollama",
                "session_id": f"sel-{self.call_count}",
                "generation_usage": _gen_usage(95),
            }
        task = self._find_task(prompt)
        tid = task["id"]
        # Baseline: task 1 verified empty (731 tok, non-standard count!), task 2 malformed JSON, task 3 partial wrong, rest exact.
        if self.call_count == 1:
            raise TrialTurnError("empty-reply", usage=_empty_usage("sess-e1", 731, 900))
        if self.call_count == 2:
            return {
                "text": "{not valid json",
                "model": MODEL_TAG,
                "provider": "ollama",
                "session_id": "sess-malformed-2",
                "generation_usage": _gen_usage(180),
            }
        if self.call_count == 3:
            ans = copy.deepcopy(self.answers[tid])
            first_key = sorted(task["response_fields"])[0]
            ans[first_key] = 999999 if task["response_fields"][first_key] == "int" else "wrong"
            return {
                "text": json.dumps(ans),
                "model": MODEL_TAG,
                "provider": "ollama",
                "session_id": "sess-partial-3",
                "generation_usage": _gen_usage(310, 310),
            }
        # Omit generation_usage on task 4 to test unrecorded turns honestly.
        res = {
            "text": json.dumps(self.answers[tid]),
            "model": MODEL_TAG,
            "provider": "ollama",
            "session_id": f"sess-{self.call_count}",
        }
        if self.call_count != 4:
            res["generation_usage"] = _gen_usage(200)
        return res


class HarderTokenDiagnosticsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = harder_practice.load_fixture()
        self.answers = verify_all_extension_tasks()
        self.tasks_by_id = {t["id"]: t for t in self.fixture["tasks"]}

    def _new_env(self) -> tuple[Path, FakeStartup]:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        home = _make_home(Path(td.name))
        return home, FakeStartup(home)

    def test_summarize_results_separates_failure_modes_and_observed_tokens_without_budget_claims(self) -> None:
        tasks = self.fixture["tasks"][:12]
        items = [
            # 0: exact pass with generation_usage
            {"task_id": tasks[0]["id"], "passed": True, "fields_passed": 3, "fields_total": 3,
             "parse_status": "ok", "generation_usage": _gen_usage(120, 120)},
            # 1: verified empty reply (arbitrary observed token count, full valid_usage + matching assistant_session_id)
            {"task_id": tasks[1]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response", "assistant_session_id": "s-e",
             "empty_turn_usage": _empty_usage("s-e", 1537, 2000)},
            # 2: fabricated counter-only empty reply (missing session_id/provider/model/replay_invalid) -> unverified!
            {"task_id": tasks[2]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response", "assistant_session_id": "s-fab",
             "empty_turn_usage": {"output_tokens": 999, "total_output_tokens": 999, "assistant_turns": 1, "incomplete_turn": True, "no_visible_reply": True}},
            # 3: session_id mismatch on empty reply -> unverified!
            {"task_id": tasks[3]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response", "assistant_session_id": "s-real",
             "empty_turn_usage": _empty_usage("s-other", 888, 888)},
            # 4: missing assistant_session_id on empty reply -> unverified!
            {"task_id": tasks[4]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response",
             "empty_turn_usage": _empty_usage("s-nosid", 777, 777)},
            # 5: conflicting simultaneous empty_turn_usage + generation_usage on empty reply -> unverified, neither counted!
            {"task_id": tasks[5]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response", "assistant_session_id": "s-both",
             "empty_turn_usage": _empty_usage("s-both", 666, 666),
             "generation_usage": _gen_usage(555, 555)},
            # 6: malformed JSON with generation_usage
            {"task_id": tasks[6]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "invalid_json", "generation_usage": _gen_usage(410, 410)},
            # 7: multiple JSON blocks (malformed) with invalid/extra-key generation_usage -> unrecorded
            {"task_id": tasks[7]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "multiple_json_blocks",
             "generation_usage": {"last_output_tokens": 100, "total_output_tokens": 100, "assistant_turns": 1, "extra": 1}},
            # 8: wrong_answer JSON (0 passed) with no usage -> unrecorded (legacy)
            {"task_id": tasks[8]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "ok"},
            # 9: partial JSON (1 passed) with valid generation_usage
            {"task_id": tasks[9]["id"], "passed": False, "fields_passed": 1, "fields_total": 3,
             "parse_status": "ok", "generation_usage": _gen_usage(250, 300, 2)},
            # 10: conflicting empty_turn_usage on non-empty ok item -> NOT added to observed_tokens!
            {"task_id": tasks[10]["id"], "passed": True, "fields_passed": 3, "fields_total": 3,
             "parse_status": "ok", "assistant_session_id": "s-nonempty",
             "empty_turn_usage": _empty_usage("s-nonempty", 444, 444),
             "generation_usage": _gen_usage(333, 333)},
            # 11: empty_turn_usage with extra fabricated field -> unverified!
            {"task_id": tasks[11]["id"], "passed": False, "fields_passed": 0, "fields_total": 3,
             "parse_status": "empty_response", "assistant_session_id": "s-extra",
             "empty_turn_usage": {**_empty_usage("s-extra", 222, 222), "extra": True}},
        ]

        summary = harder_practice.summarize_results(items, self.tasks_by_id)
        ov = summary["overall"]
        # Existing keys unchanged
        self.assertEqual(ov["exact_passed"], 2)
        self.assertEqual(ov["total_tasks"], 12)
        self.assertEqual(ov["parse_errors"], 8)  # 6 empty + 1 invalid_json + 1 multiple_json_blocks
        self.assertEqual(ov["multi_json_blocks"], 1)
        # New separated counts (stable field names)
        self.assertEqual(ov["verified_empty_replies"], 1)
        self.assertEqual(ov["unverified_empty_replies"], 5)
        self.assertEqual(ov["malformed_replies"], 2)
        self.assertEqual(ov["wrong_replies"], 2)
        self.assertEqual(ov["wrong_answer_replies"], 1)
        self.assertEqual(ov["partial_replies"], 1)
        # Observed output tokens ONLY from valid non-conflicting records (items 0, 1, 6, 9)
        self.assertEqual(ov["observed_tokens"], {
            "observed_turns": 4,
            "unrecorded_turns": 8,
            "last_call_output_tokens_sum": 120 + 1537 + 410 + 250,
            "last_call_output_tokens_max": 1537,
            "total_output_tokens_sum": 120 + 2000 + 410 + 300,
            "empty_observed_count": 1,
            "empty_last_call_output_tokens_sum": 1537,
            "empty_last_call_output_tokens_max": 1537,
            "empty_total_output_tokens_sum": 2000,
        })

        # Legacy records with zero usage counters (including empty_response) remain compatible and report unrecorded (None).
        old_items = [
            {"task_id": tasks[0]["id"], "passed": True, "fields_passed": 3, "fields_total": 3, "parse_status": "ok"},
            {"task_id": tasks[1]["id"], "passed": False, "fields_passed": 0, "fields_total": 3, "parse_status": "invalid_json"},
            {"task_id": tasks[2]["id"], "passed": False, "fields_passed": 0, "fields_total": 3, "parse_status": "empty_response"},
        ]
        old_ov = harder_practice.summarize_results(old_items, self.tasks_by_id)["overall"]
        self.assertEqual(old_ov["verified_empty_replies"], 0)
        self.assertEqual(old_ov["unverified_empty_replies"], 1)
        self.assertEqual(old_ov["malformed_replies"], 1)
        self.assertEqual(old_ov["observed_tokens"]["observed_turns"], 0)
        self.assertEqual(old_ov["observed_tokens"]["unrecorded_turns"], 3)
        self.assertIsNone(old_ov["observed_tokens"]["last_call_output_tokens_sum"])
        self.assertIsNone(old_ov["observed_tokens"]["empty_last_call_output_tokens_max"])

        # Selector prompt exposes separated counts + observed tokens and makes no fixed-limit/exhaustion claims.
        prompt = harder_practice.build_choice_prompt(summary)
        for token in ("verified_empty_replies", "malformed_replies", "wrong_replies", "observed_tokens", "1537", "Do not assume a fixed token limit"):
            self.assertIn(token, prompt)
        low = prompt.lower()
        for forbidden in ("4096", "2048", "hit the limit", "output cap", "budget exhausted", "truncated at"):
            self.assertNotIn(forbidden, low)

    def test_auto_climb_persists_usage_updates_selector_and_validates_on_resume(self) -> None:
        home, startup = self._new_env()
        runner = DiagnosticOpenClawRunner(home, self.fixture, self.answers)
        ctrl = auto_climb.Controller(startup, home=home, runner=runner, sleep_fn=lambda _: None)
        ctrl._live_model_digest = lambda _tag: DIGEST_A
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")

        # Selector received separated counts and non-hardcoded observed token counts.
        self.assertEqual(len(runner.choice_prompts), 1)
        cp = runner.choice_prompts[0]
        self.assertIn('"verified_empty_replies": 1', cp)
        self.assertIn('"malformed_replies": 1', cp)
        self.assertIn('"wrong_replies": 1', cp)
        self.assertIn('"empty_last_call_output_tokens_max": 731', cp)
        self.assertIn('"unrecorded_turns": 1', cp)
        self.assertNotIn("4096", cp)

        # Baseline summary exposed on snapshot for operator countdown view.
        base_ov = ctrl.snapshot()["harder_practice"]["baseline_summary"]["overall"]
        self.assertEqual(base_ov["verified_empty_replies"], 1)
        self.assertEqual(base_ov["malformed_replies"], 1)
        self.assertEqual(base_ov["wrong_replies"], 1)
        self.assertEqual(base_ov["observed_tokens"]["observed_turns"], 29)
        self.assertEqual(base_ov["observed_tokens"]["unrecorded_turns"], 1)

        ctrl.try_now(ctrl.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
        _wait_worker_done(ctrl)

        snap = ctrl.snapshot()
        reason = snap["stopping_reason"]
        self.assertIn("1 verified empty, 1 malformed, 1 wrong", reason)
        self.assertNotIn("4096", reason)
        self.assertNotIn("exhaust", reason.lower())

        base_id = snap["harder_practice"]["baseline_run_id"]
        base_items = snap["suite_runs"][base_id]["items"]
        self.assertEqual(base_items[0]["empty_turn_usage"]["output_tokens"], 731)
        self.assertEqual(base_items[1]["generation_usage"]["last_output_tokens"], 180)
        self.assertNotIn("generation_usage", base_items[3])  # unrecorded turn stays unrecorded
        ctrl.close()

        # Tampered/conflicting usage records on resume ALL fail closed; legacy record without generation_usage passes.
        resume_cases = [
            ("neg_gen_usage", lambda items: items[1].update({"generation_usage": {"last_output_tokens": -5, "total_output_tokens": 1, "assistant_turns": 1}})),
            ("both_usages_on_empty", lambda items: items[0].update({"generation_usage": _gen_usage(10)})),
            ("gen_usage_on_empty", lambda items: (items[0].pop("empty_turn_usage", None), items[0].update({"generation_usage": _gen_usage(10)}))),
            ("empty_usage_on_non_empty", lambda items: items[4].update({"empty_turn_usage": _empty_usage(items[4]["assistant_session_id"], 50)})),
            ("empty_session_mismatch", lambda items: items[0]["empty_turn_usage"].update({"session_id": "wrong-session"})),
        ]
        for label, mutate in resume_cases:
            with self.subTest(label=label):
                h2, s2 = self._new_env()
                r2 = DiagnosticOpenClawRunner(h2, self.fixture, self.answers)
                c2 = auto_climb.Controller(s2, home=h2, runner=r2, sleep_fn=lambda _: None)
                c2._live_model_digest = lambda _tag: DIGEST_A
                c2.start_harder_practice()
                _wait_until(lambda: c2.snapshot()["phase"] == "countdown")
                c2.pause()
                b_rec = c2.session["suite_runs"][c2.session["harder_practice"]["baseline_run_id"]]
                mutate(b_rec["items"])
                b_rec["record_sha256"] = auto_climb._suite_run_digest(b_rec)
                with self.assertRaises(auto_climb.Refused):
                    c2.resume()
                self.assertEqual(c2.snapshot()["phase"], "blocked")
                self.assertEqual(c2.snapshot()["failure_code"], "invalid-suite-run-ledger")
                c2.close()

        # Legacy record missing generation_usage on normal items still resumes cleanly.
        h3, s3 = self._new_env()
        r3 = DiagnosticOpenClawRunner(h3, self.fixture, self.answers)
        c3 = auto_climb.Controller(s3, home=h3, runner=r3, sleep_fn=lambda _: None)
        c3._live_model_digest = lambda _tag: DIGEST_A
        c3.start_harder_practice()
        _wait_until(lambda: c3.snapshot()["phase"] == "countdown")
        c3.pause()
        b_rec3 = c3.session["suite_runs"][c3.session["harder_practice"]["baseline_run_id"]]
        for it in b_rec3["items"][1:]:
            it.pop("generation_usage", None)
        b_rec3["record_sha256"] = auto_climb._suite_run_digest(b_rec3)
        c3.resume()
        _wait_until(lambda: c3.snapshot()["phase"] == "countdown")
        self.assertEqual(c3.snapshot()["harder_practice"]["baseline_summary"]["overall"]["observed_tokens"]["observed_turns"], 1)
        c3.stop()
        c3.close()

    def test_app_js_operator_diagnostics_helpers(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node runtime unavailable")
        app_js = APP_JS_PATH.read_text(encoding="utf-8")
        start = app_js.index("function harderFailureBreakdown(")
        end = app_js.index("function renderAutoClimb()")
        snippet = app_js[start:end]

        script = snippet + "\n" + r"""
const validEU = {
  session_id: 'sess-e1',
  provider: 'ollama',
  model: 'qwen3.8:27b',
  output_tokens: 731,
  total_output_tokens: 900,
  assistant_turns: 1,
  incomplete_turn: true,
  no_visible_reply: true,
  replay_invalid: true,
};
const validGU = (last) => ({ last_output_tokens: last, total_output_tokens: last, assistant_turns: 1 });
const out = {
  full: harderFailureBreakdown({
    total_tasks: 30,
    verified_empty_replies: 1,
    unverified_empty_replies: 0,
    malformed_replies: 2,
    wrong_replies: 3,
    observed_tokens: {
      observed_turns: 29,
      unrecorded_turns: 1,
      last_call_output_tokens_max: 731,
      total_output_tokens_sum: 8420,
      empty_observed_count: 1,
      empty_last_call_output_tokens_max: 731,
    },
  }),
  old_no_usage: harderFailureBreakdown({
    total_tasks: 30,
    verified_empty_replies: 0,
    malformed_replies: 1,
    wrong_replies: 2,
    observed_tokens: { observed_turns: 0, unrecorded_turns: 30 },
  }),
  legacy_empty: harderFailureBreakdown({ exact_passed: 20, total_tasks: 30 }),
  rc_empty: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response',
    reply: { session_id: 'sess-e1' }, empty_turn_usage: validEU }),
  rc_empty_counter_only: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response',
    reply: { session_id: 'sess-e1' }, empty_turn_usage: { incomplete_turn: true, no_visible_reply: true, output_tokens: 731 } }),
  rc_empty_sid_mismatch: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response',
    reply: { session_id: 'sess-other' }, empty_turn_usage: validEU }),
  rc_empty_no_reply_sid: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response',
    empty_turn_usage: validEU }),
  rc_empty_conflict: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response',
    reply: { session_id: 'sess-e1' }, empty_turn_usage: validEU, generation_usage: validGU(50) }),
  rc_empty_unrec: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'empty_response' }),
  rc_malformed: autoClimbReceipt({ fields_passed: 0, fields_total: 4, passed: false, parse_status: 'invalid_json',
    generation_usage: validGU(180) }),
  rc_partial: autoClimbReceipt({ fields_passed: 2, fields_total: 4, passed: false, parse_status: 'ok',
    generation_usage: validGU(310) }),
  rc_partial_conflict: autoClimbReceipt({ fields_passed: 2, fields_total: 4, passed: false, parse_status: 'ok',
    reply: { session_id: 'sess-e1' }, empty_turn_usage: validEU, generation_usage: validGU(310) }),
  rc_gu_extra: autoClimbReceipt({ fields_passed: 2, fields_total: 4, passed: false, parse_status: 'ok',
    generation_usage: { last_output_tokens: 310, total_output_tokens: 310, assistant_turns: 1, extra: 1 } }),
  rc_legacy: autoClimbReceipt({ fields_passed: 2, fields_total: 4, passed: false, parse_status: 'ok' }),
};
console.log(JSON.stringify(out));
"""
        proc = subprocess.run([node, "-e", script], capture_output=True, text=True, encoding="utf-8", check=True)
        res = json.loads(proc.stdout)
        self.assertEqual(res["full"], "1 verified empty, 2 malformed, 3 wrong · observed output tokens: 29/30 turns, max 731, total 8420, empty-reply max 731")
        self.assertEqual(res["old_no_usage"], "0 verified empty, 1 malformed, 2 wrong · observed output tokens: unrecorded")
        self.assertEqual(res["legacy_empty"], "")
        self.assertEqual(res["rc_empty"], "Verified empty (0/4, 731 out tok)")
        self.assertEqual(res["rc_empty_counter_only"], "Empty reply (0/4 · unrecorded tokens)")
        self.assertEqual(res["rc_empty_sid_mismatch"], "Empty reply (0/4 · unrecorded tokens)")
        self.assertEqual(res["rc_empty_no_reply_sid"], "Empty reply (0/4 · unrecorded tokens)")
        self.assertEqual(res["rc_empty_conflict"], "Empty reply (0/4 · unrecorded tokens)")
        self.assertEqual(res["rc_empty_unrec"], "Empty reply (0/4 · unrecorded tokens)")
        self.assertEqual(res["rc_malformed"], "Malformed (0/4 · invalid json) · 180 out tok")
        self.assertEqual(res["rc_partial"], "2/4 fields · 310 out tok")
        self.assertEqual(res["rc_partial_conflict"], "2/4 fields")
        self.assertEqual(res["rc_gu_extra"], "2/4 fields")
        self.assertEqual(res["rc_legacy"], "2/4 fields")
        for text in res.values():
            low = text.lower()
            for forbidden in ("4096", "2048", "exhaust", "limit", "truncat"):
                self.assertNotIn(forbidden, low)

    def test_python_311_syntax_compatible(self) -> None:
        for path in (
            RUNTIME_DIR / "argoslive" / "harder_practice.py",
            RUNTIME_DIR / "argoslive" / "auto_climb.py",
            REPO_ROOT / "tests" / "test_harder_token_diagnostics.py",
        ):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
