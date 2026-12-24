"""Public-practice-only Harder Extension experiment support for Auto Climb.

Uses only Python stdlib and never accesses held-out or private transfer pools.
All prompt strategies are ephemeral prompt-only prefixes: no persistent file,
instruction, model, or validation inventory mutation is ever performed.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from . import budgeted, turn_diagnostics

FIXTURE_PATH = Path(__file__).with_name("data") / "assistant-trials" / "harder-extension-practice.json"
FIXTURE_SCHEMA = "argos-harder-practice-fixture/1"
SUITE = "extension"
VERSION = "argos-harder-extension/1.0.0"
PARTITION = "practice"
EXPECTED_TASK_COUNT = 30
ALLOWED_FIELD_TYPES = frozenset(("int", "bool", "str", "str_set", "str_list"))
ALLOWED_CATEGORIES = frozenset((
    "advanced_reasoning",
    "resource_planning",
    "multi_document_investigation",
))
ALLOWED_FOCUS_AREAS = frozenset((
    "arithmetic_verification",
    "constraints",
    "optimization",
))
ALLOWED_PARSE_STATUSES = frozenset((
    "ok",
    "empty_response",
    "invalid_json",
    "multiple_json_blocks",
    "json_not_object",
))
_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)

PROMPT_STRATEGIES: tuple[dict[str, str], ...] = (
    {
        "id": "verify-constraints",
        "title": "Verify every constraint",
        "focus_area": "constraints",
        "change": "Prepend a temporary prompt-only prefix asking the model to verify every constraint, exclusion, and reference link before answering.",
        "cost": "0 MB download · temporary prefix only · 30 paired questions",
        "verification": "Paired retest on the same 30 public practice questions (practice only, never promoted)",
        "prefix": (
            "Before writing your answer, verify every listed constraint, exclusion, deadline, "
            "and cross-record reference link against your candidate solution. "
            "Check that no entity, unit, or earlier superseded record is mixed in, then output ONLY the single requested JSON object."
        ),
        "default_rationale": "Multiple baseline misses involved constraint, scope, or record-linking errors.",
    },
    {
        "id": "step-by-step-arithmetic",
        "title": "Verify units and arithmetic",
        "focus_area": "arithmetic_verification",
        "change": "Prepend a temporary prompt-only prefix asking the model to convert units first and verify each balance step.",
        "cost": "0 MB download · temporary prefix only · 30 paired questions",
        "verification": "Paired retest on the same 30 public practice questions (practice only, never promoted)",
        "prefix": (
            "Work carefully before writing JSON: convert all quantities to the requested base unit first, "
            "apply only the latest signed amendment for each revised line in date order, calculate percentage/fractional "
            "returns on the effective revised amount, apply caps/floors explicitly, and recheck every arithmetic step once. "
            "Then output ONLY the single requested JSON object."
        ),
        "default_rationale": "Multiple baseline misses involved unit conversions, revised balances, or derived totals.",
    },
    {
        "id": "enumerate-feasible-options",
        "title": "Check feasible optima",
        "focus_area": "optimization",
        "change": "Prepend a temporary prompt-only prefix asking the model to check all hard limits and compare feasible options before optimizing.",
        "cost": "0 MB download · temporary prefix only · 30 paired questions",
        "verification": "Paired retest on the same 30 public practice questions (practice only, never promoted)",
        "prefix": (
            "Before writing JSON, check every hard limit (budget, weight, volume, time, reserve floor, mandatory minimums, "
            "and special-slot caps) on your candidate plan, compare nearby feasible integer combinations to confirm "
            "the true minimum or maximum, and verify every reported total from the chosen counts. "
            "Then output ONLY the single requested JSON object."
        ),
        "default_rationale": "Multiple baseline misses involved optimization or multi-limit feasibility checks.",
    },
    {
        "id": "single-json-discipline",
        "title": "Single strict JSON reply",
        "focus_area": "format",
        "change": "Prepend a temporary prompt-only prefix enforcing exactly one JSON object with exact key names and primitive types.",
        "cost": "0 MB download · temporary prefix only · 30 paired questions",
        "verification": "Paired retest on the same 30 public practice questions (practice only, never promoted)",
        "prefix": (
            "Do not output multiple JSON blocks, drafts, commentary, or markdown prose. "
            "Return exactly ONE valid JSON object with no duplicate keys and exact requested types "
            "(use bare integers like 5, never 5.0 or strings, for integer fields; true/false for booleans). "
            "Keep your reply concise so it finishes well before the token limit."
        ),
        "default_rationale": "Baseline responses had multiple JSON blocks, invalid JSON, or output truncations.",
    },
)
STRATEGIES_BY_ID: dict[str, dict[str, str]] = {s["id"]: s for s in PROMPT_STRATEGIES}


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _recompute_tasks_sha256(version: str, tasks: list[dict[str, Any]]) -> str:
    """Recompute scripts/harder_pilot/extension_tasks.py:extension_tasks_sha256()."""
    payload = {
        "pilot_version": version,
        "tasks": [
            {
                "task_id": t["id"],
                "category": t["category"],
                "tier": t["tier"],
                "partition": t["partition"],
                "title": t["title"],
                "prompt": t["prompt"],
                "response_fields": dict(t["response_fields"]),
            }
            for t in tasks
        ],
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def load_fixture(path: Path = FIXTURE_PATH) -> dict[str, Any]:
    """Load and strictly verify the public practice-only extension fixture."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Harder practice fixture must be a JSON object")
    if data.get("schema") != FIXTURE_SCHEMA:
        raise ValueError(f"Invalid harder practice fixture schema: {data.get('schema')!r}")
    if data.get("suite") != SUITE:
        raise ValueError(f"Invalid harder practice suite: {data.get('suite')!r}")
    if data.get("version") != VERSION:
        raise ValueError(f"Invalid harder practice version: {data.get('version')!r}")
    if data.get("partition") != PARTITION:
        raise ValueError("Harder practice fixture must be practice-only")

    recorded_fixture_sha = data.get("fixture_sha256")
    if not isinstance(recorded_fixture_sha, str) or not _HEX64_RE.fullmatch(recorded_fixture_sha):
        raise ValueError("Harder practice fixture missing valid fixture_sha256")
    body = {k: v for k, v in data.items() if k != "fixture_sha256"}
    if hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest() != recorded_fixture_sha:
        raise ValueError("Harder practice fixture integrity check failed")

    tasks = data.get("tasks")
    if not isinstance(tasks, list) or len(tasks) != EXPECTED_TASK_COUNT:
        raise ValueError(f"Harder practice fixture must contain exactly {EXPECTED_TASK_COUNT} tasks")
    seen_ids: set[str] = set()
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError("Harder practice task must be an object")
        tid = task.get("id")
        if not isinstance(tid, str) or not tid.startswith("ex-") or tid in seen_ids:
            raise ValueError(f"Invalid or duplicate task ID in fixture: {tid!r}")
        seen_ids.add(tid)
        if task.get("partition") != PARTITION:
            raise ValueError(f"{tid}: non-practice partition refused")
        if task.get("category") not in ALLOWED_CATEGORIES:
            raise ValueError(f"{tid}: invalid category {task.get('category')!r}")
        if task.get("tier") not in (1, 2, 3) or type(task.get("tier")) is not int:
            raise ValueError(f"{tid}: invalid tier {task.get('tier')!r}")
        if task.get("focus_area") not in ALLOWED_FOCUS_AREAS:
            raise ValueError(f"{tid}: invalid focus_area {task.get('focus_area')!r}")
        if not isinstance(task.get("title"), str) or not task["title"].strip():
            raise ValueError(f"{tid}: missing title")
        if not isinstance(task.get("prompt"), str) or not task["prompt"].strip():
            raise ValueError(f"{tid}: missing prompt")
        rfields = task.get("response_fields")
        ehashes = task.get("expected_sha256")
        if not isinstance(rfields, dict) or not rfields or not isinstance(ehashes, dict):
            raise ValueError(f"{tid}: missing response_fields or expected_sha256")
        if set(rfields.keys()) != set(ehashes.keys()):
            raise ValueError(f"{tid}: response_fields and expected_sha256 keys differ")
        for key, ftype in rfields.items():
            if not isinstance(key, str) or not key or ftype not in ALLOWED_FIELD_TYPES:
                raise ValueError(f"{tid}: invalid field schema {key!r}:{ftype!r}")
            digest = ehashes[key]
            if not isinstance(digest, str) or not _HEX64_RE.fullmatch(digest):
                raise ValueError(f"{tid}: invalid expected_sha256 for {key!r}")

    recorded_tasks_sha = data.get("tasks_sha256")
    if (
        not isinstance(recorded_tasks_sha, str)
        or not _HEX64_RE.fullmatch(recorded_tasks_sha)
        or _recompute_tasks_sha256(VERSION, tasks) != recorded_tasks_sha
    ):
        raise ValueError("Harder practice tasks_sha256 mismatch")

    return data


