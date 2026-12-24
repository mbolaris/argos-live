"""Offline tests for Harder Practice generator, privacy projection, JS scoring parity, and static UI markup."""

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
from harder_pilot.extension_tasks import EXTENSION_TASKS, extension_tasks_sha256
from harder_pilot.extension_verify import verify_all_extension_tasks

DEFAULT_CSV = Path(r"C:\Users\mike\Documents\argos-extension-review-99ded54\extension-scores.csv")
DEFAULT_SUMMARY = Path(r"C:\Users\mike\Documents\argos-extension-review-99ded54\extension-summary.json")


def _extract_projection_from_js(js_text: str) -> dict:
    assert js_text.count(gen.MARKER_START) == 1
    assert js_text.count(gen.MARKER_END) == 1
    start = js_text.index(gen.MARKER_START) + len(gen.MARKER_START)
    end = js_text.index(gen.MARKER_END)
    body = js_text[start:end].strip()
    prefix = "const HARDER_PRACTICE_DATA = "
    assert body.startswith(prefix) and body.endswith(";")
    return json.loads(body[len(prefix) : -1])


class HarderPracticeGeneratorTests(unittest.TestCase):
    @unittest.skipUnless(DEFAULT_CSV.exists() and DEFAULT_SUMMARY.exists(), "verified calibration review files unavailable")
    def test_committed_tests_js_matches_generator_and_is_privacy_safe(self) -> None:
        js_path = STATIC_DIR / "tests.js"
        self.assertTrue(gen.inject_into_js(js_path, gen.render_data_block(gen.build_public_projection(DEFAULT_CSV, DEFAULT_SUMMARY)), check_only=True))

        proj = _extract_projection_from_js(js_path.read_text(encoding="utf-8"))
        self.assertEqual(proj["suite"], "extension")
        self.assertEqual(proj["partition"], "practice")
        self.assertEqual(proj["tasks_sha256"], extension_tasks_sha256())
        self.assertEqual(len(proj["tasks"]), 30)
        self.assertEqual(len(proj["models"]), 2)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "shared_miss"), 15)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "split"), 10)
        self.assertEqual(sum(1 for t in proj["tasks"] if t["outcome"] == "both_solved"), 5)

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

    @unittest.skipUnless(DEFAULT_CSV.exists() and DEFAULT_SUMMARY.exists(), "verified calibration review files unavailable")
    def test_strict_validation_rejects_bad_inputs(self) -> None:
        base_summary = json.loads(DEFAULT_SUMMARY.read_text(encoding="utf-8"))
        base_csv_lines = DEFAULT_CSV.read_text(encoding="utf-8").splitlines()

        with tempfile.TemporaryDirectory() as td:
            tdp = Path(td)
            good_csv = tdp / "scores.csv"
            good_sum = tdp / "summary.json"
            good_csv.write_text("\n".join(base_csv_lines) + "\n", encoding="utf-8")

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

            # Restore valid summary and test bad CSV mutations.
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
    def test_static_markup_scoping_csp_and_isolation(self) -> None:
        tests_html = (STATIC_DIR / "tests.html").read_text(encoding="utf-8")
        tests_css = (STATIC_DIR / "tests.css").read_text(encoding="utf-8")
        tests_js = (STATIC_DIR / "tests.js").read_text(encoding="utf-8")
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

        # Test Lab keeps Harder Practice above rings and preserves Qwen4 orbit distinction.
        self.assertIn('<body class="hp-tests-page">', tests_html)
        self.assertLess(tests_html.index('id="harder-practice"'), tests_html.index('id="visuals"'))
        self.assertLess(tests_html.index('id="harder-practice"'), tests_html.index('id="spotlight"'))
        self.assertIn("Separate from Harder practice above: these rings track Qwen4 comparison reports", tests_html)

        # No inline styles/scripts in HTML (CSP safe).
        self.assertIsNone(re.search(r"<script(?![^>]*\bsrc=)", tests_html, re.I))
        self.assertIsNone(re.search(r"<style\b", tests_html, re.I))
        self.assertIsNone(re.search(r"\bstyle=", tests_html, re.I))

        # Index has exactly ONE contiguous insertion inside #auto-climb and outside start/summary views.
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

        # Harder Practice CSS has no unscoped global element rules outside body.hp-tests-page / .hp-root / #hp-climb-focus.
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

        # Harder Practice section in tests.js uses no persistence or network APIs.
        hp_code = tests_js.split("/* Existing Test lab Qwen4 orbit", 1)[0]
        for forbidden in ("localStorage", "sessionStorage", "indexedDB", "fetch(", "XMLHttpRequest", "sendBeacon"):
            self.assertNotIn(forbidden, hp_code, f"unexpected persistence/network call in Harder Practice JS: {forbidden}")

    def test_js_scorer_parity_with_python_all_30_tasks(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node runtime unavailable")

        js_text = (STATIC_DIR / "tests.js").read_text(encoding="utf-8")
        proj = _extract_projection_from_js(js_text)
        answers = verify_all_extension_tasks()

        # Extract helper functions up to initHarderPractice().
        end_marker = "function initHarderPractice()"
        snippet = js_text[: js_text.index(end_marker)]
        # Execute in Node with minimal browser globals stubbed out.
        harness = snippet + r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = {hashes: {}, golden: {}, negatives: {}};
for (const s of input.hash_samples) out.hashes[s] = hpSha256Hex(s);
for (const task of HARDER_PRACTICE_DATA.tasks) {
  const ans = input.answers[task.task_id];
  out.golden[task.task_id] = hpScoreResponse(task, JSON.stringify(ans));
}
const ar02 = HARDER_PRACTICE_DATA.tasks.find(t => t.task_id === 'ex-ar-02');
const md01 = HARDER_PRACTICE_DATA.tasks.find(t => t.task_id === 'ex-md-01');
const rp01 = HARDER_PRACTICE_DATA.tasks.find(t => t.task_id === 'ex-rp-01');
const md01Ans = input.answers['ex-md-01'];
out.negatives.empty = hpScoreResponse(ar02, '   ');
out.negatives.invalid_json = hpScoreResponse(ar02, '{bad');
out.negatives.dup_key = hpScoreResponse(ar02, '{"c1":2,"c1":2,"c2":5,"c3":3}');
out.negatives.multi_fence = hpScoreResponse(ar02, '```json\n{"c1":2}\n```\n```json\n{"c2":5}\n```');
out.negatives.bool_as_int = hpScoreResponse(rp01, JSON.stringify({...input.answers['ex-rp-01'], herb_cycles: true}));
out.negatives.str_as_bool = hpScoreResponse(rp01, JSON.stringify({...input.answers['ex-rp-01'], feasible: 'true'}));
out.negatives.partial = hpScoreResponse(ar02, JSON.stringify({...input.answers['ex-ar-02'], c1: 9}));
out.negatives.reordered_set = hpScoreResponse(md01, JSON.stringify({...md01Ans, evidence_ids: [...md01Ans.evidence_ids].reverse()}));
out.negatives.dup_set_item = hpScoreResponse(md01, JSON.stringify({...md01Ans, evidence_ids: [...md01Ans.evidence_ids, md01Ans.evidence_ids[0]]}));
out.negatives.fenced_ok = hpScoreResponse(ar02, 'Here is my answer:\n```json\n' + JSON.stringify(input.answers['ex-ar-02']) + '\n```');
out.negatives.missing_key = hpScoreResponse(ar02, JSON.stringify({c1: input.answers['ex-ar-02'].c1, c2: input.answers['ex-ar-02'].c2}));
process.stdout.write(JSON.stringify(out));
"""
        samples = ["", "int:0", "bool:true", "str:hello world", "café", 'str_set:["DOC-01","DOC-02"]']
        with tempfile.TemporaryDirectory() as td:
            harness_path = Path(td) / "harness.js"
            harness_path.write_text(harness, encoding="utf-8")
            res = subprocess.run(
                [node, str(harness_path)],
                input=json.dumps({"hash_samples": samples, "answers": answers}),
                capture_output=True, text=True, check=True, timeout=20,
            )
        out = json.loads(res.stdout)
        for s in samples:
            self.assertEqual(out["hashes"][s], hashlib.sha256(s.encode("utf-8")).hexdigest(), s)
        for task in EXTENSION_TASKS:
            tid = task["task_id"]
            self.assertTrue(out["golden"][tid]["exact_pass"], f"JS golden failed for {tid}: {out['golden'][tid]}")
        self.assertEqual(out["negatives"]["empty"]["parse_status"], "empty_response")
        self.assertEqual(out["negatives"]["invalid_json"]["parse_status"], "invalid_json")
        self.assertEqual(out["negatives"]["dup_key"]["parse_status"], "invalid_json")
        self.assertEqual(out["negatives"]["multi_fence"]["parse_status"], "multiple_json_blocks")
        self.assertFalse(out["negatives"]["bool_as_int"]["results"][1]["passed"])
        self.assertEqual(out["negatives"]["bool_as_int"]["results"][1]["reason"], "wrong_type")
        self.assertFalse(out["negatives"]["str_as_bool"]["results"][0]["passed"])
        self.assertEqual(out["negatives"]["str_as_bool"]["results"][0]["reason"], "wrong_type")
        self.assertEqual(out["negatives"]["partial"]["fields_passed"], 2)
        self.assertFalse(out["negatives"]["partial"]["exact_pass"])
        self.assertTrue(out["negatives"]["reordered_set"]["exact_pass"])
        self.assertFalse(out["negatives"]["dup_set_item"]["exact_pass"])
        self.assertEqual(out["negatives"]["dup_set_item"]["results"][0]["reason"], "duplicate_item")
        self.assertTrue(out["negatives"]["fenced_ok"]["exact_pass"])
        self.assertEqual(out["negatives"]["missing_key"]["fields_passed"], 2)
        self.assertEqual(out["negatives"]["missing_key"]["results"][2]["reason"], "missing")
        self.assertEqual(len(proj["tasks"]), 30)

    def test_python_311_syntax_compatible(self) -> None:
        for path in (
            REPO_ROOT / "scripts" / "generate_harder_practice_assets.py",
            REPO_ROOT / "tests" / "test_harder_practice_ui.py",
        ):
            ast.parse(path.read_text(encoding="utf-8"), filename=str(path), feature_version=(3, 11))


if __name__ == "__main__":
    unittest.main()
