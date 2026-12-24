"""Offline unit and loopback mock-server tests for the harder benchmark pilot."""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harder_pilot import PILOT_VERSION
from harder_pilot.tasks import TASKS, public_tasks, tasks_sha256
from harder_pilot.verify import (
    score_response,
    solve_bench_lineup,
    solve_radio_shifts,
    verify_all_tasks,
)
import harder_pilot_runner as runner


class HarderPilotTaskTests(unittest.TestCase):
    def test_all_30_tasks_unique_varied_and_solution_free(self) -> None:
        answers = verify_all_tasks()
        self.assertEqual(len(answers), 30)
        sha_first = tasks_sha256()
        self.assertEqual(len(sha_first), 64)
        self.assertEqual(sha_first, tasks_sha256())

        by_cat: dict[str, int] = {}
        tiers_by_cat: dict[str, set[int]] = {}
        for task in public_tasks():
            by_cat[task["category"]] = by_cat.get(task["category"], 0) + 1
            tiers_by_cat.setdefault(task["category"], set()).add(task["tier"])
            self.assertEqual(task["partition"], "practice")
            self.assertNotIn("spec", task)
            self.assertNotIn("answer", task)
            self.assertNotIn("heldout", task["prompt"].lower())
        self.assertEqual(
            by_cat,
            {
                "advanced_reasoning": 10,
                "multi_document_investigation": 10,
                "resource_planning": 10,
            },
        )
        for cat, tiers in tiers_by_cat.items():
            self.assertEqual(tiers, {1, 2, 3}, f"{cat} must span tiers 1, 2, and 3")

    def test_review_refinements_no_health_claims_and_explicit_evidence_roles(self) -> None:
        by_id = {t["task_id"]: t for t in TASKS}
        rp04 = by_id["rp-04"]
        for banned in ("infant", "formula", "chlorine", "purify", "safe water"):
            self.assertNotIn(banned, rp04["prompt"].lower())
        self.assertEqual(
            set(rp04["response_fields"].keys()),
            {"min_cost", "additive_batches", "distill_batches", "deionizer_batches"},
        )
        self.assertIn("count its 15 heat units", by_id["rp-02"]["prompt"].lower())
        self.assertIn("right after hour 12", by_id["rp-06"]["prompt"].lower())
        self.assertIn("group d's own assigned zone", by_id["rp-09"]["prompt"].lower())
        self.assertNotIn("loaned out without signature", by_id["md-05"]["prompt"].lower())
        self.assertIn("unverified_note_exists: boolean", by_id["md-05"]["prompt"].lower())
        self.assertIn("both opening check-in logs", by_id["md-08"]["prompt"].lower())
        for i in range(1, 11):
            tid = f"md-{i:02d}"
            self.assertIn("evidence_ids, cite", by_id[tid]["prompt"])
            self.assertIn("exclude", by_id[tid]["prompt"].lower())
        self.assertIn("grade a–approved methods", rp04["prompt"].lower())
        self.assertIn("even if infeasible", by_id["rp-06"]["prompt"].lower())
        self.assertIn("negative means shortfall", by_id["rp-06"]["prompt"].lower())
        self.assertIn("20 - total_miles", by_id["rp-10"]["prompt"].lower())

    def test_v101_negative_controls_no_copyable_examples_and_balanced_feasibility(self) -> None:
        self.assertEqual(PILOT_VERSION, "argos-harder-pilot/1.0.1")
        answers = verify_all_tasks()

        # Negative control 1: copying any JSON object from prompts must score 0 fields across all 30 tasks.
        total_fields = 0
        copied_passed = 0
        for task in TASKS:
            prompt = task["prompt"]
            self.assertNotIn("Format example", prompt)
            self.assertNotIn("placeholders only", prompt)
            total_fields += len(task["response_fields"])
            scored = score_response(task, answers[task["task_id"]], prompt)
            self.assertEqual(scored["parse_status"], "invalid_json", f"{task['task_id']} prompt parsed as JSON!")
            copied_passed += scored["fields_passed"]
            for key in task["response_fields"]:
                self.assertIn(f'"{key}":', prompt, f"{task['task_id']} missing type spec for {key}")
        self.assertEqual(copied_passed, 0)
        self.assertEqual(total_fields, 116)

        # Negative control 2: feasibility flags are balanced (2 true, 2 false -> constant guessing scores 50%).
        feas_tasks = [t["task_id"] for t in TASKS if "feasible" in t["response_fields"]]
        self.assertEqual(sorted(feas_tasks), ["rp-01", "rp-06", "rp-07", "rp-10"])
        feas_vals = [answers[tid]["feasible"] for tid in feas_tasks]
        self.assertEqual(feas_vals.count(True), 2)
        self.assertEqual(feas_vals.count(False), 2)
        self.assertEqual(answers["rp-06"], {"total_draw_wh": 2880, "ending_wh": 480, "margin_above_floor_wh": -120, "feasible": False})
        self.assertEqual(answers["rp-10"], {"route": ["D", "S2", "S1", "S3", "D"], "total_miles": 24, "fuel_left_tenths_gal": -4, "feasible": False})

    def test_negative_ambiguous_puzzle_has_multiple_solutions(self) -> None:
        sols = solve_radio_shifts(constraints_variant="ambiguous")
        self.assertGreater(len(sols), 1)
        unique = solve_radio_shifts(constraints_variant="standard")
        self.assertEqual(len(unique), 1)

    def test_negative_relaxed_bench_puzzle_is_ambiguous(self) -> None:
        relaxed = solve_bench_lineup(extra_ira_left_of_gus=False)
        self.assertGreaterEqual(len(relaxed), 2)
        strict = solve_bench_lineup(extra_ira_left_of_gus=True)
        self.assertEqual(len(strict), 1)

    def test_scoring_partial_credit_separate_from_exact_and_fabricated_id_rejected(self) -> None:
        answers = verify_all_tasks()
        md01 = next(t for t in TASKS if t["task_id"] == "md-01")
        exp = answers["md-01"]

        # Exact match inside fenced JSON block accepted (no format trap).
        fenced = f"```json\n{json.dumps(exp)}\n```"
        s_ok = score_response(md01, exp, fenced)
        self.assertEqual(s_ok["parse_status"], "ok")
        self.assertTrue(s_ok["exact_pass"])
        self.assertEqual(s_ok["field_score"], 1.0)

        # Fabricated extra DOC-99 fails evidence_ids while keeping partial credit separate.
        bad_doc = json.dumps({"net_liters": 185, "had_return": True, "evidence_ids": ["DOC-02", "DOC-03", "DOC-99"]})
        s_part = score_response(md01, exp, bad_doc)
        self.assertFalse(s_part["exact_pass"])
        self.assertEqual(s_part["fields_passed"], 2)
        self.assertEqual(s_part["fields_total"], 3)
        self.assertAlmostEqual(s_part["field_score"], 0.6667, places=4)
        self.assertFalse(s_part["field_results"]["evidence_ids"]["passed"])

        # Boolean True rejected where integer expected.
        ar06 = next(t for t in TASKS if t["task_id"] == "ar-06")
        ar06_exp = answers["ar-06"]
        bool_as_int = dict(ar06_exp, min_trips=True)
        s_bool = score_response(ar06, ar06_exp, json.dumps(bool_as_int))
        self.assertFalse(s_bool["exact_pass"])
        self.assertFalse(s_bool["field_results"]["min_trips"]["passed"])

        # Duplicate key JSON and reasoning-only text return parse_error.
        s_dup = score_response(md01, exp, '{"net_liters": 100, "net_liters": 185, "had_return": true, "evidence_ids": ["DOC-02","DOC-03"]}')
        self.assertEqual(s_dup["parse_status"], "invalid_json")
        self.assertFalse(s_dup["exact_pass"])

        s_nonjson = score_response(md01, exp, "I think the net liters delivered were 185.")
        self.assertEqual(s_nonjson["parse_status"], "invalid_json")
        self.assertEqual(s_nonjson["field_score"], 0.0)

    def test_endpoint_validation_rejects_remote_or_wrong_port(self) -> None:
        base, chat = runner.validate_endpoint("http://127.0.0.1:11436/api/chat")
        self.assertEqual(base, "http://127.0.0.1:11436")
        self.assertEqual(chat, "http://127.0.0.1:11436/api/chat")
        for bad in (
            "https://127.0.0.1:11436/api/chat",
            "http://localhost:11436/api/chat",
            "http://127.0.0.1:11434/api/chat",
            "http://192.168.1.5:11436/api/chat",
            "http://127.0.0.1:11436/api/pull",
            "http://127.0.0.1:11436/api/chat?x=1",
            "http://user:pw@127.0.0.1:11436/api/chat",
        ):
            with self.assertRaises(ValueError, msg=bad):
                runner.validate_endpoint(bad)


