#!/usr/bin/env python3
"""Run both reasoning forms on a catalog-pinned model in hosted disposable scratch."""
import argparse
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import auto_setup, catalog, model_verify, proctor_service
from argoslive.proctor.signing import Ed25519Signer, verify_envelope


SECTION_SIZES = {'patterns': 7, 'series': 7, 'relations': 6}
GENERATION_BUDGET = 512
FORM_TIERS = {
    'reasoning-practice-v1': 'practice',
    'reasoning-heldout-v1': 'held_out',
}


def safe_failure(path):
    """Export fixed-schema worker facts only; never copy stdout, stderr or prompts."""
    path = Path(path)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'schema_valid': False}
    failure = value.get('failure') if isinstance(value, dict) else None
    if (not isinstance(value, dict) or value.get('schema') != 'argos-controller-failure/1' or
            not isinstance(failure, dict)):
        return {'schema_valid': False}
    result = {'schema_valid': True}
    for key in ('code', 'exception_class'):
        item = failure.get(key)
        if isinstance(item, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', item):
            result[key] = item
    for key in ('returncode', 'stdout_bytes', 'stderr_bytes', 'live_group_members'):
        item = failure.get(key)
        if type(item) is int and -255 <= item <= 2 * 1024**2:
            result[key] = item
    response = failure.get('worker_response')
    if isinstance(response, dict):
        safe = {}
        for key in ('json_valid', 'size_limited', 'object', 'result_object', 'error_present',
                    'session_bound'):
            if type(response.get(key)) is bool:
                safe[key] = response[key]
        for key in ('status', 'error_code', 'error_name', 'error_type', 'error_kind'):
            item = response.get(key)
            if isinstance(item, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', item):
                safe[key] = item
        if response.get('hook_block_code') in {
                'host-slot-busy', 'session-binding-rejected', 'controller-request-rejected',
                'invalid-admission-response', 'controller-transport', 'other-hook-block'}:
            safe['hook_block_code'] = response['hook_block_code']
        if type(response.get('payload_count')) is int and 0 <= response['payload_count'] <= 10000:
            safe['payload_count'] = response['payload_count']
        result['worker_response'] = safe
    return result


def safe_progress(event, elapsed):
    """Keep only bounded turn counters and fixed state names from service telemetry."""
    if not isinstance(event, dict):
        return None
    result = {'elapsed_seconds': round(elapsed, 1)}
    for key, allowed in (
            ('phase', {'practice'}),
            ('stage', {'turn-start', 'turn-finished'}),
            ('state', {'starting', 'READY', 'ACTIVE', 'BREAK', 'COMPLETED', 'ABANDONED',
                       'TIMED_OUT', 'INVALIDATED', 'unavailable'})):
        if event.get(key) in allowed:
            result[key] = event[key]
    for key in ('turn', 'total'):
        if type(event.get(key)) is int and 0 <= event[key] <= 48:
            result[key] = event[key]
    return result if len(result) > 1 else None


def validate_public_result(result):
    """Require section raw counts only, with no aggregate or diagnostic detail."""
    if (not isinstance(result, dict) or
            set(result) != {'status', 'modelled_on', 'disclaimer', 'practice', 'held_out'} or
            result['status'] != 'completed' or
            not isinstance(result['modelled_on'], str) or
            not isinstance(result['disclaimer'], str) or
            'not an IQ test' not in result['disclaimer'] or
            'human norms' not in result['disclaimer']):
        raise ValueError('Reasoning assessment result or disclaimer is invalid')
    for label in ('practice', 'held_out'):
        form = result[label]
        if not isinstance(form, dict) or set(form) != {'status', 'sections'} or form['status'] != 'completed':
            raise ValueError('Reasoning form did not complete with the section-only public projection')
        sections = form['sections']
        if not isinstance(sections, dict) or set(sections) != set(SECTION_SIZES):
            raise ValueError('Reasoning result does not contain the three required sections')
        for section, expected_total in SECTION_SIZES.items():
            counts = sections[section]
            if (not isinstance(counts, dict) or set(counts) != {'correct', 'total'} or
                    type(counts['correct']) is not int or type(counts['total']) is not int or
                    counts['total'] != expected_total or not 0 <= counts['correct'] <= expected_total):
                raise ValueError('Reasoning section raw count is invalid')


def verify_transcripts(home, expected_identity):
    """Verify both signed completed transcripts without exporting item answers."""
    root = home / '.local/state/argos-live/proctor'
    signer = Ed25519Signer(root / 'transcript-ed25519.pem')
    with sqlite3.connect(root / 'state.sqlite3') as db:
        rows = db.execute('''SELECT s.session_id, s.form_id, s.tier, s.state,
                                    p.payload_json, t.envelope_json
                             FROM sessions s
                             JOIN transcript_payloads p USING(session_id)
                             JOIN transcripts t USING(session_id)
                             WHERE s.form_id IN (?, ?)
                             ORDER BY s.form_id''', tuple(FORM_TIERS)).fetchall()
    if len(rows) != 2:
        raise ValueError('Expected exactly two signed reasoning form transcripts')
    receipts = []
    seen = set()
    for session_id, form_id, tier, state, payload_json, envelope_json in rows:
        expected_tier = FORM_TIERS.get(form_id)
        payload = json.loads(payload_json)
        envelope = json.loads(envelope_json)
        if (form_id in seen or expected_tier is None or tier != expected_tier or
                state != 'COMPLETED' or payload.get('session_id') != session_id or
                payload.get('form_id') != form_id or payload.get('outcome') != 'COMPLETED' or
                payload.get('exposure_tier') != tier or payload.get('total_items') != 20 or
                payload.get('unanswered') != 0 or
                payload.get('subject', {}).get('model_identity') != expected_identity or
                payload.get('scaled_score') is not None or
                not verify_envelope(envelope, signer.public_key_der)):
            raise ValueError('A reasoning transcript failed completion, identity, or signature validation')
        domains = payload.get('domains')
        if not isinstance(domains, dict) or set(domains) != set(SECTION_SIZES):
            raise ValueError('Signed reasoning transcript does not contain the expected sections')
        sections = {}
        for section, expected_total in SECTION_SIZES.items():
            counts = domains[section]
            if (not isinstance(counts, dict) or type(counts.get('correct')) is not int or
                    type(counts.get('total')) is not int or counts['total'] != expected_total or
                    not 0 <= counts['correct'] <= expected_total):
                raise ValueError('Signed reasoning section count is invalid')
            sections[section] = {'correct': counts['correct'], 'total': counts['total']}
        seen.add(form_id)
        receipts.append({'form_id': form_id, 'exposure_tier': tier,
                         'signature_verified': True, 'model_identity_bound': True,
                         'sections': sections})
    if seen != set(FORM_TIERS):
        raise ValueError('Practice and held-out transcripts are not both present')
    return receipts


def run(cli, ollama, model_store, model_tag, report):
    scratch = Path(os.environ.get('RUNNER_TEMP', '/missing')).resolve()
    model_store = model_store.resolve(strict=True)
    if (sys.platform != 'linux' or os.environ.get('GITHUB_ACTIONS') != 'true' or
            os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or
            scratch not in model_store.parents or os.geteuid() == 0):
        raise ValueError('Reasoning smoke requires unprivileged disposable hosted scratch')
    entry = next((row for row in catalog.load()['models'] if row['tag'] == model_tag), None)
    if entry is None or 'tools' not in entry['capabilities']:
        raise ValueError('Reasoning smoke requires an exact catalog-pinned tool-capable model')
    identity = model_verify.verify(model_store, entry, sync=False, include_identity=True)
    report = Path(report)
    report.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    progress = []
    try:
        with tempfile.TemporaryDirectory(prefix='argos-reasoning-real-', dir=scratch) as temporary:
            home = Path(temporary)
            try:
                workspace = home / '.openclaw/workspace'
                workspace.mkdir(mode=0o700, parents=True)
                for target, source_name in auto_setup.WORKSPACE_FILES:
                    destination = workspace / target
                    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    destination.write_bytes(auto_setup.workspace_file(source_name))
                config = auto_setup.conversation_config(model_tag, workspace,
                    plugin_root=ROOT / 'openclaw-plugin/argos-improve')
                model_config = config['models']['providers']['ollama']['models'][0]
                # The hosted CPU fixture needs a bounded completion budget for a 40-item
                # battery; this applies only to disposable acceptance, not deployed profiles.
                model_config['maxTokens'] = GENERATION_BUDGET
                model_config['params'] = {'temperature': 0, 'num_predict': GENERATION_BUDGET}
                config_path = home / '.openclaw/openclaw.json'
                config_path.write_text(json.dumps(config), encoding='utf-8')
                config_path.chmod(0o600)
                state = home / '.config/argos-live/state.json'
                state.parent.mkdir(mode=0o700, parents=True)
                state.write_text(json.dumps({'model': model_tag}), encoding='utf-8')

                def source(_home, *, include_model_identity=False):
                    return ((model_store, model_tag, identity) if include_model_identity
                            else (model_store, model_tag))

                def on_progress(event):
                    safe = safe_progress(event, time.monotonic() - started)
                    if safe is not None and len(progress) < 128:
                        progress.append(safe)

                with patch.object(proctor_service.startup, 'source', side_effect=source), \
                        patch.object(auto_setup, 'PLUGIN_ROOT', str(ROOT / 'openclaw-plugin/argos-improve')), \
                        patch.dict(os.environ, {'PATH': str(ollama.resolve().parent) + os.pathsep + os.environ['PATH']}):
                    result = proctor_service.run_reasoning_assessment(
                        home, executable=str(cli.resolve()), on_progress=on_progress)
                validate_public_result(result)
                forms = verify_transcripts(home, identity)
            except BaseException as error:
                state_root = home / '.local/state/argos-live/workload'
                turn_path = state_root / 'controller-turn.json'
                try:
                    turn = json.loads(turn_path.read_text(encoding='utf-8')) if turn_path.is_file() else {}
                except (OSError, ValueError):
                    turn = {}
                failure = {
                    'schema': 'argos-real-reasoning-battery/1', 'status': 'failed',
                    'failure_class': type(error).__name__, 'practice_only': True,
                    'elapsed_seconds': round(time.monotonic() - started, 1),
                    'controller_failure': safe_failure(state_root / 'controller-failure.json'),
                    'completed_worker_turns': len(turn.get('worker_turns', []))
                    if isinstance(turn.get('worker_turns'), list) else 0,
                    'progress': progress,
                }
                report.write_text(json.dumps(failure, indent=2) + '\n', encoding='utf-8')
                raise
            report.write_text(json.dumps({
                'schema': 'argos-real-reasoning-battery/1',
                'status': result['status'],
                'model_tag': model_tag,
                'calibration_status': 'uncalibrated',
                'generation_budget': GENERATION_BUDGET,
                'elapsed_seconds': round(time.monotonic() - started, 1),
                'progress': progress,
                'public_result': result,
                'verified_forms': forms,
            }, indent=2) + '\n', encoding='utf-8')
    except BaseException:
        if not report.is_file():
            report.write_text(json.dumps({
                'schema': 'argos-real-reasoning-battery/1', 'status': 'failed',
                'failure_class': 'setup-failed', 'practice_only': True,
            }, indent=2) + '\n', encoding='utf-8')
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('openclaw', 'ollama', 'model-store', 'report'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--model-tag', required=True)
    args = parser.parse_args()
    run(args.openclaw, args.ollama, args.model_store, args.model_tag, args.report)