def _no_dup_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate JSON key: {k}")
        obj[k] = v
    return obj


def extract_json_object(content: str) -> tuple[dict[str, Any] | None, str]:
    """Match scripts/harder_pilot/verify.py:extract_json_object()."""
    if not isinstance(content, str) or not content.strip():
        return None, "empty_response"
    text = content.strip()
    candidates = [text]
    fenced = _FENCE_RE.findall(text)
    if len(fenced) == 1:
        candidates.insert(0, fenced[0].strip())
    elif len(fenced) > 1:
        return None, "multiple_json_blocks"
    for cand in candidates:
        try:
            parsed = json.loads(cand, object_pairs_hook=_no_dup_pairs_hook)
        except Exception:
            continue
        if isinstance(parsed, dict):
            return parsed, "ok"
        return None, "json_not_object"
    return None, "invalid_json"


def _canonical_field_token(field_type: str, value: Any) -> tuple[str | None, str]:
    if field_type == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            return None, "wrong_type"
        return f"int:{value}", "ok"
    if field_type == "bool":
        if not isinstance(value, bool):
            return None, "wrong_type"
        return ("bool:true" if value else "bool:false"), "ok"
    if field_type == "str":
        if not isinstance(value, str):
            return None, "wrong_type"
        return f"str:{value.strip()}", "ok"
    if field_type == "str_set":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return None, "wrong_type"
        norm = [x.strip() for x in value]
        if len(set(norm)) != len(norm):
            return None, "duplicate_item"
        return "str_set:" + json.dumps(sorted(norm), ensure_ascii=True, separators=(",", ":")), "ok"
    if field_type == "str_list":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            return None, "wrong_type"
        norm = [x.strip() for x in value]
        return "str_list:" + json.dumps(norm, ensure_ascii=True, separators=(",", ":")), "ok"
    return None, "wrong_type"


