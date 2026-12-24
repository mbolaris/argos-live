"""Independent Linux subprocess validation for practice_recovery.RecoveryObserver.

Exercises OpenClawRunner._embedded_turn() against a real synthetic local CLI
process (no mocked sleep or communicate()) to check retry-marker detection,
cumulative stderr observation, session/provider binding, timing tolerances, and
exit-only unknown-timing controls.
"""

from __future__ import annotations

import ast
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import textwrap
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DIR = REPO_ROOT / "runtime"
if str(RUNTIME_DIR) not in sys.path:
    sys.path.insert(0, str(RUNTIME_DIR))

from argoslive import assistant_trial
from argoslive.assistant_trial import OpenClawRunner, TrialTurnError
from argoslive.practice_recovery import RecoveryObserver

MODEL_TAG = "qwen3.8:27b"

FAKE_CLI_SOURCE = textwrap.dedent(
    """\
    #!/usr/bin/env python3
    import json
    import sys
    import time

    args = sys.argv[1:]
    session_id = args[args.index("--session-id") + 1]
    spec = json.loads(args[args.index("--message") + 1])
    model = spec["model"]

    if spec.get("pre_sleep", 0) > 0:
        time.sleep(spec["pre_sleep"])

    for ev in spec.get("events", []):
        if ev.get("delay_before", 0) > 0:
            time.sleep(ev["delay_before"])
        kind = ev.get("kind", "reasoning-only assistant turn")
        sid = ev.get("session_id", session_id)
        provider = ev.get("provider", f"ollama/{model}")
        run_id = ev.get("run_id", "run-1")
        idx = ev.get("index", 1)
        total = ev.get("total", 2 if kind == "reasoning-only assistant turn" else 1)
        stop = ev.get("stop_reason")
        stop_part = f" stopReason={stop}" if stop else ""
        suffix = "" if ev.get("no_newline") else "\\n"
        line = (
            f"[agent/embedded] {kind} detected: "
            f"runId={run_id} sessionId={sid} provider={provider}"
            f"{stop_part} \\u2014 retrying {idx}/{total} "
            f"with visible-answer continuation{suffix}"
        ).encode("utf-8")
        sys.stderr.buffer.write(line)
        sys.stderr.buffer.flush()

    if spec.get("post_sleep", 0) > 0:
        time.sleep(spec["post_sleep"])

    if spec.get("stdout_kind") == "reasoning_only_stop":
        payload = {
            "ok": True,
            "status": "ok",
            "result": {
                "payloads": [{"text": ""}],
                "meta": {
                    "finalAssistantVisibleText": "",
                    "finalAssistantMessageRawText": "",
                    "aborted": False,
                    "replayInvalid": True,
                    "error": {"kind": "incomplete_turn"},
                    "agentMeta": {
                        "sessionId": session_id,
                        "provider": "ollama",
                        "model": model,
                        "assistantTurns": 2,
                        "usage": {"output": 8184},
                        "lastCallUsage": {"output": 4096},
                    },
                    "agentTerminal": {
                        "version": 1,
                        "lastMessageRole": "assistant",
                        "finalTextState": "reasoning_only",
                        "lastAssistantStopReason": "length",
                    },
                },
            },
        }
    else:
        payload = {
            "ok": True,
            "status": "ok",
            "result": {
                "payloads": [{"text": "synthetic ok reply"}],
                "meta": {
                    "agentMeta": {
                        "sessionId": session_id,
                        "provider": "ollama",
                        "model": model,
                        "assistantTurns": spec.get("assistant_turns", 2),
                        "usage": {"output": 300},
                        "lastCallUsage": {"output": 150},
                    },
                },
            },
        }

    sys.stdout.buffer.write(json.dumps(payload).encode("utf-8"))
    sys.stdout.buffer.flush()
    """
)


def _setup_env(td: Path) -> tuple[Path, Path, Path, Path]:
    home = td / "home"
    ws = home / ".openclaw" / "workspace"
    ws.mkdir(parents=True)
    cfg = home / ".openclaw" / "openclaw.json"
    cfg.write_text(
        json.dumps({"agents": {"defaults": {"workspace": str(ws), "model": {"primary": f"ollama/{MODEL_TAG}"}}}}),
        encoding="utf-8",
    )
    (home / ".config" / "argos-live").mkdir(parents=True)
    (home / ".config" / "argos-live" / "state.json").write_text(
        json.dumps({"model": MODEL_TAG}), encoding="utf-8",
    )
    (ws / "AGENTS.md").write_text("# Baseline\n", encoding="utf-8")
    cli = td / "fake-openclaw"
    cli.write_text(FAKE_CLI_SOURCE, encoding="utf-8")
    cli.chmod(stat.S_IRWXU)
    return home, cfg, ws, cli


def _make_runner(home: Path, cli: Path, *, suite: str = "extension") -> OpenClawRunner:
    runner = OpenClawRunner(home, executable=str(cli))
    runner.expected_provider = "ollama"
    runner.expected_model = MODEL_TAG
    runner.failure_context = {
        "suite": suite,
        "suite_version": "argos-harder-extension/1.0.0",
        "run_id": "test-run-1",
        "item_id": "ex-ar-01",
        "category": "advanced_reasoning",
    }
    return runner


