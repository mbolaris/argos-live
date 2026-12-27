"""Private monitor with optional desktop-approved controls for Tailscale Serve."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import threading
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from argoslive.evaluation_context import chat_model
from argoslive.web import telemetry, test_view

ASSETS = Path(__file__).with_name('static')
PORT = 8766


_SAFE_ID_RE = re.compile(r'^[A-Za-z0-9_.:/\-]{1,64}$')
_SAFE_CAT_RE = re.compile(r'^[A-Za-z0-9_.:/\- ]{1,40}$')
_MISS_OUTCOMES = frozenset({'wrong_answer', 'format_error', 'unscored'})
_OUTCOME_CODES = {'pass': 'p', 'wrong_answer': 'w', 'format_error': 'f', 'unscored': 'u'}
_HELDOUT_CACHE = {}
MAX_MISSED_ITEMS = 64
MAX_RUN_MISSED_ITEMS = 200
MAX_COMPARE_SUITES = 12
MAX_COMPARE_RUNS_PER_SUITE = 8
MAX_COMPARE_ITEMS = 200
MAX_COMPARE_CATEGORIES = 16


def _safe_id(value):
    if not isinstance(value, str):
        return ''
    cleaned = value.strip()
    return cleaned if _SAFE_ID_RE.fullmatch(cleaned) else ''


def _safe_cat(value):
    if not isinstance(value, str):
        return ''
    cleaned = ' '.join(value.split())
    if not cleaned or not _SAFE_CAT_RE.fullmatch(cleaned) or len(cleaned.split(' ')) > 3:
        return ''
    return cleaned


def _binary_score(value):
    if type(value) is int and value in (0, 1):
        return value
    if type(value) is float and value in (0.0, 1.0):
        return int(value)
    return None


def _miss_outcome(value):
    return value if isinstance(value, str) and value in _MISS_OUTCOMES else None


def _heldout_item_ids(suite_version):
    """Return known heldout item IDs for a bundled suite version, never raising."""
    if not isinstance(suite_version, str) or not suite_version.startswith('argos-openclaw-ability/'):
        return frozenset()
    if suite_version in _HELDOUT_CACHE:
        return _HELDOUT_CACHE[suite_version]
    parts = suite_version.split('/')
    found = frozenset()
    if len(parts) == 3 and parts[1] and parts[2]:
        try:
            from argoslive import bench_openclaw
            data, items, _path, _omitted = bench_openclaw.suite_content(parts[1])
            if str(data.get('version')) == parts[2]:
                found = frozenset(
                    item['id'] for item in items
                    if isinstance(item, dict)
                    and isinstance(item.get('id'), str)
                    and isinstance(item.get('scorer'), dict)
                    and item['scorer'].get('partition') == 'heldout'
                )
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            found = frozenset()
    if len(_HELDOUT_CACHE) < 32:
        _HELDOUT_CACHE[suite_version] = found
    return found


def _outcome_code(value):
    return _OUTCOME_CODES.get(value, '-') if isinstance(value, str) else '-'


def _partition_label(value, item_id, heldout_ids):
    if value == 'heldout' or (item_id and item_id in heldout_ids):
        return 'heldout'
    return 'practice' if value == 'practice' else ''


def _project_missed_items(items, limit=MAX_MISSED_ITEMS, heldout_ids=frozenset()):
    """Return bounded allowlisted miss records for explicit score==0 non-heldout items."""
    if not isinstance(items, list):
        return [], 0, False, 0, 0
    found = []
    seen = set()
    omitted = 0
    heldout_missed = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        if _binary_score(item.get('score')) != 0:
            continue
        raw_id = item.get('item_id')
        item_id = _safe_id(raw_id)
        if item.get('partition') == 'heldout' or (isinstance(raw_id, str) and raw_id in heldout_ids) or (item_id and item_id in heldout_ids):
            heldout_missed += 1
            continue
        if not item_id:
            omitted += 1
            continue
        if item_id in seen:
            continue
        seen.add(item_id)
        entry = {'item_id': item_id}
        category = _safe_cat(item.get('category'))
        if category:
            entry['category'] = category
        outcome = _miss_outcome(item.get('outcome'))
        if outcome:
            entry['outcome'] = outcome
        found.append(entry)
    total = len(found)
    return found[:limit], total, total > limit, omitted, heldout_missed


def _safe_settings_from_run(run):
    """Extract secret-free settings controls from an already-loaded run dict."""
    if not isinstance(run, dict):
        return None
    settings = run.get('settings') or {}
    if not isinstance(settings, dict):
        settings = {}
    model = settings.get('model') if isinstance(settings.get('model'), dict) else {}
    metadata = model.get('metadata') if isinstance(model.get('metadata'), dict) else {}
    generation = settings.get('configured_generation') if isinstance(settings.get('configured_generation'), dict) else {}
    scopes = {}
    allowed = {'temperature', 'topP', 'maxTokens', 'seed', 'num_ctx', 'num_predict', 'think', 'thinking',
               'contextTokens', 'thinkingDefault', 'top_k', 'top_p', 'min_p'}
    for name in ('defaults', 'default_params', 'model_params', 'agent_params', 'agent_model_params', 'provider_model_params'):
        values = generation.get(name)
        if not isinstance(values, dict):
            continue
        safe = {}
        for key, value in values.items():
            if key not in allowed:
                continue
            if type(value) is bool or type(value) in (int, float) and math.isfinite(value):
                safe[key] = value
            elif key in ('think', 'thinking', 'thinkingDefault') and value in ('off', 'none', 'disabled', 'minimal', 'low', 'medium', 'high', 'xhigh', 'max', 'adaptive', 'ultra'):
                safe[key] = value
        if safe:
            scopes[name] = safe
    return {
        'context_window': metadata.get('contextWindow') if type(metadata.get('contextWindow')) is int else None,
        'max_tokens': metadata.get('maxTokens') if type(metadata.get('maxTokens')) is int else None,
        'execution_path': 'isolated; tools denied' if settings.get('execution_path') == 'openclaw embedded; ephemeral state; tools denied; v2' else 'see run record',
        'configured_generation': scopes,
    }


def _settings_tag(safe_settings):
    if not isinstance(safe_settings, dict):
        return None
    has_any = (safe_settings.get('context_window') is not None
               or safe_settings.get('max_tokens') is not None
               or bool(safe_settings.get('configured_generation')))
    if not has_any:
        return None
    blob = json.dumps(safe_settings, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hashlib.sha256(blob).hexdigest()[:12]


def _instructions_tag(run):
    fp = run.get('prompt_fingerprint') if isinstance(run, dict) else None
    raw = fp.get('workspace_agents_sha256') if isinstance(fp, dict) else None
    if not isinstance(raw, str) or not re.fullmatch(r'[0-9a-fA-F]{32,128}', raw):
        return None
    return hashlib.sha256(b'argos-inst:' + raw.lower().encode('ascii')).hexdigest()[:12]


def evaluation_settings(store, run_id):
    """Project recorded evaluation controls, never prompts or configuration secrets."""
    try:
        run = store.load(run_id)
        safe = _safe_settings_from_run(run)
        if safe is None:
            return None
        return {'run_id': run.get('id'), 'suite_version': run.get('suite_version'), 'model': run.get('model'), **safe}
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def _elapsed_from_stamp(value):
    if not isinstance(value, str):
        return None
    try:
        started = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
    except (ValueError, OverflowError):
        return None


def _count(value):
    return value if type(value) is int and value >= 0 else None


def _label(value, limit=120):
    return value[:limit] if isinstance(value, str) else ''


def _activity_snapshot(server, match=None):
    """Return a secret-free projection of the one currently active workload."""
    activities = []
    campaign = server.proctor_campaign.snapshot() if server.proctor_campaign else {}
    if campaign.get('active') is True:
        progress = campaign.get('progress') if isinstance(campaign.get('progress'), dict) else {}
        runs = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
        run = runs[-1] if runs and isinstance(runs[-1], dict) else {}
        current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
        heldout_ids = _heldout_item_ids(run.get('suite_version'))
        items = run.get('items') if isinstance(run.get('items'), list) else []
        scores = [_binary_score(item.get('score')) for item in items
                  if isinstance(item, dict) and _binary_score(item.get('score')) is not None]
        scored_total = (_count(run.get('scored_total'))
                        if _count(run.get('scored_total')) is not None else len(scores))
        correct = (_count(run.get('correct'))
                   if _count(run.get('scored_total')) is not None else sum(scores))
        missed_items, missed_total, missed_trunc, missed_omit, heldout_missed = _project_missed_items(
            items, MAX_MISSED_ITEMS, heldout_ids=heldout_ids)
        missed_evidenced = bool(isinstance(run.get('items'), list)
                                and (missed_total > 0 or heldout_missed > 0 or len(scores) >= scored_total))
        current_is_heldout = (
            current.get('partition') == 'heldout'
            or (isinstance(current.get('item_id'), str) and current['item_id'] in heldout_ids)
        )
        current_proj = {key: _label(current.get(key), 128) for key in ('item_id', 'category', 'state')
                        if isinstance(current.get(key), str) and not (key == 'item_id' and current_is_heldout)}
        if current_is_heldout:
            current_proj['partition'] = 'heldout'
        if match is not None:
            match.update(run_id=run.get('run_id'), suite_version=run.get('suite_version'),
                         scored_ids=[item.get('item_id') for item in items if isinstance(item, dict)
                                     and _binary_score(item.get('score')) is not None])
        entry = {
            'model': _label(run.get('model') or campaign.get('model'), 256),
            'kind': 'campaign', 'label': 'Campaign',
            'title': _label(campaign.get('measurement_suite')) or 'Campaign',
            'state': _label(campaign.get('phase')) or 'running',
            'stage': _label(progress.get('stage')),
            'elapsed_seconds': _count(campaign.get('elapsed_seconds')),
            'completed': _count(run.get('completed')),
            'total': _count(run.get('total')),
            'correct': correct,
            'scored_total': scored_total,
            'pass_streak': _count(run.get('pass_streak')) if _count(run.get('pass_streak')) is not None
                           else _streaks(scores)[0],
            'miss_streak': _count(run.get('miss_streak')) if _count(run.get('miss_streak')) is not None
                           else _streaks(scores)[1],
            'current': current_proj,
            'missed_items_evidenced': missed_evidenced,
        }
        if missed_evidenced:
            entry.update(missed_items=missed_items, missed_items_total=missed_total,
                         missed_items_truncated=missed_trunc, missed_items_omitted=missed_omit,
                         heldout_missed_count=heldout_missed)
        activities.append(entry)

    auto_climb = server.auto_climb.snapshot() if server.auto_climb else {}
    if auto_climb.get('active') is True:
        progress = auto_climb.get('progress') if isinstance(auto_climb.get('progress'), dict) else {}
        current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
        receipt_rows = auto_climb.get('receipts') if isinstance(auto_climb.get('receipts'), list) else []
        receipts = [item for item in receipt_rows if isinstance(item, dict)]
        scores = [1 if item.get('passed') is True else 0 for item in receipts
                  if type(item.get('passed')) is bool]
        normalized_receipts = [
            {'item_id': item.get('id'), 'category': item.get('kind'),
             'score': 1 if item.get('passed') is True else (0 if item.get('passed') is False else None)}
            for item in receipts
        ]
        missed_items, missed_total, missed_trunc, missed_omit, heldout_missed = _project_missed_items(
            normalized_receipts, MAX_MISSED_ITEMS)
        active_model = auto_climb.get('active_model') if isinstance(auto_climb.get('active_model'), dict) else {}
        label = _label(progress.get('label')) or _label(progress.get('side')) or 'Experiment'
        current_projection = {key: _label(current.get(source), limit) for key, source, limit in
                             (('item_id', 'id', 128), ('category', 'kind', 80))
                             if isinstance(current.get(source), str)}
        if current_projection:
            latest = progress.get('latest') if isinstance(progress.get('latest'), dict) else {}
            current_projection['state'] = 'scored' if latest.get('id') == current.get('id') else 'thinking'
        activities.append({
            'kind': 'auto-climb', 'label': 'Auto Climb',
            'title': label, 'model': _label(active_model.get('model'), 256),
            'state': _label(auto_climb.get('phase')) or 'running',
            'stage': _label(auto_climb.get('phase')),
            'elapsed_seconds': _elapsed_from_stamp(auto_climb.get('session_started_at')),
            'completed': _count(progress.get('done')),
            'total': _count(progress.get('total')),
            'correct': sum(scores), 'scored_total': len(scores),
            'pass_streak': _streaks(scores)[0], 'miss_streak': _streaks(scores)[1],
            'current': current_projection,
            'missed_items_evidenced': True,
            'missed_items': missed_items,
            'missed_items_total': missed_total,
            'missed_items_truncated': missed_trunc,
            'missed_items_omitted': missed_omit,
            'heldout_missed_count': heldout_missed,
        })

    lap_controller = server.lap_controller
    lap = lap_controller.snapshot() if lap_controller else {}
    if lap.get('state') in ('running', 'cancelling'):
        progress = lap.get('progress') if isinstance(lap.get('progress'), dict) else {}
        stage = _label(lap.get('stage'))
        scoring = not stage.startswith('speed:')
        if match is not None and scoring:
            match.update(progress)
        if match is not None and not progress.get('model'):
            match['lap_steps'] = lap.get('steps', [])
        activities.append({
            'model': _label(progress.get('model'), 256),
            'kind': 'lap', 'label': 'Shakedown lap',
            'title': stage.replace(':', ' · ') or 'Shakedown lap',
            'state': _label(lap.get('state')),
            'stage': stage,
            'elapsed_seconds': _elapsed_from_stamp(lap.get('started_at')),
            'completed': _count(progress.get('completed')),
            'total': _count(progress.get('total')),
            'correct': _count(progress.get('correct')) if scoring else None,
            'scored_total': _count(progress.get('scored_total')),
            'pass_streak': _count(progress.get('pass_streak')) if scoring else None,
            'miss_streak': _count(progress.get('miss_streak')) if scoring else None,
            'current': {key: _label(progress.get(source), limit) for key, source, limit in
                        (('item_id', 'current_item_id', 128), ('category', 'current_category', 80),
                         ('state', 'current_state', 32))
                        if isinstance(progress.get(source), str)},
        })

    queue_controller = server.queue_controller
    queue = queue_controller.snapshot() if queue_controller else {}
    if queue.get('state') == 'running':
        entries = queue.get('entries') if isinstance(queue.get('entries'), list) else []
        progress = queue.get('active_progress') if isinstance(queue.get('active_progress'), dict) else {}
        position = _count(queue.get('position')) or 0
        current_queue_step = _label(progress.get('suite') or progress.get('stage'))
        scoring = progress.get('stage') != 'speed'
        queue_title = (f'Lap {position} of {len(entries)}' if position else 'Preparing queue')
        if current_queue_step:
            queue_title += ' · ' + current_queue_step
        if match is not None and scoring:
            match.update(progress)
        activities.append({
            'model': _label(progress.get('model'), 256),
            'kind': 'queue', 'label': 'Shakedown queue',
            'title': queue_title,
            'state': 'running', 'stage': _label(progress.get('stage')),
            'elapsed_seconds': _elapsed_from_stamp(queue.get('started_at')),
            'completed': _count(progress.get('completed')),
            'total': _count(progress.get('total')),
            'correct': _count(progress.get('correct')) if scoring else None,
            'scored_total': _count(progress.get('scored_total')),
            'pass_streak': _count(progress.get('pass_streak')) if scoring else None,
            'miss_streak': _count(progress.get('miss_streak')) if scoring else None,
            'current': {key: _label(progress.get(source), limit) for key, source, limit in
                        (('item_id', 'current_item_id', 128), ('category', 'current_category', 80),
                         ('state', 'current_state', 32))
                        if isinstance(progress.get(source), str)},
        })
    if match is not None:
        match['lap_recovery'] = lap.get('recovery_required') is True
    if len(activities) == 1:
        return activities[0], []
    if len(activities) > 1:
        return None, [{'kind': item['kind'], 'label': item['label']} for item in activities]
    return None, []


def _streaks(scores):
    passed = missed = 0
    for score in reversed(scores):
        if score == 1 and missed == 0:
            passed += 1
        elif score == 0 and passed == 0:
            missed += 1
        else:
            break
    return passed, missed


def _history_and_comparison(store, versions, include_comparison=False):
    """Load complete validated ability runs in one listing for benchmarks and comparisons."""
    rows = {version: [] for version in versions}
    compare_groups = {}
    if (not include_comparison and not any(versions)) or not hasattr(store, 'list'):
        return rows, {'schema': 'argos-monitor-compare/1', 'groups': []}
    try:
        entries = store.list()['runs']
    except (OSError, ValueError, KeyError, TypeError):
        return rows, {'schema': 'argos-monitor-compare/1', 'groups': []}
    if not isinstance(entries, list):
        return rows, {'schema': 'argos-monitor-compare/1', 'groups': []}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        version = entry.get('suite_version')
        if entry.get('kind') != 'ability' or entry.get('state') != 'completed' or not isinstance(version, str) or not version:
            continue
        want_history = version in versions
        if not want_history and not include_comparison:
            continue
        try:
            run = store.load(entry['id'])
            if not isinstance(run, dict) or run.get('kind', 'ability') != 'ability':
                continue
            items = run.get('items')
            coverage = run.get('coverage')
            if (not isinstance(items, list) or not isinstance(coverage, dict)
                    or not items or coverage.get('complete') is not True
                    or len(items) != coverage.get('total')
                    or not isinstance(run.get('model'), str) or not run.get('model').strip()
                    or run.get('suite_version') != version or not isinstance(run.get('created'), str)):
                continue
            scores = [_binary_score(x.get('score')) if isinstance(x, dict) else None for x in items]
            if any(score is None for score in scores):
                continue
            raw_ids = [x.get('item_id') for x in items]
            if not all(isinstance(i, str) and i for i in raw_ids) or len(set(raw_ids)) != len(raw_ids):
                continue
            model_label = _label(run['model'], 256)
            digest = run.get('manifest_digest') if isinstance(run.get('manifest_digest'), str) else None
            if want_history:
                rows[version].append((entry['id'], run['created'], model_label, raw_ids, scores, digest))
            if include_comparison and len(items) <= MAX_COMPARE_ITEMS:
                safe_ids = [_safe_id(i) for i in raw_ids]
                run_id = _safe_id(entry.get('id'))
                if not run_id or any(not i for i in safe_ids):
                    continue
                heldout_ids = _heldout_item_ids(version)
                safe_parts = [_partition_label(x.get('partition'), safe_ids[idx], heldout_ids)
                              for idx, x in enumerate(items)]
                exported_ids = ['' if safe_parts[idx] == 'heldout' else safe_ids[idx]
                                for idx in range(len(safe_ids))]
                safe_cats = [_safe_cat(x.get('category')) for x in items]
                outcomes_str = ''.join(_outcome_code(x.get('outcome')) for x in items)
                settings_obj = run.get('settings') if isinstance(run.get('settings'), dict) else {}
                raw_suite_sha = settings_obj.get('suite_sha256')
                suite_sha = raw_suite_sha.strip() if isinstance(raw_suite_sha, str) and raw_suite_sha.strip() else ''
                # Group strictly by test identity, never by model manifest_digest.
                group_key = (version, suite_sha, tuple(safe_ids), tuple(safe_parts), tuple(safe_cats))
                group = compare_groups.get(group_key)
                if group is None:
                    skills = []
                    id_index = {item_id: idx for idx, item_id in enumerate(safe_ids)}
                    for skill_label, skill_ids in SKILLS.get(version, ()):
                        indices = [id_index[k] for k in skill_ids if k in id_index]
                        if indices:
                            skills.append({'label': skill_label, 'indices': indices})
                    group_id = hashlib.sha256(json.dumps(
                        [version, suite_sha, safe_ids, safe_parts, safe_cats], separators=(',', ':')).encode('utf-8')).hexdigest()[:12]
                    group = {
                        'id': group_id,
                        'suite': _label(run.get('suite'), 80),
                        'suite_version': _label(version, 160),
                        'item_count': len(safe_ids),
                        'item_ids': exported_ids,
                        'item_categories': safe_cats,
                        'item_partitions': safe_parts,
                        'skills': skills,
                        'runs': [],
                    }
                    compare_groups[group_key] = group
                safe_settings = _safe_settings_from_run(run)
                group['runs'].append({
                    'run_id': run_id,
                    'model': model_label,
                    'created': _label(run['created'], 64),
                    'correct': sum(scores),
                    'scored_total': len(scores),
                    'scores': ''.join(str(s) for s in scores),
                    'outcomes': outcomes_str,
                    'settings_tag': _settings_tag(safe_settings),
                    'settings': safe_settings,
                    'instructions_tag': _instructions_tag(run),
                })
        except (ValueError, OSError, KeyError, TypeError, AttributeError):
            continue
    selected_groups = []
    if include_comparison:
        for group in compare_groups.values():
            runs = sorted(group['runs'], key=lambda r: r['created'], reverse=True)
            # Keep the latest run per distinct model first so one model cannot crowd out another.
            chosen = []
            seen_models = set()
            seen_ids = set()
            for row in runs:
                if row['model'] not in seen_models:
                    chosen.append(row)
                    seen_models.add(row['model'])
                    seen_ids.add(row['run_id'])
                    if len(chosen) >= MAX_COMPARE_RUNS_PER_SUITE:
                        break
            if len(chosen) < MAX_COMPARE_RUNS_PER_SUITE:
                for row in runs:
                    if row['run_id'] not in seen_ids:
                        chosen.append(row)
                        seen_ids.add(row['run_id'])
                        if len(chosen) >= MAX_COMPARE_RUNS_PER_SUITE:
                            break
            if len(chosen) < 2:
                continue
            chosen.sort(key=lambda r: r['created'], reverse=True)
            group['runs'] = chosen
            group['distinct_models'] = len({r['model'] for r in chosen})
            selected_groups.append(group)
        selected_groups.sort(
            key=lambda g: (g['distinct_models'] >= 2, g['runs'][0]['created'], g['distinct_models']),
            reverse=True,
        )
        selected_groups = selected_groups[:MAX_COMPARE_SUITES]
    return rows, {'schema': 'argos-monitor-compare/1', 'groups': selected_groups}


def _history(store, versions):
    """Keep only identifiers and scores for matching complete ability runs."""
    rows, _comparison = _history_and_comparison(store, versions, include_comparison=False)
    return rows


def run_detail_payload(store, run_id):
    """Bounded sanitized miss and category projection for one saved ability run."""
    from argoslive.results import identifier
    if store is None:
        raise ValueError('Saved ability run unavailable')
    safe_run_id = identifier(run_id)
    run = store.load(safe_run_id)
    if not isinstance(run, dict) or run.get('kind') != 'ability' or not isinstance(run.get('items'), list):
        raise ValueError('Saved ability run unavailable')
    items = run['items']
    coverage = run.get('coverage') if isinstance(run.get('coverage'), dict) else {}
    complete = coverage.get('complete') is True
    completed = _count(coverage.get('completed'))
    total = _count(coverage.get('total'))
    version = _label(run.get('suite_version'), 160)
    heldout_ids = _heldout_item_ids(version)
    missed_items, missed_total, missed_trunc, missed_omit, heldout_missed = _project_missed_items(
        items, MAX_RUN_MISSED_ITEMS, heldout_ids=heldout_ids)
    scored_items = [item for item in items if isinstance(item, dict) and _binary_score(item.get('score')) is not None]
    scored_total = len(scored_items)
    correct = sum(_binary_score(item.get('score')) for item in scored_items)
    by_cat = {}
    by_part = {}
    outcome_counts = {'pass': 0, 'wrong_answer': 0, 'format_error': 0, 'unscored': 0}
    by_id = {}
    for item in scored_items:
        score = _binary_score(item.get('score'))
        cat = _safe_cat(item.get('category')) or 'uncategorized'
        bucket = by_cat.setdefault(cat, {'category': cat, 'correct': 0, 'total': 0, 'missed': 0})
        bucket['total'] += 1
        bucket['correct'] += score
        bucket['missed'] += 1 - score
        item_id = _safe_id(item.get('item_id'))
        part = _partition_label(item.get('partition'), item_id, heldout_ids)
        if part:
            pb = by_part.setdefault(part, {'correct': 0, 'total': 0, 'missed': 0})
            pb['total'] += 1
            pb['correct'] += score
            pb['missed'] += 1 - score
        oc = item.get('outcome')
        if oc in outcome_counts:
            outcome_counts[oc] += 1
        if item_id and part != 'heldout':
            by_id[item_id] = score
    categories = sorted(by_cat.values(), key=lambda c: (-c['missed'], c['category']))[:MAX_COMPARE_CATEGORIES]
    skills = []
    for label, skill_ids in SKILLS.get(version, ()):
        values = [by_id[k] for k in skill_ids if k in by_id]
        if values:
            skills.append({
                'label': label,
                'correct': sum(values),
                'answered': len(values),
                'total': len(skill_ids),
                'missed': len(values) - sum(values),
                'partial': not complete,
            })
    safe_settings = _safe_settings_from_run(run)
    return {
        'schema': 'argos-monitor-run/1',
        'run_id': _safe_id(run.get('id')) or safe_run_id,
        'created': _label(run.get('created'), 64),
        'suite': _label(run.get('suite'), 80),
        'suite_version': version,
        'model': _label(run.get('model'), 256),
        'state': run.get('state') if run.get('state') in ('completed', 'cancelled', 'failed') else 'unknown',
        'complete': complete,
        'completed': completed,
        'total': total,
        'correct': correct if scored_total > 0 else None,
        'scored_total': scored_total if scored_total > 0 or items == [] else None,
        'missed_count': (scored_total - correct) if scored_total > 0 else (0 if items == [] else None),
        'missed_items': missed_items,
        'missed_items_total': missed_total,
        'missed_items_truncated': missed_trunc,
        'missed_items_omitted': missed_omit,
        'heldout_missed_count': heldout_missed,
        'partitions': by_part,
        'outcomes': outcome_counts,
        'categories': categories,
        'skills': skills,
        'recorded_settings': safe_settings,
    }


def _benchmark(history, run_id, ids, total, before=None, model=None):
    if not ids or not all(isinstance(i, str) and i for i in ids) or len(set(ids)) != len(ids):
        return None
    eligible = [(sum(scores), date, name, scores) for ident, date, name, questions, scores, _ in history
                if ident != run_id and (not before or date < before)
                and len(questions) == total and questions[:len(ids)] == ids]
    if not eligible:
        return None
    best, _, name, scores = max(eligible)
    result = {'model': name, 'correct': best, 'total': total, 'matched': sum(scores[:len(ids)]),
              'count': len(ids), 'runs': len(eligible)}
    other = [r for r in eligible if r[2] and r[2] != model]
    if model and model == name and other:
        points, _, rival, values = max(other)
        result['other'] = dict(model=rival, correct=points, matched=sum(values[:len(ids)]))
    return result


# These anchors describe item content only. Never infer a person's grade or IQ.
SKILLS = {
    'argos-openclaw-ability/standard/1.0.0': [
        ('Grade 4 · Factors and primes', ['choice-01', 'choice-13']),
        ('Multiply, then subtract', [f'math-{n:02}' for n in range(1, 15)])],
    'argos-openclaw-ability/challenge/1.3.1': [
        ('Grade 7 · Multistep percentages', [f'calc-{n:02}' for n in range(1, 6)]),
        ('Apply a logical rule', [f'logic-{n:02}' for n in range(1, 9)])],
}


def _prior_scores(run, history):
    # A partial form only establishes a prefix. Never add its score to the series.
    digest = run.get('manifest_digest')
    created = run.get('created')
    ids = [item.get('item_id') for item in run['items']]
    total = run['coverage']['total']
    if not digest or not created or not ids or len(ids) != run['coverage']['completed']:
        return []
    prior = [(date, ident, sum(scores)) for ident, date, model, questions, scores, fingerprint in history
             if ident != run['id'] and date < created and model == run['model'] and fingerprint == digest
             and len(questions) == total and questions[:len(ids)] == ids]
    return [score for _, _, score in sorted(prior)[-10:]]


def skill_profile(store, recent, by_version=None):
    if not recent:
        return None
    try:
        last = store.load(recent[0]['run_id'])
        model = last.get('model')
        if not model:
            return None
        skills = []
        seen = set()
        for row in recent:
            run = store.load(row['run_id'])
            if run.get('model') != model or run.get('manifest_digest') != last.get('manifest_digest'):
                continue
            if run.get('id') != last.get('id') and (not last.get('lap_id') or run.get('lap_id') != last['lap_id']):
                continue
            version = run.get('suite_version')
            if version in seen or version not in SKILLS:
                continue
            seen.add(version)
            scores = {x['item_id']: x['score'] for x in run['items']
                      if type(x.get('score')) is int and x['score'] in (0, 1)}
            for label, ids in SKILLS[version]:
                values = [scores[k] for k in ids if k in scores]
                if values:
                    skills.append(dict(label=label, correct=sum(values), answered=len(values),
                                       total=len(ids), form=version.split('/')[1],
                                       partial=not row.get('complete')))
        coverage = last.get('coverage', {})
        prior = _prior_scores(last, by_version.get(last.get('suite_version'), [])) if by_version else []
        return dict(model=_label(model, 256), skills=skills, prior_scores=prior,
                    completed=_count(coverage.get('completed')),
                    total=_count(coverage.get('total')), failure=_label(last.get('failure_code'), 64),
                    form=_label(last.get('suite_version')), complete=bool(recent[0].get('complete')))
    except (KeyError, TypeError, AttributeError, ValueError, OSError):
        return None


def exam_summary(server):
    room = getattr(server, 'exam_room', None)
    if room is None:
        return []
    try:
        state = room.snapshot()
        result = []
        for partition in ('practice', 'sealed'):
            seen = set()
            for row in state.get(partition, []):
                if row['form'] in seen or row['state'] != 'COMPLETED':
                    continue
                seen.add(row['form'])
                result.append(dict(form=_label(row['form']), partition=partition,
                                   disclaimer=_label(row['disclaimer'], 500),
                                   sections=[dict(name=_label(x['name']), correct=_count(x['correct']),
                                                  total=_count(x['total'])) for x in row['sections']]))
        return result
    except (sqlite3.Error, KeyError, TypeError, AttributeError, ValueError, OSError):
        return []


def running_now(server, match=None):
    """The app's own work first; otherwise a test started outside it, such as a baseline."""
    from argoslive.web import live_run
    match = {} if match is None else match
    activity, concurrent = _activity_snapshot(server, match)
    if activity is None and not concurrent:
        activity = live_run.current(live_run.owner_home(server), match)
    if activity is not None and isinstance(match.get('run_id'), str):
        activity['run_id'] = _label(match['run_id'])  # So a page can find the saved run when this ends.
    return activity, concurrent