class _MockOllamaState:
    def __init__(self, answers: dict[str, dict]) -> None:
        self.answers = answers
        self.tags_models = [
            {"name": "qwen3.8:27b", "model": "qwen3.8:27b", "digest": "sha256:aaa111"},
            {"name": "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M", "model": "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M", "digest": "sha256:bbb222"},
        ]
        self.ps_models: object = []
        self.ps_override = None
        self.report_model_override: str | None = None
        self.done_reason = "stop"
        self.events: list[tuple[str, str, dict | None]] = []
        self.fail_on_call: int | None = None
        self.fail_all_chat = False
        self.sleep_on_call: dict[int, float] = {}
        self.redirect_chat = False
        self.call_count = 0
        self.stop_trigger = None
        self.ps_calls = 0


def _start_mock_server(state: _MockOllamaState) -> tuple[HTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:  # pragma: no cover
            return

        def _send_json(self, code: int, obj: dict) -> None:
            raw = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            state.events.append(("GET", self.path, None))
            if self.path == "/api/tags":
                self._send_json(200, {"models": state.tags_models})
            elif self.path == "/api/ps":
                state.ps_calls += 1
                if state.ps_override is not None:
                    self._send_json(200, state.ps_override(state.ps_calls))
                else:
                    self._send_json(200, {"models": state.ps_models})
            else:
                self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            state.events.append(("POST", self.path, body))
            if self.path != "/api/chat":
                self._send_json(404, {"error": "unexpected endpoint"})
                return
            if state.redirect_chat:
                self.send_response(302)
                self.send_header("Location", "http://example.com/blocked")
                self.end_headers()
                return
            if body.get("messages") == [] and body.get("keep_alive") == 0:
                self._send_json(200, {"model": body.get("model"), "done": True})
                return
            state.call_count += 1
            if state.sleep_on_call.get(state.call_count):
                time.sleep(state.sleep_on_call[state.call_count])
            if state.stop_trigger is not None:
                state.stop_trigger()
            if state.fail_all_chat or state.fail_on_call == state.call_count:
                self._send_json(500, {"error": "synthetic failure"})
                return
            # Match prompt to task answer; return secret thinking field that MUST NOT be logged!
            user_text = body["messages"][-1]["content"]
            content = "not valid json"
            for t in TASKS:
                if t["prompt"] == user_text:
                    if state.call_count == 1:
                        content = json.dumps(state.answers[t["task_id"]])
                    else:
                        # Second call returns partial-credit / invalid JSON to test denominators.
                        content = "reasoning leak? no JSON here"
                    break
            self._send_json(200, {
                "model": state.report_model_override if state.report_model_override is not None else body["model"],
                "done_reason": state.done_reason,
                "message": {
                    "role": "assistant",
                    "content": content,
                    "thinking": "SECRET_CHAIN_OF_THOUGHT_DO_NOT_LOG",
                },
                "thinking": "SECRET_TOP_LEVEL_REASONING_DO_NOT_LOG",
                "total_duration": 2_500_000_000,
                "eval_duration": 1_500_000_000,
                "load_duration": 500_000_000,
                "prompt_eval_count": 120,
                "eval_count": 25,
            })

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    return srv, f"http://127.0.0.1:{port}/api/chat"


class HarderPilotRunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.answers = verify_all_tasks()

    def test_sequential_blocks_settings_no_reasoning_logs_unload_and_resume(self) -> None:
        state = _MockOllamaState(self.answers)
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=out_dir,
                    limit=2,
                    seed=7,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 0)
                self.assertEqual(summary["run_status"], "completed")
                self.assertFalse(summary["reasoning_logged"])

                # Verify zero reasoning text persisted anywhere in progress or summary.
                prog_text = (out_dir / "progress.jsonl").read_text(encoding="utf-8")
                summ_text = (out_dir / "summary.json").read_text(encoding="utf-8")
                for secret in ("SECRET_CHAIN_OF_THOUGHT_DO_NOT_LOG", "SECRET_TOP_LEVEL_REASONING_DO_NOT_LOG"):
                    self.assertNotIn(secret, prog_text)
                    self.assertNotIn(secret, summ_text)

                # Verify sequential order, exact options (no format, no tools, think:false), and own-model unload.
                posts = [body for m, p, body in state.events if m == "POST" and p == "/api/chat"]
                self.assertEqual(len(posts), 6)  # (2 tasks + unload) * 2 models
                self.assertEqual(posts[0]["model"], "qwen3.8:27b")
                self.assertEqual(posts[1]["model"], "qwen3.8:27b")
                self.assertEqual(posts[2], {"model": "qwen3.8:27b", "messages": [], "keep_alive": 0, "stream": False})
                self.assertEqual(posts[3]["model"], "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M")
                self.assertEqual(posts[4]["model"], "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M")
                self.assertEqual(posts[5], {"model": "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M", "messages": [], "keep_alive": 0, "stream": False})
                for req in (posts[0], posts[1], posts[3], posts[4]):
                    self.assertIs(req["think"], False)
                    self.assertNotIn("format", req)
                    self.assertNotIn("tools", req)
                    self.assertEqual(req["options"], {"temperature": 0, "seed": 7, "num_ctx": 8192, "num_predict": 512})

                # Never called /api/pull.
                self.assertFalse(any("/api/pull" in p for _, p, _ in state.events))

                # Summary denominators, done_reason, & digests recorded.
                m1 = summary["models"]["qwen3.8:27b"]
                self.assertEqual(m1["model_digest"], "sha256:aaa111")
                self.assertEqual(m1["overall"]["total_tasks"], 2)
                self.assertEqual(m1["overall"]["exact_passed"], 1)
                self.assertEqual(m1["overall"]["parse_errors"], 1)
                prog_rows = [json.loads(line) for line in prog_text.splitlines() if line.strip()]
                self.assertTrue(all(r.get("done_reason") == "stop" for r in prog_rows))

                # Resume with identical settings sends ZERO chat calls (no repeats).
                calls_before = state.call_count
                code2, _ = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=out_dir,
                    limit=2,
                    seed=7,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code2, 0)
                self.assertEqual(state.call_count, calls_before)

                # Resume with different seed MUST fail due to settings_signature mismatch.
                with self.assertRaises(ValueError):
                    runner.run_pilot(
                        endpoint=endpoint,
                        out_dir=out_dir,
                        limit=2,
                        seed=99,
                        timeout=5.0,
                        _allow_loopback_port=True,
                    )
        finally:
            srv.shutdown()
            srv.server_close()

    def test_busy_model_fails_safe_without_unload_or_chat(self) -> None:
        state = _MockOllamaState(self.answers)
        state.ps_models = [{"name": "other-user-model:latest"}]
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 3)
                self.assertEqual(summary["run_status"], "blocked")
                self.assertIn("model_busy:other-user-model:latest", summary["stop_reason"])
                self.assertEqual([e for e in state.events if e[0] == "POST"], [])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_missing_model_fails_safe_without_pull(self) -> None:
        state = _MockOllamaState(self.answers)
        state.tags_models = [{"name": "qwen3.8:27b", "digest": "sha256:aaa111"}]
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 2)
                self.assertIn("models_missing", summary["stop_reason"])
                self.assertFalse(any("/api/pull" in p for _, p, _ in state.events))
                self.assertEqual([e for e in state.events if e[0] == "POST"], [])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_stop_file_and_error_denominators(self) -> None:
        state = _MockOllamaState(self.answers)
        state.fail_on_call = 2
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                stop_file = out_dir / "STOP"
                state.stop_trigger = lambda: stop_file.write_text("stop", encoding="utf-8") if state.call_count == 2 else None
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=out_dir,
                    limit=3,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 0)
                self.assertEqual(summary["run_status"], "stopped")
                ov = summary["models"]["qwen3.8:27b"]["overall"]
                self.assertEqual(ov["total_tasks"], 2)
                self.assertEqual(ov["completed"], 1)
                self.assertEqual(ov["api_errors"], 1)
                self.assertEqual(ov["exact_rate_all"], 0.5)
                self.assertEqual(ov["exact_rate_completed"], 1.0)
                # Confirm runner still unloaded its own model on stop.
                posts = [body for m, p, body in state.events if m == "POST" and p == "/api/chat"]
                self.assertEqual(posts[-1], {"model": "qwen3.8:27b", "messages": [], "keep_alive": 0, "stream": False})
        finally:
            srv.shutdown()
            srv.server_close()

    def test_timeout_recorded_in_denominators(self) -> None:
        state = _MockOllamaState(self.answers)
        state.sleep_on_call = {1: 1.5}
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=Path(td),
                    limit=1,
                    timeout=1.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 0)
                ov = summary["models"]["qwen3.8:27b"]["overall"]
                self.assertEqual(ov["timeouts"], 1)
                self.assertEqual(ov["completed"], 0)
                self.assertEqual(ov["exact_rate_all"], 0.0)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_redirect_rejected_and_recorded_as_connection_error(self) -> None:
        state = _MockOllamaState(self.answers)
        state.redirect_chat = True
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 0)
                ov = summary["models"]["qwen3.8:27b"]["overall"]
                self.assertEqual(ov["api_errors"], 1)
                self.assertEqual(ov["completed"], 0)
        finally:
            srv.shutdown()
            srv.server_close()

    def test_preloaded_requested_model_rejected_without_unload(self) -> None:
        state = _MockOllamaState(self.answers)
        state.ps_models = [{"name": "qwen3.8:27b"}]
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 3)
                self.assertEqual(summary["run_status"], "blocked")
                self.assertEqual(summary["stop_reason"], "model_busy:qwen3.8:27b")
                self.assertEqual([e for e in state.events if e[0] == "POST"], [])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_malformed_ps_rejected_without_chat_or_unload(self) -> None:
        for bad_payload in ({}, {"models": "bad"}, {"models": [{}]}):
            state = _MockOllamaState(self.answers)
            state.ps_override = lambda _n, bp=bad_payload: bp
            srv, endpoint = _start_mock_server(state)
            try:
                with tempfile.TemporaryDirectory() as td:
                    code, summary = runner.run_pilot(
                        endpoint=endpoint,
                        models=["qwen3.8:27b"],
                        out_dir=Path(td),
                        limit=1,
                        timeout=5.0,
                        _allow_loopback_port=True,
                    )
                    self.assertEqual(code, 3)
                    self.assertEqual(summary["run_status"], "blocked")
                    self.assertTrue(summary["stop_reason"].startswith("ps_malformed:"))
                    self.assertEqual([e for e in state.events if e[0] == "POST"], [])
            finally:
                srv.shutdown()
                srv.server_close()

    def test_unload_waits_for_release_or_blocks_next_block(self) -> None:
        # Case 1: still loaded on first post-unload /api/ps, released on second.
        state = _MockOllamaState(self.answers)
        state.ps_override = lambda n: {"models": [{"name": "qwen3.8:27b"}]} if n == 2 else {"models": []}
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                    _unload_wait_s=2.0,
                    _unload_poll_interval=0.05,
                )
                self.assertEqual(code, 0)
                self.assertEqual(summary["run_status"], "completed")
                self.assertGreaterEqual(state.ps_calls, 4)
        finally:
            srv.shutdown()
            srv.server_close()

        # Case 2: model refuses to release -> blocks before next model block starts.
        state2 = _MockOllamaState(self.answers)
        state2.ps_override = lambda n: {"models": []} if n == 1 else {"models": [{"name": "qwen3.8:27b"}]}
        srv2, endpoint2 = _start_mock_server(state2)
        try:
            with tempfile.TemporaryDirectory() as td:
                code2, summary2 = runner.run_pilot(
                    endpoint=endpoint2,
                    out_dir=Path(td),
                    limit=1,
                    timeout=5.0,
                    _allow_loopback_port=True,
                    _unload_wait_s=0.15,
                    _unload_poll_interval=0.05,
                )
                self.assertEqual(code2, 3)
                self.assertEqual(summary2["run_status"], "blocked")
                self.assertEqual(summary2["stop_reason"], "unload_unconfirmed:qwen3.8:27b")
                models_called = [b.get("model") for m, p, b in state2.events if m == "POST" and p == "/api/chat" and b.get("messages")]
                self.assertEqual(models_called, ["qwen3.8:27b"])
        finally:
            srv2.shutdown()
            srv2.server_close()

    def test_mismatched_model_response_never_scored(self) -> None:
        state = _MockOllamaState(self.answers)
        state.report_model_override = "wrong-model:9b"
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=out_dir,
                    limit=3,
                    max_consecutive_errors=2,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 4)
                self.assertEqual(summary["run_status"], "error")
                self.assertEqual(summary["stop_reason"], "consecutive_errors:qwen3.8:27b:2")
                ov = summary["models"]["qwen3.8:27b"]["overall"]
                self.assertEqual(ov["model_mismatches"], 2)
                self.assertEqual(ov["completed"], 0)
                self.assertEqual(ov["exact_passed"], 0)
                rows = [json.loads(line) for line in (out_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(rows), 2)
                self.assertTrue(all(r["parse_status"] == "not_scored" and r["field_results"] == {} for r in rows))
                # Never unloaded a model whose response did not match.
                unloads = [b for m, p, b in state.events if m == "POST" and p == "/api/chat" and b.get("messages") == []]
                self.assertEqual(unloads, [])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_fail_fast_preserves_rows_and_skips_unload_when_nothing_loaded(self) -> None:
        state = _MockOllamaState(self.answers)
        state.fail_all_chat = True
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    out_dir=out_dir,
                    limit=30,
                    max_consecutive_errors=3,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 4)
                self.assertEqual(summary["run_status"], "error")
                self.assertEqual(summary["stop_reason"], "consecutive_errors:qwen3.8:27b:3")
                self.assertEqual(state.call_count, 3)  # stopped early, did NOT waste all 60
                rows = [json.loads(line) for line in (out_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines()]
                self.assertEqual(len(rows), 3)
                unloads = [b for m, p, b in state.events if m == "POST" and p == "/api/chat" and b.get("messages") == []]
                self.assertEqual(unloads, [])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_resume_rejects_model_digest_change(self) -> None:
        state = _MockOllamaState(self.answers)
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                prog = out_dir / "progress.jsonl"
                prog.write_text(
                    json.dumps({
                        "pilot_version": PILOT_VERSION,
                        "tasks_sha256": tasks_sha256(),
                        "settings_signature": runner.build_settings_signature(42),
                        "model_requested": "qwen3.8:27b",
                        "model_digest": "sha256:old-digest-999",
                        "task_id": "ar-01",
                    }) + "\n",
                    encoding="utf-8",
                )
                with self.assertRaises(ValueError):
                    runner.run_pilot(
                        endpoint=endpoint,
                        models=["qwen3.8:27b"],
                        out_dir=out_dir,
                        limit=2,
                        timeout=5.0,
                        _allow_loopback_port=True,
                    )
        finally:
            srv.shutdown()
            srv.server_close()

    def test_num_predict_sensitivity_preserves_512_sig_and_guards_resume(self) -> None:
        # Original frozen 512 signature and 1.0.1 task hash must stay byte-for-byte identical.
        self.assertEqual(tasks_sha256(), "01ca37a9631dd1e7d1acdc3a296fb754deb66fee558ca7d42e8b3b407474ed88")
        sig_512 = runner.build_settings_signature(42)
        self.assertEqual(sig_512, "fa05229de7f4e09d")
        self.assertEqual(runner.build_settings_signature(42, 512), sig_512)
        sig_2048 = runner.build_settings_signature(42, 2048)
        self.assertNotEqual(sig_2048, sig_512)

        for bad_val in (0, 256, 1024, 4096, True):
            with self.assertRaises(ValueError):
                runner.build_settings_signature(42, bad_val)  # type: ignore[arg-type]

        # CLI dry-run propagates num_predict=2048 and its signature, rejects invalid values.
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = runner.main(["--dry-run", "--num-predict", "2048"])
        self.assertEqual(rc, 0)
        dry = json.loads(buf.getvalue())
        self.assertEqual(dry["settings"]["num_predict"], 2048)
        self.assertEqual(dry["settings_signature"], sig_2048)
        with self.assertRaises(SystemExit):
            runner.main(["--dry-run", "--num-predict", "1024"])

        # Mock loopback run sends options.num_predict=2048, saves summary, and rejects resuming with 512.
        state = _MockOllamaState(self.answers)
        srv, endpoint = _start_mock_server(state)
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                code, summary = runner.run_pilot(
                    endpoint=endpoint,
                    models=["qwen3.8:27b"],
                    out_dir=out_dir,
                    limit=1,
                    seed=42,
                    num_predict=2048,
                    timeout=5.0,
                    _allow_loopback_port=True,
                )
                self.assertEqual(code, 0)
                self.assertEqual(summary["settings"]["num_predict"], 2048)
                self.assertEqual(summary["settings_signature"], sig_2048)
                chat_posts = [b for m, p, b in state.events if m == "POST" and p == "/api/chat" and b.get("messages")]
                self.assertEqual(len(chat_posts), 1)
                self.assertEqual(chat_posts[0]["options"]["num_predict"], 2048)

                with self.assertRaises(ValueError):
                    runner.run_pilot(
                        endpoint=endpoint,
                        models=["qwen3.8:27b"],
                        out_dir=out_dir,
                        limit=1,
                        seed=42,
                        num_predict=512,
                        timeout=5.0,
                        _allow_loopback_port=True,
                    )
        finally:
            srv.shutdown()
            srv.server_close()

    def test_python_311_syntax_compatibility(self) -> None:
        import ast
        for rel in (
            "scripts/harder_pilot/__init__.py",
            "scripts/harder_pilot/tasks.py",
            "scripts/harder_pilot/verify.py",
            "scripts/harder_pilot_runner.py",
            "tests/test_harder_pilot.py",
        ):
            src = (REPO_ROOT / rel).read_text(encoding="utf-8")
            ast.parse(src, filename=rel, feature_version=(3, 11))

    def test_resume_rejects_mismatched_tasks_hash(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td)
            prog = out_dir / "progress.jsonl"
            prog.write_text(
                json.dumps({
                    "pilot_version": PILOT_VERSION,
                    "tasks_sha256": hashlib.sha256(b"other").hexdigest(),
                    "settings_signature": runner.build_settings_signature(42),
                    "model_requested": "qwen3.8:27b",
                    "task_id": "ar-01",
                }) + "\n",
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                runner.run_pilot(
                    endpoint="http://127.0.0.1:11436/api/chat",
                    out_dir=out_dir,
                    limit=1,
                )


if __name__ == "__main__":
    unittest.main()
