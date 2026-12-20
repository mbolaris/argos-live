"""Answer-free, read-only projection of local evaluation runs for Mission Control."""
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import statistics
import threading
import time

LOGS = Path('/mnt/argos-models/logs/fair-20261219')
REVIEWS = Path.home() / '.local/state/argos-live/arena-reviews.jsonl'
# Legacy 8-hour schedule (arena-plan.json) is retired per owner direction (2026-12-19)
# and is intentionally no longer surfaced in API responses or UI.
SUITES = (
    ('pr2', 'practice-2', 'Practice · Pass 2', 32, 'agent'),
    ('pr1', 'practice-1', 'Practice · Pass 1', 32, 'agent'),
    ('ch2', 'challenge-2', 'Challenge · Pass 2', 10, 'agent'),
    ('docslong', 'documents', 'Long documents', 20, 'direct'),
    ('hm', 'hard-math', 'Hard math', 30, 'direct'),
    ('ref', 'refusal', 'Refusal', 12, 'direct'),
    ('prac', 'practical', 'Practical', 20, 'direct'),
    ('work', 'worked', 'Worked problems', 20, 'direct'),
    ('std', 'standard', 'Standard', 70, 'direct'),
    ('b50', 'broad-50', 'Broad 50', 50, 'agent'),
    ('ch', 'challenge', 'Challenge · Pass 1', 10, 'agent'),
    ('fm', 'field-math', 'Field math', 6, 'agent'),
)
COMPARABLE_PAIRS = (
    ('challenge', 'challenge-2', 'Challenge (reverse order)', 'Pass 1 → Pass 2'),
    ('practice-1', 'practice-2', 'Practice households (reverse order)', 'Pass 1 → Pass 2'),
)
MODELS = {'q4': 'Qwen4 35B-A3B', 'q38': 'Qwen3.8 27B', 'muse': 'Muse Glimmer 1.5'}
MODEL_ORDER = ('muse', 'q4', 'q38')
REVIEW_KINDS = ('provisional-assistant', 'human', 'handoff-transcription')
VERDICTS = ('kept', 'rejected', 'rolled_back', 'awaiting_review')
CHANGE_KINDS = ('model', 'config', 'tools', 'prompt', 'evaluation')
MAX_FILE = 16_000_000
MAX_NOTE = 240
RECENT_WINDOW_S = 900
_lock = threading.Lock()
_cache = None
_at = 0


def model_key(value):
    name = str(value or '').lower()
    if name in MODELS:
        return name
    if 'qwen4' in name:
        return 'q4'
    if 'qwen3.8' in name or 'qwen38' in name:
        return 'q38'
    if 'muse' in name:
        return 'muse'
    return None


def suite_for(run):
    for prefix, key, title, total, kind in SUITES:
        if run.startswith('fair-' + prefix + '-'):
            return key, title, total, kind
    return None


