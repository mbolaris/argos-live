"""Offline unit and loopback mock-server tests for argos-harder-extension/1.0.0."""

from __future__ import annotations

import ast
import contextlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import re
import sys
import tempfile
import threading
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harder_pilot import PILOT_VERSION
from harder_pilot.extension_tasks import (
    EXTENSION_TASKS,
    EXTENSION_VERSION,
    SHARED_MISS_TARGETS,
    extension_public_tasks,
    extension_task_categories,
    extension_tasks_sha256,
)
from harder_pilot.extension_verify import (
    solve_ex_ar_01,
    solve_ex_ar_08,
    verify_all_extension_tasks,
)
from harder_pilot.tasks import TASKS, tasks_sha256
from harder_pilot.verify import score_response
import harder_pilot_runner as runner

REQUIRED_PILOT_SHA256 = "01ca37a9631dd1e7d1acdc3a296fb754deb66fee558ca7d42e8b3b407474ed88"
REQUIRED_SIG_512 = "fa05229de7f4e09d"
REQUIRED_SIG_2048 = "388b27052bb2ef9e"
REQUIRED_SHARED_MISSES = (
    "ar-02",
    "ar-07",
    "ar-08",
    "ar-10",
    "rp-01",
    "rp-02",
    "rp-03",
    "rp-05",
    "rp-07",
    "md-05",
)