def score_task_reply(task: dict[str, Any], content: str) -> dict[str, Any]:
    """Score one reply with exact typed parity to scripts/harder_pilot/verify.py (no plaintext keys)."""
    parsed, parse_status = extract_json_object(content)
    schema = task["response_fields"]
    hashes = task["expected_sha256"]
    fields_total = len(schema)
    if parsed is None:
        return {
            "parse_status": parse_status,
            "exact_pass": False,
            "fields_passed": 0,
            "fields_total": fields_total,
            "field_score": 0.0,
            "checks": {k: False for k in sorted(schema)},
            "field_reasons": {k: parse_status for k in sorted(schema)},
            "missed_fields": sorted(schema),
            "failure_reason": parse_status,
        }

    passed = 0
    checks: dict[str, bool] = {}
    reasons: dict[str, str] = {}
    missed: list[str] = []
    for key in sorted(schema):
        if key not in parsed:
            checks[key] = False
            reasons[key] = "missing"
            missed.append(key)
            continue
        token, tok_status = _canonical_field_token(schema[key], parsed[key])
        if token is None:
            checks[key] = False
            reasons[key] = tok_status
            missed.append(key)
            continue
        ok = _sha256_text(token) == hashes[key]
        checks[key] = ok
        reasons[key] = "ok" if ok else "mismatch"
        if ok:
            passed += 1
        else:
            missed.append(key)

    exact = passed == fields_total
    reason = "ok" if exact else ("partial" if passed > 0 else "wrong_answer")
    return {
        "parse_status": "ok",
        "exact_pass": exact,
        "fields_passed": passed,
        "fields_total": fields_total,
        "field_score": round(passed / fields_total, 4) if fields_total else 0.0,
        "checks": checks,
        "field_reasons": reasons,
        "missed_fields": missed,
        "failure_reason": reason,
    }


def _safe_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    cleaned = " ".join("".join(ch for ch in value if ord(ch) >= 32 or ch in "\n\t").split())
    return cleaned[:limit]


_MALFORMED_PARSE_STATUSES = frozenset((
    "invalid_json",
    "multiple_json_blocks",
    "json_not_object",
))