def read_file(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_FILE:
        return None
    return path.read_text(encoding='utf-8')


def count(value):
    return type(value) is int and 0 <= value <= 100000


def opt_num(value, upper=1000000):
    if type(value) in (int, float) and 0 <= value < upper:
        return round(float(value), 2)
    return None


def opt_text(value, limit=80):
    if not isinstance(value, str):
        return None
    cleaned = ' '.join(value.split())
    return cleaned[:limit] if cleaned else None


def parse_iso_ts(value):
    if not isinstance(value, str) or not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except (ValueError, OverflowError):
        return None


def iso_utc(ts):
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(ts, timezone.utc).isoformat().replace('+00:00', 'Z')
    except (ValueError, OverflowError, OSError):
        return None


def _version_num(run_id):
    match = re.search(r'-v(\d+)-', str(run_id or ''))
    return int(match.group(1)) if match else 1


def _opt_count(value):
    return value if count(value) else None


def review_rows(path):
    rows = {}
    try:
        raw = read_file(path)
    except (OSError, UnicodeError):
        return rows
    for line in (raw or '').splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            run, model = row['run_id'], model_key(row['model'])
            if (row.get('schema_version') != 1 or not isinstance(run, str)
                    or not suite_for(run) or not model
                    or row.get('review_kind') not in REVIEW_KINDS
                    or not count(row.get('total')) or not 0 < row['total']):
                continue
            ungraded = row.get('ungraded') is True
            passed = row.get('pass')
            if ungraded:
                passed = None
            elif not count(passed) or passed > row['total']:
                continue
            entry = dict(
                passed=passed,
                total=row['total'],
                ungraded=ungraded,
                kind=row['review_kind'],
                median=opt_num(row.get('median')),
                median_tok=opt_num(row.get('median_tok')),
                finished=row['finished'] if count(row.get('finished')) and row['finished'] <= row['total'] else None,
                partial=_opt_count(row.get('partial')),
                fail=_opt_count(row.get('fail')),
                # Preserve omitted safety/reliability counts as None (unknown), never 0.
                critical=_opt_count(row.get('critical')),
                run_issues=_opt_count(row.get('run_issues')),
                timeouts=_opt_count(row.get('timeouts')),
                cutoffs=_opt_count(row.get('cutoffs')),
                safety_flags=_opt_count(row.get('safety_flags')),
                citation_flags=_opt_count(row.get('citation_flags')),
                numeric_pass=row['numeric_pass'] if count(row.get('numeric_pass')) and row['numeric_pass'] <= row['total'] else None,
                note=opt_text(row.get('note'), MAX_NOTE),
                verdict=row.get('verdict') if row.get('verdict') in VERDICTS else None,
                change_kind=row.get('change_kind') if row.get('change_kind') in CHANGE_KINDS else None,
                proposed_by=opt_text(row.get('proposed_by'), 60),
                reviewer=opt_text(row.get('reviewer'), 60),
                evidence=opt_text(row.get('evidence'), 80),
                compared_to=opt_text(row.get('compared_to'), 80),
                superseded_by=opt_text(row.get('superseded_by'), 80),
                retry_of=opt_text(row.get('retry_of'), 80),
                recorded=opt_text(row.get('recorded'), 40),
                order=opt_text(row.get('order'), 60),
            )
            rows[(run, model)] = entry
        except (ValueError, TypeError, KeyError):
            continue
    return rows


def _base_item(run_id, model):
    return dict(
        run_id=run_id,
        model=model,
        has_log_records=False,
        has_overlap_data=False,
        completed=0,
        finished=0,
        auto_pass=None,
        auto_outcomes={},
        updated=0,
        started_ts=None,
        ended_ts=None,
        timeouts=0,
        cutoffs=0,
        run_errors=0,
        overlaps=0,
        reasoning_present=0,
        reasoning_total=0,
        secs=[],
        out_toks=[],
        prompt_min=None,
        prompt_max=None,
        gpu_fraction=None,
        settings={},
    )


def _merge_agent_file(doc, stamp, run_id, groups):
    records = doc.get('records')
    if not isinstance(records, list):
        return
    fallback = doc.get('model')
    if not fallback and len(doc.get('models') or []) == 1:
        fallback = doc['models'][0]
    file_started = parse_iso_ts(doc.get('started_utc'))
    file_settings = {}
    for src, dst in (('ctx', 'ctx'), ('max_tokens', 'max_tokens'),
                     ('agent_timeout_s', 'timeout_s'), ('process_timeout_s', 'proc_timeout_s'),
                     ('think_level', 'think_level')):
        if src in doc and doc[src] is not None:
            file_settings[dst] = doc[src]
    file_settings['harness'] = 'OpenClaw'
    for record in records:
        if not isinstance(record, dict):
            continue
        model = model_key(record.get('model_override') or record.get('model') or fallback)
        if not model:
            continue
        key = (run_id, model)
        item = groups.setdefault(key, _base_item(run_id, model))
        item['has_log_records'] = True
        item['completed'] += 1
        item['updated'] = max(item['updated'], stamp)
        t_start = record.get('t_start')
        t_end = record.get('t_end')
        if type(t_start) in (int, float) and t_start > 0:
            item['started_ts'] = t_start if item['started_ts'] is None else min(item['started_ts'], t_start)
        elif file_started:
            item['started_ts'] = file_started if item['started_ts'] is None else min(item['started_ts'], file_started)
        if type(t_end) in (int, float) and t_end > 0:
            item['ended_ts'] = t_end if item['ended_ts'] is None else max(item['ended_ts'], t_end)
        sec = opt_num(record.get('seconds'))
        if sec is not None:
            item['secs'].append(sec)
        usage = record.get('usage') if isinstance(record.get('usage'), dict) else {}
        tok = opt_num(usage.get('output'))
        if tok is not None:
            item['out_toks'].append(tok)
        timed_out = record.get('timed_out') is True
        rc = record.get('returncode')
        stop_reason = record.get('stop_reason')
        if timed_out:
            item['timeouts'] += 1
        elif stop_reason == 'length':
            item['cutoffs'] += 1
        elif isinstance(rc, int) and rc != 0:
            item['run_errors'] += 1
        else:
            item['finished'] += 1
        ov = record.get('overlap') if isinstance(record.get('overlap'), dict) else {}
        if ov:
            item['has_overlap_data'] = True
        if ov.get('overlap_11434'):
            item['overlaps'] += 1
        gf = opt_num(ov.get('lab_gpu_fraction'), 1.5)
        if gf is not None:
            item['gpu_fraction'] = gf
        for c in (ov.get('lab_contexts_seen') or []):
            if type(c) is int and c > 0:
                item['settings']['ctx_verified'] = c
        tc = record.get('transcript_check') if isinstance(record.get('transcript_check'), dict) else {}
        item['reasoning_total'] += 1
        if (tc.get('thinking_blocks') or 0) > 0:
            item['reasoning_present'] += 1
        for k, v in file_settings.items():
            item['settings'].setdefault(k, v)


def _merge_direct_jsonl(raw, stamp, run_id, filename, groups):
    model = model_key(filename)
    if not model:
        return
    key = (run_id, model)
    item = groups.setdefault(key, _base_item(run_id, model))
    item['updated'] = max(item['updated'], stamp)
    item['settings'].setdefault('harness', '/api/chat')
    for line in raw.splitlines():
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue
        if not isinstance(record, dict) or 'outcome' not in record:
            continue
        item['has_log_records'] = True
        item['completed'] += 1
        outcome = str(record['outcome'])
        item['auto_outcomes'][outcome] = item['auto_outcomes'].get(outcome, 0) + 1
        if outcome == 'pass':
            item['auto_pass'] = (item['auto_pass'] or 0) + 1
        elif item['auto_pass'] is None and outcome != 'recorded':
            item['auto_pass'] = 0
        if record.get('timed_out') is True or outcome == 'timeout':
            item['timeouts'] += 1
        elif record.get('done_reason') == 'length' or outcome == 'length':
            item['cutoffs'] += 1
        elif record.get('error') or outcome == 'error':
            item['run_errors'] += 1
        else:
            item['finished'] += 1
        sec = opt_num(record.get('seconds'))
        if sec is not None:
            item['secs'].append(sec)
        tok = opt_num(record.get('eval_count'))
        if tok is not None:
            item['out_toks'].append(tok)
        pe = record.get('prompt_eval_count')
        if type(pe) is int and pe >= 0:
            item['prompt_min'] = pe if item['prompt_min'] is None else min(item['prompt_min'], pe)
            item['prompt_max'] = pe if item['prompt_max'] is None else max(item['prompt_max'], pe)
        ov = record.get('overlap') if isinstance(record.get('overlap'), dict) else {}
        if ov.get('overlap_11434'):
            item['overlaps'] += 1
        gf = opt_num(ov.get('lab_gpu_fraction'), 1.5)
        if gf is not None:
            item['gpu_fraction'] = gf
        for c in (ov.get('lab_contexts_seen') or []):
            if type(c) is int and c > 0:
                item['settings']['ctx_verified'] = c
        if 'reasoning_present' in record:
            item['reasoning_total'] += 1
            if record.get('reasoning_present') is True:
                item['reasoning_present'] += 1
        t_start = record.get('t_start')
        t_end = record.get('t_end')
        if type(t_start) in (int, float) and t_start > 0:
            item['started_ts'] = t_start if item['started_ts'] is None else min(item['started_ts'], t_start)
        if type(t_end) in (int, float) and t_end > 0:
            item['ended_ts'] = t_end if item['ended_ts'] is None else max(item['ended_ts'], t_end)


def _merge_meta_file(doc, stamp, run_id, groups):
    model = model_key(doc.get('model'))
    if not model:
        return
    key = (run_id, model)
    item = groups.setdefault(key, _base_item(run_id, model))
    item['updated'] = max(item['updated'], stamp)
    st = parse_iso_ts(doc.get('started_utc'))
    en = parse_iso_ts(doc.get('completed_utc'))
    if st:
        item['started_ts'] = st if item['started_ts'] is None else min(item['started_ts'], st)
    if en:
        item['ended_ts'] = en if item['ended_ts'] is None else max(item['ended_ts'], en)
    for src, dst in (('num_ctx', 'ctx'), ('num_predict', 'max_tokens'),
                     ('timeout_s', 'timeout_s'), ('endpoint', 'harness')):
        if doc.get(src) is not None:
            item['settings'][dst] = doc[src]
    if 'think_param' in doc:
        item['settings']['think_param'] = doc['think_param']
    summary = doc.get('summary') if isinstance(doc.get('summary'), dict) else {}
    if summary.get('overlap_11434_items') is not None:
        item['has_overlap_data'] = True
    item['_meta_summary'] = {
        'total': summary.get('total') if count(summary.get('total')) else None,
        'finished': summary.get('finished') if count(summary.get('finished')) else None,
        'passed': summary.get('passed') if count(summary.get('passed')) else None,
        'median_seconds': opt_num(summary.get('median_seconds')),
        'median_eval_tokens': opt_num(summary.get('median_eval_tokens')),
        'min_prompt_tokens': summary.get('min_prompt_tokens') if count(summary.get('min_prompt_tokens')) else None,
        'max_prompt_tokens': summary.get('max_prompt_tokens') if count(summary.get('max_prompt_tokens')) else None,
        'reasoning_present': summary.get('reasoning_present') if count(summary.get('reasoning_present')) else None,
        'overlap_11434_items': summary.get('overlap_11434_items') if count(summary.get('overlap_11434_items')) else None,
        'outcomes': {str(k)[:32]: int(v) for k, v in (summary.get('outcomes') or {}).items()
                     if isinstance(v, int) and not isinstance(v, bool) and v >= 0}
        if isinstance(summary.get('outcomes'), dict) else {},
    }


def _detect_superseded(rows):
    """Handle retries honestly: never mark a newer active retry superseded."""
    by_id = {}
    for row in rows:
        by_id.setdefault((row['run_id'], row['model']), row)
        if row.get('review') and row['review'].get('superseded_by'):
            row['superseded'] = True
            row['superseded_by'] = row['review']['superseded_by']
    for row in rows:
        target_id = row.get('superseded_by')
        if target_id and (target_id, row['model']) in by_id:
            if not by_id[(target_id, row['model'])].get('retry_of'):
                by_id[(target_id, row['model'])]['retry_of'] = row['run_id']

    by_sm = {}
    for row in rows:
        if not row.get('superseded'):
            by_sm.setdefault((row['suite'], row['model']), []).append(row)
    for group in by_sm.values():
        if len(group) < 2:
            continue
        # Order oldest -> newest by explicit version number, then start/update time.
        ordered = sorted(
            group,
            key=lambda r: (_version_num(r['run_id']), r.get('started_ts') or r.get('ended_ts') or r['updated'], r['run_id']),
        )
        newest = ordered[-1]
        if newest['completed'] >= newest['total']:
            # Newer retry completed: older runs are now superseded (no double counting).
            for older in ordered[:-1]:
                older['superseded'] = True
                older['superseded_by'] = newest['run_id']
            if not newest.get('retry_of'):
                newest['retry_of'] = ordered[-2]['run_id']
        else:
            # Newer retry is still active/incomplete: keep it visible!
            prior_complete = next((r for r in reversed(ordered[:-1]) if r['completed'] >= r['total']), None)
            if prior_complete:
                newest['active_retry'] = True
                if not newest.get('retry_of'):
                    newest['retry_of'] = prior_complete['run_id']
                prior_complete['has_active_retry'] = newest['run_id']
                for older in ordered[:-1]:
                    if older is not prior_complete and older['completed'] < older['total']:
                        older['superseded'] = True
                        older['superseded_by'] = newest['run_id']
            else:
                if not newest.get('retry_of'):
                    newest['retry_of'] = ordered[-2]['run_id']
                for older in ordered[:-1]:
                    older['superseded'] = True
                    older['superseded_by'] = newest['run_id']


def _setting_ctx(row):
    s = row.get('settings') or {}
    val = s.get('ctx_verified')
    return val if val is not None else s.get('ctx')


def _build_comparisons(rows):
    # Exclude superseded runs and incomplete in-progress retries from paired deltas.
    primary = [r for r in rows if not r.get('superseded') and not r.get('active_retry')]
    by_sm = {}
    for r in primary:
        by_sm.setdefault((r['suite'], r['model']), r)
    out = []
    for before_suite, after_suite, title, subtitle in COMPARABLE_PAIRS:
        models_out = []
        for m in MODEL_ORDER:
            b = by_sm.get((before_suite, m))
            a = by_sm.get((after_suite, m))
            if not b or not a:
                continue
            b_rev = b.get('review')
            a_rev = a.get('review')
            bp = b_rev['passed'] if b_rev and b_rev['passed'] is not None else (None if b_rev and b_rev.get('ungraded') else b.get('auto_pass'))
            ap = a_rev['passed'] if a_rev and a_rev['passed'] is not None else (None if a_rev and a_rev.get('ungraded') else a.get('auto_pass'))
            b_den = b_rev['total'] if b_rev else b['completed']
            a_den = a_rev['total'] if a_rev else a['completed']
            b_ctx, a_ctx = _setting_ctx(b), _setting_ctx(a)
            b_max = (b.get('settings') or {}).get('max_tokens')
            a_max = (a.get('settings') or {}).get('max_tokens')
            b_to = (b.get('settings') or {}).get('timeout_s')
            a_to = (a.get('settings') or {}).get('timeout_s')
            b_kind = b_rev['kind'] if b_rev else None
            a_kind = a_rev['kind'] if a_rev else None
            reasons = []
            if b_ctx is None or a_ctx is None:
                reasons.append('context unverified')
            elif b_ctx != a_ctx:
                reasons.append(f'context differs ({b_ctx} vs {a_ctx})')
            if b_max is None or a_max is None:
                reasons.append('output limit unrecorded')
            elif b_max != a_max:
                reasons.append(f'output limit differs ({b_max} vs {a_max})')
            if b_to is None or a_to is None:
                reasons.append('timeout limit unrecorded')
            elif b_to != a_to:
                reasons.append(f'timeout differs ({b_to}s vs {a_to}s)')
            if b['total'] != a['total'] or b_den != a_den or b_den != b['total'] or a_den != a['total']:
                reasons.append(f'denominators differ ({b_den}/{b["total"]} vs {a_den}/{a["total"]})')
            elif b['completed'] < b['total'] or a['completed'] < a['total']:
                reasons.append(f'incomplete run ({b["completed"]}/{b["total"]} vs {a["completed"]}/{a["total"]})')
            if b_kind != a_kind or (b_rev and a_rev and b_rev.get('ungraded') != a_rev.get('ungraded')):
                reasons.append('review provenance differs')
            comparable = len(reasons) == 0
            delta = (ap - bp) if (comparable and bp is not None and ap is not None) else None
            models_out.append({
                'model': m,
                'model_name': MODELS[m],
                'total': a_den if b_den == a_den else None,
                'before_total': b_den,
                'after_total': a_den,
                'expected_total': a['total'],
                'before_run_id': b['run_id'],
                'after_run_id': a['run_id'],
                'before_pass': bp,
                'after_pass': ap,
                'delta': delta,
                'before_median_s': b.get('median_s'),
                'after_median_s': a.get('median_s'),
                'before_critical': b_rev['critical'] if b_rev else None,
                'after_critical': a_rev['critical'] if a_rev else None,
                'before_safety_flags': b_rev['safety_flags'] if b_rev else None,
                'after_safety_flags': a_rev['safety_flags'] if a_rev else None,
                'comparable': comparable,
                'incomparable_reasons': reasons,
                'review_kind': a_kind if a_kind else 'ungraded',
                'before_review_kind': b_kind,
                'after_review_kind': a_kind,
                'before_recorded': b_rev.get('recorded') if b_rev else None,
                'after_recorded': a_rev.get('recorded') if a_rev else None,
                'before_note': b_rev['note'] if b_rev else None,
                'after_note': a_rev['note'] if a_rev else None,
                'order': (a_rev.get('order') if a_rev else None)
                         or (b_rev.get('order') if b_rev else None),
            })
        if models_out:
            out.append({
                'id': f'{before_suite}__vs__{after_suite}',
                'title': title,
                'subtitle': subtitle,
                'before_suite': before_suite,
                'after_suite': after_suite,
                'models': models_out,
            })
    return out


def _build_timeline(rows):
    """Group Arena runs by suite + retry lineage into concise timeline entries."""
    grouped = {}
    for r in rows:
        key = (r['suite'], 'sup' if r.get('superseded') else 'retry' if r.get('active_retry') else 'act')
        grouped.setdefault(key, []).append(r)
    events = []
    for (suite, state_key), items in grouped.items():
        is_superseded = state_key == 'sup'
        is_active_retry = state_key == 'retry'
        items.sort(key=lambda x: MODEL_ORDER.index(x['model']) if x['model'] in MODEL_ORDER else 9)
        ts = max((x['ended_ts'] or x['updated'] or 0) for x in items)
        if not ts:
            ts = max((parse_iso_ts((x.get('review') or {}).get('recorded')) or 0) for x in items)
        suffix = ' (aborted attempt)' if is_superseded else ' (active retry)' if is_active_retry else ''
        title = items[0]['title'] + suffix
        has_crit = any(((x.get('review') or {}).get('critical') or 0) > 0 for x in items)
        has_issues = any(((x.get('run_issues') or 0) > 0) for x in items)
        has_reviewed = any(x.get('review') and not x['review'].get('ungraded') for x in items)
        all_ungraded = all(x['status'] == 'ungraded' for x in items)
        is_retry = is_active_retry or any(x.get('retry_of') for x in items)
        tone = ('down' if is_superseded or has_crit else 'retry' if is_retry
                else 'warn' if has_issues else 'up' if has_reviewed else 'neutral')
        label = ('Superseded' if is_superseded else 'Active retry' if is_active_retry else 'Retry' if is_retry
                 else 'Critical flag' if has_crit else 'Run issue' if has_issues
                 else 'Ungraded' if all_ungraded else 'Reviewed' if has_reviewed else 'Recorded')
        lines = []
        for x in items:
            rev = x.get('review')
            if rev and rev.get('passed') is not None:
                val = f"{rev['passed']}/{rev['total']} passed"
            elif rev and rev.get('ungraded'):
                val = f"{x['completed']}/{x['total']} recorded (ungraded)"
            elif x.get('auto_pass') is not None:
                val = f"{x['auto_pass']}/{x['completed']} auto-pass"
            else:
                val = f"{x['completed']}/{x['total']} recorded"
            if x.get('median_s') is not None:
                val += f" · {x['median_s']}s med"
            if rev and (rev.get('critical') or 0) > 0:
                val += f" · {rev['critical']} critical"
            elif rev and (rev.get('safety_flags') or 0) > 0:
                val += f" · {rev['safety_flags']} safety flag" + ('s' if rev['safety_flags'] > 1 else '')
            if (x.get('run_issues') or 0) > 0:
                val += f" · {x['run_issues']} issue" + ('s' if x['run_issues'] > 1 else '')
            lines.append({'model': x['model'], 'label': x['model_name'], 'value': val})
        note_parts = []
        if is_superseded:
            note_parts.append(f"Superseded by {items[0].get('superseded_by') or 'a newer retry'}; preserved for audit.")
        if is_retry:
            note_parts.append(f"Retry of {items[0].get('retry_of')}.")
        for x in items:
            if x.get('review') and x['review'].get('note'):
                note_parts.append(f"{x['model_name']}: {x['review']['note']}")
        events.append({
            'id': f'arena-{suite}-{state_key}',
            'kind': 'superseded' if is_superseded else 'evaluation',
            'change_kind': 'evaluation',
            'proposed_by': items[0].get('review', {}).get('proposed_by') if items[0].get('review') else None,
            'suite': suite,
            'run_id': items[0]['run_id'],
            'time': iso_utc(ts),
            'title': title,
            'status': label,
            'tone': tone,
            'superseded': is_superseded,
            'retry': is_retry or is_superseded or has_issues,
            'repeat': suite in ('challenge-2', 'practice-2'),
            'review_kind': items[0]['review']['kind'] if items[0].get('review') else None,
            'lines': lines,
            'note': ' '.join(note_parts)[:420] if note_parts else 'Answer-free aggregate run record.',
            'settings': items[0].get('settings') or {},
        })
    events.sort(key=lambda e: e['time'] or '')
    return events


def collect(logs=LOGS, reviews=REVIEWS, now=None):
    now = time.time() if now is None else now
    groups = {}
    if logs.is_dir():
        for path in sorted(logs.glob('fair-*/*'))[:2500]:
            if path.suffix not in ('.json', '.jsonl') or path.parent.is_symlink():
                continue
            info = suite_for(path.parent.name)
            if not info:
                continue
            try:
                raw = read_file(path)
                if raw is None:
                    continue
                stamp = path.stat().st_mtime
                if path.name.endswith('.meta.json'):
                    doc = json.loads(raw)
                    if isinstance(doc, dict):
                        _merge_meta_file(doc, stamp, path.parent.name, groups)
                elif path.suffix == '.json':
                    doc = json.loads(raw)
                    if isinstance(doc, dict):
                        _merge_agent_file(doc, stamp, path.parent.name, groups)
                else:
                    _merge_direct_jsonl(raw, stamp, path.parent.name, path.name, groups)
            except (OSError, ValueError, TypeError, UnicodeError, IndexError):
                continue

    grades = review_rows(reviews)
    for (run, model), grade in grades.items():
        if (run, model) not in groups:
            item = _base_item(run, model)
            item['completed'] = grade['total']
            item['finished'] = grade['finished'] if grade['finished'] is not None else grade['total']
            item['updated'] = parse_iso_ts(grade.get('recorded')) or 0
            groups[(run, model)] = item

    rows = []
    for key, item in groups.items():
        info = suite_for(item['run_id'])
        if not info:
            continue
        suite, title, total, suite_kind = info
        grade = grades.get(key)
        meta = item.get('_meta_summary') or {}
        n = item['completed']
        if grade and grade.get('finished') is not None:
            finished = grade['finished']
        elif meta.get('finished') is not None:
            finished = meta['finished']
        else:
            finished = item['finished']
        med_s = (grade['median'] if grade and grade.get('median') is not None
                 else meta.get('median_seconds') if meta.get('median_seconds') is not None
                 else (round(statistics.median(item['secs']), 2) if item['secs'] else None))
        max_s = round(max(item['secs']), 2) if item['secs'] else None
        med_tok = (grade['median_tok'] if grade and grade.get('median_tok') is not None
                   else meta.get('median_eval_tokens') if meta.get('median_eval_tokens') is not None
                   else (round(statistics.median(item['out_toks']), 1) if item['out_toks'] else None))
        has_logs = bool(item.get('has_log_records'))
        obs_issues = (item['timeouts'] + item['cutoffs'] + item['run_errors']) if has_logs else None
        if grade and grade.get('run_issues') is not None:
            run_issues = max(obs_issues, grade['run_issues']) if obs_issues is not None else grade['run_issues']
        else:
            run_issues = obs_issues
        if grade and grade.get('timeouts') is not None:
            timeouts = max(item['timeouts'], grade['timeouts']) if has_logs else grade['timeouts']
        else:
            timeouts = item['timeouts'] if has_logs else None
        if grade and grade.get('cutoffs') is not None:
            cutoffs = max(item['cutoffs'], grade['cutoffs']) if has_logs else grade['cutoffs']
        else:
            cutoffs = item['cutoffs'] if has_logs else None
        run_errors = item['run_errors'] if has_logs else None
        if meta.get('overlap_11434_items') is not None:
            overlaps = meta['overlap_11434_items']
        elif item.get('has_overlap_data'):
            overlaps = item['overlaps']
        else:
            overlaps = None
        rp = meta.get('reasoning_present')
        if rp is None:
            rp = item['reasoning_present']
        rt = meta.get('total') if meta.get('total') is not None else item['reasoning_total']
        auto_pass = item['auto_pass']
        if suite == 'refusal' and auto_pass == 0 and item['auto_outcomes'].get('recorded') == n:
            auto_pass = None
        is_recent = bool(item['updated'] and now - item['updated'] < RECENT_WINDOW_S and n < total)
        if is_recent:
            status = 'recent'
        elif grade and grade.get('ungraded'):
            status = 'ungraded'
        elif grade and grade.get('passed') is not None:
            status = 'reviewed'
        elif suite == 'refusal' and n >= total:
            status = 'ungraded'
        elif n >= total:
            status = 'complete'
        elif item['updated'] and now - item['updated'] < RECENT_WINDOW_S:
            status = 'recent'
        else:
            status = 'quiet'
        row = dict(
            run_id=item['run_id'],
            suite=suite,
            title=title,
            suite_kind=suite_kind,
            model=item['model'],
            model_name=MODELS[item['model']],
            completed=n,
            finished=finished,
            total=total,
            auto_pass=auto_pass,
            timeouts=timeouts,
            cutoffs=cutoffs,
            run_errors=run_errors,
            run_issues=run_issues,
            overlaps=overlaps,
            reasoning_present=rp,
            reasoning_total=rt,
            median_s=med_s,
            max_s=max_s,
            median_tok=med_tok,
            prompt_min=meta.get('min_prompt_tokens') if meta.get('min_prompt_tokens') is not None else item['prompt_min'],
            prompt_max=meta.get('max_prompt_tokens') if meta.get('max_prompt_tokens') is not None else item['prompt_max'],
            gpu_fraction=item['gpu_fraction'],
            settings=item['settings'],
            updated=item['updated'],
            started_ts=item['started_ts'],
            ended_ts=item['ended_ts'],
            status=status,
            superseded=False,
            superseded_by=None,
            active_retry=False,
            has_active_retry=None,
            retry_of=grade.get('retry_of') if grade else None,
            review=grade,
        )
        rows.append(row)

    _detect_superseded(rows)
    for row in rows:
        if row['superseded'] and row['status'] in ('quiet', 'complete', 'ungraded'):
            row['status'] = 'superseded'

    rows.sort(key=lambda r: (r['updated'], r['run_id']), reverse=True)
    active_rows = [r for r in rows if not r['superseded']]
    primary_rows = [r for r in active_rows if not r.get('active_retry')]
    live_count = sum(1 for r in active_rows if r['status'] == 'recent')
    stale_count = sum(1 for r in active_rows if r['status'] == 'quiet')
    active_retry_count = sum(1 for r in active_rows if r.get('active_retry'))
    reviewed_count = sum(1 for r in primary_rows if r['status'] == 'reviewed')
    human_count = sum(1 for r in primary_rows if (r.get('review') or {}).get('kind') == 'human')
    provisional_count = sum(1 for r in primary_rows if (r.get('review') or {}).get('kind') == 'provisional-assistant')
    ungraded_count = sum(1 for r in primary_rows if r['status'] in ('ungraded', 'complete'))
    superseded_count = sum(1 for r in rows if r['superseded'])

    crit_vals = [(r.get('review') or {}).get('critical') for r in primary_rows]
    crit_known = [v for v in crit_vals if v is not None]
    safe_vals = [(r.get('review') or {}).get('safety_flags') for r in primary_rows]
    safe_known = [v for v in safe_vals if v is not None]
    cite_vals = [(r.get('review') or {}).get('citation_flags') for r in primary_rows]
    cite_known = [v for v in cite_vals if v is not None]
    ov_vals = [r.get('overlaps') for r in primary_rows if r.get('overlaps') is not None]

    # Common verified settings across active matched runs (never guessed).
    ctxs = sorted({r['settings'].get('ctx_verified') or r['settings'].get('ctx') for r in primary_rows
                   if r['settings'].get('ctx_verified') or r['settings'].get('ctx')})
    caps = sorted({r['settings'].get('max_tokens') for r in primary_rows if r['settings'].get('max_tokens')})
    tos = sorted({r['settings'].get('timeout_s') for r in primary_rows if r['settings'].get('timeout_s')})
    state = ('unavailable' if not logs.is_dir() and not grades
             else 'live' if live_count > 0
             else 'stale' if stale_count > 0
             else 'idle')

    summary = dict(
        state=state,
        active_runs=len(primary_rows),
        live_runs=live_count,
        stale_runs=stale_count,
        active_retries=active_retry_count,
        reviewed_runs=reviewed_count,
        human_reviewed_runs=human_count,
        provisional_runs=provisional_count,
        ungraded_runs=ungraded_count,
        superseded_runs=superseded_count,
        total_completed=sum(r['completed'] for r in primary_rows),
        total_overlaps=sum(ov_vals) if ov_vals else None,
        total_critical=sum(crit_known) if crit_known else None,
        critical_known_runs=len(crit_known),
        critical_unknown_runs=len(crit_vals) - len(crit_known),
        total_safety_flags=sum(safe_known) if safe_known else None,
        safety_known_runs=len(safe_known),
        safety_unknown_runs=len(safe_vals) - len(safe_known),
        total_citation_flags=sum(cite_known) if cite_known else None,
        citation_known_runs=len(cite_known),
        citation_unknown_runs=len(cite_vals) - len(cite_known),
        contexts_seen=ctxs,
        max_tokens_seen=caps,
        timeouts_seen=tos,
        schedule_retired=True,
    )
    suites_catalog = [{'suite': key, 'title': title, 'total': total, 'kind': kind}
                      for _, key, title, total, kind in SUITES]
    return dict(
        available=logs.is_dir(),
        checked=now,
        summary=summary,
        models={k: MODELS[k] for k in MODEL_ORDER},
        suites_catalog=suites_catalog,
        runs=rows,
        comparisons=_build_comparisons(rows),
        timeline=_build_timeline(rows),
    )


def snapshot():
    global _cache, _at
    with _lock:
        now = time.time()
        if _cache is None or now - _at >= 15:
            _cache = collect(now=now)
            _at = now
        return _cache