class HarderExtensionTaskTests(unittest.TestCase):
    def test_composition_tiers_disjoint_ids_and_privacy(self) -> None:
        answers = verify_all_extension_tasks()
        self.assertEqual(EXTENSION_VERSION, "argos-harder-extension/1.0.0")
        self.assertEqual(len(answers), 30)

        ext_sha = extension_tasks_sha256()
        self.assertEqual(len(ext_sha), 64)
        self.assertNotEqual(ext_sha, tasks_sha256())

        pilot_ids = {t["task_id"] for t in TASKS}
        by_cat: dict[str, int] = {}
        tiers_by_cat: dict[str, dict[int, int]] = {}
        banned = re.compile(
            r"(?i)\b(infant|formula|bleach|chlorine|dosage|medical|patient|vaccine|poison|medicine|triage|drug)\b"
        )
        for task in extension_public_tasks():
            tid = task["task_id"]
            self.assertTrue(tid.startswith("ex-"), f"unexpected extension ID {tid}")
            self.assertNotIn(tid, pilot_ids)
            self.assertEqual(task["partition"], "practice")
            self.assertNotIn("spec", task)
            self.assertNotIn("answer", task)
            self.assertNotIn("maps_from", task)
            self.assertNotIn("heldout", task["prompt"].lower())
            self.assertIsNone(banned.search(task["prompt"]), f"banned term in {tid}")
            by_cat[task["category"]] = by_cat.get(task["category"], 0) + 1
            tiers_by_cat.setdefault(task["category"], {})
            tiers_by_cat[task["category"]][task["tier"]] = (
                tiers_by_cat[task["category"]].get(task["tier"], 0) + 1
            )

        self.assertEqual(
            by_cat,
            {
                "advanced_reasoning": 10,
                "multi_document_investigation": 10,
                "resource_planning": 10,
            },
        )
        self.assertEqual(tiers_by_cat["advanced_reasoning"], {1: 3, 2: 4, 3: 3})
        self.assertEqual(tiers_by_cat["resource_planning"], {1: 3, 2: 4, 3: 3})
        self.assertEqual(tiers_by_cat["multi_document_investigation"], {1: 1, 2: 4, 3: 5})

    def test_all_ten_shared_miss_targets_mapped(self) -> None:
        self.assertEqual(sorted(SHARED_MISS_TARGETS.keys()), sorted(REQUIRED_SHARED_MISSES))
        by_id = {t["task_id"]: t for t in EXTENSION_TASKS}
        for pilot_id in REQUIRED_SHARED_MISSES:
            mapped = SHARED_MISS_TARGETS[pilot_id]
            self.assertGreaterEqual(len(mapped), 1, f"{pilot_id} must map to >= 1 task")
            for eid in mapped:
                self.assertIn(eid, by_id)
                self.assertEqual(by_id[eid]["maps_from"], pilot_id)

    def test_multi_document_record_counts_and_rules(self) -> None:
        answers = verify_all_extension_tasks()
        md_tasks = [t for t in EXTENSION_TASKS if t["category"] == "multi_document_investigation"]
        self.assertEqual(len(md_tasks), 10)
        giveaway_re = re.compile(
            r"(?i)(distractor|post-window|outside window|inside 48|06:30 pst|15:15 pst|"
            r"not an invoice|october rental|annex stock only|double-entered|neighbor batch|"
            r"superseded by #|not yet written off|include opening|include initial|"
            r"exclude west branch|exclude pine|exclude r\. lim|exclude dome 2|exclude lot k-10)"
        )
        for task in md_tasks:
            tid = task["task_id"]
            prompt = task["prompt"]
            doc_ids = re.findall(r"\[DOC-\d+\]", prompt)
            self.assertEqual(len(doc_ids), len(set(doc_ids)), f"duplicate DOC marker in {tid}")
            self.assertGreaterEqual(len(doc_ids), 8, f"{tid} has fewer than 8 records")
            self.assertLessEqual(len(doc_ids), 12, f"{tid} has more than 12 records")
            self.assertIn("Citation rule (evidence_ids):", prompt, f"{tid} missing generic citation rule")
            self.assertIn("Exclude ", prompt, f"{tid} missing generic exclusion rule")
            self.assertIsNone(giveaway_re.search(prompt), f"giveaway hint found in {tid}")
            for eid in answers[tid]["evidence_ids"]:
                self.assertIn(f"[{eid}]", prompt)

        # Verify multi-step cross-record docs include calculated fields beyond counting exclusions.
        by_id = {t["task_id"]: t for t in md_tasks}
        self.assertEqual(answers["ex-md-02"]["cedar_bf"], 360)
        self.assertEqual(answers["ex-md-02"]["shortfall_below_400_bf"], 40)
        self.assertEqual(answers["ex-md-03"]["stoneware_bags"], 63)
        self.assertEqual(answers["ex-md-03"]["reorder_needed_bags"], 12)
        self.assertEqual(answers["ex-md-06"]["lot_k1_kg"], 174)
        self.assertEqual(answers["ex-md-06"]["full_12kg_batches"], 14)
        self.assertEqual(answers["ex-md-06"]["leftover_kg"], 6)
        self.assertEqual(answers["ex-md-07"]["net_eligible_usd"], 754)
        self.assertEqual(answers["ex-md-07"]["reimbursable_usd"], 680)
        self.assertEqual(answers["ex-md-07"]["over_cap_usd"], 74)
        self.assertEqual(answers["ex-md-08"]["tubes_26in"], 79)
        self.assertEqual(answers["ex-md-08"]["full_bins_of_12"], 6)
        self.assertEqual(answers["ex-md-08"]["loose_tubes"], 7)
        self.assertEqual(answers["ex-md-10"]["verified_reams_80g"], 267)
        self.assertEqual(answers["ex-md-10"]["overflow_reams_above_250"], 17)
        self.assertIn("one of refund_approved, insufficient_evidence, denied", by_id["ex-md-04"]["prompt"])
        self.assertIn("one of none, deposit_receipt, signed_checkin_form, late_fee_clearance, damage_inspection", by_id["ex-md-04"]["prompt"])
        self.assertIn("one of online, offline, swapped, decommissioned", by_id["ex-md-05"]["prompt"])
        self.assertIn("one of none, motor_calibration, manual_lock_check, roller_repair", by_id["ex-md-09"]["prompt"])

    def test_ex_ar_07_wording_and_ex_ar_08_redesign(self) -> None:
        by_id = {t["task_id"]: t for t in EXTENSION_TASKS}
        self.assertIn("cannot lead n4", by_id["ex-ar-07"]["prompt"].lower())
        self.assertIn("backup on n4", by_id["ex-ar-07"]["prompt"].lower())
        self.assertEqual(
            set(by_id["ex-ar-08"]["response_fields"].keys()),
            {"bay_1_team", "bay_3_sensor", "sonar_mass_kg", "vision_bay"},
        )
        self.assertIn("exclusive or", by_id["ex-ar-08"]["prompt"].lower())
        self.assertEqual(len(solve_ex_ar_08(relaxed=False)), 1)
        self.assertGreaterEqual(len(solve_ex_ar_08(relaxed=True)), 2)

    def test_negative_controls_prompt_copy_feasibility_and_scoring(self) -> None:
        answers = verify_all_extension_tasks()
        total_fields = 0
        copied_passed = 0
        for task in EXTENSION_TASKS:
            tid = task["task_id"]
            prompt = task["prompt"]
            self.assertNotIn("Format example", prompt)
            self.assertIsNone(re.search(r"(?i)(\bwait\b|todo|fixme)", prompt), f"draft text in {tid}")
            total_fields += len(task["response_fields"])
            copied = score_response(task, answers[tid], prompt)
            self.assertEqual(copied["parse_status"], "invalid_json", f"{tid} prompt parsed as JSON")
            copied_passed += copied["fields_passed"]
            for key in task["response_fields"]:
                self.assertIn(f'"{key}":', prompt, f"{tid} missing type spec for {key}")
            perfect = score_response(task, answers[tid], json.dumps(answers[tid]))
            self.assertTrue(perfect["exact_pass"], f"golden failed for {tid}: {perfect}")
            self.assertEqual(perfect["field_score"], 1.0)
        self.assertEqual(copied_passed, 0)
        self.assertEqual(total_fields, 123)

        # Ambiguity negative control: dropping distance constraint leaves >= 2 solutions.
        self.assertEqual(len(solve_ex_ar_01(relaxed=False)), 1)
        self.assertGreaterEqual(len(solve_ex_ar_01(relaxed=True)), 2)

        # Balanced feasibility: 2 true, 2 false.
        feas_tasks = sorted(t["task_id"] for t in EXTENSION_TASKS if "feasible" in t["response_fields"])
        self.assertEqual(feas_tasks, ["ex-rp-01", "ex-rp-02", "ex-rp-04", "ex-rp-10"])
        feas_vals = [answers[tid]["feasible"] for tid in feas_tasks]
        self.assertEqual(feas_vals.count(True), 2)
        self.assertEqual(feas_vals.count(False), 2)
        self.assertEqual(
            answers["ex-rp-02"],
            {"total_draw_mah": 3600, "ending_mah": 700, "margin_above_floor_mah": -100, "feasible": False},
        )
        self.assertEqual(
            answers["ex-rp-10"],
            {"total_draw_wh": 2400, "min_wh_seen": 1200, "ending_wh": 1200, "feasible": True},
        )

        # Revised constraints actually affect optima.
        old_rp03 = min(
            (6 * t + 10 * s + 4 * si, t, s, si)
            for t in range(5) for s in range(4) for si in range(1, 7)
            if 10 * t + 15 * s + 5 * si >= 50
        )
        self.assertEqual(old_rp03, (32, 3, 1, 1))
        self.assertEqual((answers["ex-rp-03"]["min_cost"], answers["ex-rp-03"]["spar"]), (32, 0))
        no_frag_rp06 = max(
            22 * cp + 16 * gl + 12 * lm + 11 * pr + 13 * fr
            for cp in (1, 2) for gl in range(3) for lm in range(3) for pr in range(4) for fr in range(3)
            if 18 * cp + 12 * gl + 8 * lm + 10 * pr + 14 * fr <= 75
            and 12 * cp + 10 * gl + 8 * lm + 11 * pr + 14 * fr <= 55
        )
        self.assertGreater(no_frag_rp06, answers["ex-rp-06"]["max_score"])

        # Fabricated evidence ID must fail exact match while preserving partial credit.
        md01 = next(t for t in EXTENSION_TASKS if t["task_id"] == "ex-md-01")
        bad_ev = dict(answers["ex-md-01"], evidence_ids=list(answers["ex-md-01"]["evidence_ids"]) + ["DOC-99"])
        scored_bad_ev = score_response(md01, answers["ex-md-01"], json.dumps(bad_ev))
        self.assertFalse(scored_bad_ev["exact_pass"])
        self.assertEqual(scored_bad_ev["fields_passed"], 2)
        self.assertFalse(scored_bad_ev["field_results"]["evidence_ids"]["passed"])

        # Boolean must not satisfy integer field.
        rp01 = next(t for t in EXTENSION_TASKS if t["task_id"] == "ex-rp-01")
        bad_bool = dict(answers["ex-rp-01"], herb_cycles=True)
        scored_bool = score_response(rp01, answers["ex-rp-01"], json.dumps(bad_bool))
        self.assertFalse(scored_bool["field_results"]["herb_cycles"]["passed"])


