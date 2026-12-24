#!/usr/bin/env python3
"""Offline stdlib generator for runtime/argoslive/data/assistant-trials/harder-extension-practice.json.

Produces a solution-key-free (SHA-256 per-field hashes only), public practice-only fixture
for Auto Climb's opt-in harder practice experiment. Never accesses any private/held-out pool.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from generate_harder_practice_assets import TASK_FOCUS_AREAS, canonical_field_token
from harder_pilot.extension_tasks import (
    EXTENSION_VERSION,
    extension_public_tasks,
    extension_tasks_sha256,
)
from harder_pilot.extension_verify import verify_all_extension_tasks

FIXTURE_SCHEMA = "argos-harder-practice-fixture/1"
DEFAULT_OUT = (
    REPO_ROOT
    / "runtime"
    / "argoslive"
    / "data"
    / "assistant-trials"
    / "harder-extension-practice.json"
)


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_fixture() -> dict[str, Any]:
    pub_tasks = extension_public_tasks()
    answers = verify_all_extension_tasks()
    expected_sha = extension_tasks_sha256()

    if len(pub_tasks) != 30:
        raise ValueError(f"expected 30 public extension tasks, got {len(pub_tasks)}")
    if set(TASK_FOCUS_AREAS.keys()) != {t["task_id"] for t in pub_tasks}:
        raise ValueError("TASK_FOCUS_AREAS does not match extension task IDs")

    tasks_out = []
    for task in pub_tasks:
        tid = task["task_id"]
        if task["partition"] != "practice":
            raise ValueError(f"{tid}: non-practice partition refused")
        resp_fields = dict(sorted(task["response_fields"].items()))
        exp_hashes = {
            key: hashlib.sha256(
                canonical_field_token(ftype, answers[tid][key]).encode("utf-8")
            ).hexdigest()
            for key, ftype in resp_fields.items()
        }
        tasks_out.append({
            "id": tid,
            "title": task["title"],
            "category": task["category"],
            "tier": task["tier"],
            "partition": "practice",
            "focus_area": TASK_FOCUS_AREAS[tid],
            "prompt": task["prompt"],
            "response_fields": resp_fields,
            "expected_sha256": exp_hashes,
        })

    body = {
        "schema": FIXTURE_SCHEMA,
        "suite": "extension",
        "version": EXTENSION_VERSION,
        "partition": "practice",
        "tasks_sha256": expected_sha,
        "tasks": tasks_out,
    }
    body["fixture_sha256"] = hashlib.sha256(_canonical_json(body).encode("utf-8")).hexdigest()
    return body


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate runtime harder-extension practice fixture.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Destination fixture JSON path.")
    parser.add_argument("--check", action="store_true", help="Fail if destination differs from generated fixture.")
    args = parser.parse_args(argv)

    fixture = build_fixture()
    rendered = json.dumps(fixture, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.check:
        if not args.out.exists():
            print(f"MISSING: {args.out}", file=sys.stderr)
            return 1
        existing = args.out.read_text(encoding="utf-8")
        if existing != rendered:
            print(f"OUT_OF_DATE: {args.out}", file=sys.stderr)
            return 1
        print(json.dumps({
            "status": "checked",
            "out": str(args.out),
            "tasks": len(fixture["tasks"]),
            "tasks_sha256": fixture["tasks_sha256"],
            "fixture_sha256": fixture["fixture_sha256"],
        }))
        return 0

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8", newline="\n")
    print(json.dumps({
        "status": "updated",
        "out": str(args.out),
        "tasks": len(fixture["tasks"]),
        "tasks_sha256": fixture["tasks_sha256"],
        "fixture_sha256": fixture["fixture_sha256"],
    }))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
