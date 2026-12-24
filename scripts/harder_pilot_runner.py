#!/usr/bin/env python3
"""Standalone Python stdlib runner for the Argos harder preparedness pilot.

Targets the direct Ollama archive endpoint http://127.0.0.1:11436/api/chat only.
Never downloads models, never enables tools or schema forcing, never logs reasoning
text, never evicts unrelated models, and unloads only the model it loaded.
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import socket
import sys
import time
from typing import Any
from urllib import error as urlerror
from urllib import parse as urlparse
from urllib import request as urlrequest

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from harder_pilot import PILOT_VERSION
from harder_pilot.extension_tasks import (
    EXTENSION_TASKS,
    EXTENSION_VERSION,
    extension_public_tasks,
    extension_task_categories,
    extension_tasks_sha256,
)
from harder_pilot.extension_verify import verify_all_extension_tasks
from harder_pilot.tasks import TASKS, public_tasks, task_categories, tasks_sha256
from harder_pilot.verify import score_response, verify_all_tasks

ALLOWED_SUITES = ("pilot", "extension")


def _resolve_suite(suite: str) -> dict[str, Any]:
    if suite == "pilot":
        return {
            "suite": "pilot",
            "version": PILOT_VERSION,
            "tasks": TASKS,
            "public_tasks": public_tasks,
            "tasks_sha256": tasks_sha256,
            "categories": task_categories,
            "verify_all": verify_all_tasks,
            "default_num_predict": 512,
        }
    if suite == "extension":
        return {
            "suite": "extension",
            "version": EXTENSION_VERSION,
            "tasks": EXTENSION_TASKS,
            "public_tasks": extension_public_tasks,
            "tasks_sha256": extension_tasks_sha256,
            "categories": extension_task_categories,
            "verify_all": verify_all_extension_tasks,
            "default_num_predict": 2048,
        }
    raise ValueError(f"unknown suite: {suite!r} (expected one of {ALLOWED_SUITES})")

DEFAULT_ENDPOINT = "http://127.0.0.1:11436/api/chat"
DEFAULT_MODELS = (
    "qwen3.8:27b",
    "hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M",
)
SYSTEM_PROMPT = (
    "Solve the problem accurately and return only the requested JSON object. "
    "Do not call tools."
)
ALLOWED_NUM_PREDICT = (512, 2048)
FIXED_SETTINGS = {
    "think": False,
    "temperature": 0,
    "num_ctx": 8192,
    "num_predict": 512,
    "stream": False,
    "format_forced": False,
    "tools_enabled": False,
}


class _NoRedirectHandler(urlrequest.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str, headers: Any, newurl: str) -> Any:
        raise ValueError(f"HTTP redirect rejected ({code}) for endpoint safety")


def _build_opener() -> urlrequest.OpenerDirector:
    return urlrequest.build_opener(_NoRedirectHandler())


def validate_endpoint(endpoint: str, *, _allow_loopback_port: bool = False) -> tuple[str, str]:
    """Validate direct Ollama archive URL and return (base_url, chat_url)."""
    parsed = urlparse.urlsplit(endpoint)
    if parsed.scheme != "http":
        raise ValueError("endpoint must use http://")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("endpoint must not include credentials, query, or fragment")
    if parsed.hostname != "127.0.0.1":
        raise ValueError("endpoint host must be 127.0.0.1 only")
    if parsed.port is None:
        raise ValueError("endpoint must include explicit port 11436")
    if not _allow_loopback_port and parsed.port != 11436:
        raise ValueError("endpoint port must be 11436 (direct Ollama archive only)")
    if parsed.path != "/api/chat":
        raise ValueError("endpoint path must be /api/chat")
    base_url = f"http://127.0.0.1:{parsed.port}"
    return base_url, f"{base_url}/api/chat"


def _validate_num_predict(num_predict: int) -> int:
    if isinstance(num_predict, bool) or num_predict not in ALLOWED_NUM_PREDICT:
        raise ValueError(f"num_predict must be one of {ALLOWED_NUM_PREDICT}")
    return num_predict


def build_settings_signature(seed: int, num_predict: int = 512) -> str:
    np_val = _validate_num_predict(num_predict)
    payload = dict(
        FIXED_SETTINGS,
        num_predict=np_val,
        seed=seed,
        system_prompt_sha256=hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest(),
    )
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _utc_now_iso() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    req = urlrequest.Request(url, data=data, headers=headers, method=method)
    opener = _build_opener()
    with opener.open(req, timeout=timeout) as resp:
        raw = resp.read()
        status = int(resp.getcode())
    parsed = json.loads(raw.decode("utf-8"))
    if not isinstance(parsed, dict):
        raise ValueError("expected JSON object from Ollama endpoint")
    return status, parsed


def _open_private_append(path: Path) -> Any:
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(path), flags, 0o600)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return os.fdopen(fd, "a", encoding="utf-8", newline="\n")


def _write_private_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp-{os.getpid()}-{path.name}"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(tmp), flags, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as out:
            json.dump(data, out, indent=2, sort_keys=True)
            out.write("\n")
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _append_record(path: Path, record: dict[str, Any]) -> None:
    line = json.dumps(record, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    with _open_private_append(path) as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def load_progress(
    path: Path,
    *,
    expected_version: str,
    expected_sha: str,
    expected_settings_sig: str,
    expected_suite: str = "pilot",
) -> tuple[set[tuple[str, str]], list[dict[str, Any]], dict[str, str]]:
    """Load existing progress JSONL, enforcing suite, version, hash, settings, and digest consistency."""
    if not path.exists():
        return set(), [], {}
    done: set[tuple[str, str]] = set()
    rows: list[dict[str, Any]] = []
    prior_digests: dict[str, str] = {}
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{path}:{lineno}: progress row must be a JSON object")
        row_suite = row.get("suite") or "pilot"
        if row_suite != expected_suite:
            raise ValueError(f"{path}:{lineno}: suite mismatch on resume ({row_suite!r} != {expected_suite!r})")
        if row.get("pilot_version") != expected_version:
            raise ValueError(f"{path}:{lineno}: pilot_version mismatch on resume")
        if row.get("tasks_sha256") != expected_sha:
            raise ValueError(f"{path}:{lineno}: tasks_sha256 mismatch on resume")
        if row.get("settings_signature") != expected_settings_sig:
            raise ValueError(f"{path}:{lineno}: settings_signature mismatch on resume")
        model = str(row.get("model_requested") or "")
        tid = str(row.get("task_id") or "")
        if not model or not tid:
            raise ValueError(f"{path}:{lineno}: missing model_requested or task_id")
        digest = str(row.get("model_digest") or "")
        if model in prior_digests and prior_digests[model] != digest:
            raise ValueError(f"{path}:{lineno}: conflicting model_digest in progress for {model}")
        prior_digests[model] = digest
        done.add((model, tid))
        rows.append(row)
    return done, rows, prior_digests


def _extract_models_from_tags(tags_payload: dict[str, Any]) -> dict[str, str]:
    found: dict[str, str] = {}
    models = tags_payload.get("models")
    if not isinstance(models, list):
        raise ValueError("malformed /api/tags response: models must be a list")
    for entry in models:
        if not isinstance(entry, dict):
            raise ValueError("malformed /api/tags response: model entry must be an object")
        name = entry.get("name") or entry.get("model")
        digest = entry.get("digest") or ""
        if not isinstance(name, str) or not name:
            raise ValueError("malformed /api/tags response: missing model name")
        found[name] = str(digest)
        if isinstance(entry.get("model"), str) and entry["model"]:
            found[entry["model"]] = str(digest)
    return found


def _extract_loaded_models_from_ps(ps_payload: dict[str, Any]) -> list[str]:
    if not isinstance(ps_payload, dict) or "models" not in ps_payload:
        raise ValueError("malformed /api/ps response: missing models key")
    models = ps_payload.get("models")
    if not isinstance(models, list):
        raise ValueError("malformed /api/ps response: models must be a list")
    loaded: list[str] = []
    for entry in models:
        if not isinstance(entry, dict):
            raise ValueError("malformed /api/ps response: model entry must be an object")
        name = entry.get("name") or entry.get("model")
        if not isinstance(name, str) or not name:
            raise ValueError("malformed /api/ps response: model entry missing name")
        loaded.append(name)
    return loaded


def _ns_to_s(val: Any) -> float | None:
    if isinstance(val, (int, float)) and not isinstance(val, bool) and val >= 0:
        return round(float(val) / 1e9, 4)
    return None


def _count_int(val: Any) -> int | None:
    if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
        return val
    return None


def summarize_rows(
    rows: list[dict[str, Any]],
    *,
    models: list[str],
    tasks_sha: str,
    settings_sig: str,
    model_digests: dict[str, str],
    seed: int,
    num_predict: int = 512,
    suite: str = "pilot",
    run_status: str,
    stop_reason: str = "",
) -> dict[str, Any]:
    spec = _resolve_suite(suite)
    by_model: dict[str, Any] = {}
    cats = spec["categories"]()

    def bucket_stats(items: list[dict[str, Any]]) -> dict[str, Any]:
        total = len(items)
        completed = sum(1 for r in items if r.get("status") == "completed")
        api_errors = sum(1 for r in items if r.get("status") in ("api_error", "connection_error"))
        timeouts = sum(1 for r in items if r.get("status") == "timeout")
        model_mismatches = sum(1 for r in items if r.get("status") == "model_mismatch")
        parse_errors = sum(1 for r in items if r.get("status") == "completed" and r.get("parse_status") != "ok")
        exact = sum(1 for r in items if r.get("exact_pass") is True)
        f_passed = sum(int(r.get("fields_passed") or 0) for r in items)
        f_total = sum(int(r.get("fields_total") or 0) for r in items)
        partial_sum = sum(float(r.get("field_score") or 0.0) for r in items)
        dur = round(sum(float(r.get("duration_s") or 0.0) for r in items), 3)
        ptok = sum(int(r.get("prompt_tokens") or 0) for r in items)
        etok = sum(int(r.get("eval_tokens") or 0) for r in items)
        return {
            "total_tasks": total,
            "completed": completed,
            "api_errors": api_errors,
            "timeouts": timeouts,
            "model_mismatches": model_mismatches,
            "parse_errors": parse_errors,
            "exact_passed": exact,
            "exact_rate_all": round(exact / total, 4) if total else 0.0,
            "exact_rate_completed": round(exact / completed, 4) if completed else 0.0,
            "mean_partial_score": round(partial_sum / total, 4) if total else 0.0,
            "fields_passed": f_passed,
            "fields_total": f_total,
            "total_duration_s": dur,
            "total_prompt_tokens": ptok,
            "total_eval_tokens": etok,
            "total_tokens": ptok + etok,
        }

    for model in models:
        m_rows = [r for r in rows if r.get("model_requested") == model]
        reported_models = sorted({str(r.get("model_reported")) for r in m_rows if r.get("model_reported")})
        by_model[model] = {
            "model_digest": model_digests.get(model, ""),
            "reported_models": reported_models,
            "overall": bucket_stats(m_rows),
            "by_category": {
                cat: bucket_stats([r for r in m_rows if r.get("category") == cat])
                for cat in cats
            },
        }

    summary_out: dict[str, Any] = {
        "pilot_version": spec["version"],
        "tasks_sha256": tasks_sha,
        "settings_signature": settings_sig,
        "settings": dict(FIXED_SETTINGS, num_predict=_validate_num_predict(num_predict), seed=seed),
        "partition": "practice",
        "run_status": run_status,
        "stop_reason": stop_reason,
        "updated_at": _utc_now_iso(),
        "reasoning_logged": False,
        "models": by_model,
    }
    if suite != "pilot":
        summary_out["suite"] = suite
    return summary_out


def _unload_model(chat_url: str, model: str, timeout: float) -> bool:
    try:
        _http_json(
            chat_url,
            method="POST",
            body={"model": model, "messages": [], "keep_alive": 0, "stream": False},
            timeout=timeout,
        )
        return True
    except Exception:
        return False


def _wait_for_model_release(
    base_url: str,
    model: str,
    *,
    probe_timeout: float,
    wait_s: float,
    poll_interval: float,
) -> tuple[bool, str]:
    deadline = time.monotonic() + max(0.0, wait_s)
    while True:
        try:
            ps_st, ps_payload = _http_json(f"{base_url}/api/ps", timeout=probe_timeout)
            if ps_st != 200:
                return False, f"ps_unavailable_after_unload:http_{ps_st}"
            loaded_now = _extract_loaded_models_from_ps(ps_payload)
        except ValueError:
            return False, "ps_malformed_after_unload"
        except Exception as exc:
            return False, f"ps_unavailable_after_unload:{type(exc).__name__}"
        if model not in loaded_now:
            return True, ""
        if time.monotonic() >= deadline:
            return False, f"unload_unconfirmed:{model}"
        time.sleep(max(0.01, poll_interval))


def _run_single_task(
    chat_url: str,
    model: str,
    model_digest: str,
    task: dict[str, Any],
    expected: dict[str, Any],
    *,
    seed: int,
    num_predict: int = 512,
    suite: str = "pilot",
    pilot_version: str = PILOT_VERSION,
    timeout: float,
    tasks_sha: str,
    settings_sig: str,
) -> dict[str, Any]:
    req_body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task["prompt"]},
        ],
        "stream": False,
        "think": False,
        "options": {
            "temperature": 0,
            "seed": seed,
            "num_ctx": 8192,
            "num_predict": _validate_num_predict(num_predict),
        },
    }
    base_record: dict[str, Any] = {
        "pilot_version": pilot_version,
        "tasks_sha256": tasks_sha,
        "settings_signature": settings_sig,
        "recorded_at": _utc_now_iso(),
        "model_requested": model,
        "model_reported": "",
        "model_digest": model_digest,
        "done_reason": "",
        "task_id": task["task_id"],
        "category": task["category"],
        "tier": task["tier"],
        "partition": task["partition"],
        "fields_total": len(task["response_fields"]),
        "fields_passed": 0,
        "field_score": 0.0,
        "exact_pass": False,
        "parse_status": "not_run",
        "parsed_fields": None,
        "field_results": {},
        "content_sha256": "",
        "content_chars": 0,
        "duration_s": 0.0,
        "ollama_total_s": None,
        "ollama_eval_s": None,
        "ollama_load_s": None,
        "prompt_tokens": None,
        "eval_tokens": None,
        "total_tokens": None,
    }
    if suite != "pilot":
        base_record["suite"] = suite
    t0 = time.monotonic()
    try:
        status_code, resp = _http_json(chat_url, method="POST", body=req_body, timeout=timeout)
    except (socket.timeout, TimeoutError):
        base_record["duration_s"] = round(time.monotonic() - t0, 4)
        base_record["status"] = "timeout"
        base_record["failure_reason"] = "timeout"
        return base_record
    except urlerror.HTTPError as exc:
        base_record["duration_s"] = round(time.monotonic() - t0, 4)
        code_num = exc.code
        exc.close()
        base_record["status"] = "api_error"
        base_record["failure_reason"] = f"http_{code_num}"
        return base_record
    except Exception as exc:
        base_record["duration_s"] = round(time.monotonic() - t0, 4)
        is_to = isinstance(getattr(exc, "reason", None), (socket.timeout, TimeoutError)) or "timed out" in str(exc).lower()
        base_record["status"] = "timeout" if is_to else "connection_error"
        base_record["failure_reason"] = "timeout" if is_to else "connection_error"
        return base_record

    wall_s = round(time.monotonic() - t0, 4)
    base_record["duration_s"] = wall_s
    if status_code != 200:
        base_record["status"] = "api_error"
        base_record["failure_reason"] = f"http_{status_code}"
        return base_record

    # Explicitly ignore any thinking / reasoning fields — never persist or log them.
    reported_model = resp.get("model") if isinstance(resp.get("model"), str) else ""
    done_reason = resp.get("done_reason")[:32] if isinstance(resp.get("done_reason"), str) else ""
    base_record["model_reported"] = reported_model
    base_record["done_reason"] = done_reason
    if not reported_model or reported_model != model:
        base_record["status"] = "model_mismatch"
        base_record["parse_status"] = "not_scored"
        base_record["failure_reason"] = f"model_mismatch:{reported_model or 'missing'}"
        return base_record

    msg = resp.get("message") if isinstance(resp.get("message"), dict) else {}
    content = msg.get("content") if isinstance(msg.get("content"), str) else ""
    ptok = _count_int(resp.get("prompt_eval_count"))
    etok = _count_int(resp.get("eval_count"))
    base_record.update({
        "status": "completed",
        "ollama_total_s": _ns_to_s(resp.get("total_duration")),
        "ollama_eval_s": _ns_to_s(resp.get("eval_duration")),
        "ollama_load_s": _ns_to_s(resp.get("load_duration")),
        "prompt_tokens": ptok,
        "eval_tokens": etok,
        "total_tokens": (ptok + etok) if (ptok is not None and etok is not None) else None,
        "content_sha256": hashlib.sha256(content.encode("utf-8")).hexdigest(),
        "content_chars": len(content),
    })
    scored = score_response(task, expected, content)
    base_record.update(scored)
    if scored["parse_status"] != "ok":
        base_record["failure_reason"] = scored["parse_status"]
    elif scored["exact_pass"]:
        base_record["failure_reason"] = "ok"
    elif scored["fields_passed"] > 0:
        base_record["failure_reason"] = "partial"
    else:
        base_record["failure_reason"] = "wrong_answer"
    return base_record


def run_pilot(
    *,
    endpoint: str = DEFAULT_ENDPOINT,
    models: list[str] | None = None,
    out_dir: Path,
    progress_path: Path | None = None,
    summary_path: Path | None = None,
    stop_file: Path | None = None,
    seed: int = 42,
    num_predict: int | None = None,
    suite: str = "pilot",
    timeout: float = 180.0,
    probe_timeout: float = 15.0,
    unload_timeout: float = 30.0,
    max_consecutive_errors: int = 3,
    limit: int | None = None,
    _allow_loopback_port: bool = False,
    _unload_wait_s: float = 15.0,
    _unload_poll_interval: float = 0.5,
) -> tuple[int, dict[str, Any]]:
    spec = _resolve_suite(suite)
    num_predict = _validate_num_predict(spec["default_num_predict"] if num_predict is None else num_predict)
    if not (1.0 <= timeout <= 600.0):
        raise ValueError("timeout must be within [1, 600] seconds")
    if not (1.0 <= probe_timeout <= 60.0):
        raise ValueError("probe_timeout must be within [1, 60] seconds")
    if max_consecutive_errors < 1:
        raise ValueError("max_consecutive_errors must be >= 1")
    base_url, chat_url = validate_endpoint(endpoint, _allow_loopback_port=_allow_loopback_port)
    model_list = list(models) if models else list(DEFAULT_MODELS)
    if not model_list:
        raise ValueError("at least one model is required")

    answers = spec["verify_all"]()
    tasks_sha = spec["tasks_sha256"]()
    suite_version = spec["version"]
    settings_sig = build_settings_signature(seed, num_predict)
    selected_tasks = spec["tasks"][:limit] if limit is not None else list(spec["tasks"])

    out_dir.mkdir(parents=True, exist_ok=True)
    prog = progress_path or (out_dir / "progress.jsonl")
    summ = summary_path or (out_dir / "summary.json")
    stop_p = stop_file or (out_dir / "STOP")

    done_keys, rows, prior_digests = load_progress(
        prog,
        expected_version=suite_version,
        expected_sha=tasks_sha,
        expected_settings_sig=settings_sig,
        expected_suite=suite,
    )
    model_digests: dict[str, str] = dict(prior_digests)

    # Verify requested models exist locally (never download / never call /api/pull).
    try:
        t_st, tags_payload = _http_json(f"{base_url}/api/tags", timeout=probe_timeout)
        if t_st != 200:
            raise RuntimeError(f"tags HTTP {t_st}")
        available = _extract_models_from_tags(tags_payload)
    except ValueError as exc:
        summary = summarize_rows(
            rows, models=model_list, tasks_sha=tasks_sha, settings_sig=settings_sig,
            model_digests=model_digests, seed=seed, num_predict=num_predict, suite=suite, run_status="error", stop_reason=f"tags_malformed:{exc}",
        )
        _write_private_json(summ, summary)
        return 2, summary
    except Exception as exc:
        summary = summarize_rows(
            rows, models=model_list, tasks_sha=tasks_sha, settings_sig=settings_sig,
            model_digests=model_digests, seed=seed, num_predict=num_predict, suite=suite, run_status="error", stop_reason=f"tags_unavailable:{type(exc).__name__}",
        )
        _write_private_json(summ, summary)
        return 2, summary

    missing = [m for m in model_list if m not in available]
    if missing:
        summary = summarize_rows(
            rows, models=model_list, tasks_sha=tasks_sha, settings_sig=settings_sig,
            model_digests=model_digests, seed=seed, num_predict=num_predict, suite=suite, run_status="error", stop_reason=f"models_missing:{','.join(missing)}",
        )
        _write_private_json(summ, summary)
        return 2, summary
    for m in model_list:
        if m in prior_digests and prior_digests[m] != available[m]:
            raise ValueError(f"model_digest mismatch on resume for {m}: prior={prior_digests[m]} current={available[m]}")
        model_digests[m] = available[m]

    run_status = "completed"
    stop_reason = ""
    exit_code = 0

    for model in model_list:
        pending = [t for t in selected_tasks if (model, t["task_id"]) not in done_keys]
        if not pending:
            continue
        if stop_p.exists():
            run_status = "stopped"
            stop_reason = "stop_file"
            exit_code = 0
            break

        # Fail safe if ANY model (including requested model) is already loaded/busy, or /api/ps is malformed.
        try:
            ps_st, ps_payload = _http_json(f"{base_url}/api/ps", timeout=probe_timeout)
            if ps_st != 200:
                raise RuntimeError(f"ps HTTP {ps_st}")
            loaded_now = _extract_loaded_models_from_ps(ps_payload)
        except ValueError as exc:
            run_status = "blocked"
            stop_reason = f"ps_malformed:{exc}"
            exit_code = 3
            break
        except Exception as exc:
            run_status = "blocked"
            stop_reason = f"ps_unavailable:{type(exc).__name__}"
            exit_code = 3
            break

        if loaded_now:
            run_status = "blocked"
            stop_reason = f"model_busy:{','.join(loaded_now)}"
            exit_code = 3
            break

        loaded_by_runner = False
        consecutive_errors = 0
        release_failed_reason = ""
        try:
            for task in pending:
                if stop_p.exists():
                    run_status = "stopped"
                    stop_reason = "stop_file"
                    exit_code = 0
                    break
                rec = _run_single_task(
                    chat_url,
                    model,
                    model_digests[model],
                    task,
                    answers[task["task_id"]],
                    seed=seed,
                    num_predict=num_predict,
                    suite=suite,
                    pilot_version=suite_version,
                    timeout=timeout,
                    tasks_sha=tasks_sha,
                    settings_sig=settings_sig,
                )
                if rec.get("status") == "completed":
                    loaded_by_runner = True
                    consecutive_errors = 0
                else:
                    consecutive_errors += 1
                _append_record(prog, rec)
                rows.append(rec)
                done_keys.add((model, task["task_id"]))
                if consecutive_errors >= max_consecutive_errors:
                    run_status = "error"
                    stop_reason = f"consecutive_errors:{model}:{consecutive_errors}"
                    exit_code = 4
                    break
        finally:
            if loaded_by_runner:
                _unload_model(chat_url, model, unload_timeout)
                released, rel_reason = _wait_for_model_release(
                    base_url,
                    model,
                    probe_timeout=probe_timeout,
                    wait_s=_unload_wait_s,
                    poll_interval=_unload_poll_interval,
                )
                if not released:
                    release_failed_reason = rel_reason
        if release_failed_reason:
            if exit_code == 0:
                run_status = "blocked"
                stop_reason = release_failed_reason
                exit_code = 3
            break
        if run_status in ("stopped", "error", "blocked"):
            break

    summary = summarize_rows(
        rows,
        models=model_list,
        tasks_sha=tasks_sha,
        settings_sig=settings_sig,
        model_digests=model_digests,
        seed=seed,
        num_predict=num_predict,
        suite=suite,
        run_status=run_status,
        stop_reason=stop_reason,
    )
    _write_private_json(summ, summary)
    return exit_code, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Standalone Argos harder preparedness pilot runner (practice-only).")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--verify-only", action="store_true", help="Verify all 30 task solvers & uniqueness offline.")
    mode.add_argument("--dry-run", action="store_true", help="Verify tasks and print frozen metadata/plan without HTTP calls.")
    mode.add_argument("--run", action="store_true", help="Run sequential model blocks against http://127.0.0.1:11436/api/chat.")

    parser.add_argument("--suite", choices=ALLOWED_SUITES, default="pilot", help="Benchmark suite to verify or run (default: pilot; extension defaults to num-predict 2048).")
    parser.add_argument("--endpoint", default=DEFAULT_ENDPOINT, help="Direct Ollama archive URL (127.0.0.1:11436/api/chat only).")
    parser.add_argument("--models", nargs="+", default=list(DEFAULT_MODELS), help="Sequential model list to evaluate.")
    parser.add_argument("--out-dir", type=Path, default=Path("output/harder-pilot"), help="Output directory for private JSONL & summary.")
    parser.add_argument("--progress", type=Path, default=None, help="Explicit append-only progress JSONL path.")
    parser.add_argument("--summary", type=Path, default=None, help="Explicit summary JSON path.")
    parser.add_argument("--stop-file", type=Path, default=None, help="Stop file checked before each block and task.")
    parser.add_argument("--seed", type=int, default=42, help="Fixed generation seed (default: 42).")
    parser.add_argument("--num-predict", type=int, choices=ALLOWED_NUM_PREDICT, default=None, help="Output token cap (defaults: 512 for pilot, 2048 for extension).")
    parser.add_argument("--timeout", type=float, default=180.0, help="Per-task request timeout in seconds (1..600).")
    parser.add_argument("--probe-timeout", type=float, default=15.0, help="Timeout for /api/tags and /api/ps probes.")
    parser.add_argument("--max-consecutive-errors", type=int, default=3, help="Stop fail-fast after N consecutive transport/HTTP/mismatch errors.")
    parser.add_argument("--limit", type=int, default=None, help="Optional max tasks per model (for smoke checks).")
    args = parser.parse_args(argv)

    spec = _resolve_suite(args.suite)
    num_predict = spec["default_num_predict"] if args.num_predict is None else args.num_predict
    suite_tasks = spec["tasks"]
    suite_public = spec["public_tasks"]()
    answers = spec["verify_all"]()
    sha = spec["tasks_sha256"]()
    sig = build_settings_signature(args.seed, num_predict)

    if args.verify_only:
        payload: dict[str, Any] = {
            "status": "verified",
            "pilot_version": spec["version"],
            "task_count": len(answers),
            "categories": {c: sum(1 for t in suite_tasks if t["category"] == c) for c in spec["categories"]()},
            "tiers": {str(tr): sum(1 for t in suite_tasks if t["tier"] == tr) for tr in (1, 2, 3)},
            "partition": "practice",
            "tasks_sha256": sha,
        }
        if args.suite != "pilot":
            payload["suite"] = args.suite
        print(json.dumps(payload, indent=2))
        return 0

    validate_endpoint(args.endpoint)
    if args.dry_run:
        payload = {
            "status": "dry_run",
            "pilot_version": spec["version"],
            "endpoint": args.endpoint,
            "models": args.models,
            "task_count": len(suite_public[:args.limit] if args.limit is not None else suite_public),
            "tasks_sha256": sha,
            "settings_signature": sig,
            "settings": dict(FIXED_SETTINGS, num_predict=num_predict, seed=args.seed),
            "out_dir": str(args.out_dir),
            "stop_file": str(args.stop_file or (args.out_dir / "STOP")),
        }
        if args.suite != "pilot":
            payload["suite"] = args.suite
        print(json.dumps(payload, indent=2))
        return 0

    code, summary = run_pilot(
        endpoint=args.endpoint,
        models=args.models,
        out_dir=args.out_dir,
        progress_path=args.progress,
        summary_path=args.summary,
        stop_file=args.stop_file,
        seed=args.seed,
        num_predict=num_predict,
        suite=args.suite,
        timeout=args.timeout,
        probe_timeout=args.probe_timeout,
        max_consecutive_errors=args.max_consecutive_errors,
        limit=args.limit,
    )
    print(json.dumps(summary, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
