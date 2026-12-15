"""Summarize a saved content-aware archive audit without exposing its text."""
import argparse
import collections
import json
import sys

MODELS = (
    "ollama/hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M",
    "ollama/qwen3.8:27b",
    "ollama/gpt-oss:120b",
)
CASES = tuple(f"Q{i:02d}" for i in range(1, 51))
VERDICTS = ("pass", "partial", "fail")


def summarize(audit, reviews=None):
    if not isinstance(audit, dict) or not isinstance(audit.get("cases"), list):
        raise ValueError("expected audit with cases array")
    rows = collections.defaultdict(list)
    invalid = 0
    for row in audit["cases"]:
        if not isinstance(row, dict) or row.get("model") not in MODELS or row.get("case_id") not in CASES:
            invalid += 1
            continue
        rows[row["model"], row["case_id"]].append(row)
    judgments = {}
    if reviews is not None:
        if not isinstance(reviews, list):
            raise ValueError("expected reviews array")
        for review in reviews:
            if not isinstance(review, dict):
                raise ValueError("invalid review")
            key = (review.get("model"), review.get("case_id"))
            if key[0] not in MODELS or key[1] not in CASES or review.get("verdict") not in VERDICTS or key in judgments:
                raise ValueError("invalid or duplicate review")
            judgments[key] = review["verdict"]
    result = {"attempt_records": len(audit["cases"]), "invalid_records": invalid, "models": {}}
    valid = not invalid and len(audit["cases"]) == 150
    for model in MODELS:
        missing, duplicates, no_evidence, failures, unreviewed = [], [], [], [], []
        counts = dict.fromkeys(VERDICTS, 0)
        for case in CASES:
            entries = rows[model, case]
            if not entries:
                missing.append(case)
                continue
            if len(entries) != 1:
                duplicates.append(case)
                continue
            row = entries[0]
            sources = row.get("opened_sources")
            if not isinstance(sources, list) or not any(isinstance(s, dict) and isinstance(s.get("excerpt"), str) and s["excerpt"].strip() for s in sources):
                no_evidence.append(case)
            if row.get("returncode") != 0:
                failures.append(case)
            verdict = judgments.get((model, case))
            if verdict is None:
                unreviewed.append(case)
            else:
                counts[verdict] += 1
        valid = valid and not missing and not duplicates
        result["models"][model] = {
            "records": sum(len(rows[model, case]) for case in CASES),
            "missing": missing, "duplicates": duplicates,
            "missing_evidence": no_evidence, "nonzero_or_missing_returncode": failures,
            "unreviewed": unreviewed, "review_verdicts": counts,
        }
    result["valid_attempt_matrix"] = bool(valid)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit")
    parser.add_argument("--reviews", help="JSON array of model, case_id and verdict records")
    args = parser.parse_args()
    try:
        with open(args.audit, encoding="utf-8") as stream:
            audit = json.load(stream)
        reviews = None
        if args.reviews:
            with open(args.reviews, encoding="utf-8") as stream:
                reviews = json.load(stream)
        result = summarize(audit, reviews)
    except (OSError, ValueError, TypeError):
        print("Unable to read or validate input.", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0 if result["valid_attempt_matrix"] else 1


if __name__ == "__main__":
    sys.exit(main())
