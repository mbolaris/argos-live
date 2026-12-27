"""Portable offline tests for Harder Practice generator, privacy projection, JS parity, and static UI markup."""

from __future__ import annotations

import ast
import copy
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
STATIC_DIR = REPO_ROOT / "runtime" / "argoslive" / "web" / "static"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import generate_harder_practice_assets as gen
from harder_pilot.extension_tasks import EXTENSION_TASKS, EXTENSION_VERSION, extension_tasks_sha256
from harder_pilot.extension_verify import verify_all_extension_tasks
from harder_pilot.verify import score_response
from harder_pilot_runner import FIXED_SETTINGS, build_settings_signature


def _extract_projection_from_js(js_text: str) -> dict:
    assert js_text.count(gen.MARKER_START) == 1
    assert js_text.count(gen.MARKER_END) == 1
    start = js_text.index(gen.MARKER_START) + len(gen.MARKER_START)
    end = js_text.index(gen.MARKER_END)
    body = js_text[start:end].strip()
    prefix = "const HARDER_PRACTICE_DATA = "
    assert body.startswith(prefix) and body.endswith(";")
    return json.loads(body[len(prefix) : -1])


def _build_portable_fixture_from_projection(proj: dict, td: Path) -> tuple[Path, Path]:
    """Synthesize a valid 60-row CSV + matching summary JSON strictly from frozen tasks & public projection."""
    csv_path = td / "scores.csv"
    sum_path = td / "summary.json"
    rows: list[dict[str, str]] = []
    models_summary: dict[str, dict] = {}

    def bucket(items: list[dict[str, str]]) -> dict:
        n = len(items)
        exact = sum(1 for r in items if r["exact_pass"] == "1")
        f_pass = sum(int(r["fields_passed"]) for r in items)
        f_tot = sum(int(r["fields_total"]) for r in items)
        parse_err = sum(1 for r in items if r["failure_reason"] not in ("ok", "partial", "wrong_answer"))
        mean_p = sum(int(r["fields_passed"]) / int(r["fields_total"]) for r in items) / n
        dur = round(sum(float(r["duration_s"]) for r in items), 3)
        ptok = sum(int(r["prompt_tokens"]) for r in items)
        etok = sum(int(r["eval_tokens"]) for r in items)
        return {
            "total_tasks": n,
            "completed": n,
            "api_errors": 0,
            "timeouts": 0,
            "model_mismatches": 0,
            "parse_errors": parse_err,
            "exact_passed": exact,
            "exact_rate_all": round(exact / n, 4),
            "exact_rate_completed": round(exact / n, 4),
            "fields_passed": f_pass,
            "fields_total": f_tot,
            "mean_partial_score": round(mean_p, 4),
            "total_duration_s": dur,
            "total_prompt_tokens": ptok,
            "total_eval_tokens": etok,
            "total_tokens": ptok + etok,
        }

    for mi, model_id in enumerate(gen.EXPECTED_MODELS):
        m_rows: list[dict[str, str]] = []
        for ti, task in enumerate(proj["tasks"]):
            res = task["results"][model_id]
            done_reason = "length" if res["output_issue"] == "token_limit" else "stop"
            row = {
                "model": model_id,
                "task_id": task["task_id"],
                "title": task["title"],
                "category": task["category"],
                "tier": str(task["tier"]),
                "exact_pass": "1" if res["exact_pass"] else "0",
                "fields_passed": str(res["fields_passed"]),
                "fields_total": str(res["fields_total"]),
                "partial_percent": f"{round(100.0 * res['fields_passed'] / res['fields_total'], 2):.2f}",
                "failure_reason": res["failure_reason"],
                "done_reason": done_reason,
                "duration_s": f"{1.0 + mi * 0.25 + ti * 0.01:.4f}",
                "prompt_tokens": str(200 + ti),
                "eval_tokens": str(2048 if done_reason == "length" else 50 + ti),
                "missed_fields": " ".join(res["missed_fields"]),
            }
            m_rows.append(row)
            rows.append(row)
        models_summary[model_id] = {
            "model_digest": hashlib.sha256(f"fixture:{model_id}".encode("utf-8")).hexdigest(),
            "reported_models": [model_id],
            "overall": bucket(m_rows),
            "by_category": {
                cat: bucket([r for r in m_rows if r["category"] == cat])
                for cat in gen.CATEGORY_ORDER
            },
        }

    summary = {
        "suite": "extension",
        "partition": "practice",
        "pilot_version": EXTENSION_VERSION,
        "tasks_sha256": extension_tasks_sha256(),
        "settings_signature": build_settings_signature(42, 2048),
        "settings": dict(FIXED_SETTINGS, num_predict=2048, seed=42),
        "run_status": "completed",
        "stop_reason": "",
        "reasoning_logged": False,
        "updated_at": "2026-01-01T00:00:00Z",
        "models": models_summary,
    }
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=gen.EXPECTED_CSV_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    sum_path.write_text(json.dumps(summary), encoding="utf-8")
    return csv_path, sum_path