def _is_verified_empty_item(item: dict[str, Any]) -> bool:
    """Require full budgeted.valid_usage(), matching session ID, and no conflicting usage."""
    if item.get("parse_status") != "empty_response" or "generation_usage" in item:
        return False
    eu = item.get("empty_turn_usage")
    sid = item.get("assistant_session_id")
    return (
        budgeted.valid_usage(eu)
        and isinstance(sid, str) and bool(sid)
        and eu["session_id"] == sid
    )


def summarize_results(items: list[dict[str, Any]], tasks_by_id: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Build aggregate-only exact/partial/output-issue summary (no raw replies or answer keys)."""
    def bucket(subset: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(subset)
        exact = sum(1 for it in subset if it.get("passed") is True)
        f_pass = sum(int(it.get("fields_passed") or 0) for it in subset)
        f_tot = sum(int(it.get("fields_total") or 0) for it in subset)
        parse_errs = sum(1 for it in subset if it.get("parse_status") != "ok")
        multi_json = sum(1 for it in subset if it.get("parse_status") == "multiple_json_blocks")
        verified_empty = 0
        unverified_empty = 0
        malformed = 0
        wrong_answer = 0
        partial_wrong = 0
        obs_last: list[int] = []
        obs_total: list[int] = []
        empty_last: list[int] = []
        empty_total: list[int] = []
        for it in subset:
            ps = it.get("parse_status")
            eu = it.get("empty_turn_usage")
            gu = it.get("generation_usage")
            has_empty_key = "empty_turn_usage" in it
            has_gen_key = "generation_usage" in it
            if ps == "empty_response":
                if _is_verified_empty_item(it):
                    verified_empty += 1
                    obs_last.append(eu["output_tokens"])
                    obs_total.append(eu["total_output_tokens"])
                    empty_last.append(eu["output_tokens"])
                    empty_total.append(eu["total_output_tokens"])
                else:
                    unverified_empty += 1
            elif ps in _MALFORMED_PARSE_STATUSES:
                malformed += 1
                if not has_empty_key and has_gen_key and budgeted.valid_generation_usage(gu):
                    obs_last.append(gu["last_output_tokens"])
                    obs_total.append(gu["total_output_tokens"])
            elif ps == "ok":
                if it.get("passed") is not True:
                    if int(it.get("fields_passed") or 0) > 0:
                        partial_wrong += 1
                    else:
                        wrong_answer += 1
                if not has_empty_key and has_gen_key and budgeted.valid_generation_usage(gu):
                    obs_last.append(gu["last_output_tokens"])
                    obs_total.append(gu["total_output_tokens"])
            elif not has_empty_key and has_gen_key and budgeted.valid_generation_usage(gu):
                obs_last.append(gu["last_output_tokens"])
                obs_total.append(gu["total_output_tokens"])
        observed_turns = len(obs_last)
        empty_observed = len(empty_last)
        mean_partial = round(
            100.0 * sum((int(it.get("fields_passed") or 0) / int(it["fields_total"])) for it in subset if it.get("fields_total")) / total,
            1,
        ) if total else 0.0
        return {
            "exact_passed": exact,
            "total_tasks": total,
            "fields_passed": f_pass,
            "fields_total": f_tot,
            "mean_partial_pct": mean_partial,
            "parse_errors": parse_errs,
            "multi_json_blocks": multi_json,
            "verified_empty_replies": verified_empty,
            "unverified_empty_replies": unverified_empty,
            "malformed_replies": malformed,
            "wrong_replies": wrong_answer + partial_wrong,
            "wrong_answer_replies": wrong_answer,
            "partial_replies": partial_wrong,
            "observed_tokens": {
                "observed_turns": observed_turns,
                "unrecorded_turns": total - observed_turns,
                "last_call_output_tokens_sum": sum(obs_last) if observed_turns else None,
                "last_call_output_tokens_max": max(obs_last) if observed_turns else None,
                "total_output_tokens_sum": sum(obs_total) if observed_turns else None,
                "empty_observed_count": empty_observed,
                "empty_last_call_output_tokens_sum": sum(empty_last) if empty_observed else None,
                "empty_last_call_output_tokens_max": max(empty_last) if empty_observed else None,
                "empty_total_output_tokens_sum": sum(empty_total) if empty_observed else None,
            },
        }

    by_category: dict[str, dict[str, Any]] = {}
    for cat in sorted(ALLOWED_CATEGORIES):
        by_category[cat] = bucket([
            it for it in items
            if tasks_by_id.get(it.get("task_id"), {}).get("category") == cat
        ])
    by_focus: dict[str, dict[str, Any]] = {}
    for area in sorted(ALLOWED_FOCUS_AREAS):
        by_focus[area] = bucket([
            it for it in items
            if tasks_by_id.get(it.get("task_id"), {}).get("focus_area") == area
        ])
    return {
        "overall": {**bucket(items), "turn_diagnostics": turn_diagnostics.summarize(items)},
        "by_category": by_category,
        "by_focus": by_focus,
        "missed_task_ids": [it["task_id"] for it in items if it.get("passed") is not True],
    }


def build_choice_prompt(failure_summary: dict[str, Any]) -> str:
    """Ask Argos itself to choose ONE bounded prompt-only prefix from aggregate baseline failures."""
    options = [
        {"id": s["id"], "title": s["title"], "targets": s["focus_area"]}
        for s in PROMPT_STRATEGIES
    ]
    facts = {
        # Argos sees aggregate counts only, never the per-question rows.
        "overall": {k: v for k, v in failure_summary["overall"].items() if k != "turn_diagnostics"},
        "by_focus": failure_summary["by_focus"],
        "by_category": failure_summary["by_category"],
        "missed_count": len(failure_summary.get("missed_task_ids", [])),
    }
    return (
        "You are Argos selecting ONE bounded, temporary prompt-only prefix to test on the same 30 public "
        "practice questions next. Do not call tools, do not edit any file, and do not propose model changes. "
        "Inspect the aggregate baseline failures below (no answers are shown), pick the single strategy ID "
        "that best targets the main failure pattern, explain briefly why, and state a testable prediction "
        "for the paired retest. "
        "Verified empty replies (incomplete turns with no visible reply and observed output tokens), "
        "malformed JSON replies, and wrong/partial JSON replies are counted separately. "
        "Do not assume a fixed token limit or claim token exhaustion from output counts alone; "
        "treat missing token counts as unrecorded.\n\n"
        f"ALLOWED STRATEGIES:\n{json.dumps(options, indent=2)}\n\n"
        f"BASELINE FAILURE SUMMARY:\n{json.dumps(facts, sort_keys=True)}\n\n"
        "Return ONLY a single JSON object with these keys:\n"
        '- "strategy_id": string (exact id from ALLOWED STRATEGIES)\n'
        '- "rationale": string (1-2 concise sentences grounded in the counts above)\n'
        '- "prediction": string (1 concise sentence stating expected exact/partial change on the retest)'
    )


def validate_scored_item(item: dict[str, Any], task: dict[str, Any]) -> bool:
    """Verify field counts, checks, field_score, parse_status, and failure_reason agree."""
    if not isinstance(item, dict) or not isinstance(task, dict):
        return False
    schema = task.get("response_fields")
    if not isinstance(schema, dict) or not schema:
        return False
    checks = item.get("checks")
    if not isinstance(checks, dict) or set(checks.keys()) != set(schema.keys()):
        return False
    if any(type(v) is not bool for v in checks.values()):
        return False
    fields_total = item.get("fields_total")
    fields_passed = item.get("fields_passed")
    field_score = item.get("field_score")
    passed = item.get("passed")
    parse_status = item.get("parse_status")
    failure_reason = item.get("failure_reason")
    if (
        type(fields_total) is not int
        or fields_total != len(schema)
        or type(fields_passed) is not int
        or fields_passed != sum(1 for v in checks.values() if v)
        or type(passed) is not bool
        or passed != (fields_passed == fields_total)
    ):
        return False
    if type(field_score) not in (int, float) or type(field_score) is bool:
        return False
    expected_score = round(fields_passed / fields_total, 4)
    if abs(float(field_score) - expected_score) > 1e-6:
        return False
    if parse_status not in ALLOWED_PARSE_STATUSES:
        return False
    if parse_status != "ok":
        return fields_passed == 0 and not passed and failure_reason == parse_status
    if passed:
        return failure_reason == "ok"
    if fields_passed > 0:
        return failure_reason == "partial"
    return failure_reason == "wrong_answer"


def is_valid_saved_choice(choice: Any) -> bool:
    """Accept only a verified Argos-selected strategy record (never a fallback)."""
    if not isinstance(choice, dict):
        return False
    sid = choice.get("id")
    if not isinstance(sid, str) or sid not in STRATEGIES_BY_ID:
        return False
    strat = STRATEGIES_BY_ID[sid]
    if choice.get("chosen_by") != "argos" or choice.get("selection_status") != "argos-selected":
        return False
    if not isinstance(choice.get("rationale"), str) or not choice["rationale"].strip():
        return False
    if not isinstance(choice.get("prediction"), str) or not choice["prediction"].strip():
        return False
    if choice.get("prefix_sha256") != _sha256_text(strat["prefix"]):
        return False
    for key in ("selection_prompt_sha256", "selection_reply_sha256"):
        val = choice.get(key)
        if not isinstance(val, str) or not _HEX64_RE.fullmatch(val):
            return False
    return True


def parse_choice_reply(prompt_text: str, reply_text: str) -> tuple[dict[str, Any] | None, str | None]:
    """Validate Argos's strategy selection strictly. Never returns a fallback strategy."""
    parsed, status = extract_json_object(reply_text)
    if status != "ok" or not isinstance(parsed, dict):
        return None, status
    sid = parsed.get("strategy_id")
    rationale = _safe_text(parsed.get("rationale"), 360)
    prediction = _safe_text(parsed.get("prediction"), 240)
    if not isinstance(sid, str) or sid not in STRATEGIES_BY_ID:
        return None, "unknown_strategy"
    if not rationale or not prediction:
        return None, "missing_rationale_or_prediction"
    strat = STRATEGIES_BY_ID[sid]
    return {
        "id": strat["id"],
        "kind": "prompt-prefix",
        "title": strat["title"],
        "focus_area": strat["focus_area"],
        "change": strat["change"],
        "rationale": rationale,
        "prediction": prediction,
        "cost": strat["cost"],
        "verification": strat["verification"],
        "chosen_by": "argos",
        "selection_status": "argos-selected",
        "selection_prompt_sha256": _sha256_text(prompt_text),
        "selection_reply_sha256": _sha256_text(reply_text if isinstance(reply_text, str) else ""),
        "prefix_sha256": _sha256_text(strat["prefix"]),
    }, None


def apply_prompt_prefix(strategy_id: str, base_prompt: str) -> str:
    strat = STRATEGIES_BY_ID[strategy_id]
    return strat["prefix"] + "\n\n" + base_prompt


def compare_harder_runs(
    baseline_items: list[dict[str, Any]],
    retest_items: list[dict[str, Any]],
    tasks_by_id: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute paired practice-only exact, partial, gains, and regressions."""
    base_ids = [it["task_id"] for it in baseline_items]
    ret_ids = [it["task_id"] for it in retest_items]
    if base_ids != ret_ids or len(set(base_ids)) != len(base_ids):
        raise ValueError("Paired harder practice runs have mismatched task IDs")

    base_map = {it["task_id"]: it for it in baseline_items}
    ret_map = {it["task_id"]: it for it in retest_items}
    gains, regressions, partial_gains, partial_regressions, unchanged = [], [], [], [], []
    for tid in base_ids:
        b = base_map[tid]
        a = ret_map[tid]
        b_ok = b.get("passed") is True
        a_ok = a.get("passed") is True
        b_fp = int(b.get("fields_passed") or 0)
        a_fp = int(a.get("fields_passed") or 0)
        if not b_ok and a_ok:
            gains.append(tid)
        elif b_ok and not a_ok:
            regressions.append(tid)
        elif a_fp > b_fp:
            partial_gains.append(tid)
        elif a_fp < b_fp:
            partial_regressions.append(tid)
        else:
            unchanged.append(tid)

    base_sum = summarize_results(baseline_items, tasks_by_id)
    ret_sum = summarize_results(retest_items, tasks_by_id)
    bo = base_sum["overall"]
    ro = ret_sum["overall"]
    return {
        "evidence": "practice-only",
        "promoted": False,
        "baseline": base_sum,
        "retest": ret_sum,
        "delta": {
            "exact_passed": ro["exact_passed"] - bo["exact_passed"],
            "fields_passed": ro["fields_passed"] - bo["fields_passed"],
            "mean_partial_pct": round(ro["mean_partial_pct"] - bo["mean_partial_pct"], 1),
        },
        "gains": gains,
        "regressions": regressions,
        "partial_gains": partial_gains,
        "partial_regressions": partial_regressions,
        "unchanged": unchanged,
    }