class HarderExtensionRunnerTests(unittest.TestCase):
    def test_pilot_101_preserved_and_extension_cli_defaults_to_2048(self) -> None:
        self.assertEqual(PILOT_VERSION, "argos-harder-pilot/1.0.1")
        self.assertEqual(tasks_sha256(), REQUIRED_PILOT_SHA256)
        self.assertEqual(runner.build_settings_signature(42, 512), REQUIRED_SIG_512)
        self.assertEqual(runner.build_settings_signature(42, 2048), REQUIRED_SIG_2048)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.main(["--verify-only"])
        self.assertEqual(rc, 0)
        p_ver = json.loads(buf.getvalue())
        self.assertNotIn("suite", p_ver)
        self.assertEqual(p_ver["pilot_version"], PILOT_VERSION)
        self.assertEqual(p_ver["tasks_sha256"], REQUIRED_PILOT_SHA256)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.main(["--dry-run"])
        self.assertEqual(rc, 0)
        p_dry = json.loads(buf.getvalue())
        self.assertNotIn("suite", p_dry)
        self.assertEqual(p_dry["settings"]["num_predict"], 512)
        self.assertEqual(p_dry["settings_signature"], REQUIRED_SIG_512)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.main(["--suite", "extension", "--verify-only"])
        self.assertEqual(rc, 0)
        e_ver = json.loads(buf.getvalue())
        self.assertEqual(e_ver["suite"], "extension")
        self.assertEqual(e_ver["pilot_version"], EXTENSION_VERSION)
        self.assertEqual(e_ver["tasks_sha256"], extension_tasks_sha256())
        self.assertEqual(e_ver["task_count"], 30)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.main(["--suite", "extension", "--dry-run"])
        self.assertEqual(rc, 0)
        e_dry = json.loads(buf.getvalue())
        self.assertEqual(e_dry["suite"], "extension")
        self.assertEqual(e_dry["pilot_version"], EXTENSION_VERSION)
        self.assertEqual(e_dry["settings"]["num_predict"], 2048)
        self.assertEqual(e_dry["settings_signature"], REQUIRED_SIG_2048)

    def test_cross_suite_resume_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            prog = Path(td) / "progress.jsonl"
            pilot_row = {
                "pilot_version": PILOT_VERSION,
                "tasks_sha256": tasks_sha256(),
                "settings_signature": REQUIRED_SIG_512,
                "model_requested": "m1",
                "model_digest": "d1",
                "task_id": "ar-01",
            }
            prog.write_text(json.dumps(pilot_row) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "suite mismatch"):
                runner.load_progress(
                    prog,
                    expected_version=EXTENSION_VERSION,
                    expected_sha=extension_tasks_sha256(),
                    expected_settings_sig=REQUIRED_SIG_2048,
                    expected_suite="extension",
                )

            ext_row = {
                "suite": "extension",
                "pilot_version": EXTENSION_VERSION,
                "tasks_sha256": extension_tasks_sha256(),
                "settings_signature": REQUIRED_SIG_2048,
                "model_requested": "m1",
                "model_digest": "d1",
                "task_id": "ex-ar-01",
            }
            prog.write_text(json.dumps(ext_row) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "suite mismatch"):
                runner.load_progress(
                    prog,
                    expected_version=PILOT_VERSION,
                    expected_sha=tasks_sha256(),
                    expected_settings_sig=REQUIRED_SIG_512,
                    expected_suite="pilot",
                )

            with self.assertRaisesRegex(ValueError, "settings_signature mismatch"):
                runner.load_progress(
                    prog,
                    expected_version=EXTENSION_VERSION,
                    expected_sha=extension_tasks_sha256(),
                    expected_settings_sig=REQUIRED_SIG_512,
                    expected_suite="extension",
                )

    def test_loopback_extension_run_uses_2048_and_tags_suite(self) -> None:
        answers = verify_all_extension_tasks()
        captured_options: list[dict[str, object]] = []
        unloaded: list[str] = []

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                pass

            def _send_json(self, code: int, payload: dict[str, object]) -> None:
                raw = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/api/tags":
                    self._send_json(200, {"models": [{"name": "mock-model:1", "digest": "sha256:abc"}]})
                elif self.path == "/api/ps":
                    self._send_json(200, {"models": []})
                else:
                    self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or "0")
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if body.get("keep_alive") == 0:
                    unloaded.append(str(body.get("model")))
                    self._send_json(200, {"model": body.get("model"), "done": True})
                    return
                captured_options.append(dict(body.get("options") or {}))
                self._send_json(200, {
                    "model": "mock-model:1",
                    "message": {
                        "role": "assistant",
                        "content": json.dumps(answers["ex-ar-01"]),
                        "thinking": "SECRET_REASONING_DO_NOT_LOG",
                    },
                    "done": True,
                    "done_reason": "stop",
                    "prompt_eval_count": 100,
                    "eval_count": 40,
                })

        srv = HTTPServer(("127.0.0.1", 0), _Handler)
        port = srv.server_port
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with tempfile.TemporaryDirectory() as td:
                out_dir = Path(td)
                rc, summary = runner.run_pilot(
                    endpoint=f"http://127.0.0.1:{port}/api/chat",
                    models=["mock-model:1"],
                    out_dir=out_dir,
                    suite="extension",
                    limit=1,
                    _allow_loopback_port=True,
                    _unload_wait_s=2.0,
                    _unload_poll_interval=0.05,
                )
                self.assertEqual(rc, 0)
                self.assertEqual(summary["suite"], "extension")
                self.assertEqual(summary["pilot_version"], EXTENSION_VERSION)
                self.assertEqual(summary["tasks_sha256"], extension_tasks_sha256())
                self.assertEqual(summary["settings"]["num_predict"], 2048)
                self.assertEqual(summary["settings_signature"], REQUIRED_SIG_2048)
                self.assertEqual(summary["models"]["mock-model:1"]["overall"]["exact_passed"], 1)
                self.assertEqual(captured_options[0]["num_predict"], 2048)
                self.assertEqual(unloaded, ["mock-model:1"])
                prog_text = (out_dir / "progress.jsonl").read_text(encoding="utf-8")
                self.assertNotIn("SECRET_REASONING_DO_NOT_LOG", prog_text)
                row = json.loads(prog_text.strip())
                self.assertEqual(row["suite"], "extension")
                self.assertEqual(row["task_id"], "ex-ar-01")
                self.assertTrue(row["exact_pass"])
        finally:
            srv.shutdown()
            srv.server_close()
            th.join(timeout=2.0)

    def test_python_311_syntax_compatible(self) -> None:
        targets = [
            REPO_ROOT / "scripts" / "harder_pilot" / "extension_tasks.py",
            REPO_ROOT / "scripts" / "harder_pilot" / "extension_verify.py",
            REPO_ROOT / "scripts" / "harder_pilot_runner.py",
            REPO_ROOT / "tests" / "test_harder_extension.py",
        ]
        for path in targets:
            src = path.read_text(encoding="utf-8")
            ast.parse(src, filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