def watch_payload(server):
    match = {}
    activity, concurrent = running_now(server, match)
    store = getattr(server, 'store', None)
    if store is None:
        store = server.benchmarks.store
    with server.watch_cache_lock:
        cached = server.watch_cache
        version = match.get('suite_version') if activity else None
        if cached is not None and cached.get('version') == version and time.monotonic() - cached['at'] < 10:
            recent, bests = cached['recent'], cached['bests']
        else:
            from argoslive import proctor_match
            from argoslive.shakedown.personal_best import best_run_ids
            recent = proctor_match.recent(store, limit=5)
            home = server.lap_controller.home if server.lap_controller else Path.home()
            try:
                best_ids = best_run_ids(home)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                best_ids = set()
            for row in recent:
                row['personal_best'] = row.get('run_id') in best_ids
            bests = []
            for run_id in best_ids:
                try:
                    run = store.load(run_id)
                    summary = run.get('summary') if isinstance(run.get('summary'), dict) else {}
                    bests.append({'model': _label(run.get('model'), 256), 'suite_version': _label(run.get('suite_version'), 160),
                                  'slice_name': _label(run.get('slice_name'), 32),
                                  'correct': _count(summary.get('correct')),
                                  'total': _count(summary.get('total')),
                                  'created': _label(run.get('created'), 64)})
                except (OSError, ValueError, TypeError, KeyError, AttributeError):
                    continue
            bests.sort(key=lambda row: row['created'], reverse=True)
            recent, bests = recent[:5], bests[:5]
            versions = {version} | {row.get('suite_version') for row in recent}
            by_version, comparison = _history_and_comparison(store, versions, include_comparison=True)
            history = by_version[version]
            for latest in recent:
                latest_version = latest.get('suite_version')
                if not latest_version or not latest.get('complete'):
                    continue
                previous = by_version[latest_version]
                for ident, date, _, ids, scores, _ in previous:
                    if ident == latest.get('run_id'):
                        latest['prior_best'] = _benchmark(previous, ident, ids, len(scores), date, latest.get("model"))
                        break
            server.watch_cache = {'at': time.monotonic(), 'recent': recent, 'bests': bests,
                                  'history': history, 'version': version, 'comparison': comparison,
                                  'profile': skill_profile(store, recent, by_version), 'exams': exam_summary(server)}
        if activity and not activity['model'] and isinstance(match.get('lap_steps'), list):
            for step in reversed(match['lap_steps']):
                if not isinstance(step, dict) or not step.get('run_id'):
                    continue
                try:
                    last = store.load(step['run_id'])
                    activity['last_step_model'] = _label(last.get('model'), 256)
                    break
                except (OSError, ValueError, KeyError, TypeError):
                    continue
        ids = match.get('scored_ids')
        if (activity and version and isinstance(ids, list) and len(ids) == activity.get('scored_total')
                and match.get('run_id')):
            activity['prior_best'] = _benchmark(server.watch_cache['history'], match['run_id'],
                                                ids, activity['total'], model=activity['model'])
        profile = server.watch_cache['profile']
        exams = server.watch_cache['exams']
        comparison = server.watch_cache['comparison']
    return {'recovery_required': match.get('lap_recovery') is True,
            'schema': 'argos-monitor-watch/1', 'activity': activity, 'profile': profile, 'exams': exams,
            'concurrent': concurrent, 'recent_results': recent, 'personal_bests': bests,
            'comparison': comparison}


