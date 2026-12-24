#!/usr/bin/env python3
"""Offline stdlib generator projecting validated harder-extension practice results into tests.js.

Strictly validates partition, suite version, task hash, generation settings, 60 unique rows,
exact model tags, types, missed field names, and summary/CSV aggregate agreement before
emitting a deterministic, privacy-safe public projection with zero raw outputs or machine metadata.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from harder_pilot.extension_tasks import (
    EXTENSION_TASKS,
    EXTENSION_VERSION,
    extension_public_tasks,
    extension_tasks_sha256,
)
from harder_pilot.extension_verify import verify_all_extension_tasks
from harder_pilot_runner import FIXED_SETTINGS, build_settings_signature

MARKER_START = "/* HARDER_PRACTICE_DATA_START */"
MARKER_END = "/* HARDER_PRACTICE_DATA_END */"

EXPECTED_SUITE = "extension"
EXPECTED_PARTITION = "practice"
EXPECTED_NUM_PREDICT = 2048
EXPECTED_SEED = 42
EXPECTED_MODELS = (
    "qwen3.8:27b",
    "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M",
)
MODEL_DISPLAY = {
    "qwen3.8:27b": ("Qwen3.8 27B", "Qwen3.8"),
    "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M": ("Qwen4 35B-A3B", "Qwen4"),
}
EXPECTED_CSV_COLUMNS = [
    "model",
    "task_id",
    "title",
    "category",
    "tier",
    "exact_pass",
    "fields_passed",
    "fields_total",
    "partial_percent",
    "failure_reason",
    "done_reason",
    "duration_s",
    "prompt_tokens",
    "eval_tokens",
    "missed_fields",
]
ALLOWED_FAILURE_REASONS = {
    "ok",
    "partial",
    "wrong_answer",
    "invalid_json",
    "multiple_json_blocks",
    "missing_json",
    "empty_response",
    "json_not_object",
    "not_scored",
}
ALLOWED_DONE_REASONS = {"stop", "length"}
CATEGORY_ORDER = (
    "advanced_reasoning",
    "resource_planning",
    "multi_document_investigation",
)
CATEGORY_META = {
    "advanced_reasoning": {"label": "Reasoning", "short_label": "Reasoning"},
    "resource_planning": {"label": "Planning", "short_label": "Planning"},
    "multi_document_investigation": {"label": "Documents", "short_label": "Documents"},
}
FOCUS_META = {
    "arithmetic_verification": {
        "label": "Arithmetic verification",
        "action": "Check unit conversions, revised balances, percentage returns, and caps step by step.",
    },
    "constraints": {
        "label": "Constraints",
        "action": "Verify every clue, scope link, and single-JSON format before finalizing.",
    },
    "optimization": {
        "label": "Optimization",
        "action": "List feasible options against every limit before selecting the minimum or maximum.",
    },
}
TASK_FOCUS_AREAS: dict[str, str] = {
    "ex-ar-01": "constraints",
    "ex-ar-02": "constraints",
    "ex-ar-03": "constraints",
    "ex-ar-04": "constraints",
    "ex-ar-05": "constraints",
    "ex-ar-06": "constraints",
    "ex-ar-07": "constraints",
    "ex-ar-08": "constraints",
    "ex-ar-09": "constraints",
    "ex-ar-10": "optimization",
    "ex-rp-01": "optimization",
    "ex-rp-02": "arithmetic_verification",
    "ex-rp-03": "optimization",
    "ex-rp-04": "arithmetic_verification",
    "ex-rp-05": "optimization",
    "ex-rp-06": "optimization",
    "ex-rp-07": "optimization",
    "ex-rp-08": "optimization",
    "ex-rp-09": "optimization",
    "ex-rp-10": "arithmetic_verification",
    "ex-md-01": "arithmetic_verification",
    "ex-md-02": "arithmetic_verification",
    "ex-md-03": "arithmetic_verification",
    "ex-md-04": "constraints",
    "ex-md-05": "constraints",
    "ex-md-06": "arithmetic_verification",
    "ex-md-07": "arithmetic_verification",
    "ex-md-08": "arithmetic_verification",
    "ex-md-09": "constraints",
    "ex-md-10": "arithmetic_verification",
}
FORBIDDEN_PROJECTION_SUBSTRINGS = (
    "model_digest",
    "evidence_sha256",
    "code_sha256",
    "updated_at",
    "reported_models",
    "raw_output",
    "thinking",
    "reasoning_text",
    "/mnt/",
    "/home/",
    "C:\\",
    "argos@",
    "192.168.",
)
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def canonical_field_token(field_type: str, value: Any) -> str:
    """Return canonical typed string for hashing public practice answers."""
    if field_type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"expected int value, got {type(value).__name__}")
        return f"int:{value}"
    if field_type == "bool":
        if not isinstance(value, bool):
            raise ValueError(f"expected bool value, got {type(value).__name__}")
        return "bool:true" if value else "bool:false"
    if field_type == "str":
        if not isinstance(value, str):
            raise ValueError(f"expected str value, got {type(value).__name__}")
        return f"str:{value.strip()}"
    if field_type == "str_set":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ValueError("expected str_set list of strings")
        norm = sorted({x.strip() for x in value})
        if len(norm) != len(value):
            raise ValueError("duplicate entries in canonical str_set")
        return "str_set:" + json.dumps(norm, ensure_ascii=True, separators=(",", ":"))
    raise ValueError(f"unsupported field type: {field_type!r}")


def field_value_sha256(field_type: str, value: Any) -> str:
    token = canonical_field_token(field_type, value)
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _require_int(raw: Any, label: str, *, allow_zero: bool = True) -> int:
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValueError(f"{label}: expected int, got {raw!r}")
    if raw < 0 or (not allow_zero and raw == 0):
        raise ValueError(f"{label}: out of range ({raw})")
    return raw


def _parse_csv_int(raw: str, label: str) -> int:
    if not re.fullmatch(r"\d+", raw):
        raise ValueError(f"{label}: invalid non-negative integer {raw!r}")
    return int(raw)


def _parse_csv_float(raw: str, label: str) -> float:
    try:
        val = float(raw)
    except ValueError as exc:
        raise ValueError(f"{label}: invalid float {raw!r}") from exc
    if not math.isfinite(val) or val < 0:
        raise ValueError(f"{label}: invalid non-negative finite float {raw!r}")
    return val


def validate_inputs(csv_path: Path, summary_path: Path) -> tuple[dict[str, Any], list[dict[str, Any]], list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Load and strictly validate summary JSON, scores CSV, and frozen extension tasks."""
    pub_tasks = extension_public_tasks()
    answers = verify_all_extension_tasks()
    expected_sha = extension_tasks_sha256()
    expected_sig = build_settings_signature(EXPECTED_SEED, EXPECTED_NUM_PREDICT)
    expected_settings = dict(FIXED_SETTINGS, num_predict=EXPECTED_NUM_PREDICT, seed=EXPECTED_SEED)

    if len(pub_tasks) != 30:
        raise ValueError(f"expected 30 public extension tasks, got {len(pub_tasks)}")
    task_map = {t["task_id"]: t for t in pub_tasks}
    if set(TASK_FOCUS_AREAS.keys()) != set(task_map.keys()):
        raise ValueError("TASK_FOCUS_AREAS keys do not match extension task IDs")
    for tid, area in TASK_FOCUS_AREAS.items():
        if area not in FOCUS_META:
            raise ValueError(f"{tid}: unknown focus area {area!r}")

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if not isinstance(summary, dict):
        raise ValueError("summary JSON must be an object")
    if summary.get("suite") != EXPECTED_SUITE:
        raise ValueError(f"suite mismatch: {summary.get('suite')!r}")
    if summary.get("partition") != EXPECTED_PARTITION:
        raise ValueError(f"partition must be 'practice', got {summary.get('partition')!r}")
    if summary.get("pilot_version") != EXTENSION_VERSION:
        raise ValueError(f"pilot_version mismatch: {summary.get('pilot_version')!r}")
    if summary.get("tasks_sha256") != expected_sha:
        raise ValueError("tasks_sha256 mismatch against extension_tasks.py")
    if summary.get("settings_signature") != expected_sig:
        raise ValueError(f"settings_signature mismatch: {summary.get('settings_signature')!r}")
    if summary.get("settings") != expected_settings:
        raise ValueError("settings mismatch against frozen calibration configuration")
    if summary.get("run_status") != "completed":
        raise ValueError(f"run_status must be 'completed', got {summary.get('run_status')!r}")
    if summary.get("reasoning_logged") is not False:
        raise ValueError("reasoning_logged must be false")
    if summary.get("stop_reason") != "":
        raise ValueError(f"stop_reason must be empty, got {summary.get('stop_reason')!r}")

    models_obj = summary.get("models")
    if not isinstance(models_obj, dict) or set(models_obj.keys()) != set(EXPECTED_MODELS):
        raise ValueError(f"models must be exact pair {EXPECTED_MODELS}")
    for m in EXPECTED_MODELS:
        m_info = models_obj[m]
        if not isinstance(m_info, dict):
            raise ValueError(f"summary.models[{m}] must be an object")
        digest = m_info.get("model_digest")
        if not isinstance(digest, str) or not _HEX64_RE.fullmatch(digest):
            raise ValueError(f"{m}: model_digest must be a 64-char lowercase hex string")
        if m_info.get("reported_models") != [m]:
            raise ValueError(f"{m}: reported_models mismatch: {m_info.get('reported_models')!r}")
        if not isinstance(m_info.get("overall"), dict) or not isinstance(m_info.get("by_category"), dict):
            raise ValueError(f"{m}: missing overall or by_category")
        if set(m_info["by_category"].keys()) != set(CATEGORY_ORDER):
            raise ValueError(f"{m}: unexpected categories {sorted(m_info['by_category'].keys())}")

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != EXPECTED_CSV_COLUMNS:
            raise ValueError(f"CSV header mismatch: {reader.fieldnames!r}")
        raw_rows = list(reader)

    if len(raw_rows) != 60:
        raise ValueError(f"expected exactly 60 CSV rows, got {len(raw_rows)}")

    seen_pairs: set[tuple[str, str]] = set()
    rows: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_rows, start=2):
        if None in raw or any(v is None for v in raw.values()):
            raise ValueError(f"row {idx}: malformed column count")
        model = raw["model"].strip()
        tid = raw["task_id"].strip()
        if model not in EXPECTED_MODELS:
            raise ValueError(f"row {idx}: unexpected model {model!r}")
        if tid not in task_map:
            raise ValueError(f"row {idx}: unknown task_id {tid!r}")
        pair = (model, tid)
        if pair in seen_pairs:
            raise ValueError(f"row {idx}: duplicate (model, task_id) {pair}")
        seen_pairs.add(pair)

        task = task_map[tid]
        if raw["title"] != task["title"]:
            raise ValueError(f"row {idx}: title mismatch for {tid}")
        if raw["category"] != task["category"]:
            raise ValueError(f"row {idx}: category mismatch for {tid}")
        tier = _parse_csv_int(raw["tier"], f"row {idx} tier")
        if tier != task["tier"]:
            raise ValueError(f"row {idx}: tier mismatch for {tid}")

        if raw["exact_pass"] not in ("0", "1"):
            raise ValueError(f"row {idx}: exact_pass must be '0' or '1'")
        exact = raw["exact_pass"] == "1"
        f_total = _parse_csv_int(raw["fields_total"], f"row {idx} fields_total")
        if f_total != len(task["response_fields"]):
            raise ValueError(f"row {idx}: fields_total mismatch for {tid}")
        f_passed = _parse_csv_int(raw["fields_passed"], f"row {idx} fields_passed")
        if f_passed > f_total:
            raise ValueError(f"row {idx}: fields_passed > fields_total")
        partial_pct = _parse_csv_float(raw["partial_percent"], f"row {idx} partial_percent")
        expected_pct = round(100.0 * f_passed / f_total, 2)
        if abs(partial_pct - expected_pct) > 0.011:
            raise ValueError(f"row {idx}: partial_percent {partial_pct} != {expected_pct}")

        reason = raw["failure_reason"].strip()
        if reason not in ALLOWED_FAILURE_REASONS:
            raise ValueError(f"row {idx}: invalid failure_reason {reason!r}")
        done_reason = raw["done_reason"].strip()
        if done_reason not in ALLOWED_DONE_REASONS:
            raise ValueError(f"row {idx}: invalid done_reason {done_reason!r}")

        dur_s = _parse_csv_float(raw["duration_s"], f"row {idx} duration_s")
        p_tok = _parse_csv_int(raw["prompt_tokens"], f"row {idx} prompt_tokens")
        e_tok = _parse_csv_int(raw["eval_tokens"], f"row {idx} eval_tokens")

        missed_raw = raw["missed_fields"].strip()
        missed = missed_raw.split() if missed_raw else []
        if len(set(missed)) != len(missed):
            raise ValueError(f"row {idx}: duplicate field in missed_fields")
        unknown_fields = [f for f in missed if f not in task["response_fields"]]
        if unknown_fields:
            raise ValueError(f"row {idx}: unknown missed_fields {unknown_fields}")
        if len(missed) != f_total - f_passed:
            raise ValueError(f"row {idx}: missed_fields count {len(missed)} != {f_total - f_passed}")

        if exact:
            if f_passed != f_total or reason != "ok" or missed:
                raise ValueError(f"row {idx}: exact_pass=1 inconsistent with fields/reason")
        else:
            if f_passed == f_total or reason == "ok":
                raise ValueError(f"row {idx}: exact_pass=0 inconsistent with fields/reason")
            is_parse_err = reason not in ("partial", "wrong_answer")
            if is_parse_err and f_passed != 0:
                raise ValueError(f"row {idx}: parse error {reason!r} cannot have fields_passed={f_passed}")
            if reason == "partial" and not (0 < f_passed < f_total):
                raise ValueError(f"row {idx}: partial reason requires 0 < fields_passed < fields_total")
            if reason == "wrong_answer" and f_passed != 0:
                raise ValueError(f"row {idx}: wrong_answer requires fields_passed == 0")

        rows.append({
            "model": model,
            "task_id": tid,
            "category": task["category"],
            "tier": tier,
            "exact_pass": exact,
            "fields_passed": f_passed,
            "fields_total": f_total,
            "partial_pct": expected_pct,
            "failure_reason": reason,
            "done_reason": done_reason,
            "duration_s": dur_s,
            "prompt_tokens": p_tok,
            "eval_tokens": e_tok,
            "missed_fields": sorted(missed),
        })

    # Verify every model covers all 30 tasks exactly once.
    for m in EXPECTED_MODELS:
        m_ids = {r["task_id"] for r in rows if r["model"] == m}
        if m_ids != set(task_map.keys()):
            raise ValueError(f"{m}: task coverage mismatch")

    # Cross-check CSV aggregates against summary.json per model and per category.
    def check_bucket(bucket_rows: list[dict[str, Any]], expected_bucket: dict[str, Any], label: str) -> None:
        total = len(bucket_rows)
        exact_cnt = sum(1 for r in bucket_rows if r["exact_pass"])
        f_passed = sum(r["fields_passed"] for r in bucket_rows)
        f_total = sum(r["fields_total"] for r in bucket_rows)
        parse_errs = sum(1 for r in bucket_rows if r["failure_reason"] not in ("ok", "partial", "wrong_answer"))
        mean_partial = sum(r["fields_passed"] / r["fields_total"] for r in bucket_rows) / total
        dur = sum(r["duration_s"] for r in bucket_rows)
        ptok = sum(r["prompt_tokens"] for r in bucket_rows)
        etok = sum(r["eval_tokens"] for r in bucket_rows)

        if _require_int(expected_bucket.get("total_tasks"), f"{label}.total_tasks", allow_zero=False) != total:
            raise ValueError(f"{label}: total_tasks mismatch")
        if _require_int(expected_bucket.get("completed"), f"{label}.completed", allow_zero=False) != total:
            raise ValueError(f"{label}: completed mismatch")
        for zero_key in ("api_errors", "timeouts", "model_mismatches"):
            if _require_int(expected_bucket.get(zero_key), f"{label}.{zero_key}") != 0:
                raise ValueError(f"{label}: expected {zero_key}=0")
        if _require_int(expected_bucket.get("exact_passed"), f"{label}.exact_passed") != exact_cnt:
            raise ValueError(f"{label}: exact_passed mismatch")
        if _require_int(expected_bucket.get("fields_passed"), f"{label}.fields_passed") != f_passed:
            raise ValueError(f"{label}: fields_passed mismatch")
        if _require_int(expected_bucket.get("fields_total"), f"{label}.fields_total", allow_zero=False) != f_total:
            raise ValueError(f"{label}: fields_total mismatch")
        if _require_int(expected_bucket.get("parse_errors"), f"{label}.parse_errors") != parse_errs:
            raise ValueError(f"{label}: parse_errors mismatch")
        if abs(float(expected_bucket.get("exact_rate_all", -1)) - (exact_cnt / total)) > 0.0002:
            raise ValueError(f"{label}: exact_rate_all mismatch")
        if abs(float(expected_bucket.get("exact_rate_completed", -1)) - (exact_cnt / total)) > 0.0002:
            raise ValueError(f"{label}: exact_rate_completed mismatch")
        if abs(float(expected_bucket.get("mean_partial_score", -1)) - mean_partial) > 0.0002:
            raise ValueError(f"{label}: mean_partial_score mismatch")
        if abs(float(expected_bucket.get("total_duration_s", -1)) - dur) > 0.01:
            raise ValueError(f"{label}: total_duration_s mismatch")
        if _require_int(expected_bucket.get("total_prompt_tokens"), f"{label}.total_prompt_tokens") != ptok:
            raise ValueError(f"{label}: total_prompt_tokens mismatch")
        if _require_int(expected_bucket.get("total_eval_tokens"), f"{label}.total_eval_tokens") != etok:
            raise ValueError(f"{label}: total_eval_tokens mismatch")
        if _require_int(expected_bucket.get("total_tokens"), f"{label}.total_tokens") != ptok + etok:
            raise ValueError(f"{label}: total_tokens mismatch")

    for m in EXPECTED_MODELS:
        m_rows = [r for r in rows if r["model"] == m]
        check_bucket(m_rows, models_obj[m]["overall"], f"{m}.overall")
        for cat in CATEGORY_ORDER:
            c_rows = [r for r in m_rows if r["category"] == cat]
            check_bucket(c_rows, models_obj[m]["by_category"][cat], f"{m}.{cat}")

    return summary, rows, pub_tasks, answers


