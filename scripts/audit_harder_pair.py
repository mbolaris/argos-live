"""Read a saved harder-practice session locally. Emit only paired result metadata."""
import argparse
from collections import Counter
import copy
import hashlib
from datetime import datetime
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "runtime"))
from argoslive import auto_climb, harder_practice as hp


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def summarize(run):
    items = run["items"]
    checks = [list(item["checks"].values()) for item in items]
    return {
        "exact": sum(all(row) for row in checks),
        "tasks": len(items),
        "fields": sum(map(sum, checks)),
        "possible": sum(map(len, checks)),
        "parse_status": dict(Counter(item["parse_status"] for item in items)),
        "parsed_but_incorrect": sum(item["parse_status"] == "ok" and not item["passed"]
                                   for item in items),
        "empty_output_tokens": [item["empty_turn_usage"]["output_tokens"] for item in items
                                if item["parse_status"] == "empty_response"],
        "wall_seconds": round((datetime.fromisoformat(run["finished_at"]) -
                               datetime.fromisoformat(run["started_at"])).total_seconds(), 2),
        "record_sha256": run["record_sha256"],
    }


def validate_session(session, fixture):
    data = session["harder_practice"]
    require(session["mode"] == "harder-practice" and data["promoted"] is False
            and data["evidence"] == "practice-only", "Expected public practice")
    require(all(data[k] == fixture[k] for k in ("tasks_sha256", "fixture_sha256", "version", "partition")),
            "Public fixture mismatch")
    return data


TOKEN_DIAGNOSTIC_KEYS = ("verified_empty_replies", "unverified_empty_replies", "malformed_replies",
                         "wrong_replies", "wrong_answer_replies", "partial_replies", "observed_tokens")


def without_turn_diagnostics(comparison):
    """Project the schema that had token buckets but no per-task turn rows."""
    result = copy.deepcopy(comparison)
    for side in ("baseline", "retest"):
        result[side]["overall"].pop("turn_diagnostics", None)
    return result


def legacy_comparison(comparison):
    """Project just the pre-diagnostics bucket schema, retaining every score."""
    result = without_turn_diagnostics(comparison)
    for side in ("baseline", "retest"):
        summary = result[side]
        for bucket in [summary["overall"], *summary["by_category"].values(), *summary["by_focus"].values()]:
            for key in TOKEN_DIAGNOSTIC_KEYS:
                bucket.pop(key, None)
    return result


def identical(left, right):
    """Compare as canonical JSON, so 1, 1.0 and true stay different."""
    return json.dumps(left, sort_keys=True) == json.dumps(right, sort_keys=True)


def current_code_digests():
    """Digest today's scorer as recorded on hosts with either line ending."""
    unix = Path(hp.__file__).read_bytes().replace(b"\r\n", b"\n")
    return {hashlib.sha256(raw).hexdigest() for raw in (unix, unix.replace(b"\n", b"\r\n"))}


def comparison_schema(saved, expected, runs):
    """Name the one schema that the saved comparison matches in full, or refuse it.

    Each older form is recomputed from the checked items and compared whole, so
    a removed, partial or changed measurement never matches. An older form also
    needs runs made by other code (today's always writes every field) and items
    without evidence that the older form could not have shown.
    """
    if identical(saved, expected):
        return "current"
    current_code = current_code_digests()
    recorded = {key for run in runs for item in run["items"] for key in item}
    if (all(run["harder_practice_code_sha256"] not in current_code for run in runs)
            and not recorded.intersection({"recovery", "reasoning_length_stop"})):
        if identical(saved, without_turn_diagnostics(expected)):
            return "before-turn-diagnostics"
        if "generation_usage" not in recorded and identical(saved, legacy_comparison(expected)):
            return "before-token-diagnostics"
    raise ValueError("Saved comparison mismatch")


def audit(session, repeat=None):
    fixture = hp.load_fixture()
    data = validate_session(session, fixture)
    seen = set()
    if repeat is None:
        choice = data["choice"]
        require(data["comparison"] and hp.is_valid_saved_choice(choice) and choice["selector_session_id"],
                "Invalid strategy selection")
        seen.add(choice["selector_session_id"])
        pairs = [(session, "baseline"), (session, "retest")]
    else:
        validate_session(repeat, fixture)
        require(session["session_id"] != repeat["session_id"], "Duplicate session")
        pairs = [(session, "baseline"), (repeat, "baseline")]
    # Use only the controller's stateless record validation, never start a worker.
    validator = object.__new__(auto_climb.Controller)
    runs = []
    for source, role in pairs:
        validator.session = source
        run_id = source["harder_practice"][role + "_run_id"]
        run = source["suite_runs"][run_id]
        if role == "baseline":
            require(not run["candidate_id"] and not run["strategy_prefix_sha256"], "Prefixed baseline")
        strategy = hp.STRATEGIES_BY_ID[choice["id"]] if role == "retest" else None
        require(run["run_id"] == run_id and validator._harder_run_is_complete(
            run, fixture, comparison_role="harder_practice_" + role, strategy=strategy,
            require_verified_digest=True), "Invalid or incomplete " + role)
        require(run["model_identity"]["session_active_model"] == source["active_model"]
                and run["model_identity"]["runner_expected_model"] == source["active_model"]["model"],
                "Model identity mismatch")
        for item in run["items"]:
            sid = item["assistant_session_id"]
            require(sid not in seen, "Reused assistant session")
            seen.add(sid)
        runs.append(run)
    base, retest = runs
    require(base["run_id"] != retest["run_id"], "Duplicate run")
    for key in ("model_identity", "verified_model_digest", "config_fingerprint", "instructions_sha256", "runner_type",
                "auto_climb_code_sha256", "harder_practice_code_sha256"):
        require(base[key] and base[key] == retest[key], "Changed " + key)
    comparison = hp.compare_harder_runs(base["items"], retest["items"],
                                        {task["id"]: task for task in fixture["tasks"]})
    schema = comparison_schema(data["comparison"], comparison, runs) if repeat is None else None
    report = {"evidence": "practice-only", "promoted": False,
              "strategy": choice["id"] if repeat is None else "unchanged-baseline",
              "fixture_sha256": fixture["fixture_sha256"],
              "model_digest": base["verified_model_digest"],
              "baseline": summarize(base), ("retest" if repeat is None else "repeat"): summarize(retest)}
    for name in ("gains", "regressions", "partial_gains", "partial_regressions"):
        report[name] = comparison[name]
    if schema:
        report["saved_comparison_schema"] = schema
    report["unchanged_count"] = len(comparison["unchanged"])
    report["output_issues"] = [
        {"task": b["task_id"], "before": b["parse_status"], "after": r["parse_status"]}
        for b, r in zip(base["items"], retest["items"])
        if b["parse_status"] != "ok" or r["parse_status"] != "ok"]
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", type=Path)
    parser.add_argument("--repeat", type=Path, help="Compare unprefixed baselines from two saved sessions")
    args = parser.parse_args()
    try:
        other = json.loads(args.repeat.read_text(encoding="utf-8")) if args.repeat else None
        require(args.repeat is None or isinstance(other, dict), "Expected repeat session")
        result = audit(json.loads(args.session.read_text(encoding="utf-8")), other)
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        parser.error("Incomplete, inconsistent or unreadable practice evidence")
    print(json.dumps(result, indent=2, allow_nan=False))