class HarderPracticeGeneratorTests(unittest.TestCase):
    def test_committed_tests_js_matches_portable_roundtrip_and_is_privacy_safe(self) -> None:
        js_path = STATIC_DIR / "tests.js"
        proj = _extract_projection_from_js(js_path.read_text(encoding="utf-8"))
        self.assertEqual(proj["suite"], "extension")
        self.assertEqual(proj["partition"], "practice")
        self.assertEqual(proj["tasks_sha256"], extension_tasks_sha256())
        self.assertEqual(len(proj["tasks"]), 30)
        self.assertEqual(len(proj["models"]), 2)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "shared_miss"), 15)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "split"), 10)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "both_solved"), 5)

        with tempfile.TemporaryDirectory() as td:
            csv_path, sum_path = _build_portable_fixture_from_projection(proj, Path(td))
            rebuilt = gen.build_public_projection(csv_path, sum_path)
            self.assertEqual(rebuilt, proj)
            self.assertTrue(gen.inject_into_js(js_path, gen.render_data_block(rebuilt), check_only=True))

        raw = json.dumps(proj)
        for bad in (
            "model_digest",
            "evidence_sha256",
            "code_sha256",
            "updated_at",
            "reported_models",
            "duration_s",
            "prompt_tokens",
            "eval_tokens",
            "total_duration_s",
            "raw_output",
            "thinking",
            "C:\\",
            "/mnt/",
            "/home/",
            "argos@",
            "192.168.",
            "b45285c1cc1f",
            "bc31c9eabdf3",
        ):
            self.assertNotIn(bad, raw, f"private/machine metadata leaked: {bad}")

        # Verify no plaintext answer dictionary was embedded in the projection.
        answers = verify_all_extension_tasks()
        for task in proj["tasks"]:
            tid = task["task_id"]
            self.assertNotIn("answer", task)
            self.assertEqual(set(task["expected_sha256"].keys()), set(answers[tid].keys()))

    def test_strict_validation_rejects_bad_inputs(self) -> None:
        proj = _extract_projection_from_js((STATIC_DIR / "tests.js").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            good_csv, good_sum = _build_portable_fixture_from_projection(proj, tdp)
            base_summary = json.loads(good_sum.read_text(encoding="utf-8"))
            base_csv_lines = good_csv.read_text(encoding="utf-8").splitlines()

            cases = [
                ("partition", lambda s: s.__setitem__("partition", "heldout"), "partition"),
                ("version", lambda s: s.__setitem__("pilot_version", "argos-harder-extension/9.9.9"), "pilot_version"),
                ("hash", lambda s: s.__setitem__("tasks_sha256", "0" * 64), "tasks_sha256"),
                ("sig", lambda s: s.__setitem__("settings_signature", "deadbeefdeadbeef"), "settings_signature"),
                ("num_predict", lambda s: s["settings"].__setitem__("num_predict", 512), "settings mismatch"),
                ("run_status", lambda s: s.__setitem__("run_status", "stopped"), "run_status"),
                ("reasoning", lambda s: s.__setitem__("reasoning_logged", True), "reasoning_logged"),
                ("bad_digest", lambda s: s["models"]["qwen3.8:27b"].__setitem__("model_digest", "not-hex"), "model_digest"),
                ("agg_mismatch", lambda s: s["models"]["qwen3.8:27b"]["overall"].__setitem__("exact_passed", 11), "exact_passed mismatch"),
            ]
            for name, mut, pat in cases:
                s = copy.deepcopy(base_summary)
                mut(s)
                good_sum.write_text(json.dumps(s), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, pat, msg=f"case {name}"):
                    gen.validate_inputs(good_csv, good_sum)

            good_sum.write_text(json.dumps(base_summary), encoding="utf-8")

            # Duplicate row -> 61 rows
            dup_csv = tdp / "dup.csv"
            dup_csv.write_text("\n".join(base_csv_lines + [base_csv_lines[1]]) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "60 CSV rows"):
                gen.validate_inputs(dup_csv, good_sum)

            # Duplicate (model, task_id) keeping 60 rows
            dup60 = list(base_csv_lines)
            dup60[-1] = dup60[1]
            dup_csv.write_text("\n".join(dup60) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                gen.validate_inputs(dup_csv, good_sum)

            # Unknown missed field
            rows = list(csv.DictReader(base_csv_lines))
            rows[1]["missed_fields"] = "c1 c2 fake_field"
            bad_f = tdp / "badfield.csv"
            with bad_f.open("w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=gen.EXPECTED_CSV_COLUMNS)
                w.writeheader()
                w.writerows(rows)
            with self.assertRaisesRegex(ValueError, "unknown missed_fields"):
                gen.validate_inputs(bad_f, good_sum)

            # Parse error claiming non-zero fields_passed
            rows = list(csv.DictReader(base_csv_lines))
            rows[9]["fields_passed"] = "1"
            rows[9]["partial_percent"] = "25.0"
            rows[9]["missed_fields"] = "b2_start_h b3_start_h b4_start_h"
            with bad_f.open("w", encoding="utf-8", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=gen.EXPECTED_CSV_COLUMNS)
                w.writeheader()
                w.writerows(rows)
            with self.assertRaisesRegex(ValueError, "parse error"):
                gen.validate_inputs(bad_f, good_sum)


class HarderPracticeStaticAndScoringTests(unittest.TestCase):
    def test_static_markup_scoping_csp_iife_and_isolation(self) -> None:
        tests_html = (STATIC_DIR / "tests.html").read_text(encoding="utf-8")
        tests_css = (STATIC_DIR / "tests.css").read_text(encoding="utf-8")
        tests_js = (STATIC_DIR / "tests.js").read_text(encoding="utf-8")
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

        self.assertRegex(tests_html, r'<body[^>]*class="[^"]*\bhp-tests-page\b')
        self.assertLess(tests_html.index('id="harder-practice"'), tests_html.index('id="visuals"'))
        self.assertLess(tests_html.index('id="harder-practice"'), tests_html.index('id="spotlight"'))
        self.assertIn("Separate comparison reports. For running tests and campaigns, use Live tests.", tests_html)
        self.assertNotIn("NOT QWEN4 ORBIT", tests_js)
        self.assertIn("Public practice · ", tests_js)
        self.assertIn("Each model answered once. Use these results to choose what to practice.", tests_js)
        self.assertTrue(tests_js.lstrip().startswith("(() => {\n'use strict';"))
        self.assertTrue(tests_js.rstrip().endswith("})();"))

        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", tests_html, re.I))
        self.assertIsNone(re.search(r"<style\b", tests_html, re.I))
        self.assertIsNone(re.search(r"\bstyle=", tests_html, re.I))

        self.assertEqual(index_html.count("<!-- harder-practice:start -->"), 1)
        self.assertEqual(index_html.count("<!-- harder-practice:end -->"), 1)
        ac_start = index_html.index('id="auto-climb"')
        summary_end = index_html.index("</div>", index_html.index('id="auto-climb-restart-btn"'))
        ins_start = index_html.index("<!-- harder-practice:start -->")
        ins_end = index_html.index("<!-- harder-practice:end -->")
        ac_end = index_html.index("</section>", ins_end)
        self.assertGreater(ins_start, ac_start)
        self.assertGreater(ins_start, summary_end)
        self.assertLess(ins_end, ac_end)
        insertion = index_html[ins_start:ins_end]
        self.assertIn('id="hp-climb-focus"', insertion)
        self.assertIn('/tests.css?token=__SESSION_TOKEN__', insertion)
        self.assertIn('/tests.js?token=__SESSION_TOKEN__', insertion)

        stripped = re.sub(r"/\*.*?\*/", "", tests_css, flags=re.S)
        for line in stripped.splitlines():
            s = line.strip()
            if not s or s.startswith("@") or s == "}":
                continue
            if "{" in s:
                sel = s.split("{", 1)[0].strip()
                if sel.startswith(("from", "to")):
                    continue
                for part in sel.split(","):
                    p = part.strip()
                    self.assertTrue(
                        p.startswith(("body.hp-tests-page", ".hp-", "#hp-climb-focus")),
                        f"unscoped CSS selector in tests.css: {p!r}",
                    )

        hp_manual_code = tests_js.split("function initHarderClimbFocus()", 1)[0]
        for forbidden in ("localStorage", "sessionStorage", "indexedDB", "fetch(", "XMLHttpRequest", "sendBeacon"):
            self.assertNotIn(forbidden, hp_manual_code, f"unexpected persistence/network call in Harder Practice manual JS: {forbidden}")
        hp_focus_code = tests_js.split("function initHarderClimbFocus()", 1)[1].split("if (byId('harder-practice'))", 1)[0]
        self.assertIn("Run harder practice", hp_focus_code)
        self.assertNotIn("Run harder practice experiment (practice only)", hp_focus_code)
        self.assertNotIn("setInterval(", hp_focus_code)
        self.assertNotIn("/api/auto-climb'", hp_focus_code)
        self.assertNotIn('"/api/auto-climb"', hp_focus_code)
        self.assertIn("argos-auto-climb-state", hp_focus_code)
        self.assertIn("/api/auto-climb/start-harder-practice", hp_focus_code)
        self.assertIn("X-Argos-Token", hp_focus_code)
        for forbidden in ("localStorage", "sessionStorage", "indexedDB", "XMLHttpRequest", "sendBeacon"):
            self.assertNotIn(forbidden, hp_focus_code, f"unexpected persistence call in focus launcher JS: {forbidden}")

    def test_js_no_global_leaks_and_scorer_parity_with_python(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node runtime unavailable")

        js_text = (STATIC_DIR / "tests.js").read_text(encoding="utf-8")
        answers = verify_all_extension_tasks()
        by_id = {t["task_id"]: t for t in EXTENSION_TASKS}

        # 1. Confirm executing the full tests.js IIFE leaks zero properties onto globalThis.
        leak_harness = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync(process.argv[2], 'utf8');
const sandbox = {
  document: { getElementById: () => null },
  TextEncoder, Uint8Array, Uint32Array, DataView, Array, Object, Set, JSON, Math, Number, String, Symbol, Error, RegExp, URL, URLSearchParams, location: { origin: 'http://127.0.0.1:8765', search: '' },
};
sandbox.globalThis = sandbox;
const before = new Set(Object.keys(sandbox));
vm.runInNewContext(src, sandbox, { filename: 'tests.js' });
const leaked = Object.keys(sandbox).filter(k => !before.has(k));
process.stdout.write(JSON.stringify(leaked));
"""
        # 2. Extract helper body from inside the IIFE and run exact Python vs JS parity matrix.
        start_idx = js_text.index(gen.MARKER_START)
        end_idx = js_text.index("function initHarderPractice()")
        snippet = "'use strict';\n" + js_text[start_idx:end_idx]

        # Build diverse parity cases including float/exponent/-0/-0.0/big-int lexemes (field-level only).
        ar02 = answers["ex-ar-02"]
        rp01 = answers["ex-rp-01"]
        rp04 = answers["ex-rp-04"]
        md01 = answers["ex-md-01"]
        parity_cases = [
            ("ar02_float_2_0", "ex-ar-02", '{"c1":2.0,"c2":5,"c3":3}'),
            ("ar02_exp_2e0", "ex-ar-02", '{"c1":2e0,"c2":5,"c3":3}'),
            ("ar02_exp_2_0e0", "ex-ar-02", '{"c1":2.0e0,"c2":5,"c3":3}'),
            ("ar02_exp_2E_plus0", "ex-ar-02", '{"c1":2E+0,"c2":5,"c3":3}'),
            ("ar02_str_int", "ex-ar-02", '{"c1":"2","c2":5,"c3":3}'),
            ("ar02_null_field", "ex-ar-02", '{"c1":null,"c2":5,"c3":3}'),
            ("ar02_big_int", "ex-ar-02", '{"c1":99999999999999999999999,"c2":5,"c3":3}'),
            ("rp04_neg_zero_int", "ex-rp-04", '{"feasible":false,"roll_trays":-0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("rp04_neg_zero_float", "ex-rp-04", '{"feasible":false,"roll_trays":-0.0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("rp04_zero_float", "ex-rp-04", '{"feasible":false,"roll_trays":0.0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("rp04_zero_exp", "ex-rp-04", '{"feasible":false,"roll_trays":0e0,"mandatory_shortfall_tenths":10,"gas_left_if_forced_tenths":20}'),
            ("rp01_bool_as_int", "ex-rp-01", json.dumps({**rp01, "herb_cycles": True})),
            ("rp01_str_as_bool", "ex-rp-01", json.dumps({**rp01, "feasible": "true"})),
            ("ar02_empty", "ex-ar-02", "   "),
            ("ar02_invalid", "ex-ar-02", "{bad"),
            ("ar02_leading_zero", "ex-ar-02", '{"c1":02,"c2":5,"c3":3}'),
            ("ar02_dup_key", "ex-ar-02", '{"c1":2,"c1":2,"c2":5,"c3":3}'),
            ("ar02_nested_dup_key", "ex-ar-02", '{"c1":2,"c2":5,"c3":3,"extra":{"a":1,"a":2}}'),
            ("ar02_multi_fence", "ex-ar-02", '```json\n{"c1":2}\n```\n```json\n{"c2":5}\n```'),
            ("ar02_fenced_ok", "ex-ar-02", "Here:\n```json\n" + json.dumps(ar02) + "\n```"),
            ("ar02_missing_key", "ex-ar-02", json.dumps({"c1": ar02["c1"], "c2": ar02["c2"]})),
            ("ar02_json_array", "ex-ar-02", "[1,2,3]"),
            ("md01_reordered_set", "ex-md-01", json.dumps({**md01, "evidence_ids": list(reversed(md01["evidence_ids"]))})),
            ("md01_dup_set_item", "ex-md-01", json.dumps({**md01, "evidence_ids": md01["evidence_ids"] + [md01["evidence_ids"][0]]})),
            ("md01_float_in_set", "ex-md-01", json.dumps({**md01, "evidence_ids": md01["evidence_ids"][:-1] + [1.0]})),
        ]
        # Add every task's golden answer and a numeric-lexeme variant on every int field!
        for task in EXTENSION_TASKS:
            tid = task["task_id"]
            parity_cases.append((f"golden_{tid}", tid, json.dumps(answers[tid])))
            for key, ftype in task["response_fields"].items():
                if ftype == "int":
                    val = answers[tid][key]
                    parts = [
                        f"{json.dumps(k)}:{f'{val}.0' if k == key else json.dumps(v)}"
                        for k, v in answers[tid].items()
                    ]
                    parity_cases.append((f"float_{tid}_{key}", tid, "{" + ",".join(parts) + "}"))
                    parts_exp = [
                        f"{json.dumps(k)}:{f'{val}e0' if k == key else json.dumps(v)}"
                        for k, v in answers[tid].items()
                    ]
                    parity_cases.append((f"exp_{tid}_{key}", tid, "{" + ",".join(parts_exp) + "}"))

        harness = snippet + r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const byIdMap = Object.fromEntries(HARDER_PRACTICE_DATA.tasks.map(t => [t.task_id, t]));
const out = {hashes: {}, results: {}};
for (const s of input.hash_samples) out.hashes[s] = hpSha256Hex(s);
for (const [name, tid, text] of input.cases) {
  out.results[name] = hpScoreResponse(byIdMap[tid], text);
}
process.stdout.write(JSON.stringify(out));
"""
        samples = ["", "int:0", "bool:true", "str:hello world", "café", 'str_set:["DOC-01","DOC-02"]']
        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            leak_js = tdp / "leak.js"
            leak_js.write_text(leak_harness, encoding="utf-8")
            leak_res = subprocess.run(
                [node, str(leak_js), str(STATIC_DIR / "tests.js")],
                capture_output=True, text=True, encoding="utf-8", check=True, timeout=20,
            )
            self.assertEqual(json.loads(leak_res.stdout), [], "tests.js leaked globals onto window/globalThis")

            harness_path = tdp / "harness.js"
            harness_path.write_text(harness, encoding="utf-8")
            res = subprocess.run(
                [node, str(harness_path)],
                input=json.dumps({"hash_samples": samples, "cases": parity_cases}),
                capture_output=True, text=True, encoding="utf-8", check=True, timeout=20,
            )

        out = json.loads(res.stdout)
        for s in samples:
            self.assertEqual(out["hashes"][s], hashlib.sha256(s.encode("utf-8")).hexdigest(), s)

        for name, tid, text in parity_cases:
            py_sc = score_response(by_id[tid], answers[tid], text)
            js_sc = out["results"][name]
            self.assertEqual(js_sc["parse_status"], py_sc["parse_status"], f"{name}: parse_status mismatch")
            self.assertEqual(js_sc["exact_pass"], py_sc["exact_pass"], f"{name}: exact_pass mismatch")
            self.assertEqual(js_sc["fields_passed"], py_sc["fields_passed"], f"{name}: fields_passed mismatch")
            self.assertEqual(js_sc["fields_total"], py_sc["fields_total"], f"{name}: fields_total mismatch")
            for fr in js_sc["results"]:
                self.assertEqual(fr["passed"], py_sc["field_results"][fr["key"]]["passed"], f"{name}.{fr['key']}: field pass mismatch")

        # Verify field-level behavior explicitly on 2.0 / 2e0 / -0.0 / big int.
        c1_float = out["results"]["ar02_float_2_0"]
        self.assertEqual((c1_float["parse_status"], c1_float["fields_passed"]), ("ok", 2))
        self.assertEqual(next(r for r in c1_float["results"] if r["key"] == "c1")["reason"], "wrong_type")
        c1_exp = out["results"]["ar02_exp_2e0"]
        self.assertEqual((c1_exp["parse_status"], c1_exp["fields_passed"]), ("ok", 2))
        self.assertEqual(next(r for r in c1_exp["results"] if r["key"] == "c1")["reason"], "wrong_type")
        rz_float = out["results"]["rp04_neg_zero_float"]
        self.assertEqual((rz_float["parse_status"], rz_float["fields_passed"]), ("ok", 3))
        self.assertEqual(next(r for r in rz_float["results"] if r["key"] == "roll_trays")["reason"], "wrong_type")
        rz_int = out["results"]["rp04_neg_zero_int"]
        self.assertTrue(rz_int["exact_pass"])
        bi = out["results"]["ar02_big_int"]
        self.assertEqual((bi["parse_status"], bi["fields_passed"]), ("ok", 2))
        self.assertEqual(next(r for r in bi["results"] if r["key"] == "c1")["reason"], "mismatch")

    def test_python_311_syntax_compatible(self) -> None:
        for path in (
            REPO_ROOT / "scripts" / "generate_harder_practice_assets.py",
            REPO_ROOT / "tests" / "test_harder_practice_ui.py",
        ):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
