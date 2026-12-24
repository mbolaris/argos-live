"""Offline tests for bounded public failure_context in harder-practice turns."""

from __future__ import annotations

import ast
import copy
import json
from pathlib import Path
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

EXPECTED_CONTEXT_KEYS = frozenset({"suite", "suite_version", "run_id", "item_id", "category"})
DIGEST_A = "sha256:" + "a" * 64
MODEL_TAG = "qwen3.8:27b"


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
    worker = ctrl.worker
    if worker is not None:
        worker.join(timeout=timeout)
        if worker.is_alive():
            raise AssertionError("worker thread did not exit")


def _make_empty_usage(session_id: str) -> dict:
    return {
        "session_id": session_id,
        "provider": "ollama",
        "model": MODEL_TAG,
        "output_tokens": 4096,
        "total_output_tokens": 4096,
        "assistant_turns": 1,
        "incomplete_turn": True,
        "no_visible_reply": True,
        "replay_invalid": True,
    }


class RecordingOpenClawRunner(OpenClawRunner):
    def __init__(self, home: Path, fixture: dict, answers: dict, *,
                 raise_on_call: dict[int, Exception] | None = None,
                 on_call=None):
        super().__init__(home)
        self.fixture = fixture
        self.answers = answers
        self.by_prompt = {t["prompt"]: t for t in fixture["tasks"]}
        self.expected_model = MODEL_TAG
        self.expected_provider = "ollama"
        self.model_tag = None
        self.raise_on_call = raise_on_call or {}
        self.on_call = on_call
        self.call_count = 0
        self.observed_contexts: list[dict] = []
        self.set_calls: list[dict] = []

    def set_failure_context(self, *, suite, suite_version, run_id, item_id, category):
        super().set_failure_context(
            suite=suite, suite_version=suite_version, run_id=run_id,
            item_id=item_id, category=category,
        )
        self.set_calls.append(dict(self.failure_context))

    def _find_task(self, prompt: str) -> dict | None:
        if prompt in self.by_prompt:
            return self.by_prompt[prompt]
        for base_prompt, task in self.by_prompt.items():
            if prompt.endswith("\n\n" + base_prompt):
                return task
        return None

    def turn(self, prompt: str, timeout: float | None = None):
        self.call_count += 1
        # Snapshot exactly what _record_turn_failure() would read if CLI exited during this turn.
        self.observed_contexts.append(copy.deepcopy(self.failure_context))
        if self.on_call:
            self.on_call(self.call_count)
        if self.call_count in self.raise_on_call:
            raise self.raise_on_call[self.call_count]
        if "ALLOWED STRATEGIES:" in prompt and "BASELINE FAILURE SUMMARY:" in prompt:
            return {
                "text": json.dumps({
                    "strategy_id": "verify-constraints",
                    "rationale": "One baseline miss involved an incomplete reply.",
                    "prediction": "Rechecking constraints may recover the miss.",
                }),
                "model": MODEL_TAG,
                "provider": "ollama",
                "session_id": f"sel-{self.call_count}",
            }
        task = self._find_task(prompt)
        if task is None:
            raise AssertionError("unexpected prompt")
        return {
            "text": json.dumps(self.answers[task["id"]]),
            "model": MODEL_TAG,
            "provider": "ollama",
            "session_id": f"sess-{self.call_count}",
        }


class HarderFailureContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = harder_practice.load_fixture()
        self.answers = verify_all_extension_tasks()

    def _new_env(self) -> tuple[Path, FakeStartup]:
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        home = _make_home(Path(td.name))
        return home, FakeStartup(home)

    def test_baseline_retest_and_empty_reply_record_whitelisted_context_and_clear_for_selector(self) -> None:
        home, startup = self._new_env()
        runner = RecordingOpenClawRunner(
            home, self.fixture, self.answers,
            raise_on_call={
                8: TrialTurnError("empty-reply", usage=_make_empty_usage("sess-empty-8")),
                34: TrialTurnError("empty-reply", usage=_make_empty_usage("sess-empty-34")),
            },
        )
        # Seed stale context before starting to confirm selector and turns never leak it.
        runner.failure_context = {"suite": "stale", "suite_version": "0", "run_id": "old", "item_id": "old-1", "category": "old"}
        ctrl = auto_climb.Controller(startup, home=home, runner=runner, sleep_fn=lambda _: None)
        ctrl._live_model_digest = lambda _tag: DIGEST_A
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        # Context must be cleared while waiting in countdown after selector turn.
        self.assertEqual(runner.failure_context, {})
        ctrl.try_now(ctrl.snapshot()["countdown"]["action_id"])
        _wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
        _wait_worker_done(ctrl)

        self.assertEqual(runner.call_count, 61)
        self.assertEqual(len(runner.observed_contexts), 61)
        self.assertEqual(len(runner.set_calls), 60)  # 30 baseline + 30 retest (never selector)
        self.assertEqual(runner.failure_context, {})

        hp = ctrl.session["harder_practice"]
        base_id = hp["baseline_run_id"]
        ret_id = hp["retest_run_id"]
        base_tasks = self.fixture["tasks"]

        # Baseline 0..29
        for idx, task in enumerate(base_tasks):
            ctx = runner.observed_contexts[idx]
            self.assertEqual(set(ctx), EXPECTED_CONTEXT_KEYS)
            self.assertEqual(ctx, {
                "suite": self.fixture["suite"],
                "suite_version": self.fixture["version"],
                "run_id": base_id,
                "item_id": task["id"],
                "category": task["category"],
            })

        # Selector turn (#31 -> index 30) MUST see empty context (no stale baseline item data).
        self.assertEqual(runner.observed_contexts[30], {})

        # Retest 31..60
        for idx, task in enumerate(base_tasks):
            ctx = runner.observed_contexts[31 + idx]
            self.assertEqual(set(ctx), EXPECTED_CONTEXT_KEYS)
            self.assertEqual(ctx, {
                "suite": self.fixture["suite"],
                "suite_version": self.fixture["version"],
                "run_id": ret_id,
                "item_id": task["id"],
                "category": task["category"],
            })

        # Confirm scoring and empty_response behavior preserved verbatim.
        b8 = ctrl.session["suite_runs"][base_id]["items"][7]
        r3 = ctrl.session["suite_runs"][ret_id]["items"][2]
        self.assertEqual(b8["parse_status"], "empty_response")
        self.assertEqual(r3["parse_status"], "empty_response")
        self.assertEqual(b8["assistant_session_id"], "sess-empty-8")
        self.assertEqual(r3["assistant_session_id"], "sess-empty-34")
        ctrl.close()

    def test_stale_context_cleared_when_resuming_straight_to_selector(self) -> None:
        home, startup = self._new_env()
        runner = RecordingOpenClawRunner(
            home, self.fixture, self.answers,
            raise_on_call={8: TrialTurnError("empty-reply", usage=_make_empty_usage("sess-empty-sel"))},
        )
        ctrl = auto_climb.Controller(startup, home=home, runner=runner, sleep_fn=lambda _: None)
        ctrl._live_model_digest = lambda _tag: DIGEST_A

        cancel_ev = threading.Event()
        def pause_before_selector(n):
            if n == 31 and not cancel_ev.is_set():
                cancel_ev.set()
                ctrl.pause_event.set()
                ctrl.cancel_event.set()
        runner.on_call = pause_before_selector
        ctrl.start_harder_practice()
        _wait_until(lambda: cancel_ev.is_set())
        ctrl.pause()

        # Simulate stale context left on a reused runner before resuming straight to selector.
        runner.failure_context = {"suite": "stale", "suite_version": "0", "run_id": "stale", "item_id": "ex-stale", "category": "stale"}
        runner.on_call = None
        ctrl.resume()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "countdown")
        self.assertEqual(runner.observed_contexts[-1], {})
        self.assertEqual(runner.failure_context, {})
        ctrl.stop()
        ctrl.close()

    def test_context_cleared_on_exception_cancel_timeout_drift_and_invalid_context_value(self) -> None:
        # 1. Unhandled exception inside turn
        h1, s1 = self._new_env()
        r1 = RecordingOpenClawRunner(h1, self.fixture, self.answers, raise_on_call={2: RuntimeError("boom")})
        c1 = auto_climb.Controller(s1, home=h1, runner=r1, sleep_fn=lambda _: None)
        c1._live_model_digest = lambda _tag: DIGEST_A
        c1.start_harder_practice()
        _wait_until(lambda: c1.snapshot()["phase"] == "blocked")
        _wait_worker_done(c1)
        self.assertEqual(r1.observed_contexts[1]["item_id"], self.fixture["tasks"][1]["id"])
        self.assertEqual(r1.failure_context, {})
        c1.close()

        # 2. Cancelled turn
        h2, s2 = self._new_env()
        r2 = RecordingOpenClawRunner(h2, self.fixture, self.answers, raise_on_call={2: TrialTurnError("cancelled")})
        c2 = auto_climb.Controller(s2, home=h2, runner=r2, sleep_fn=lambda _: None)
        c2._live_model_digest = lambda _tag: DIGEST_A
        c2.start_harder_practice()
        _wait_until(lambda: c2.snapshot()["phase"] == "blocked")
        _wait_worker_done(c2)
        self.assertEqual(r2.observed_contexts[1]["item_id"], self.fixture["tasks"][1]["id"])
        self.assertEqual(r2.failure_context, {})
        c2.close()

        # 3. Turn timeout hitting budget exhaustion
        h3, s3 = self._new_env()
        now = [0.0]
        r3 = RecordingOpenClawRunner(
            h3, self.fixture, self.answers,
            raise_on_call={2: TrialTurnError("turn-timeout")},
            on_call=lambda n: now.__setitem__(0, 3601.0) if n == 2 else None,
        )
        c3 = auto_climb.Controller(s3, home=h3, runner=r3, clock=lambda: now[0], sleep_fn=lambda _: None)
        c3._live_model_digest = lambda _tag: DIGEST_A
        c3.start_harder_practice({"max_duration_seconds": 3600})
        _wait_until(lambda: c3.snapshot()["phase"] == "budget-exhausted")
        _wait_worker_done(c3)
        self.assertEqual(r3.observed_contexts[1]["item_id"], self.fixture["tasks"][1]["id"])
        self.assertEqual(r3.failure_context, {})
        c3.close()

        # 4. Drift discovered right after verified empty-reply
        h4, s4 = self._new_env()
        r4 = RecordingOpenClawRunner(
            h4, self.fixture, self.answers,
            raise_on_call={2: TrialTurnError("empty-reply", usage=_make_empty_usage("sess-drift"))},
        )
        c4 = auto_climb.Controller(s4, home=h4, runner=r4, sleep_fn=lambda _: None)
        c4._live_model_digest = lambda _tag: (DIGEST_A if r4.call_count < 2 else None)
        c4.start_harder_practice()
        _wait_until(lambda: c4.snapshot()["phase"] == "blocked")
        _wait_worker_done(c4)
        self.assertEqual(c4.snapshot()["failure_code"], "model-drift")
        self.assertEqual(r4.observed_contexts[1]["item_id"], self.fixture["tasks"][1]["id"])
        self.assertEqual(r4.failure_context, {})
        c4.close()

        # 5. Invalid whitelist character rejected by OpenClawRunner.set_failure_context fails closed and clears stale context.
        h5, s5 = self._new_env()
        r5 = RecordingOpenClawRunner(h5, self.fixture, self.answers)
        r5.failure_context = {"suite": "stale"}
        c5 = auto_climb.Controller(s5, home=h5, runner=r5, sleep_fn=lambda _: None)
        c5._live_model_digest = lambda _tag: DIGEST_A
        bad_fixture = copy.deepcopy(self.fixture)
        bad_fixture["tasks"][0]["id"] = "ex-bad id with spaces"
        orig_load = harder_practice.load_fixture
        harder_practice.load_fixture = lambda _path=None: bad_fixture
        try:
            c5.start_harder_practice()
            _wait_until(lambda: c5.snapshot()["phase"] == "blocked")
            _wait_worker_done(c5)
        finally:
            harder_practice.load_fixture = orig_load
        self.assertEqual(r5.call_count, 0)
        self.assertEqual(r5.failure_context, {})
        c5.close()

    def test_non_openclaw_runner_does_not_call_set_failure_context(self) -> None:
        home, startup = self._new_env()
        class NonOpenClaw:
            expected_model = MODEL_TAG
            def __init__(self, fixture, answers):
                self.by_prompt = {t["prompt"]: t for t in fixture["tasks"]}
                self.answers = answers
                self.set_called = False
            def set_failure_context(self, **kwargs):
                self.set_called = True
            def turn(self, prompt: str):
                if "ALLOWED STRATEGIES:" in prompt:
                    return json.dumps({"strategy_id": "verify-constraints", "rationale": "r", "prediction": "p"})
                return json.dumps(self.answers[self.by_prompt[prompt]["id"]])

        runner = NonOpenClaw(self.fixture, self.answers)
        ctrl = auto_climb.Controller(startup, home=home, runner=runner, sleep_fn=lambda _: None)
        ctrl.start_harder_practice()
        _wait_until(lambda: ctrl.snapshot()["phase"] == "options-exhausted")
        _wait_worker_done(ctrl)
        self.assertFalse(runner.set_called)
        ctrl.close()

    def test_python_311_syntax_compatible(self) -> None:
        for path in (
            RUNTIME_DIR / "argoslive" / "auto_climb.py",
            REPO_ROOT / "tests" / "test_harder_failure_context.py",
        ):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