def tailscale_login():
    """Return the local Tailnet account identity, or None when unavailable."""
    executable = shutil.which('tailscale')
    if not executable:
        return None
    try:
        result = subprocess.run([executable, 'status', '--json'], capture_output=True,
                                text=True, timeout=4, check=True)
        value = json.loads(result.stdout)
        if value.get('BackendState') != 'Running':
            return None
        profile = (value.get('Self') or {}).get('UserProfile') or {}
        login = profile.get('LoginName')
        if isinstance(login, str) and login and len(login) <= 254:
            return login
        # Newer Tailscale status JSON can omit Self.UserProfile even while the
        # node is authenticated. Resolve the local node through whois instead
        # of failing closed with a permanent None identity.
        addresses = (value.get('Self') or {}).get('TailscaleIPs') or value.get('TailscaleIPs') or []
        for address in addresses:
            if not isinstance(address, str) or not address:
                continue
            whois = subprocess.run([executable, 'whois', '--json', address],
                                   capture_output=True, text=True, timeout=4, check=True)
            identity = json.loads(whois.stdout)
            profile = identity.get('UserProfile') or {}
            login = profile.get('LoginName')
            if isinstance(login, str) and login and len(login) <= 254:
                return login
        return None
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, AttributeError):
        return None


class RemoteMonitorServer(ThreadingHTTPServer):
    request_queue_size = 64  # The default of 5 turns pages away when several open at once.
    """Private activity projections and separately authorized phone controls."""
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, *, proctor_campaign, store, startup=None, auto_climb=None,
                 lap_controller=None, queue_controller=None, host='127.0.0.1', port=PORT,
                 allowed_login=None):
        if host != '127.0.0.1' or type(port) is not int or not 0 <= port <= 65535:
            raise ValueError('Remote monitor must bind to loopback')
        self.proctor_campaign = proctor_campaign
        self.startup = startup
        self.auto_climb = auto_climb
        self.lap_controller = lap_controller
        self.queue_controller = queue_controller
        self.store = store
        self.watch_cache_lock = threading.Lock()
        self.watch_cache = None
        # Fail closed until Tailscale is installed, authenticated, and the account
        # identity can be established. The listener remains loopback-only.
        self.controls = None
        self.allowed_login = allowed_login if allowed_login is not None else tailscale_login()
        super().__init__((host, port), RemoteMonitorHandler)