def _output_issue_for_row(row: dict[str, Any]) -> str | None:
    if row["done_reason"] == "length":
        return "token_limit"
    if row["failure_reason"] not in ("ok", "partial", "wrong_answer"):
        return row["failure_reason"]
    return None


def _summarize_bucket(bucket_rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(bucket_rows)
    exact = sum(1 for r in bucket_rows if r["exact_pass"])
    f_passed = sum(r["fields_passed"] for r in bucket_rows)
    f_total = sum(r["fields_total"] for r in bucket_rows)
    token_limits = sum(1 for r in bucket_rows if r["done_reason"] == "length")
    multi_json = sum(1 for r in bucket_rows if r["failure_reason"] == "multiple_json_blocks")
    output_issues = sum(1 for r in bucket_rows if _output_issue_for_row(r) is not None)
    mean_partial = round(100.0 * sum(r["fields_passed"] / r["fields_total"] for r in bucket_rows) / total, 1) if total else 0.0
    return {
        "exact_passed": exact,
        "fields_passed": f_passed,
        "fields_total": f_total,
        "mean_partial_pct": mean_partial,
        "multi_json_blocks": multi_json,
        "output_issues": output_issues,
        "token_limits": token_limits,
        "total_tasks": total,
    }


def build_public_projection(csv_path: Path, summary_path: Path) -> dict[str, Any]:
    """Return safe, deterministic public projection dict (no digests, timings, paths, or raw outputs)."""
    summary, rows, pub_tasks, answers = validate_inputs(csv_path, summary_path)
    by_pair = {(r["model"], r["task_id"]): r for r in rows}

    models_out = []
    for m in EXPECTED_MODELS:
        m_rows = [r for r in rows if r["model"] == m]
        label, short_label = MODEL_DISPLAY[m]
        models_out.append({
            "by_category": {
                cat: _summarize_bucket([r for r in m_rows if r["category"] == cat])
                for cat in CATEGORY_ORDER
            },
            "id": m,
            "label": label,
            "overall": _summarize_bucket(m_rows),
            "short_label": short_label,
        })

    tasks_out = []
    for task in sorted(pub_tasks, key=lambda t: (CATEGORY_ORDER.index(t["category"]), t["task_id"])):
        tid = task["task_id"]
        results: dict[str, Any] = {}
        exact_flags = []
        for m in EXPECTED_MODELS:
            r = by_pair[(m, tid)]
            exact_flags.append(r["exact_pass"])
            results[m] = {
                "exact_pass": r["exact_pass"],
                "failure_reason": r["failure_reason"],
                "fields_passed": r["fields_passed"],
                "fields_total": r["fields_total"],
                "missed_fields": r["missed_fields"],
                "output_issue": _output_issue_for_row(r),
                "partial_pct": r["partial_pct"],
            }
        if all(exact_flags):
            outcome = "both_solved"
        elif any(exact_flags):
            outcome = "split"
        else:
            outcome = "shared_miss"

        expected_hashes = {
            key: field_value_sha256(ftype, answers[tid][key])
            for key, ftype in sorted(task["response_fields"].items())
        }
        tasks_out.append({
            "category": task["category"],
            "expected_sha256": expected_hashes,
            "focus_area": TASK_FOCUS_AREAS[tid],
            "outcome": outcome,
            "prompt": task["prompt"],
            "response_fields": dict(sorted(task["response_fields"].items())),
            "results": results,
            "task_id": tid,
            "tier": task["tier"],
            "title": task["title"],
        })

    projection = {
        "categories": [
            {"id": cat, "label": CATEGORY_META[cat]["label"], "short_label": CATEGORY_META[cat]["short_label"]}
            for cat in CATEGORY_ORDER
        ],
        "focus_areas": [
            {"action": FOCUS_META[k]["action"], "id": k, "label": FOCUS_META[k]["label"]}
            for k in ("arithmetic_verification", "constraints", "optimization")
        ],
        "models": models_out,
        "partition": EXPECTED_PARTITION,
        "settings": {
            "format_forced": summary["settings"]["format_forced"],
            "num_ctx": summary["settings"]["num_ctx"],
            "num_predict": summary["settings"]["num_predict"],
            "seed": summary["settings"]["seed"],
            "temperature": summary["settings"]["temperature"],
            "think": summary["settings"]["think"],
            "tools_enabled": summary["settings"]["tools_enabled"],
        },
        "settings_signature": summary["settings_signature"],
        "suite": EXPECTED_SUITE,
        "tasks": tasks_out,
        "tasks_sha256": summary["tasks_sha256"],
        "version": EXTENSION_VERSION,
    }

    serialized = json.dumps(projection, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    for forbidden in FORBIDDEN_PROJECTION_SUBSTRINGS:
        if forbidden in serialized:
            raise ValueError(f"forbidden metadata leaked into public projection: {forbidden!r}")
    return projection


def render_data_block(projection: dict[str, Any]) -> str:
    payload = json.dumps(projection, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return f"{MARKER_START}\nconst HARDER_PRACTICE_DATA = {payload};\n{MARKER_END}"


def inject_into_js(js_path: Path, block: str, *, check_only: bool = False) -> bool:
    text = js_path.read_text(encoding="utf-8")
    if text.count(MARKER_START) != 1 or text.count(MARKER_END) != 1:
        raise ValueError(f"{js_path}: expected exactly one marker pair")
    start_idx = text.index(MARKER_START)
    end_idx = text.index(MARKER_END) + len(MARKER_END)
    if end_idx <= start_idx:
        raise ValueError(f"{js_path}: malformed marker order")
    updated = text[:start_idx] + block + text[end_idx:]
    if updated == text:
        return True
    if check_only:
        return False
    js_path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate validated public Harder Practice data inside tests.js.")
    parser.add_argument("--csv", type=Path, required=True, help="Path to verified extension-scores.csv.")
    parser.add_argument("--summary", type=Path, required=True, help="Path to verified extension-summary.json.")
    parser.add_argument(
        "--out-js",
        type=Path,
        default=REPO_ROOT / "runtime" / "argoslive" / "web" / "static" / "tests.js",
        help="Target JS file containing HARDER_PRACTICE_DATA markers.",
    )
    parser.add_argument("--check", action="store_true", help="Exit non-zero if target JS differs from regenerated output.")
    args = parser.parse_args(argv)

    projection = build_public_projection(args.csv, args.summary)
    block = render_data_block(projection)
    ok = inject_into_js(args.out_js, block, check_only=args.check)
    if not ok:
        print(f"OUT_OF_DATE: {args.out_js}", file=sys.stderr)
        return 1
    counts = {
        "tasks": len(projection["tasks"]),
        "shared_misses": sum(1 for t in projection["tasks"] if t["outcome"] == "shared_miss"),
        "split": sum(1 for t in projection["tasks"] if t["outcome"] == "split"),
        "both_solved": sum(1 for t in projection["tasks"] if t["outcome"] == "both_solved"),
        "bytes": len(block.encode("utf-8")),
    }
    print(json.dumps({"status": "checked" if args.check else "updated", "out_js": str(args.out_js), **counts}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