class RecoveryClockUnitTests(unittest.TestCase):
    def test_python_311_syntax_compatible(self) -> None:
        ast.parse(
            Path(__file__).read_text(encoding="utf-8"),
            filename=str(Path(__file__)),
            feature_version=(3, 11),
        )

    def test_observer_direct_controls(self) -> None:
        sid = "11111111-1111-1111-1111-111111111111"
        other = "22222222-2222-2222-2222-222222222222"
        line = (
            f"[agent/embedded] reasoning-only assistant turn detected: "
            f"runId=r1 sessionId={sid} provider=ollama/{MODEL_TAG} "
            f"stopReason=length \u2014 retrying 1/2 with visible-answer continuation\n"
        ).encode("utf-8")
        foreign = line.replace(sid.encode(), other.encode())

        # Foreign marker does not latch first_seen; real marker latches once.
        obs = RecoveryObserver(sid, MODEL_TAG)
        obs.observe(foreign, 10.0)
        self.assertIsNone(obs.first_seen)
        obs.observe(foreign + line, 10.4)
        self.assertEqual(obs.first_seen[1], 10.4)
        obs.observe(foreign + line, 11.0)
        self.assertEqual(obs.first_seen[1], 10.4)
        self.assertEqual(obs.finish(foreign + line, 11.25), {
            "retries": 1, "reason": "reasoning_only", "recovery_ms": 850,
        })

        # Non-positive delta or unobserved marker keeps recovery_ms None.
        self.assertIsNone(obs.finish(line, 10.4)["recovery_ms"])
        self.assertIsNone(obs.finish(line, 10.0)["recovery_ms"])
        obs_exit = RecoveryObserver(sid, MODEL_TAG)
        self.assertEqual(obs_exit.finish(line, 12.0), {
            "retries": 1, "reason": "reasoning_only", "recovery_ms": None,
        })

        # Sequence / runId validation rejects contradictory retry pairs.
        bad_seq = (
            f"[agent/embedded] reasoning-only assistant turn detected: "
            f"runId=r1 sessionId={sid} provider=ollama/{MODEL_TAG} "
            f"\u2014 retrying 2/2 with visible-answer continuation\n"
        ).encode("utf-8")
        self.assertIsNone(obs_exit.finish(bad_seq, 12.0))
        diff_run = line + line.replace(b"runId=r1", b"runId=r2").replace(b"1/2", b"2/2")
        self.assertIsNone(obs_exit.finish(diff_run, 12.0))