class RemoteMonitorHandler(BaseHTTPRequestHandler):
    server_version = 'ArgosReadOnlyMonitor'
    routes = {
        '/controls': ('controls.html', 'text/html; charset=utf-8'),
        '/controls.css': ('controls.css', 'text/css; charset=utf-8'),
        '/controls.js': ('controls.js', 'text/javascript; charset=utf-8'),
        '/navigation.js': ('navigation.js', 'text/javascript; charset=utf-8'),
        '/navigation.css': ('navigation.css', 'text/css; charset=utf-8'),
        '/tests': ('tests.html', 'text/html; charset=utf-8'),
        '/tests.css': ('tests.css', 'text/css; charset=utf-8'),
        '/tests.js': ('tests.js', 'text/javascript; charset=utf-8'),
        '/': ('monitor.html', 'text/html; charset=utf-8'),
        '/atlas': ('atlas.html', 'text/html; charset=utf-8'),
        '/atlas.js': ('atlas.js', 'text/javascript; charset=utf-8'),
        '/atlas.css': ('atlas.css', 'text/css; charset=utf-8'),
        '/monitor.js': ('monitor.js', 'text/javascript; charset=utf-8'),
        '/monitor.css': ('monitor.css', 'text/css; charset=utf-8'),
        '/favicon.svg': ('favicon.svg', 'image/svg+xml'),
    }

    def log_message(self, *_args):
        # Do not retain health or campaign request details.
        pass

    def reply(self, status, body, content_type='application/json; charset=utf-8'):
        if isinstance(body, dict):
            body = json.dumps(body, separators=(',', ':')).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.send_header('Connection', 'close')
        self.end_headers()
        self.close_connection = True
        if self.command != 'HEAD':
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass

    def authorized(self):
        allowed = self.server.allowed_login
        supplied = self.headers.get_all('Tailscale-User-Login') or []
        if (not allowed or len(supplied) != 1 or supplied[0] != allowed or
                self.client_address[0] not in ('127.0.0.1', '::1') or
                self.headers.get('X-Forwarded-Proto') != 'https'):
            self.reply(403, {'error': 'Private monitor access required'})
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        parsed = urlsplit(self.path)
        if parsed.scheme or parsed.netloc or parsed.fragment:
            self.reply(400, {'error': 'Invalid request target'})
            return
        path = parsed.path
        if path in self.routes:
            filename, mime = self.routes[path]
            try:
                body = (ASSETS / filename).read_bytes()
            except OSError:
                self.reply(503, {'error': 'Monitor page unavailable'})
                return
            if path in ('/', '/tests', '/atlas'):
                body = body.replace(b'__SESSION_TOKEN__', b'')
                body = re.sub(rb'<body(?![^>]*data-watch-only)', b'<body data-watch-only', body, count=1)
            self.reply(200, body, mime)
            return
        if path == '/api/score-history/compare':
            from argoslive import score_history
            self.reply(*score_history.compare_reply(getattr(self.server, 'store', None), parsed.query))
            return
        if parsed.query:
            self.reply(400, {'error': 'Unexpected monitor query'})
            return
        if path == '/api/atlas':
            from .atlas import inventory
            try:
                self.reply(200, inventory())
            except (OSError, ValueError, AttributeError):
                self.reply(503, {'error': 'Inventory unavailable'})
            return
        if path == '/api/tests':
            try:
                data = test_view.snapshot()
                for row in data['rows']:
                    for report in row:
                        if report:
                            report['file'] = 'Private monitor'
                self.reply(200, data)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Test reports unavailable'})
            return
        if path == '/api/score-history':
            # Read-only: built from saved runs on the configured store, runs no model and changes nothing.
            store = getattr(self.server, 'store', None)
            if store is None:
                self.reply(503, {'error': 'Score history unavailable'})
                return
            try:
                from argoslive import score_history
                self.reply(200, score_history.report(store))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Score history unavailable'})
            return
        if path == '/api/telemetry':
            sample = telemetry.snapshot()
            try:
                state = self.server.startup.snapshot() if self.server.startup else {}
                metrics = state.get('metrics') or {}
                sample['assistant'] = {'phase': state.get('phase'), 'model': state.get('model'),
                    'chat_model': chat_model(getattr(self.server, 'owner_home', None) or Path.home()) or state.get('model'),
                    'generation_tokens_per_second': metrics.get('generation_tokens_per_second'),
                    'time_to_first_token_seconds': metrics.get('time_to_first_token_seconds')}
            except (OSError, ValueError, TypeError, AttributeError):
                sample['assistant'] = None
            self.reply(200, sample)
            return
        if path == '/api/monitor/campaign':
            try:
                state = (self.server.proctor_campaign.snapshot()
                         if self.server.proctor_campaign else {})
                progress = state.get('progress') if isinstance(state.get('progress'), dict) else {}
                current = progress.get('current') if isinstance(progress.get('current'), dict) else {}
                result = state.get('result') if isinstance(state.get('result'), dict) else {}
                campaign = result.get('campaign') if isinstance(result.get('campaign'), dict) else {}
                runs = progress.get('evaluation_runs') if isinstance(progress.get('evaluation_runs'), list) else []
                latest_run = next((row.get('run_id') for row in reversed(runs) if isinstance(row, dict) and isinstance(row.get('run_id'), str)), None)
                fields = ('run_id', 'suite', 'suite_version', 'model', 'completed', 'total',
                          'correct', 'format_errors', 'no_answers', 'wrong_answers', 'run_state')
                payload = {
                    'schema': 'argos-monitor-campaign/1', 'available': bool(self.server.proctor_campaign),
                    'active': state.get('active'), 'phase': state.get('phase'),
                    'elapsed_seconds': state.get('elapsed_seconds'), 'model': state.get('model'),
                    'measurement_suite': state.get('measurement_suite'),
                    'assistant_ready': state.get('assistant_ready'),
                    'failure_code': state.get('failure_code'), 'failure_stage': state.get('failure_stage'),
                    'progress': {key: progress.get(key) for key in
                                 ('stage', 'turn', 'total', 'saved_evaluation_count', 'audit_status', 'current_elapsed_seconds')},
                    'steps': [{key: step.get(key) for key in ('tool', 'status', 'step_status', 'resolution', 'passed')}
                              for step in progress.get('campaign_steps', [])[-12:] if isinstance(step, dict)],
                    'recorded_settings': evaluation_settings(self.server.store, latest_run) if latest_run else None,
                    'current': {key: current.get(key) for key in ('run_id', 'item_id', 'category', 'state')},
                    'evaluation_runs': [{key: row.get(key) for key in fields if key in row}
                                        for row in progress.get('evaluation_runs', [])
                                        if isinstance(row, dict)],
                    'result': {key: result.get(key) for key in ('status', 'failure_code')},
                    'result_campaign': {key: campaign.get(key) for key in
                                        ('outcome', 'audit_status', 'saved_evaluation_ids', 'missing')},
                }
                self.reply(200, payload)
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Campaign status unavailable'})
            return
        if path == '/api/monitor/watch':
            try:
                self.reply(200, watch_payload(self.server))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Live activity feed unavailable'})
            return
        if path.startswith('/api/monitor/run/'):
            try:
                store = getattr(self.server, 'store', None) or self.server.benchmarks.store
                self.reply(200, run_detail_payload(store, path.removeprefix('/api/monitor/run/')))
            except ValueError:
                self.reply(404, {'error': 'Saved ability run unavailable'})
            except (OSError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved run details unavailable'})
            return
        if path == '/api/monitor/results':
            try:
                from argoslive import proctor_match
                fields = ('run_id', 'created', 'suite', 'suite_version', 'state',
                          'complete', 'correct', 'scored_total', 'partitions', 'model', 'median_latency_seconds')
                rounds = [{key: row.get(key) for key in fields}
                          for row in proctor_match.recent(self.server.store, limit=6)]
                for row in rounds:
                    row['recorded_settings'] = evaluation_settings(self.server.store, row.get('run_id'))
                self.reply(200, {'schema': 'argos-monitor-results/1', 'rounds': rounds})
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.reply(503, {'error': 'Saved results unavailable'})
            return
        self.reply(404, {'error': 'Unknown read-only monitor route'})

    def do_HEAD(self):
        self.do_GET()

    def do_POST(self):
        controls = self.server.controls
        if not controls or not self.path.startswith('/api/phone/'):
            self.reply(405, {'error': 'Action unavailable'})
            return
        if not self.authorized():
            return
        host = self.headers.get('Host', '')
        if (not host or self.headers.get_all('Origin') != ['https://' + host]
                or self.headers.get_all('X-Argos-Phone') != ['1']
                or self.headers.get_all('Content-Type') != ['application/json']
                or self.headers.get('Transfer-Encoding') is not None):
            self.reply(403, {'error': 'Private same-origin request required'})
            return
        try:
            lengths = self.headers.get_all('Content-Length') or []
            if len(lengths) != 1 or not 1 <= int(lengths[0]) <= 32768:
                raise ValueError
            self.connection.settimeout(5)
            body = json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(body, dict):
                raise ValueError
            action = self.path.removeprefix('/api/phone/')
            code, result = controls.handle(action, self.headers.get('X-Phone-Key', ''), body)
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RuntimeError, RecursionError):
            code, result = 409, {'error': 'Action unavailable. Check the desktop and Live feed.'}
        self.reply(code, result)

    def reject_write(self):
        self.reply(405, {'error': 'Action unavailable'})

    do_PUT = reject_write
    do_PATCH = reject_write
    do_DELETE = reject_write
    do_OPTIONS = reject_write