@unittest.skipUnless(sys.platform == "linux", "Real Linux pipe/communicate recovery clock test requires Linux")
class RecoveryClockLinuxSubprocessTests(unittest.TestCase):
    def test_live_marker_then_real_sleep_measures_recovery_ms_and_binds_session(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            spec = {
                "model": MODEL_TAG,
                "events": [{"stop_reason": "length"}],
                "post_sleep": 0.9,
            }
            t0 = time.monotonic()
            res = runner._embedded_turn(json.dumps(spec), 10, home, cfg, ws)
            wall_ms = (time.monotonic() - t0) * 1000.0

            self.assertEqual(res["text"], "synthetic ok reply")
            self.assertGreaterEqual(wall_ms, 850.0)
            self.assertIsNotNone(runner.practice_recovery)
            rec_sid, rec, is_len_stop = runner.practice_recovery
            self.assertEqual(rec_sid, res["session_id"])
            self.assertFalse(is_len_stop)
            self.assertIsInstance(rec, dict)
            self.assertEqual(rec["retries"], 1)
            self.assertEqual(rec["reason"], "reasoning_only")
            self.assertIsInstance(rec["recovery_ms"], int)
            # 200 ms poll window: marker observed at ~0..200 ms (+ scheduling jitter), then ~900 ms remaining.
            self.assertGreaterEqual(rec["recovery_ms"], 550)
            self.assertLessEqual(rec["recovery_ms"], 1500)
            self.assertLessEqual(rec["recovery_ms"], int(round(wall_ms)) + 50)
            self.assertLessEqual(rec["recovery_ms"], int(round(res["elapsed_seconds"] * 1000)) + 25)

    def test_marker_only_at_exit_keeps_recovery_ms_unknown(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            spec = {
                "model": MODEL_TAG,
                "pre_sleep": 0.55,
                "events": [{"kind": "empty response", "index": 1, "total": 1}],
                "post_sleep": 0.0,
            }
            t0 = time.monotonic()
            res = runner._embedded_turn(json.dumps(spec), 10, home, cfg, ws)
            wall_ms = (time.monotonic() - t0) * 1000.0

            self.assertGreaterEqual(wall_ms, 500.0)
            rec_sid, rec, is_len_stop = runner.practice_recovery
            self.assertEqual(rec_sid, res["session_id"])
            self.assertFalse(is_len_stop)
            self.assertEqual(rec, {
                "retries": 1,
                "reason": "empty_response",
                "recovery_ms": None,
            })

    def test_mixed_two_markers_anchor_timing_to_first_observed_event(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            spec = {
                "model": MODEL_TAG,
                "events": [
                    {"kind": "empty response", "index": 1, "total": 1, "run_id": "run-mix"},
                    {"kind": "reasoning-only assistant turn", "index": 1, "total": 2,
                     "run_id": "run-mix", "delay_before": 0.5, "stop_reason": "length"},
                ],
                "post_sleep": 0.5,
                "assistant_turns": 3,
            }
            t0 = time.monotonic()
            res = runner._embedded_turn(json.dumps(spec), 10, home, cfg, ws)
            wall_ms = (time.monotonic() - t0) * 1000.0

            rec_sid, rec, _ = runner.practice_recovery
            self.assertEqual(rec_sid, res["session_id"])
            self.assertEqual(rec["retries"], 2)
            self.assertEqual(rec["reason"], "mixed")
            self.assertIsInstance(rec["recovery_ms"], int)
            # Total delay after first marker is ~1.0 s (must exceed the 0.5 s second leg alone).
            self.assertGreaterEqual(rec["recovery_ms"], 650)
            self.assertLessEqual(rec["recovery_ms"], int(round(wall_ms)) + 50)

    def test_session_and_provider_binding_ignores_foreign_markers(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))

            # Wrong sessionId only -> ignored completely.
            r1 = _make_runner(home, cli)
            r1._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "events": [{"session_id": "99999999-9999-9999-9999-999999999999"}],
                "post_sleep": 0.45,
            }), 10, home, cfg, ws)
            self.assertIsNone(r1.practice_recovery[1])

            # Wrong provider only -> ignored completely.
            r2 = _make_runner(home, cli)
            r2._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "events": [{"provider": "ollama/wrong-model"}],
                "post_sleep": 0.45,
            }), 10, home, cfg, ws)
            self.assertIsNone(r2.practice_recovery[1])

            # Foreign marker precedes real marker by 0.6 s; timing must anchor to the real marker (~0.6 s, not ~1.2 s).
            r3 = _make_runner(home, cli)
            res3 = r3._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "events": [
                    {"session_id": "99999999-9999-9999-9999-999999999999", "run_id": "foreign"},
                    {"delay_before": 0.65, "run_id": "real"},
                ],
                "post_sleep": 0.65,
            }), 10, home, cfg, ws)
            rec_sid, rec, _ = r3.practice_recovery
            self.assertEqual(rec_sid, res3["session_id"])
            self.assertEqual(rec["retries"], 1)
            self.assertIsInstance(rec["recovery_ms"], int)
            self.assertGreaterEqual(rec["recovery_ms"], 300)
            self.assertLess(rec["recovery_ms"], 950)

    def test_reasoning_only_length_stop_sets_exhaustion_receipt_and_timing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            spec = {
                "model": MODEL_TAG,
                "events": [{"stop_reason": "length"}],
                "post_sleep": 0.55,
                "stdout_kind": "reasoning_only_stop",
            }
            with self.assertRaises(TrialTurnError) as ctx:
                runner._embedded_turn(json.dumps(spec), 10, home, cfg, ws)
            self.assertEqual(ctx.exception.code, "empty-reply")
            self.assertIsNotNone(runner.practice_recovery)
            rec_sid, rec, is_len_stop = runner.practice_recovery
            self.assertTrue(rec_sid)
            self.assertTrue(is_len_stop)
            self.assertEqual(rec["retries"], 1)
            self.assertEqual(rec["reason"], "reasoning_only")
            self.assertIsInstance(rec["recovery_ms"], int)
            self.assertGreaterEqual(rec["recovery_ms"], 250)

    def test_non_extension_suite_leaves_practice_recovery_none(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli, suite="quick")
            runner._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "events": [{"stop_reason": "length"}],
                "post_sleep": 0.35,
            }), 10, home, cfg, ws)
            self.assertIsNone(runner.practice_recovery)

    def test_stderr_without_trailing_newline_at_exit_still_parses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            res = runner._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "pre_sleep": 0.45,
                "events": [{"kind": "empty response", "index": 1, "total": 1, "no_newline": True}],
                "post_sleep": 0.0,
            }), 10, home, cfg, ws)
            rec_sid, rec, _ = runner.practice_recovery
            self.assertEqual(rec_sid, res["session_id"])
            self.assertEqual(rec["retries"], 1)
            self.assertIsNone(rec["recovery_ms"])

    def test_no_marker_emitted_yields_none_recovery_and_false_length_stop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home, cfg, ws, cli = _setup_env(Path(td))
            runner = _make_runner(home, cli)
            res = runner._embedded_turn(json.dumps({
                "model": MODEL_TAG,
                "pre_sleep": 0.25,
                "events": [],
                "post_sleep": 0.0,
            }), 10, home, cfg, ws)
            rec_sid, rec, is_len_stop = runner.practice_recovery
            self.assertEqual(rec_sid, res["session_id"])
            self.assertIsNone(rec)
            self.assertFalse(is_len_stop)


if __name__ == "__main__":
    unittest.main()
