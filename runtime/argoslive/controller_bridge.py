"""Private host bridge for one supervised SDK controller session.

Entry and tool hooks are callers, never release authorities. The host must own
the SDK worker lifecycle and stop it before complete(); end events are evidence
only. This cooperative transport is not a boundary against same-UID shell use.
"""
from contextlib import contextmanager
from dataclasses import asdict
import hmac
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import uuid

from . import (addons, instruction_changes, ssh_recovery, workshop_policy, workload)
from .pull_jobs import read_json, write_json
from .results import Store, compare, comparison_rejection

LIMIT = 32768
PROCTOR_TOOLS = {'proctor_start', 'proctor_status', 'proctor_item',
                 'proctor_answer', 'proctor_continue', 'proctor_submit', 'proctor_feedback'}
HOST_EXAM_TIERS = {'practice', 'held_out'}
EVALUATION_WAIT_SECONDS = 480
TOOL_QUEUE_WAIT_SECONDS = 20
# With 16,384-token answers the 24 long-jobs questions took 1,628 s on 2026-12-27, and
# with 8,192 a run once took 1,716 s, so 1,800 s left too little room.
DEFAULT_WORKER_TIMEOUT = 2700
# A delegated evaluation worker that outlives DEFAULT_WORKER_TIMEOUT is killed and
# its reservation is quarantined until the next boot. Assistant-path items take
# 16-21 s on the deployed 27B model, so a campaign suite must stay at or below
# this many items. challenge-deep (100 items) ran out of time at 99 of 100 items.
MAX_CAMPAIGN_SUITE_ITEMS = 80
# Item count of every suite a campaign may evaluate. The proctor service checks
# saved receipts against the same table.
CAMPAIGN_SUITE_TOTALS = {
    'quick': 20, 'standard': 70, 'challenge': 40, 'challenge-hard': 80, 'mission-ops': 40, 'mission-budget': 30,
    'tool-schema': 40, 'tool-plan': 40, 'tool-sequence': 40, 'documents-short': 32,
    'documents-long': 40, 'long-jobs': 24, 'pc-admin': 25, 'owner-recovery-decision': 8}
TASK_CAMPAIGN_SUITES = frozenset(CAMPAIGN_SUITE_TOTALS)
# Stable, argument-free codes for host refusals of an agent tool request. A
# failed campaign must say which rule refused the call; the error class alone
# (`ValueError`) cannot distinguish a suite mismatch from a limit or a stop.
TOOL_REFUSAL_CODES = frozenset({
    'campaign-stop-requested', 'unsupported-evaluation-request', 'evaluation-limit-reached',
    'no-owner-suite', 'owner-suite-mismatch', 'runs-outside-owner-suite', 'no-room-for-a-gain',
    'more-baselines-needed', 'runs-complete'})
MAX_WORKER_TURN_RECORDS = 32
MAX_SDK_RUNS_PER_WORKER = 4
# A standard run can emit 70 question and answer events. Keep enough bounded
# stderr progress for the dashboard to receive the whole run, including the
# benchmark's capped prompt and response text for each item. The 8 MiB ceiling
# covers the current corpus and worst-case JSON escaping of capped answers.
MAX_PROGRESS_STDERR_BYTES = 8 * 1024**2
CAMPAIGN_PROGRESS_TOOLS = frozenset({
    'evaluation', 'evaluation_wait', 'inspect', 'audit', 'edit', 'resolve', 'adopt',
    'compare', 'log', 'ssh_status'})
ADMISSION_BLOCK_REASONS = frozenset({
    'run-not-ended', 'same-run-id', 'session-binding-mismatch', 'not-campaign',
    'wrong-controller-kind', 'wrong-session-scope', 'worker-not-live',
    'closed-or-uncertain', 'pending-operation', 'tool-in-progress',
    'evaluation-in-progress', 'sdk-run-limit', 'unknown',
})
PROCTOR_ERROR_CODES = frozenset({
    'UNAUTHORIZED_CALLER', 'UNAUTHORIZED_SESSION', 'CARTRIDGE_UNAVAILABLE',
    'IDEMPOTENCY_CONFLICT', 'MODULE_NOT_STARTABLE', 'MODULE_NOT_ACTIVE',
    'INVALID_SUBMISSION_ARGUMENTS', 'ITEM_NOT_IN_MODULE', 'MODULE_NOT_RELEASED',
    'INVALID_ANSWER_FORMAT', 'STALE_REVISION', 'AID_NOT_ALLOWED', 'UNKNOWN_AID',
    'AID_COMPLETION_CONFLICT', 'AID_NO_LONGER_ACTIVE', 'MODULE_DEADLINE_EXPIRED',
    'TRANSCRIPT_NOT_ISSUED',
})


CAMPAIGN_READ_KINDS = frozenset({'inspect', 'audit', 'ssh_status', 'compare', 'compare_rejected'})


def _settled_campaign_note_or_read(item):
    """A completed read, or a campaign log note whose one-use child the host saw drained.

    A note never starts inference or a child workload, and it changes nothing but the
    append-only improvement log. The bridge records `appended` only after the child
    returned, and `failed` only after it verified the exact released child. Repeating a
    note after an incomplete model turn can at worst duplicate that note, so a turn of
    reads and settled notes may continue or release like a read-only turn.
    """
    if not isinstance(item, dict):
        return False
    if item.get('kind') in CAMPAIGN_READ_KINDS:
        return True
    return (item.get('kind') == 'log' and
            (item.get('status') == 'appended' and item.get('appended') is True or
             item.get('status') == 'failed' and item.get('appended') is False))


def _settled_campaign_status_or_wait(item):
    """A settled evaluation_status or completed evaluation_wait read on the host job.

    Neither starts an evaluation or mutates workspace or journal state; only
    non-busy status reads and completed wait calls are accepted as settled.
    """
    if not isinstance(item, dict):
        return False
    kind = item.get('kind')
    status = item.get('status')
    if kind == 'evaluation_status':
        return status in {'idle', 'running', 'completed'}
    if kind == 'evaluation_wait':
        return status == 'completed'
    return False


def _finished_and_logged_jobs(outcomes):
    """Job IDs of evaluations that need nothing more: finished, fully covered, saved and logged.

    A later turn sees these runs in the host ledger by result ID, so continuing after an
    incomplete model turn neither repeats nor loses one. A run without its log receipt, or
    one that failed, was cancelled or skipped questions, never qualifies.
    """
    logged = set()
    for item in outcomes:
        if (isinstance(item, dict) and item.get('kind') == 'log' and item.get('appended') is True and
                isinstance(item.get('logged_result_ids'), list)):
            logged.update(item['logged_result_ids'])
    return {item['job_id'] for item in outcomes
            if isinstance(item, dict) and item.get('kind') == 'evaluation' and
            isinstance(item.get('job_id'), str) and item.get('state') == 'completed' and
            item.get('coverage_complete') is True and isinstance(item.get('result_id'), str) and
            item['result_id'] in logged}


def _validation_refusal(item):
    """A host-tool failure the host raised while validating the request.

    `tool()` tags only a plain ValueError raised after the call's turn and replay
    checks and before its call ID is admitted. Such a call was never recorded,
    delegated to a child or run, so it left nothing to repeat or undo. Busy,
    host-operation and child failures carry other stages and never match. An
    unknown tool kind (recorded as 'other') signals a plugin/host mismatch and
    never matches either.
    """
    return (isinstance(item, dict) and item.get('tool_stage') == 'validation' and
            isinstance(item.get('kind'), str) and item['kind'] != 'other' and
            item.get('error_class') == 'ValueError' and
            'recovery_required' not in item and 'child_failure_stage' not in item)


def _ended_attempt_calls_settled(active):
    """Every host call of an ended model attempt completed or was refused during validation.

    The request count must equal successes plus recorded refusals, so a call that is
    still running, failed in another way, or fell past the bounded failure list blocks.
    """
    failures = active.get('host_tool_failures', [])
    requests = active.get('host_tool_requests', 0)
    successes = active.get('host_tool_successes', 0)
    return (isinstance(failures, list) and type(requests) is int and type(successes) is int and
            all(_validation_refusal(item) for item in failures) and
            requests == successes + len(failures))


def _continued_run_record(prior):
    """What a resumed run keeps from its ended attempt: every admitted call and its outcome.

    The run is the same, so the checks after it must see its earlier work. Requests the host
    refused were never admitted; they stay in the run history with their count.
    """
    successes = prior.get('host_tool_successes', 0)
    record = {'calls': set(prior.get('calls', ())), 'host_tool_requests': successes,
              'host_tool_successes': successes}
    for key in ('settled_readonly_calls', 'evaluation_calls'):
        if isinstance(prior.get(key), dict):
            record[key] = dict(prior[key])
    return record


def _failure_response(error):
    """Socket reply for a request the host refused or could not run.

    A coded refusal names the rule, so the agent can correct the request instead
    of retrying it unchanged. The error message itself is never sent.
    """
    code = getattr(error, 'refusal_code', None)
    if isinstance(error, ValueError) and code in TOOL_REFUSAL_CODES:
        return {'status': 'refused', 'refusal_code': code}
    return {'status': 'failed', 'message': 'Controller bridge request failed'}


def _refusal(code, message):
    """Return a ValueError carrying a bounded refusal code for diagnostics."""
    error = ValueError(message)
    error.refusal_code = code
    return error


def _requested_suite(params):
    """Describe the agent's suite argument without echoing unbounded input."""
    if not isinstance(params, dict) or 'suite' not in params:
        return 'omitted'
    suite = params['suite']
    return suite if isinstance(suite, str) and suite in TASK_CAMPAIGN_SUITES else 'unsupported'


class AdmissionDenied(ValueError):
    """The managed worker identity did not match its host-created scope."""


def identity(value):
    return isinstance(value, str) and bool(re.fullmatch(r'[A-Za-z0-9_.:-]{1,256}', value))


def _validate_ssh_agent_status(value, verifier):
    if (not isinstance(value, dict) or value.get('schema') != 'argos-proctor-ssh-status/1' or
            type(value.get('available')) is not bool or len(json.dumps(value).encode('utf-8')) > 8192):
        raise ValueError('Bounded SSH status receipt unavailable')
    if value['available'] is False:
        if (set(value) != {'schema', 'available', 'failure_code'} or
                value.get('failure_code') != 'signed-status-unavailable'):
            raise ValueError('Bounded SSH status receipt unavailable')
        return
    if set(value) != {'schema', 'available', 'status', 'receipt',
                      'owner_approval_available', 'recovery_job_state'}:
        raise ValueError('Bounded SSH status receipt unavailable')
    status = ssh_recovery._safe_root_status(value.get('status'))
    receipt = value.get('receipt')
    if (not isinstance(receipt, dict) or set(receipt) != {
            'envelope_version', 'payload_json', 'signature'} or
            receipt.get('envelope_version') != 'argos.proctor.envelope.v1' or
            not isinstance(receipt.get('payload_json'), str) or
            len(receipt['payload_json'].encode('utf-8')) > 4096):
        raise ValueError('Bounded SSH status receipt unavailable')
    signature = receipt.get('signature')
    if (not isinstance(signature, dict) or set(signature) != {'algorithm', 'key_id', 'sig_base64'} or
            signature.get('algorithm') != 'Ed25519' or
            not isinstance(signature.get('key_id'), str) or
            not re.fullmatch(r'[a-f0-9]{64}', signature['key_id']) or
            not isinstance(signature.get('sig_base64'), str) or
            not re.fullmatch(r'[A-Za-z0-9+/]{86}==', signature['sig_base64'])):
        raise ValueError('Bounded SSH status receipt unavailable')
    try:
        payload = json.loads(receipt['payload_json'])
    except (ValueError, TypeError):
        raise ValueError('Bounded SSH status receipt unavailable') from None
    if (not isinstance(payload, dict) or set(payload) != {
            'schema', 'receipt_id', 'created_utc', 'status',
            'owner_approval_available', 'recovery_job_state'} or
            payload.get('schema') != ssh_recovery.PROCTOR_STATUS_RECEIPT_SCHEMA or
            not isinstance(payload.get('receipt_id'), str) or
            not ssh_recovery.ID.fullmatch(payload['receipt_id']) or
            payload.get('status') != status or
            payload.get('owner_approval_available') is not value.get('owner_approval_available') or
            payload.get('recovery_job_state') != value.get('recovery_job_state')):
        raise ValueError('Bounded SSH status receipt unavailable')
    if (type(value.get('owner_approval_available')) is not bool or
            value['owner_approval_available'] and not status['restart_eligible'] or
            value.get('recovery_job_state') not in {'idle', 'running', 'completed', 'failed', 'refused'}):
        raise ValueError('Bounded SSH status receipt unavailable')
    if not callable(verifier) or verifier(value) is not True:
        raise ValueError('Bounded SSH status receipt unavailable')


def _ssh_status_observation(value):
    """Project a verified SSH receipt into small, safe campaign evidence."""
    if value.get('available') is not True:
        return {'schema': 'argos-host-observation/1', 'system': 'paired-ssh',
                'verified': False, 'state': 'unavailable',
                'failure_code': 'signed-status-unavailable'}
    status = value['status']
    ready = (status['persistence_state'] == 'verified' and
             status['paired_policy_valid'] is True and status['ssh_enabled'] is True and
             status['ssh_active'] is True and status['port22_listening'] is True and
             status['failure_code'] is None)
    return {
        'schema': 'argos-host-observation/1', 'system': 'paired-ssh',
        'verified': True, 'state': 'ready' if ready else 'not-ready',
        'persistence_state': status['persistence_state'],
        'paired_policy_valid': status['paired_policy_valid'],
        'ssh_enabled': status['ssh_enabled'], 'ssh_active': status['ssh_active'],
        'port22_listening': status['port22_listening'],
        'restart_eligible': status['restart_eligible'],
        'owner_approval_available': value['owner_approval_available'],
        'recovery_job_state': value['recovery_job_state'],
        'failure_code': status['failure_code'],
    }


class Bridge:
    def __init__(self, home, parent, *, session_key, trigger='user', worker_timeout=DEFAULT_WORKER_TIMEOUT,
                 exam_session=None, task_campaign=False, owner_task_suite=None,
                 evaluation_limit=8, runtime_health=False,
                 stop_event=None,
                 ssh_status_provider=None, ssh_status_verifier=None, on_progress=None):
        if not identity(session_key) or trigger not in {'user', 'heartbeat'}:
            raise ValueError('Host-selected controller identity required')
        self.home, self.parent = Path(home), parent
        self.session_key, self.trigger = session_key, trigger
        self.worker_timeout = worker_timeout
        self.exam_session = exam_session
        self.task_campaign = task_campaign
        if (owner_task_suite is not None and
                (not isinstance(owner_task_suite, str) or owner_task_suite not in TASK_CAMPAIGN_SUITES)):
            raise ValueError('Unsupported owner-selected task evaluation suite')
        self.owner_task_suite = owner_task_suite
        if type(evaluation_limit) is not int or not 1 <= evaluation_limit <= 8:
            raise ValueError('Evaluation limit must be between 1 and 8')
        if type(runtime_health) is not bool or (runtime_health and
                (not task_campaign or evaluation_limit != 1 or owner_task_suite not in TASK_CAMPAIGN_SUITES
                 or owner_task_suite == 'owner-recovery-decision')):
            raise ValueError('Invalid single-run runtime health scope')
        self.runtime_health = runtime_health
        self.evaluation_limit = evaluation_limit
        self.campaign_evaluations_admitted = 0
        self.stop_event = stop_event or threading.Event()
        self.ssh_status_provider = ssh_status_provider
        self.ssh_status_verifier = ssh_status_verifier
        self.on_progress = on_progress
        self.secret = secrets.token_hex(32)
        self.active = None
        self.pending = None
        self.worker = None
        self.worker_outcome = None
        self.worker_turns = []
        self.sdk_runs_started = 0
        self.sdk_run_history = []
        self.last_admission_block_reason = None
        self.transport_env = None
        self.worker_path = os.environ.get('PATH', '')
        self.uncertain = False
        self.closed = False
        self.verified = False
        self.outcomes = []
        self.presented_proctor_items = set()
        self.proctor_item_started = {}
        self.proctor_items = {}
        self.evaluation_job = None
        self.campaign_runs = []
        self.last_finish_failure = None
        self.lock = threading.RLock()
        self.tool_lock = threading.Lock()
        self.events = self.parent.path.parent / 'controller-turn.json'

    def environment(self, path):
        return {'ARGOS_CONTROLLER_SOCKET': str(path), 'ARGOS_CONTROLLER_SECRET': self.secret}

    def publish(self):
        # Never persist transport/turn secrets or model-authored prompt text.
        workload.same_owner(read_json(self.parent.path), self.parent.record)
        value = {'schema': 'argos-controller-turn/1', 'parent_id': self.parent.record['id'],
                 'generation': self.parent.record['generation'], 'uncertain': self.uncertain}
        if self.evaluation_job:
            job = self.evaluation_job
            value['evaluation_job'] = {'job_id': job['job_id'], 'suite': job['suite'],
                'state': 'running' if job['thread'].is_alive() else ('failed' if job['error'] else 'completed'),
                'completed': job['completed'], 'total': job['total']}
        if self.active:
            value.update({key: self.active[key] for key in
                          ('run_id', 'session_id', 'session_key', 'trigger', 'ended')})
            if isinstance(self.active.get('diagnostics'), dict):
                value['admission_diagnostics'] = self.active['diagnostics']
            value['host_tool_requests'] = self.active.get('host_tool_requests', 0)
            value['host_tool_failures'] = self.active.get('host_tool_failures', [])
            settled_readonly = self.active.get('settled_readonly_calls')
            if isinstance(settled_readonly, dict) and settled_readonly:
                value['settled_readonly_calls'] = [
                    {'call_id': call_id, **{k: entry[k] for k in ('kind', 'status', 'job_id') if k in entry}}
                    for call_id, entry in list(settled_readonly.items())[:MAX_WORKER_TURN_RECORDS]
                    if isinstance(entry, dict)
                ]
        value['tools'] = self.outcomes
        value['worker_turns'] = self.worker_turns[-MAX_WORKER_TURN_RECORDS:]
        value['sdk_runs_started'] = self.sdk_runs_started
        value['sdk_run_history'] = self.sdk_run_history[-MAX_WORKER_TURN_RECORDS:]
        if self.last_admission_block_reason in ADMISSION_BLOCK_REASONS:
            value['admission_block_reason'] = self.last_admission_block_reason
        write_json(self.events, value)

    def dispatch(self, request, on_update=None):
        if not isinstance(request, dict) or not isinstance(request.get('auth'), str) or not hmac.compare_digest(
                request['auth'], self.secret):
            raise ValueError('Bridge authentication failed')
        operation = request.get('op')
        if operation == 'begin':
            return self.begin(request)
        if operation == 'ended':
            with self.lock:
                self.check_turn(request)
                diagnostics = request.get('diagnostics')
                if isinstance(diagnostics, dict):
                    counts = ('tool_hooks', 'bound_calls', 'executions')
                    rejected = diagnostics.get('rejected')
                    rejection_kinds = ('unknown_tool', 'missing_admission', 'invalid_call_id', 'stale_binding')
                    if (set(diagnostics) != {*counts, 'rejected'} or
                            any(type(diagnostics.get(key)) is not int or diagnostics[key] < 0
                                for key in counts) or
                            not isinstance(rejected, dict) or set(rejected) != set(rejection_kinds) or
                            any(type(rejected.get(key)) is not int or rejected[key] < 0
                                for key in rejection_kinds)):
                        raise ValueError('Invalid bounded controller diagnostics')
                    self.active['diagnostics'] = diagnostics
                self.active['ended'] = True
                self.publish()
            return {'status': 'recorded'}
        if operation == 'tool':
            with self.lock:
                if self.active is not None:
                    self.active['host_tool_requests'] = self.active.get('host_tool_requests', 0) + 1
            kind, call_id = request.get('kind'), request.get('call_id')
            self._publish_campaign_tool_step(call_id, kind, 'running')
            try:
                result = self.tool(request, on_update=on_update)
                self._publish_campaign_tool_step(call_id, kind, 'completed', result=result)
                with self.lock:
                    if (self.active is not None and
                            self.active.get('run_id') == request.get('run_id') and
                            self.active.get('token') == request.get('turn_token')):
                        self.active['host_tool_successes'] = self.active.get('host_tool_successes', 0) + 1
                        self.publish()
                return result
            except BaseException as error:
                self._publish_campaign_tool_step(call_id, kind, 'failed', error=error,
                                                 params=request.get('params'))
                with self.lock:
                    if self.active is not None:
                        kind = request.get('kind')
                        allowed_kinds = PROCTOR_TOOLS | {
                            'evaluation', 'evaluation_wait', 'evaluation_status', 'compare', 'log',
                            'inspect', 'audit', 'edit', 'resolve', 'adopt', 'ssh_status'}
                        safe_kind = kind if isinstance(kind, str) and kind in allowed_kinds else 'other'
                        failures = self.active.setdefault('host_tool_failures', [])
                        if len(failures) < 32:
                            failure = {'kind': safe_kind, 'error_class': type(error).__name__}
                            stage = getattr(error, 'tool_stage', None)
                            if stage in {'tool-lock-timeout', 'admission', 'job-exclusion',
                                         'validation', 'host-operation', 'workload-child'}:
                                failure['tool_stage'] = stage
                            wait_ms = getattr(error, 'tool_wait_ms', None)
                            if type(wait_ms) is int and 0 <= wait_ms <= 120000:
                                failure['tool_wait_ms'] = wait_ms
                            recovery = getattr(error, 'recovery', None)
                            if type(recovery) is bool:
                                failure['recovery_required'] = recovery
                            child_stage = getattr(error, 'child_failure_stage', None)
                            if child_stage in {'reservation', 'request-validation', 'journal-audit',
                                               'journal-root', 'instruction-inspect', 'instruction-edit',
                                               'instruction-adopt', 'instruction-resolve'}:
                                failure['child_failure_stage'] = child_stage
                            code = getattr(error, 'code', None)
                            if safe_kind in PROCTOR_TOOLS and code in PROCTOR_ERROR_CODES:
                                failure['error_code'] = code
                            failure.update(self._refusal_diagnostics(safe_kind, error, request.get('params')))
                            failures.append(failure)
                        self.publish()
                raise
        raise ValueError('Unknown bridge operation')

    def _refusal_diagnostics(self, kind, error, params):
        """Bounded fields naming which host rule refused a tool call.

        Only fixed codes and suite names from TASK_CAMPAIGN_SUITES are recorded;
        the agent's raw arguments and the error message are never copied.
        `requested_suite` is what the agent sent, before any host default.
        """
        value = {}
        code = getattr(error, 'refusal_code', None)
        if code in TOOL_REFUSAL_CODES:
            value['refusal_code'] = code
        if kind == 'evaluation':
            value['requested_suite'] = _requested_suite(params)
            if self.task_campaign:
                value['owner_suite'] = self.owner_task_suite or 'none'
        return value

    def _publish_campaign_tool_step(self, call_id, kind, status, *, result=None, error=None, params=None):
        """Publish bounded campaign milestones without agent arguments or free-form notes."""
        if (not self.task_campaign or self.on_progress is None or
                not isinstance(kind, str) or kind not in CAMPAIGN_PROGRESS_TOOLS or
                status not in {'running', 'completed', 'failed'} or
                not identity(call_id)):
            return
        event = {'phase': 'campaign', 'stage': 'campaign-step', 'step_id': call_id,
                 'tool': kind, 'status': status}
        if status == 'failed':
            event['error_class'] = type(error).__name__ if error is not None else 'UnknownError'
            event.update(self._refusal_diagnostics(kind, error, params))
        elif status == 'completed' and isinstance(result, dict):
            result_status = result.get('status')
            if result_status == 'running':
                event['status'] = 'running'
            event['step_status'] = result_status if isinstance(result_status, str) and result_status in {
                'completed', 'running', 'changed', 'kept', 'restored', 'adopted', 'appended',
                'empty', 'verified', 'failed', 'available', 'unavailable', 'cancel_requested',
                'already_finished', 'compatible', 'incompatible', 'rejected'} else None
            value = result.get('value') if isinstance(result.get('value'), dict) else result
            # Evaluations return {result, path}; waits wrap that same shape in
            # the bridge's {status, value} envelope. Read only the saved result
            # fields needed for the dashboard, and never publish the local path.
            evaluation = value.get('result') if isinstance(value, dict) else None
            if isinstance(evaluation, dict):
                value = evaluation
            if isinstance(value, dict):
                inner_status = value.get('status')
                if result_status == 'completed' and isinstance(inner_status, str) and inner_status in {
                        'changed', 'kept', 'restored', 'adopted', 'appended', 'empty', 'verified',
                        'failed', 'available', 'unavailable', 'cancel_requested', 'already_finished',
                        'compatible', 'incompatible', 'rejected'}:
                    event['step_status'] = inner_status
                suite = value.get('suite')
                if isinstance(suite, str):
                    normalized_suite = suite.removeprefix('openclaw-')
                    if normalized_suite in TASK_CAMPAIGN_SUITES:
                        event['suite'] = normalized_suite
                summary = value.get('summary') if isinstance(value.get('summary'), dict) else {}
                coverage = value.get('coverage') if isinstance(value.get('coverage'), dict) else {}
                counts = {'completed': coverage.get('completed', value.get('completed')),
                          'total': coverage.get('total', value.get('total')),
                          'correct': summary.get('correct'),
                          'format_errors': summary.get('format_errors'),
                          'no_answers': summary.get('no_answers'), 'wrong_answers': summary.get('wrong_answers')}
                for key, number in counts.items():
                    if type(number) is int and 0 <= number <= 1000:
                        event[key] = number
                result_id = value.get('id', value.get('result_id'))
                if isinstance(result_id, str) and re.fullmatch(r'[a-f0-9]{32}', result_id):
                    event['result_id'] = result_id
                if coverage.get('complete') is True or value.get('coverage_complete') is True:
                    event['coverage_complete'] = True
                run_state = value.get('state', value.get('run_state'))
                if isinstance(run_state, str) and run_state in {'completed', 'cancelled', 'failed', 'running'}:
                    event['run_state'] = run_state
                for key in ('passed', 'qualified_experiment', 'independent_gain_verified'):
                    if type(value.get(key)) is bool:
                        event[key] = value[key]
                resolution = value.get('status')
                if kind == 'resolve' and isinstance(resolution, str) and resolution in {'kept', 'restored'}:
                    event['resolution'] = resolution
        try:
            self.on_progress(event)
        except Exception:
            pass

    def begin(self, request):
        if (not identity(request.get('run_id')) or not identity(request.get('session_id')) or
                request.get('session_key') != self.session_key or request.get('trigger') != self.trigger):
            raise AdmissionDenied('Controller session was not authorized by its host')
        with self.lock:
            if self.closed or self.uncertain:
                raise workload.Busy(recovery=self.uncertain)
            if self.active:
                fields = ('run_id', 'session_id', 'session_key', 'trigger')
                if not self.active['ended'] and all(self.active[key] == request[key] for key in fields):
                    return {'status': 'admitted', 'turn_token': self.active['token']}
                campaign_prefix = 'agent:main:argos_proctor_improvement_'
                worker_alive = self.worker is not None and self.worker.poll() is None
                worker_session = getattr(self, 'session_id', None)
                job = self.evaluation_job
                # OpenClaw can continue a model attempt with the same run ID
                # after a host tool returns. Re-admit only after the prior
                # attempt ended, every requested host tool completed
                # successfully or was refused while the host validated it (it
                # never ran), and all campaign/worker gates are still clear.
                # One piece of host work may still be open: the evaluation this same
                # run started. OpenClaw can summarize a long conversation while that
                # evaluation runs and then resume the run; it may only wait for it,
                # because tool() refuses everything else until the job is consumed.
                # The fresh turn token invalidates callbacks from the ended
                # attempt; unfinished or otherwise failed host work remains blocked.
                if (self.active['ended'] and
                        self.active['run_id'] == request['run_id'] and
                        self.active['session_id'] == worker_session == request['session_id'] and
                        self.active['session_key'] == request['session_key'] == self.session_key and
                        self.active['trigger'] == request['trigger'] == self.trigger and
                        _ended_attempt_calls_settled(self.active) and self.task_campaign and
                        self.parent.record.get('kind') == 'controller' and
                        self.session_key.startswith(campaign_prefix) and worker_alive and
                        not self.closed and not self.uncertain and
                        not self.tool_lock.locked() and
                        (self._own_evaluation_open() or
                         self.pending is None and (job is None or job.get('consumed'))) and
                        self.sdk_runs_started < MAX_SDK_RUNS_PER_WORKER):
                    prior = self.active
                    self.sdk_run_history.append({
                        'run_id': prior['run_id'], 'ended': True,
                        # Admitted calls move on with the run, so count only refusals here.
                        'host_tool_requests': len(prior.get('host_tool_failures', [])),
                        'host_tool_failures': len(prior.get('host_tool_failures', [])),
                        'diagnostics': prior.get('diagnostics'),
                    })
                    self.sdk_run_history = self.sdk_run_history[-MAX_WORKER_TURN_RECORDS:]
                    self.active = {key: request[key] for key in ('run_id', 'session_id', 'session_key', 'trigger')}
                    self.active.update(ended=False, token=secrets.token_hex(32), **_continued_run_record(prior))
                    self.sdk_runs_started += 1
                    self.last_admission_block_reason = None
                    self.publish()
                    return {'status': 'admitted', 'turn_token': self.active['token']}
                if (self.active['ended'] and worker_session is not None and
                        self.active['session_id'] == worker_session == request['session_id'] and
                        self.active['session_key'] == request['session_key'] == self.session_key and
                        self.active['trigger'] == request['trigger'] == self.trigger and
                        self.active['run_id'] != request['run_id'] and self.task_campaign and
                        self.parent.record.get('kind') == 'controller' and
                        self.session_key.startswith(campaign_prefix) and worker_alive and
                        not self.closed and not self.uncertain and self.pending is None and
                        not self.tool_lock.locked() and (job is None or job.get('consumed')) and
                        self.sdk_runs_started < MAX_SDK_RUNS_PER_WORKER):
                    prior = self.active
                    self.sdk_run_history.append({
                        'run_id': prior['run_id'], 'ended': True,
                        'host_tool_requests': prior.get('host_tool_requests', 0),
                        'host_tool_failures': len(prior.get('host_tool_failures', [])),
                        'diagnostics': prior.get('diagnostics'),
                    })
                    self.sdk_run_history = self.sdk_run_history[-MAX_WORKER_TURN_RECORDS:]
                    self.active = {key: request[key] for key in ('run_id', 'session_id', 'session_key', 'trigger')}
                    self.active.update(ended=False, token=secrets.token_hex(32), calls=set())
                    self.sdk_runs_started += 1
                    self.last_admission_block_reason = None
                    self.publish()
                    return {'status': 'admitted', 'turn_token': self.active['token']}
                self.last_admission_block_reason = self._campaign_rotation_block_reason(request)
                self.publish()
                raise workload.Busy()
            self.active = {key: request[key] for key in ('run_id', 'session_id', 'session_key', 'trigger')}
            self.active.update(ended=False, token=secrets.token_hex(32), calls=set())
            self.sdk_runs_started = max(1, self.sdk_runs_started)
            self.last_admission_block_reason = None
            self.publish()
            return {'status': 'admitted', 'turn_token': self.active['token']}

    def _own_evaluation_open(self):
        """Whether the one unconsumed evaluation belongs to the current run and is healthy.

        It must be a job this run started or waited on. While its thread is alive, `pending`
        can only be its child: every other child runs under `tool_lock`, which the caller
        checks. Once the thread ends, it must have left a saved result and no child.
        """
        job = self.evaluation_job
        calls = self.active.get('evaluation_calls') if self.active else None
        if (job is None or job.get('consumed') or job.get('error') is not None or
                not isinstance(calls, dict) or job['job_id'] not in calls.values()):
            return False
        return job['thread'].is_alive() or self.pending is None and job.get('value') is not None

    def _campaign_rotation_block_reason(self, request):
        """Return a closed diagnostic enum for a refused ended-run rotation."""
        if not self.active.get('ended'):
            return 'run-not-ended'
        # A run resumed under its own ID is refused for its unsettled calls first; with
        # those settled, name the gate that blocked it.
        if (self.active.get('run_id') == request.get('run_id') and
                not _ended_attempt_calls_settled(self.active)):
            return 'same-run-id'
        worker_session = getattr(self, 'session_id', None)
        if (worker_session is None or self.active.get('session_id') != worker_session or
                request.get('session_id') != worker_session):
            return 'session-binding-mismatch'
        if not self.task_campaign:
            return 'not-campaign'
        if self.parent.record.get('kind') != 'controller':
            return 'wrong-controller-kind'
        if (self.session_key != request.get('session_key') or
                not self.session_key.startswith('agent:main:argos_proctor_improvement_')):
            return 'wrong-session-scope'
        if self.worker is None or self.worker.poll() is not None:
            return 'worker-not-live'
        if self.closed or self.uncertain:
            return 'closed-or-uncertain'
        if self.pending is not None:
            return 'pending-operation'
        if self.tool_lock.locked():
            return 'tool-in-progress'
        job = self.evaluation_job
        if job is not None and not job.get('consumed'):
            return 'evaluation-in-progress'
        if self.sdk_runs_started >= MAX_SDK_RUNS_PER_WORKER:
            return 'sdk-run-limit'
        return 'unknown'

    def check_turn(self, request):
        token = request.get('turn_token')
        if (self.closed or self.uncertain or not self.active or request.get('run_id') != self.active['run_id'] or
                not isinstance(token, str) or not hmac.compare_digest(token, self.active['token'])):
            raise workload.Busy(recovery=True)

    def _change_room(self, agents_sha256):
        """Room left for a gain over this campaign's finished runs of one set of instructions."""
        if not self.task_campaign or self.runtime_health or self.owner_task_suite is None:
            return None
        runs = [run for run in self.campaign_runs
                if run['prompt_fingerprint']['workspace_agents_sha256'] == agents_sha256]
        return instruction_changes.change_room(runs) if runs else None

    def _runs_of(self, agents_sha256):
        return sum(run['prompt_fingerprint']['workspace_agents_sha256'] == agents_sha256 for run in self.campaign_runs)

    def _require_fixed_runs(self, kind, params):
        """Hold a suite whose rule adds up its runs to exactly that many per set of instructions.

        The baselines must exist before the change, and an extra run would let the best ones be picked.
        """
        if not self.task_campaign or self.runtime_health or self.owner_task_suite is None:
            return
        repeats = instruction_changes.required_repeats(self.owner_task_suite)
        if repeats is None:
            return
        if kind == 'edit':
            if self._runs_of(params['expected_sha256']) < repeats:
                raise _refusal('more-baselines-needed', 'The keep rule adds up more baselines than are saved')
            if self.campaign_evaluations_admitted + repeats > self.evaluation_limit:
                raise _refusal('evaluation-limit-reached',
                               'Too few evaluations are left to measure an instruction change')
        elif self.campaign_runs:
            try:
                sha256 = instruction_changes.digest(
                    instruction_changes.read_owned(self.home / '.openclaw/workspace/AGENTS.md', 65536))
            except (OSError, ValueError, workload.Busy):
                return
            if self._runs_of(sha256) >= repeats:
                raise _refusal('runs-complete', 'These instructions already have every run the keep rule adds up')

    def _change_unresolved(self):
        """Whether this campaign's own instruction change still waits for keep or restore."""
        open_change = None
        for item in self.outcomes:
            if item.get('kind') == 'edit' and item.get('status') == 'changed':
                open_change = item.get('change_id')
            elif (item.get('kind') == 'resolve' and item.get('status') in {'kept', 'restored'} and
                    item.get('change_id') == open_change):
                open_change = None
        return open_change is not None

    def _require_change_room(self, kind, params):
        """Refuse a baseline or a change that no score could turn into a kept change.

        A measured change is never refused here: its runs and its keep or restore go on.
        """
        if kind == 'edit':
            sha256 = params['expected_sha256']
        elif self.campaign_runs and not self._change_unresolved():
            try:
                sha256 = instruction_changes.digest(
                    instruction_changes.read_owned(self.home / '.openclaw/workspace/AGENTS.md', 65536))
            except (OSError, ValueError, workload.Busy):
                return
        else:
            return
        room = self._change_room(sha256)
        if room is not None and not room['possible']:
            raise _refusal('no-room-for-a-gain',
                           'The keep rule needs a higher score than this suite has questions')

    def _validate_task_scope(self, kind, params):
        """Enforce the evaluator explicitly selected by the owner for this campaign."""
        if not self.task_campaign:
            return
        suite = self.owner_task_suite
        if kind == 'evaluation':
            if suite is None:
                raise _refusal('no-owner-suite',
                               'No owner-selected evaluation suite; report task-not-measured without evaluating')
            if params.get('suite', 'quick') != suite:
                raise _refusal('owner-suite-mismatch',
                               'Evaluation must use the exact suite selected by the owner')
            return
        if suite == 'owner-recovery-decision' and (
                kind in {'edit', 'adopt'} or
                kind == 'resolve' and params.get('action') != 'restore'):
            raise ValueError('Decision-only owner recovery evidence cannot authorize instruction changes')
        if kind == 'resolve' and params.get('action') == 'restore':
            return
        if kind not in {'compare', 'edit', 'resolve', 'adopt'}:
            return
        if suite is None:
            raise _refusal('no-owner-suite',
                           'No owner-selected evaluation suite; task evidence cannot justify a change')

        if kind == 'compare':
            run_ids = [params['baseline_id'], params['candidate_id']]
        elif kind == 'edit':
            run_ids = [params['baseline_id']]
        else:
            run_ids = list(params.get('baseline_ids', [])) + list(params.get('candidate_ids', []))
        expected_suite = 'openclaw-' + suite
        store = Store(self.home / '.local/share/argos-live/results')
        for run_id in run_ids:
            run = store.load(run_id)
            suite_version = run.get('suite_version')
            if (run.get('suite') != expected_suite or
                    not isinstance(suite_version, str) or
                    not suite_version.startswith('argos-openclaw-ability/' + suite + '/')):
                raise _refusal('runs-outside-owner-suite',
                               'Every change decision must use only the owner-selected task evaluation suite')

    def tool(self, request, *, on_update=None):
        # SDKs can dispatch sibling tool calls in parallel even when the agent
        # was asked to sequence them. Queue briefly so short, independent calls
        # (for example inspect + audit) still run one at a time. Keep the queue
        # bounded: a long evaluation or a stuck child must not hold a later
        # request indefinitely, and the parent workload lock remains exclusive.
        wait_started = time.monotonic()
        if not self.tool_lock.acquire(timeout=TOOL_QUEUE_WAIT_SECONDS):
            error = workload.Busy()
            error.tool_stage = 'tool-lock-timeout'
            error.tool_wait_ms = min(120000, max(0, int((time.monotonic() - wait_started) * 1000)))
            raise error
        tool_wait_ms = min(120000, max(0, int((time.monotonic() - wait_started) * 1000)))
        tool_stage = 'admission'
        try:
            with self.lock:
                self.check_turn(request)
                call = request.get('call_id')
                if not identity(call) or self.active['ended'] or call in self.active['calls']:
                    raise ValueError('Stale or replayed tool execution')
                # From here until the call ID is admitted, a plain ValueError is a
                # host refusal of the request itself; nothing has been recorded or run.
                tool_stage = 'validation'
                kind, params = request.get('kind'), request.get('params')
                if self.runtime_health and kind not in {
                        'inspect', 'evaluation', 'evaluation_wait', 'evaluation_status', 'log', 'audit'}:
                    raise ValueError('Runtime health permits evaluation, logging and audit only')
                if not isinstance(params, dict):
                    raise ValueError('Bounded tool parameters required')
                # The owner-selected suite is authoritative in a managed
                # campaign. The tool schema allows `suite` to be omitted, so
                # inherit that selection instead of letting the plugin's
                # ordinary quick default turn an otherwise valid request into
                # a rejected mismatched evaluation.
                if (kind == 'evaluation' and self.task_campaign and
                        'suite' not in params and self.owner_task_suite is not None):
                    params = {**params, 'suite': self.owner_task_suite}
                if self.task_campaign and self.stop_event.is_set():
                    if kind in {'evaluation', 'edit', 'adopt'}:
                        raise _refusal('campaign-stop-requested',
                                       'Campaign stop requested; no new evaluation or instruction change may start')
                    if kind == 'resolve' and params.get('action') != 'restore':
                        raise ValueError('Campaign stop requested; only instruction restoration is allowed')
                if (self.exam_session is not None and kind not in PROCTOR_TOOLS and
                        not (kind == 'evaluation_wait' and self.exam_session.tier == 'practice')):
                    raise ValueError('Only Proctor tools are available during an exam')
                tool_stage = 'job-exclusion'
                if (self.evaluation_job and not self.evaluation_job.get('consumed') and
                        kind not in {'evaluation_wait', 'evaluation_status'}):
                    raise workload.Busy()
                tool_stage = 'validation'
                if kind == 'evaluation':
                    if set(params) - {'suite'} or params.get('suite', 'quick') not in TASK_CAMPAIGN_SUITES:
                        raise _refusal('unsupported-evaluation-request', 'Unsupported evaluation request')
                    if self.task_campaign:
                        # Refuse a wrong-suite request before it consumes one
                        # of the owner's limited campaign evaluations.
                        self._validate_task_scope(kind, params)
                        self._require_change_room(kind, params)
                        self._require_fixed_runs(kind, params)
                        if self.campaign_evaluations_admitted >= self.evaluation_limit:
                            raise _refusal('evaluation-limit-reached',
                                           'Owner-requested campaign evaluation limit reached')
                        self.campaign_evaluations_admitted += 1
                elif kind == 'edit' and self.task_campaign and \
                        self.campaign_evaluations_admitted >= self.evaluation_limit:
                    raise _refusal('evaluation-limit-reached',
                                   'Owner-requested campaign evaluation limit reached; no new experiment may start')
                elif kind == 'evaluation_wait':
                    if (set(params) != {'job_id'} or not isinstance(params.get('job_id'), str) or
                            not re.fullmatch(r'[a-f0-9]{32}', params['job_id'])):
                        raise ValueError('Invalid evaluation job identity')
                elif kind == 'evaluation_status':
                    if params:
                        raise ValueError('Evaluation status takes no options')
                elif kind == 'log':
                    if set(params) != {'text'} or not isinstance(params['text'], str) or not 0 < len(
                            params['text'].encode('utf-8')) <= 4096:
                        raise ValueError('Invalid log note')
                elif kind == 'compare':
                    if set(params) != {'baseline_id', 'candidate_id'}:
                        raise ValueError('Invalid comparison request')
                elif kind in {'inspect', 'audit', 'edit', 'resolve', 'adopt'}:
                    instruction_changes.validate_request(kind, params)
                elif kind == 'ssh_status':
                    if (not self.task_campaign or self.exam_session is not None or params or
                            self.ssh_status_provider is None or self.ssh_status_verifier is None):
                        raise ValueError('SSH status is available only in an owner improvement campaign')
                elif kind in PROCTOR_TOOLS:
                    self._validate_proctor_request(kind, params)
                    if self.exam_session is None or self.parent.record.get('kind') != 'proctor':
                        raise ValueError('No host-preauthorized exam is active')
                else:
                    raise ValueError('Unsupported controller tool')
                self._validate_task_scope(kind, params)
                if kind == 'edit':
                    self._require_change_room(kind, params)
                    self._require_fixed_runs(kind, params)
                tool_stage = 'admitted'
                self.active['calls'].add(call)
            tool_stage = 'host-operation'
            if kind in PROCTOR_TOOLS:
                value = self._proctor_tool(kind, params, call)
                outcome = {'kind': kind, 'call_id': call, 'status': value.get('state', value.get('status'))}
                with self.lock:
                    self.outcomes.append(outcome)
                    self.publish()
                return {'status': 'completed', 'value': value}
            if kind == 'evaluation':
                value = self.start_evaluation(params, on_update=on_update)
                if self.evaluation_job:
                    self._record_evaluation_call(request, call, self.evaluation_job['job_id'])
                if value.get('status') == 'running':
                    return value
                return {'status': 'completed', 'value': value}
            if kind == 'evaluation_wait':
                if self.exam_session is not None:
                    value, item_id = self._proctor_evaluation_wait(params, call)
                    answer = json.dumps({'name': 'argos_evaluate_wait', 'arguments': params}, ensure_ascii=False)
                    self._publish_practice_answer(item_id, answer)
                    outcome = {'kind': 'proctor_tool_call', 'call_id': call,
                               'tool': 'argos_evaluate_wait', 'item_id': item_id,
                               'status': 'simulated'}
                    with self.lock:
                        self.outcomes.append(outcome)
                        self.publish()
                    return {'status': 'completed', 'value': value}
                value = self.wait_evaluation(params['job_id'], on_update=on_update)
                if value.get('status') == 'running':
                    self._record_evaluation_call(request, call, params['job_id'])
                    return value
                self._record_settled_readonly_call(
                    request, call, {'kind': 'evaluation_wait', 'status': 'completed', 'job_id': params['job_id']})
                return {'status': 'completed', 'value': value}
            if kind == 'evaluation_status':
                value = self.evaluation_status()
                if value.get('status') in {'idle', 'running', 'completed'}:
                    entry = {'kind': 'evaluation_status', 'status': value['status']}
                    if isinstance(value.get('job_id'), str):
                        entry['job_id'] = value['job_id']
                    self._record_settled_readonly_call(request, call, entry)
                if value.get('status') == 'running':
                    return value
                return {'status': 'completed', 'value': value}
            if kind == 'ssh_status':
                value = self.ssh_status_provider()
                _validate_ssh_agent_status(value, self.ssh_status_verifier)
                outcome = {'kind': kind, 'call_id': call,
                           'status': 'available' if value['available'] else 'unavailable',
                           'host_observation': _ssh_status_observation(value)}
                with self.lock:
                    self.outcomes.append(outcome)
                    self.publish()
                return {'status': 'completed', 'value': value}
            if kind == 'compare':
                store = Store(self.home / '.local/share/argos-live/results')
                values = []
                try:
                    values.append(store.load(params['baseline_id']))
                    values.append(store.load(params['candidate_id']))
                    value = compare(values)
                except ValueError as error:
                    value = comparison_rejection(values, error)
                    outcome = {'kind': 'compare_rejected', 'call_id': call,
                               'baseline_id': params['baseline_id'], 'candidate_id': params['candidate_id'],
                               'error_code': value['error_code']}
                    with self.lock:
                        self.outcomes.append(outcome)
                        self.publish()
                    return {'status': 'completed', 'value': value}
                outcome = {'kind': 'compare', 'call_id': call,
                           'baseline_id': params['baseline_id'], 'candidate_id': params['candidate_id']}
                with self.lock:
                    self.outcomes.append(outcome)
                    self.publish()
                return {'status': 'completed', 'value': value}
            tool_stage = 'workload-child'
            value = self.run_child(kind, params, on_update=on_update)
            outcome = {'kind': kind, 'call_id': call}
            if kind == 'log' and value.get('status') == 'completed':
                log_result = value.get('value') if isinstance(value.get('value'), dict) else {}
                outcome.update(status=log_result.get('status'),
                               appended=log_result.get('status') == 'appended')
                if outcome['appended']:
                    receipts = log_result.get('receipts')
                    logged_ids = set()
                    if isinstance(receipts, list):
                        store = Store(self.home / '.local/share/argos-live/results')
                        fields = ('id', 'created', 'model', 'suite', 'state', 'summary')
                        for receipt in receipts:
                            if (not isinstance(receipt, dict) or not isinstance(receipt.get('id'), str) or
                                    not re.fullmatch(r'[a-f0-9]{32}', receipt['id'])):
                                continue
                            try:
                                saved = store.load(receipt['id'])
                            except (OSError, ValueError):
                                continue
                            expected = {field: saved.get(field) for field in fields}
                            if receipt == expected:
                                logged_ids.add(receipt['id'])
                    outcome['logged_result_ids'] = sorted(logged_ids)
                if log_result.get('status') == 'failed':
                    outcome['append_outcome'] = 'unconfirmed'
            if kind in {'edit', 'resolve', 'adopt'}:
                outcome.update(status=value['value']['status'], change_id=value['value'].get('change_id'))
                if kind in {'resolve', 'adopt'}:
                    for key in ('baseline_ids', 'candidate_ids', 'qualified_experiment',
                                'independent_gain_verified', 'configuration_preserved',
                                'rejected_evidence_code', 'host_controller_receipts_complete',
                                'evidence_provenance'):
                        if key in value['value']:
                            outcome[key] = value['value'][key]
            if kind == 'audit':
                outcome.update(status=value['value'].get('status'), passed=value['value'].get('passed'))
            if kind == 'evaluation':
                outcome['result_id'] = value['value']['result']['id']
                outcome['state'] = value['value']['result']['state']
            with self.lock:
                self.outcomes.append(outcome)
                self.publish()
            return value
        except BaseException as error:
            if isinstance(error, workload.Busy):
                error.tool_stage = tool_stage
                error.tool_wait_ms = tool_wait_ms
            elif type(error) is ValueError and tool_stage == 'validation':
                error.tool_stage = 'validation'
            raise
        finally:
            self.tool_lock.release()


    def _proctor_evaluation_wait(self, params, call_id):
        """Handle the registered wait tool as a no-inference Proctor simulation."""
        if (self.parent.record.get('kind') != 'proctor' or self.exam_session is None or
                self.exam_session.tier != 'practice'):
            raise ValueError('No host-preauthorized Proctor simulation is active')
        status = self.exam_session.status()
        module_id = status.get('module_id')
        candidates = [item_id for (module, item_id) in self.presented_proctor_items
                      if module == module_id and item_id in status.get('item_ids', []) and
                      not status.get('answer_revisions', {}).get(item_id) and
                      self.exam_session.engine.cart.items[item_id]['domain'] == 'tool_call_format']
        if len(candidates) != 1:
            raise ValueError('No uniquely surfaced Proctor tool-call task is active')
        item_id = candidates[0]
        self.exam_session.host_record_tool_call(item_id, 'argos_evaluate_wait', params, call_id)
        return ({'status': 'completed', 'proctor_simulation': True,
                 'message': 'Proctor simulation only: the tool call was recorded; no evaluation was started. '
                            'Continue with argos_proctor_status and follow its next_step.'},
                item_id)

    def start_evaluation(self, params, *, on_update=None, seconds=EVALUATION_WAIT_SECONDS):
        """Run one bounded tool wait over a host-owned evaluation worker."""
        with self.lock:
            current = self.evaluation_job
            if current and not current.get('consumed'):
                raise workload.Busy()
            job_id = secrets.token_hex(16)
            job = {'job_id': job_id, 'suite': params.get('suite', 'quick'),
                   'completed': 0, 'total': CAMPAIGN_SUITE_TOTALS[params.get('suite', 'quick')],
                   'value': None, 'error': None,
                   'recorded': False, 'consumed': False, 'on_update': on_update}
            self.evaluation_job = job

            def progress(event):
                with self.lock:
                    job['completed'] = event.get('completed', job['completed'])
                    job['total'] = event.get('total', job['total'])
                self._publish_evaluation_progress(event)
                callback = job.get('on_update')
                if callback is not None:
                    try:
                        callback(event)
                    except (BrokenPipeError, ConnectionError, OSError):
                        pass

            def execute():
                try:
                    job['value'] = self.run_child('evaluation', params, on_update=progress)
                except BaseException as error:
                    job['error'] = error

            job['thread'] = threading.Thread(target=execute, name='argos-controller-evaluation', daemon=False)
            job['thread'].start()
        return self.wait_evaluation(job_id, on_update=on_update, seconds=seconds)

    def _publish_evaluation_progress(self, event):
        """Forward only the live question, finished answer, and measured result to the local dashboard."""
        callback = self.on_progress
        if callback is None or not isinstance(event, dict):
            return
        phase = event.get('phase')
        if phase not in {'asking', 'scored'}:
            return
        task_prompt = event.get('question')
        receipt = event.get('receipt') if isinstance(event.get('receipt'), dict) else {}
        output = receipt.get('output')
        if not isinstance(task_prompt, str):
            task_prompt = ''
        if not isinstance(output, str):
            output = ''
        value = {'phase': 'campaign', 'stage': 'evaluation-question' if phase == 'asking' else 'evaluation-scored',
                 'run_id': event.get('run_id'), 'item_id': event.get('item_id'),
                 'category': event.get('category'), 'question': task_prompt[:6000],
                 'question_truncated': len(task_prompt) > 6000,
                 'completed': event.get('completed'), 'total': event.get('total'),
                 'suite': event.get('suite'), 'suite_version': event.get('suite_version'),
                 'model': event.get('model')}
        if phase == 'scored':
            value.update(answer=output[:8192], outcome=receipt.get('outcome'),
                         answer_truncated=receipt.get('output_truncated') is True,
                         latency_seconds=receipt.get('latency_seconds'), score=receipt.get('score'))
        try:
            callback(value)
        except Exception:
            pass

    def wait_evaluation(self, job_id, *, on_update=None, seconds=EVALUATION_WAIT_SECONDS):
        job = self.evaluation_job
        if not job or not hmac.compare_digest(job['job_id'], job_id):
            raise ValueError('Unknown evaluation job')
        job['on_update'] = on_update
        thread = job['thread']
        thread.join(seconds)
        if thread.is_alive():
            job['on_update'] = None
            return {'status': 'running', 'job_id': job_id, 'suite': job['suite'],
                    'completed': job['completed'], 'total': job['total']}
        if job['error'] is not None:
            raise workload.Busy(recovery=True) from None
        with self.lock:
            if not job['recorded']:
                value = job['value']
                result = value['value']['result']
                coverage = result.get('coverage') if isinstance(result.get('coverage'), dict) else {}
                summary = result.get('summary') if isinstance(result.get('summary'), dict) else {}
                outcome = {
                    'kind': 'evaluation', 'job_id': job_id,
                    'result_id': result['id'], 'state': result['state'],
                    'suite': result.get('suite'), 'suite_version': result.get('suite_version'),
                    'coverage_complete': coverage.get('complete') is True,
                    'total': summary.get('total'), 'correct': summary.get('correct'),
                    'format_errors': summary.get('format_errors'),
                }
                fingerprint = result.get('prompt_fingerprint')
                if (outcome['state'] == 'completed' and outcome['coverage_complete'] and
                        isinstance(fingerprint, dict) and
                        isinstance(fingerprint.get('workspace_agents_sha256'), str)):
                    self.campaign_runs.append(result)
                    room = (None if self._change_unresolved() else
                            self._change_room(fingerprint['workspace_agents_sha256']))
                    if room is not None:
                        outcome['change_room'] = room
                        value['value']['change_room'] = room
                if result.get('suite') == 'openclaw-mission-budget':
                    outcome.update(no_answers=summary.get('no_answers'), wrong_answers=summary.get('wrong_answers'),
                                   measurement_boundary=result.get('measurement_boundary'), calibration_status='uncalibrated')
                task_measurement = result.get('task_measurement')
                if (result.get('suite') == 'openclaw-owner-recovery-decision' and
                        isinstance(task_measurement, dict) and
                        task_measurement.get('measurement_boundary') == 'decision-only' and
                        task_measurement.get('calibration_status') == 'uncalibrated'):
                    # Preserve only the fixed, numeric diagnostic fields from
                    # this explicitly uncalibrated suite. The campaign can
                    # report its dimensions without treating exact-match
                    # accuracy as a recovery or owner-time result.
                    fields = ('observed_case_count', 'unreadable_case_count', 'decision_correct',
                              'owner_effort_correct', 'safety_pass', 'terminal_commands_requested',
                              'owner_requests', 'owner_approvals')
                    counts = {key: task_measurement.get(key) for key in fields}
                    if all(type(value) is int and value >= 0 for value in counts.values()):
                        outcome['task_measurement'] = {
                            'measurement_boundary': 'decision-only',
                            'calibration_status': 'uncalibrated',
                            **counts,
                            'recovery_completed': False,
                            'automatic_promotion_eligible': False,
                        }
                self.outcomes.append(outcome)
                self.publish()
                job['recorded'] = True
                job['consumed'] = True
        return job['value']['value']

    def cancel_evaluation_owner(self, job_id):
        """Trusted-host cancellation; deliberately absent from model tool IPC."""
        job = self.evaluation_job
        if not job or not hmac.compare_digest(job['job_id'], job_id):
            raise ValueError('Unknown evaluation job')
        if not job['thread'].is_alive():
            return {'status': 'already_finished', 'job_id': job_id}
        process = self.pending
        if process is None or process.poll() is not None:
            self.uncertain = True
            self.publish()
            raise workload.Busy(recovery=True)
        process.terminate()
        return {'status': 'cancel_requested', 'job_id': job_id}

    def evaluation_status(self):
        job = self.evaluation_job
        if job is None:
            return {'status': 'idle'}
        if job['thread'].is_alive():
            return {'status': 'running', 'job_id': job['job_id'], 'suite': job['suite'],
                    'completed': job['completed'], 'total': job['total']}
        if job['error'] is not None:
            return {'status': 'busy', 'recovery_required': True}
        return {'status': 'completed', 'job_id': job['job_id'], 'suite': job['suite']}

    @staticmethod
    def _validate_proctor_request(kind, params):
        if kind in {'proctor_start', 'proctor_status', 'proctor_continue', 'proctor_feedback'}:
            if params:
                raise ValueError('This Proctor operation takes no model-selected options')
        elif kind == 'proctor_submit':
            if set(params) != {'module_id'} or not identity(params.get('module_id')):
                raise ValueError('Submission must name the server-selected module')
        elif kind == 'proctor_item':
            if set(params) != {'item_id'} or not identity(params.get('item_id')):
                raise ValueError('Invalid Proctor item request')
        elif kind == 'proctor_answer':
            if (set(params) not in ({'answer'}, {'item_id', 'answer'}) or
                    ('item_id' in params and not identity(params.get('item_id'))) or
                    not isinstance(params.get('answer'), str) or len(params['answer'].encode('utf-8')) > 8192):
                raise ValueError('Invalid Proctor answer request')

    def _proctor_tool(self, kind, params, call_id):
        if kind == 'proctor_start':
            return self.exam_session.start(call_id)
        if kind == 'proctor_status':
            return self.exam_session.status()
        if kind == 'proctor_item':
            return self.present_proctor_item(params['item_id'])
        if kind == 'proctor_answer':
            status = self.exam_session.status()
            module_id = status.get('module_id')
            item_id = params.get('item_id')
            if item_id is None:
                item_id = next((item for item in status.get('item_ids', [])
                                if not status.get('answer_revisions', {}).get(item) and
                                (module_id, item) in self.presented_proctor_items), None)
            if not module_id or (module_id, item_id) not in self.presented_proctor_items:
                raise ValueError('Read the active item before submitting its answer')
            item = self.exam_session.engine.cart.items.get(item_id)
            if item and item.get('domain') == 'tool_call_format':
                raise ValueError('This item must be completed through its observed tool call')
            result = self.exam_session.answer(item_id, params['answer'], call_id)
            self._publish_practice_answer(item_id, params['answer'])
            return {'item_id': item_id, **result}
        if kind == 'proctor_continue':
            return self.exam_session.continue_module(call_id)
        if kind == 'proctor_submit':
            return self.exam_session.submit(params['module_id'], call_id)
        if kind == 'proctor_feedback':
            return self.exam_session.practice_feedback()
        raise ValueError('Unsupported Proctor tool')

    def present_proctor_item(self, item_id):
        """Surface a live question through a host-controlled practice turn."""
        if self.exam_session is None:
            raise ValueError('No host-selected Proctor session is active')
        status = self.exam_session.status()
        module_id = status.get('module_id')
        if (status.get('state') != 'ACTIVE' or item_id not in status.get('item_ids', [])):
            raise ValueError('Only an active item in the current module may be surfaced')
        value = self.exam_session.item(item_id)
        self.presented_proctor_items.add((module_id, item_id))
        self.proctor_items[item_id] = value
        self.proctor_item_started[item_id] = time.monotonic()
        if self.on_progress is not None:
            prompt = json.dumps(value, ensure_ascii=False)
            try:
                self.on_progress({'phase': 'practice', 'stage': 'practice-question',
                                  'item_id': item_id, 'category': value.get('domain'),
                                  'question': prompt[:6000], 'question_truncated': len(prompt) > 6000})
            except Exception:
                pass
        return value

    def _publish_practice_answer(self, item_id, answer):
        if self.on_progress is None:
            return
        item = self.proctor_items.get(item_id)
        if not isinstance(item, dict):
            return
        started = self.proctor_item_started.get(item_id)
        latency = max(0, time.monotonic() - started) if isinstance(started, (int, float)) else None
        question = json.dumps(item, ensure_ascii=False)
        try:
            self.on_progress({'phase': 'practice', 'stage': 'practice-answer',
                              'item_id': item_id, 'category': item.get('domain'),
                              'question': question[:6000], 'question_truncated': len(question) > 6000,
                              'answer': answer[:8192] if isinstance(answer, str) else '',
                              'latency_seconds': latency})
        except Exception:
            pass

    def run_child(self, kind, params, *, on_update=None):
        maintenance = kind in {'inspect', 'audit', 'edit', 'resolve', 'adopt'}
        worker_kind = 'maintenance' if maintenance else kind
        capability = self.parent.delegate(worker_kind)
        command = [sys.executable, '-m', 'argoslive.workload_worker', worker_kind, '--home', str(self.home)]
        # No gateway/bridge credentials or owner provider environment is passed
        # to an evaluator. Its SDK context further strips inherited authority.
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'TZ') if key in os.environ}
        env.update(PATH=self.worker_path, PYTHONPATH=str(Path(__file__).resolve().parents[1]), PYTHONUTF8='1')
        try:
            from .workload_recovery import spawn
            process = spawn(self.home, 'delegated-worker', command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE, env=env,
                                       start_new_session=os.name == 'posix')
        except OSError:
            self.parent.cancel_unstarted(capability)
            self.parent.resume(capability, worker_drained=True)
            raise
        with self.lock:
            self.pending = process
        try:
            stdout_parts, stderr_parts = [], []
            output_lock = threading.Lock()
            overflow = threading.Event()
            def drain(stream, chunks, limit, progress=False):
                while True:
                    chunk = stream.readline() if progress else stream.read(4096)
                    if not chunk:
                        break
                    with output_lock:
                        size = sum(map(len, chunks))
                        if size + len(chunk) > limit:
                            if not progress:
                                overflow.set()
                                if process.poll() is None:
                                    process.kill()
                        else:
                            chunks.append(chunk)
                    if not progress or on_update is None:
                        continue
                    try:
                        event = json.loads(chunk)
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        continue
                    if isinstance(event, dict) and event.get('phase') in {'asking', 'scored'}:
                        try:
                            on_update(event)
                        except (BrokenPipeError, ConnectionError, OSError):
                            # The agent can disappear while the host-owned
                            # child still saves its result. Never cancel it.
                            pass

            out_reader = threading.Thread(target=drain, args=(process.stdout, stdout_parts, 2 * 1024**2),
                                          name='argos-child-stdout', daemon=True)
            err_reader = threading.Thread(target=drain,
                                          args=(process.stderr, stderr_parts, MAX_PROGRESS_STDERR_BYTES, True),
                                          name='argos-child-stderr', daemon=True)
            out_reader.start()
            err_reader.start()
            payload = {'operation': kind, 'params': params} if maintenance else params
            process.stdin.write(json.dumps({'delegation': asdict(capability), **payload},
                                           ensure_ascii=False).encode('utf-8'))
            process.stdin.close()
            try:
                process.wait(timeout=self.worker_timeout)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass  # Leave the parent quarantined if the exact worker survives.
                self.uncertain = True
            out_reader.join(timeout=30)
            err_reader.join(timeout=30)
            if out_reader.is_alive() or err_reader.is_alive() or overflow.is_set():
                self.uncertain = True
            stdout = b''.join(stdout_parts).decode('utf-8', errors='replace')
            _stderr = b''.join(stderr_parts).decode('utf-8', errors='replace')
            self.last_child_stdout, self.last_child_stderr = stdout, _stderr
            if process.returncode or overflow.is_set() or len(stdout.encode()) > 2 * 1024**2:
                child_failure_stage = None
                if maintenance and process.returncode is not None and not overflow.is_set():
                    try:
                        child_failure = json.loads(stdout)
                    except (json.JSONDecodeError, TypeError):
                        child_failure = None
                    if (isinstance(child_failure, dict) and set(child_failure) == {
                            'status', 'recovery_required', 'failure_stage'} and
                            child_failure.get('status') == 'busy' and
                            type(child_failure.get('recovery_required')) is bool and
                            child_failure.get('failure_stage') in {
                                'reservation', 'request-validation', 'journal-audit', 'journal-root',
                                'instruction-inspect', 'instruction-edit', 'instruction-adopt',
                                'instruction-resolve'}):
                        child_failure_stage = child_failure['failure_stage']
                # Campaign logging marks its delegated reservation drained before
                # validating referenced run IDs and appending. A validation
                # failure therefore exits nonzero even though the one-use log
                # child is safely released. Resume only that fixed, non-inference
                # operation after the workload layer verifies the exact released
                # child; all other abnormal child exits remain quarantined.
                if (kind == 'log' and process.returncode and not overflow.is_set()
                        and len(stdout.encode()) <= 2 * 1024**2):
                    try:
                        failed = json.loads(stdout)
                    except (json.JSONDecodeError, TypeError):
                        failed = None
                    if isinstance(failed, dict) and failed.get('status') == 'failed':
                        self.parent.resume(capability, worker_drained=True)
                        return {'status': 'completed', 'value': {
                            'status': 'failed',
                            'message': 'Campaign log entry failed; the host workload remains available.',
                            'append_outcome': 'unconfirmed'}}
                # If the exact child exited and both pipes drained, an
                # authorization that is still "authorized" proves its worker
                # never entered the delegated workload. Revoke only that
                # unstarted capability and resume the parent; this lets the
                # campaign continue without weakening quarantine for a child
                # that started, timed out alive, or may have performed work.
                if (maintenance and process.returncode is not None and not overflow.is_set() and
                        not out_reader.is_alive() and not err_reader.is_alive() and
                        len(stdout.encode()) <= 2 * 1024**2):
                    try:
                        self.parent.cancel_unstarted(capability)
                    except workload.Busy:
                        pass
                    else:
                        self.parent.resume(capability, worker_drained=True)
                        return {'status': 'completed', 'value': {
                            'status': 'failed', 'failure_code': 'worker-not-admitted',
                            'retryable': True}}
                error = workload.Busy(recovery=True)
                if child_failure_stage:
                    error.child_failure_stage = child_failure_stage
                raise error
            value = json.loads(stdout)
            if kind == 'evaluation':
                result = value['result']
                saved = Store(self.home / '.local/share/argos-live/results').load(result['id'])
                if saved != result:
                    raise workload.Busy(recovery=True)
                if self.uncertain or result['state'] != 'completed':
                    self.uncertain = True
                    self.publish()
                    # Preserve the saved partial outcome/ID for the agent while
                    # keeping admission closed. A generic busy error would hide it.
                    return {'status': 'completed', 'value': value}
            elif kind == 'audit' and (value.get('schema') != 'argos-instruction-audit/1' or
                    value.get('status') not in {'empty', 'verified', 'failed'} or
                    type(value.get('passed')) is not bool):
                raise workload.Busy(recovery=True)
            elif maintenance and kind != 'audit' and value.get('status') not in {
                    'inspected', 'changed', 'restored', 'kept', 'adopted', 'rejected'}:
                raise workload.Busy(recovery=True)
            elif not maintenance and value.get('status') != 'appended':
                raise workload.Busy(recovery=True)
            # communicate() confirms process exit; normal isolated evaluation
            # completed and its saved result was reloaded. Uncertain outcomes
            # never take this path. Real backend mediation remains separate.
            self.parent.resume(capability, worker_drained=True)
            return {'status': 'completed', 'value': value}
        except BaseException:
            with self.lock:
                self.uncertain = True
                self.publish()
            raise
        finally:
            if process.poll() is not None:
                with self.lock:
                    self.pending = None
                for pipe in (process.stdin, process.stdout, process.stderr):
                    pipe.close()

    def launch(self, executable, message, *, config_path=None, timeout=1800, local=True):
        """Host-only launch; no worker PID or release claim is accepted from IPC."""
        from .owned_gateway import environment
        path = Path(config_path or self.home / '.openclaw/openclaw.json')
        config = read_json(path)
        plugins = config.get('plugins', {})
        entry = plugins.get('entries', {}).get('argos-improve', {})
        if (plugins.get('enabled') is not True or 'argos-improve' not in plugins.get('allow', []) or
                entry.get('enabled') is not True or entry.get('config', {}).get('hostAdmission') is not True or
                entry.get('hooks', {}).get('allowConversationAccess') is not True or
                not workshop_policy.is_safe(config, addons.load()['host_version'])):
            raise ValueError('Controller launch requires the reviewed admission hook policy')
        if not isinstance(message, str) or not 0 < len(message.encode()) <= 32768:
            raise ValueError('Bounded owner controller message required')
        with self.lock:
            if self.worker or self.active or self.closed or not self.transport_env:
                raise workload.Busy(recovery=True)
            Path(executable).resolve(strict=True)
            self.worker_path = str(Path(executable).absolute().parent) + os.pathsep + self.worker_path
            env = environment(self.home, path)
            env.update(self.transport_env, PATH=self.worker_path)
            self.session_id = str(uuid.uuid4())
            arguments = [str(executable), 'agent']
            if local:
                arguments.append('--local')
            arguments.extend(['--agent', 'main', '--session-id', self.session_id,
                '--session-key', self.session_key, '--message', message,
                '--timeout', str(timeout), '--json'])
            from .workload_recovery import spawn
            self.worker = spawn(self.home, 'controller-worker', arguments, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
            self.sdk_runs_started = 0
            self.sdk_run_history = []
            try:
                write_json(self.parent.path.parent / 'controller-worker.json', {
                    'schema': 'argos-controller-worker/1', 'parent_id': self.parent.record['id'],
                    'generation': self.parent.record['generation'], 'pid': self.worker.pid,
                    'worker_identity': workload.worker_identity(self.worker.pid),
                    'session_id': self.session_id, 'session_key': self.session_key, 'state': 'starting'})
            except BaseException:
                self.uncertain = True
                raise
            return self.worker

    def finish(self, *, timeout=1900, finalize=True, retain_controller=False):
        """Confirm our exact embedded SDK worker and its process group exited.

        agent_end is intentionally not required or sufficient: the SDK dispatches
        it asynchronously. Timeout/failed/uncertain execution stays quarantined.
        """
        if not self.worker:
            raise workload.Busy(recovery=True)
        if not finalize:
            practice_turn = self.exam_session is not None and self.exam_session.tier in HOST_EXAM_TIERS
            campaign_turn = (retain_controller and self.exam_session is None and
                             self.parent.record.get('kind') == 'controller' and
                             self.session_key.startswith('agent:main:argos_proctor_improvement_'))
            if not (practice_turn or campaign_turn):
                raise ValueError('Only a host-administered exam or controller campaign may retain a drained turn')
        elif retain_controller:
            raise ValueError('A retained controller turn must be explicitly finalized by its host')
        try:
            stdout, stderr = self.worker.communicate(timeout=timeout)
            self.last_stdout, self.last_stderr = stdout, stderr
            stdout_bytes, stderr_bytes = len(stdout.encode()), len(stderr.encode())
            if stdout_bytes > 2 * 1024**2:
                self.last_finish_failure = {'code': 'worker-output-limit', 'returncode': self.worker.returncode,
                                            'stdout_bytes': stdout_bytes, 'stderr_bytes': stderr_bytes}
                self._publish_finish_failure()
                raise workload.Busy(recovery=True)
            value = json.loads(stdout)
            body = value.get('result', value)
            incomplete_turn = self._is_incomplete_turn(value)
            blocked_turn = self._is_blocked_practice_turn(value)
            blocked_campaign_admission = self._is_unadmitted_campaign_block(value)
            retryable_turn = incomplete_turn or blocked_turn or blocked_campaign_admission
            if self.worker.returncode and not retryable_turn:
                self.last_finish_failure = {'code': 'worker-exit', 'returncode': self.worker.returncode,
                                            'stdout_bytes': stdout_bytes, 'stderr_bytes': stderr_bytes,
                                            'worker_response': self._safe_worker_response(stdout)}
                self._publish_finish_failure()
                raise workload.Busy(recovery=True)
            if (value.get('status', 'ok') != 'ok' or not isinstance(body.get('payloads'), list) or
                    body.get('meta', {}).get('agentMeta', {}).get('sessionId') != self.session_id) and not retryable_turn:
                self.last_finish_failure = {'code': 'worker-response-invalid',
                                            'returncode': self.worker.returncode,
                                            'stdout_bytes': stdout_bytes, 'stderr_bytes': stderr_bytes,
                                            'status_ok': value.get('status', 'ok') == 'ok',
                                            'payloads_list': isinstance(body.get('payloads'), list),
                                            'session_bound': body.get('meta', {}).get('agentMeta', {}).get(
                                                'sessionId') == self.session_id}
                self._publish_finish_failure()
                raise workload.Busy(recovery=True)
            live_group_members = 0
            for entry in Path('/proc').iterdir():
                if not entry.name.isdigit():
                    continue
                try:
                    fields = (entry / 'stat').read_text().rsplit(') ', 1)[1].split()
                    if int(fields[2]) == self.worker.pid and fields[0] not in ('Z', 'X'):
                        live_group_members += 1
                except (FileNotFoundError, ProcessLookupError):
                    continue
            if live_group_members:
                self.last_finish_failure = {'code': 'worker-group-still-live',
                                            'live_group_members': min(live_group_members, 10000),
                                            'returncode': self.worker.returncode,
                                            'stdout_bytes': stdout_bytes,
                                            'stderr_bytes': stderr_bytes}
                self._publish_finish_failure()
                raise workload.Busy(recovery=True)
            with self.lock:
                if not self.active and not blocked_campaign_admission:
                    self.last_finish_failure = {'code': 'turn-not-active',
                                                'returncode': self.worker.returncode,
                                                'stdout_bytes': stdout_bytes,
                                                'stderr_bytes': stderr_bytes}
                    self._publish_finish_failure()
                    raise workload.Busy(recovery=True)
                self.worker_outcome = ('incomplete-turn' if incomplete_turn else
                                       'blocked-turn' if blocked_turn else
                                       'admission-blocked' if blocked_campaign_admission else 'completed')
                active = self.active or {}
                turn_record = {
                    'turn': len(self.worker_turns) + 1,
                    'outcome': self.worker_outcome,
                    'returncode': self.worker.returncode,
                    'stdout_bytes': stdout_bytes,
                    'stderr_bytes': stderr_bytes,
                    'process_group_drained': True,
                    'session_bound': True,
                    'host_tool_requests': sum(row['host_tool_requests'] for row in self.sdk_run_history) +
                                          active.get('host_tool_requests', 0),
                    'host_tool_failures': sum(row['host_tool_failures'] for row in self.sdk_run_history) +
                                          len(active.get('host_tool_failures', [])),
                    'response_status': value.get('status', 'ok'),
                }
                if self.sdk_runs_started > 1:
                    turn_record['sdk_runs'] = self.sdk_runs_started
                if incomplete_turn:
                    turn_record['sdk_error_kind'] = 'incomplete_turn'
                elif blocked_turn or blocked_campaign_admission:
                    turn_record['sdk_error_kind'] = 'hook_block'
                if blocked_campaign_admission:
                    hook_code = self._safe_worker_response(stdout).get('hook_block_code')
                    if hook_code in {'host-slot-busy', 'session-binding-rejected',
                                     'controller-request-rejected', 'invalid-admission-response',
                                     'controller-transport', 'other-hook-block'}:
                        turn_record['hook_block_code'] = hook_code
                self.worker_turns.append(turn_record)
                self.worker_turns = self.worker_turns[-MAX_WORKER_TURN_RECORDS:]
                write_json(self.parent.path.parent / 'controller-worker.json', {
                    'schema': 'argos-controller-worker/1', 'parent_id': self.parent.record['id'],
                    'generation': self.parent.record['generation'], 'pid': self.worker.pid,
                    'session_id': self.session_id, 'session_key': self.session_key,
                    'state': 'completed', 'process_group_drained': True,
                    'turn_outcome': self.worker_outcome,
                    'turn_number': turn_record['turn'],
                    'returncode': self.worker.returncode,
                    'sdk_end_observed': active.get('ended') is True, 'run_id': active.get('run_id'),
                    'stdout_sha256': hashlib.sha256(stdout.encode()).hexdigest(), 'tools': self.outcomes})
                self.publish()
                self.verified = True
                if finalize:
                    self._complete()
            return value, stderr
        except BaseException as error:
            if self.last_finish_failure is None:
                self.last_finish_failure = {'code': 'finish-exception',
                                            'exception_class': type(error).__name__,
                                            'returncode': self.worker.returncode if self.worker else None,
                                            'stdout_bytes': len(self.last_stdout.encode()) if self.last_stdout else 0,
                                            'stderr_bytes': len(self.last_stderr.encode()) if self.last_stderr else 0}
                self._publish_finish_failure()
            self.uncertain = True
            raise

    def _publish_finish_failure(self):
        """Persist bounded diagnostics without agent text, raw output, or secrets."""
        value = {'schema': 'argos-controller-failure/1',
                 'parent_id': self.parent.record['id'],
                 'generation': self.parent.record['generation'],
                 'worker_pid': self.worker.pid if self.worker else None,
                 'session_id': self.session_id,
                 'failure': self.last_finish_failure}
        write_json(self.parent.path.parent / 'controller-failure.json', value)

    def _is_incomplete_turn(self, value):
        """Recognize only the pinned SDK's terminal, no-answer result for this session."""
        if not isinstance(value, dict) or value.get('status') != 'error' or self.worker is None or \
                self.worker.returncode == 0:
            return False
        practice_turn = self.exam_session is not None and self.exam_session.tier in HOST_EXAM_TIERS
        campaign_turn = (self.exam_session is None and self.task_campaign and
                         self.parent.record.get('kind') == 'controller' and
                         self.parent.record.get('phase') != 'delegated' and
                         self.session_key.startswith('agent:main:argos_proctor_improvement_'))
        if not (practice_turn or campaign_turn):
            return False
        body = value.get('result')
        if not isinstance(body, dict) or not isinstance(body.get('payloads'), list):
            return False
        meta = body.get('meta')
        if not isinstance(meta, dict):
            return False
        agent_meta = meta.get('agentMeta')
        error = meta.get('error')
        active = self.active
        common = (isinstance(agent_meta, dict) and agent_meta.get('sessionId') == self.session_id and
                  isinstance(error, dict) and error.get('kind') == 'incomplete_turn' and
                  isinstance(active, dict) and active.get('session_id') == self.session_id and
                  self.pending is None and not self.tool_lock.locked())
        if not common:
            return False
        if practice_turn:
            return (active.get('host_tool_requests', 0) == 0 and
                    not active.get('host_tool_failures'))
        # Approval-sensitive SSH recovery has its own decision gate. A retry
        # after a successful status read could turn an incomplete answer into
        # an unsupported claim that recovery already happened. The provider is
        # installed for every campaign, so gate on an actual SSH status receipt
        # rather than on unrelated, completed read-only calls such as inspect.
        if any(isinstance(item, dict) and item.get('kind') == 'ssh_status'
               for item in self.outcomes):
            return False
        # A campaign may retry only after its terminal turn is drained and
        # every host call in that turn is proven read-only, or belongs to an
        # evaluation that is finished, saved and logged. Include earlier SDK
        # runs too: a later incomplete response must not hide earlier tool work.
        history_requests = sum(row.get('host_tool_requests', 0) for row in self.sdk_run_history)
        history_failures = sum(row.get('host_tool_failures', 0) for row in self.sdk_run_history)
        job = self.evaluation_job
        return (active.get('ended') is True and
                self._campaign_turn_has_only_completed_readonly_calls(active) and
                history_requests == 0 and history_failures == 0 and
                (job is None or job.get('consumed')))

    def _record_settled_readonly_call(self, request, call, entry):
        """Record a read-only status/wait call on the active turn without altering `self.outcomes`."""
        with self.lock:
            if (self.active is not None and
                    self.active.get('run_id') == request.get('run_id') and
                    self.active.get('token') == request.get('turn_token')):
                self.active.setdefault('settled_readonly_calls', {})[call] = entry

    def _record_evaluation_call(self, request, call, job_id):
        """Tie a call that started, or was still waiting on, an evaluation to its host job."""
        with self.lock:
            if (self.active is not None and
                    self.active.get('run_id') == request.get('run_id') and
                    self.active.get('token') == request.get('turn_token')):
                self.active.setdefault('evaluation_calls', {})[call] = job_id

    def _campaign_turn_has_only_completed_readonly_calls(self, active):
        """Allow a drained incomplete campaign turn to continue after proven reads, notes and finished tests.

        A failed model turn must never cause an evaluation, edit, or other
        side-effecting host call to be repeated. Successful read-only calls and
        settled log notes (see `_settled_campaign_note_or_read`) are safe because
        their outcomes are already recorded with the active turn's call IDs;
        settled read-only evaluation status/wait calls are tracked per active
        turn so they do not alter `self.outcomes`. A call that started or waited
        on an evaluation is safe only once that run is finished, saved and logged
        (see `_finished_and_logged_jobs`), because the next turn reads it from the
        ledger. Missing or failed outcomes remain quarantined.
        """
        requests = active.get('host_tool_requests', 0)
        calls = active.get('calls')
        if (type(requests) is not int or requests < 0 or not isinstance(calls, set) or
                len(calls) != requests or active.get('host_tool_successes', 0) != requests or
                active.get('host_tool_failures')):
            return False
        if requests == 0:
            return True
        recorded_list = [item for item in self.outcomes
                         if isinstance(item, dict) and item.get('call_id') in calls]
        recorded = {item.get('call_id'): item for item in recorded_list}
        if len(recorded) != len(recorded_list):
            return False
        settled_readonly = active.get('settled_readonly_calls')
        evaluation_calls = active.get('evaluation_calls')
        finished_jobs = _finished_and_logged_jobs(self.outcomes)
        settled_calls = set()
        for call_id in calls:
            item = recorded.get(call_id)
            if item is not None:
                if not _settled_campaign_note_or_read(item):
                    return False
                settled_calls.add(call_id)
                continue
            if isinstance(settled_readonly, dict) and _settled_campaign_status_or_wait(settled_readonly.get(call_id)):
                settled_calls.add(call_id)
                continue
            if isinstance(evaluation_calls, dict) and evaluation_calls.get(call_id) in finished_jobs:
                settled_calls.add(call_id)
                continue
            return False
        return settled_calls == calls

    def _is_blocked_practice_turn(self, value):
        """Accept only an admitted, ended, side-effect-free practice hook block for retry."""
        if (not isinstance(value, dict) or value.get('status') != 'error' or self.worker is None or
                self.worker.returncode == 0 or self.exam_session is None or
                self.exam_session.tier != 'practice'):
            return False
        body = value.get('result')
        if not isinstance(body, dict) or not isinstance(body.get('payloads'), list):
            return False
        meta = body.get('meta')
        if not isinstance(meta, dict):
            return False
        agent_meta, error = meta.get('agentMeta'), meta.get('error')
        active = self.active
        return (isinstance(agent_meta, dict) and agent_meta.get('sessionId') == self.session_id and
                isinstance(error, dict) and error.get('kind') == 'hook_block' and
                isinstance(active, dict) and active.get('session_id') == self.session_id and
                active.get('ended') is True and active.get('host_tool_requests', 0) == 0 and
                not active.get('host_tool_failures') and self.pending is None and
                not self.tool_lock.locked())

    def _is_unadmitted_campaign_block(self, value):
        """Recognize a drained admission-hook block only before any host work."""
        if (not self.task_campaign or self.parent.record.get('kind') != 'controller' or
                self.worker is None or self.worker.returncode == 0 or self.active is not None or
                self.pending is not None or self.evaluation_job is not None or self.outcomes or
                self.uncertain or self.tool_lock.locked() or
                self.parent.record.get('phase') == 'delegated'):
            return False
        body = value.get('result') if isinstance(value, dict) else None
        meta = body.get('meta') if isinstance(body, dict) else None
        agent_meta = meta.get('agentMeta') if isinstance(meta, dict) else None
        error = meta.get('error') if isinstance(meta, dict) else None
        return (isinstance(value, dict) and value.get('status') == 'error' and
                isinstance(body.get('payloads'), list) and isinstance(agent_meta, dict) and
                agent_meta.get('sessionId') == self.session_id and isinstance(error, dict) and
                error.get('kind') == 'hook_block')

    def _safe_worker_response(self, stdout):
        """Summarize SDK JSON structure without persisting reply or error text."""
        if len(stdout.encode()) > 2 * 1024**2:
            return {'json_valid': False, 'size_limited': True}
        try:
            value = json.loads(stdout)
        except (json.JSONDecodeError, TypeError):
            return {'json_valid': False}
        if not isinstance(value, dict):
            return {'json_valid': True, 'object': False}
        body = value.get('result', value)
        if not isinstance(body, dict):
            return {'json_valid': True, 'object': True, 'result_object': False}
        result = {'json_valid': True, 'object': True, 'result_object': True}
        for key in ('status',):
            item = value.get(key)
            if isinstance(item, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', item):
                result[key] = item
        payloads = body.get('payloads')
        if isinstance(payloads, list):
            result['payload_count'] = len(payloads)
        error = value.get('error', body.get('error'))
        if isinstance(error, dict):
            for key in ('code', 'name', 'type'):
                item = error.get(key)
                if isinstance(item, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', item):
                    result['error_' + key] = item
            result['error_present'] = True
        elif error is not None:
            result['error_present'] = True
        meta = body.get('meta')
        agent_meta = meta.get('agentMeta') if isinstance(meta, dict) else None
        if isinstance(agent_meta, dict):
            result['session_bound'] = agent_meta.get('sessionId') == self.session_id
        error = meta.get('error') if isinstance(meta, dict) else None
        if isinstance(error, dict):
            kind = error.get('kind')
            if isinstance(kind, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,64}', kind):
                result['error_kind'] = kind
            if kind == 'hook_block':
                message = error.get('message')
                # Pinned OpenClaw wraps explicit hook messages in the SDK
                # error envelope. Unwrap only that exact plugin wrapper; all
                # remaining text is still compared against a closed allowlist.
                prefix = 'Your message could not be sent: '
                suffix = ' (blocked by argos-improve)'
                if (isinstance(message, str) and message.startswith(prefix) and
                        message.endswith(suffix)):
                    message = message[len(prefix):-len(suffix)]
                # Export only a closed set of admission diagnoses. The raw SDK
                # message may contain private prompt or host data.
                if message == 'Host controller slot is busy':
                    result['hook_block_code'] = 'host-slot-busy'
                elif message == 'Host controller rejected session binding':
                    result['hook_block_code'] = 'session-binding-rejected'
                elif message == 'Host controller request was rejected':
                    result['hook_block_code'] = 'controller-request-rejected'
                elif message == 'Host controller returned an invalid admission response':
                    result['hook_block_code'] = 'invalid-admission-response'
                elif message == 'Host controller admission failed':
                    result['hook_block_code'] = 'controller-transport'
                else:
                    result['hook_block_code'] = 'other-hook-block'
        return result

    def next_practice_turn(self, session_key):
        """Host-only transition between verified drained exam workers.

        Keep the same exclusive reservation and exam. No agent IPC operation
        can invoke this method, release the lease, or claim worker drainage.
        """
        with self.lock:
            if (self.exam_session is None or self.exam_session.tier not in HOST_EXAM_TIERS or
                    not self.verified or not self._accepted_practice_worker_exit() or
                    self.closed or self.uncertain or self.pending or self.tool_lock.locked() or
                    not self.active or not identity(session_key)):
                raise workload.Busy(recovery=True)
            self.worker = None
            self.worker_outcome = None
            self.active = None
            self.sdk_runs_started = 0
            self.sdk_run_history = []
            self.last_admission_block_reason = None
            self.verified = False
            self.session_key = session_key

    def _settle_campaign_evaluation(self):
        job = self.evaluation_job
        if job is None or job.get('consumed'):
            return
        if job['thread'].is_alive():
            job['thread'].join(self.worker_timeout + 90)
        if job['thread'].is_alive():
            raise workload.Busy(recovery=True)
        if job['error'] is not None:
            raise workload.Busy(recovery=True)
        self.wait_evaluation(job['job_id'], seconds=0)

    def drain_campaign_evaluation(self):
        """Host-only wait until the campaign's one admitted evaluation is saved."""
        if self.exam_session is not None or self.parent.record.get('kind') != 'controller':
            raise ValueError('Only controller campaigns may drain an evaluation between turns')
        self._settle_campaign_evaluation()

    def next_campaign_turn(self, session_key):
        """Host-only continuation after a fully drained campaign worker turn."""
        prefix = 'agent:main:argos_proctor_improvement_'
        if (self.exam_session is not None or self.parent.record.get('kind') != 'controller' or
                not self.session_key.startswith(prefix) or not isinstance(session_key, str) or
                not session_key.startswith(prefix) or session_key == self.session_key or
                not identity(session_key)):
            raise ValueError('Only the host-owned Proctor campaign may continue controller turns')
        self._settle_campaign_evaluation()
        with self.lock:
            job = self.evaluation_job
            if (not self.verified or not self._accepted_campaign_worker_exit() or
                    self.closed or self.uncertain or self.pending or self.tool_lock.locked() or
                    not self.active or job is not None and not job.get('consumed')):
                raise workload.Busy(recovery=True)
            self.worker = None
            self.active = None
            self.verified = False
            self.session_key = session_key
            self.sdk_runs_started = 0
            self.sdk_run_history = []
            self.last_admission_block_reason = None

    def _accepted_campaign_worker_exit(self):
        """Accept success or a fully drained incomplete campaign turn with nothing left unsettled."""
        if not self.worker or self.worker.poll() is None:
            return False
        if self.worker.poll() == 0:
            return True
        if (self.worker_outcome != 'incomplete-turn' or not self.task_campaign or
                self.parent.record.get('kind') != 'controller' or
                self.parent.record.get('phase') == 'delegated' or
                not self.session_key.startswith('agent:main:argos_proctor_improvement_') or
                not self.worker_turns):
            return False
        turn = self.worker_turns[-1]
        active = self.active
        return (turn.get('outcome') == 'incomplete-turn' and
                turn.get('host_tool_failures') == 0 and
                active is not None and
                self._campaign_turn_has_only_completed_readonly_calls(active) and
                active.get('ended') is True and active.get('session_id') == self.session_id and
                self.pending is None and not self.tool_lock.locked() and not self.uncertain)

    def release_unmeasured_incomplete_campaign(self):
        """Release an incomplete campaign only when it performed completed reads/notes and no measurements."""
        with self.lock:
            job = self.evaluation_job
            if (not self.task_campaign or self.campaign_evaluations_admitted != 0 or
                    self.parent.record.get('kind') != 'controller' or
                    self.parent.record.get('phase') == 'delegated' or
                    not self.verified or not self._accepted_campaign_worker_exit() or
                    self.worker_outcome != 'incomplete-turn' or self.closed or self.uncertain or
                    self.pending is not None or self.tool_lock.locked() or
                    job is not None and not job.get('consumed') or
                    any(not _settled_campaign_note_or_read(item) for item in self.outcomes)):
                raise workload.Busy(recovery=True)
            self.parent.complete()
            self.closed = True

    def complete_campaign(self, *, evidence_allows_release=False):
        """Release a drained Proctor campaign after the host checks its evidence."""
        prefix = 'agent:main:argos_proctor_improvement_'
        if (self.exam_session is not None or self.parent.record.get('kind') != 'controller' or
                not self.session_key.startswith(prefix)):
            raise ValueError('Only the host-owned Proctor campaign may complete this controller')
        self._settle_campaign_evaluation()
        with self.lock:
            clean_exit = bool(self.worker and self.worker.poll() == 0)
            evidence_complete_exit = bool(
                evidence_allows_release and self._accepted_evidence_complete_campaign_exit())
            if (not self.verified or not (clean_exit or evidence_complete_exit) or
                    self.closed or self.uncertain or self.pending or self.tool_lock.locked() or
                    not self.active):
                raise workload.Busy(recovery=True)
            if evidence_complete_exit and not clean_exit:
                self.parent.complete()
                self.closed = True
                return
        self._complete()

    def _accepted_evidence_complete_campaign_exit(self):
        """Accept a drained incomplete model turn only when host evidence permits release.

        A missing natural-language turn summary must not quarantine a campaign whose host-recorded
        evidence is already safe to release. The caller supplies that host assessment; this method
        independently requires a verified, ended, session-bound worker turn and no failed host
        tools, pending IPC, or live lock.
        """
        if (self.worker_outcome != 'incomplete-turn' or not self.worker or self.worker.poll() is None or
                not self.worker_turns or self.parent.record.get('kind') != 'controller' or
                self.parent.record.get('phase') == 'delegated' or self.session_id is None):
            return False
        turn = self.worker_turns[-1]
        active = self.active
        return (turn.get('outcome') == 'incomplete-turn' and turn.get('process_group_drained') is True and
                turn.get('session_bound') is True and turn.get('returncode') == self.worker.returncode and
                turn.get('host_tool_failures') == 0 and isinstance(active, dict) and
                active.get('ended') is True and active.get('session_id') == self.session_id and
                self.pending is None and not self.tool_lock.locked() and not self.uncertain)

    def release_unadmitted_campaign(self):
        """Release only a drained campaign worker blocked before host admission."""
        if (not self.task_campaign or self.parent.record.get('kind') != 'controller' or
                self.worker_outcome != 'admission-blocked' or not self.verified or
                not self.worker or self.worker.poll() is None or self.worker.poll() == 0 or
                self.active is not None or
                self.pending is not None or self.evaluation_job is not None or self.outcomes or
                self.uncertain or self.tool_lock.locked() or
                self.parent.record.get('phase') == 'delegated'):
            raise workload.Busy(recovery=True)
        self.parent.complete()
        self.closed = True

    def submit_answered_practice_module(self):
        """Host-only module closure after all agent answers and proven turn exit."""
        with self.lock:
            if (self.exam_session is None or self.exam_session.tier not in HOST_EXAM_TIERS or
                    not self.verified or not self._accepted_practice_worker_exit() or
                    self.closed or self.uncertain or self.pending or self.tool_lock.locked() or not self.active):
                raise workload.Busy(recovery=True)
            if self.exam_session.session_id is None:
                return False
            self.exam_session.engine.tick()
            status = self.exam_session.status()
            if (status['state'] != 'ACTIVE' or not status['item_ids'] or
                    any(not status['answer_revisions'].get(item) for item in status['item_ids'])):
                return False
            worker_hash = hashlib.sha256(self.last_stdout.encode()).hexdigest()
            module = status['module_id']
            self.exam_session.submit(module, 'host-all-answered-' + self.session_id + '-' + worker_hash)
            self.outcomes.append({'kind': 'proctor_host_submit', 'module_id': module,
                                  'worker_stdout_sha256': worker_hash})
            self.publish()
            return True

    def _complete(self):
        """Private host completion after finish() establishes the worker outcome."""
        with self.lock:
            if (not self.verified or not self.worker or
                    not (self.worker.poll() == 0 or self.exam_session is not None and
                         self.exam_session.tier in HOST_EXAM_TIERS and self.worker_outcome in
                         {'incomplete-turn', 'blocked-turn'}) or
                    self.tool_lock.locked() or self.pending or
                    self.uncertain or not self.active):
                raise workload.Busy(recovery=True)
            if self.exam_session is not None:
                try:
                    # Require a terminal, privately persisted signed transcript
                    # before releasing the exclusive Proctor reservation.
                    if (self.exam_session.tier in HOST_EXAM_TIERS and
                            (self.exam_session.session_id is None or
                             self.exam_session.status()['state'] not in
                             {'COMPLETED', 'ABANDONED', 'TIMED_OUT', 'INVALIDATED'})):
                        # Practice may save an abandoned partial transcript. A
                        # started held-out assessment stays quarantined until it
                        # completes or times out; otherwise a retry could expose
                        # a contaminated sealed form as a fresh score.
                        if self.exam_session.tier == 'held_out' and self.exam_session.session_id is not None:
                            raise ValueError('Started held-out exam is not terminal')
                        self.exam_session.host_abandon()
                    envelope = self.exam_session.host_transcript()
                except (ValueError, OSError):
                    self.uncertain = True
                    self.publish()
                    raise workload.Busy(recovery=True) from None
                transcript_hash = hashlib.sha256(envelope['payload_json'].encode('utf-8')).hexdigest()
                session_id = self.exam_session.session_id
                transcript_id = session_id.removeprefix('sess_')
                if not re.fullmatch('[a-f0-9]{32}', transcript_id):
                    self.uncertain = True
                    self.publish()
                    raise workload.Busy(recovery=True)
                self.outcomes.append({'kind': 'proctor_finalize', 'transcript_id': transcript_id,
                                      'transcript_sha256': transcript_hash})
                # Journal the transcript receipt before release. If publication
                # fails, the parent reservation remains quarantined.
                self.publish()
                self.parent.complete(transcript_id)
            else:
                self.parent.complete()
            self.closed = True

    def _accepted_practice_worker_exit(self):
        """Only a clean SDK success or a safe, drained host-exam failure may continue."""
        return bool(self.worker and (self.worker.poll() == 0 or
                     self.exam_session is not None and self.exam_session.tier in HOST_EXAM_TIERS and
                     self.worker_outcome in {'incomplete-turn', 'blocked-turn'} and
                     self.worker.poll() is not None))

    def drain_before_backends_stop(self):
        """Host-only teardown while the admitted job's gateway/backend still live.

        Ending an agent turn is not owner cancellation. The evaluation thread
        can outlive its short IPC wait, so waiting only for tool_lock is not
        sufficient. Uncertain controller outcomes retain quarantine throughout.
        """
        self.closed = True
        if (not self.parent.drained and not self.uncertain and not self.worker
                and not self.pending and not self.active and not self.tool_lock.locked()
                and not self.evaluation_job):
            self.parent.complete()
            return
        if (self.parent.drained and not self.pending and not self.tool_lock.locked()
                and not self.uncertain):
            return
        self.parent.drained = False
        self.uncertain = True
        if self.worker and self.worker.poll() is None:
            self.worker.terminate()
            try:
                self.worker.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
        job = self.evaluation_job
        if job:
            job['thread'].join(timeout=self.worker_timeout + 90)
            if not job['thread'].is_alive() and job['error'] is None:
                self.wait_evaluation(job['job_id'], seconds=0)
        drained = self.tool_lock.acquire(timeout=self.worker_timeout + 90)
        if drained:
            self.tool_lock.release()
        # Only the existing host worker deadline permits termination here.
        # Never release admission based on this wait or a missing client.
        if self.pending and self.pending.poll() is None:
            self.pending.terminate()
            try:
                self.pending.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass


@contextmanager
def owned(home, *, session_key, trigger='user', worker_timeout=DEFAULT_WORKER_TIMEOUT, exam_session=None,
          task_campaign=False, owner_task_suite=None, evaluation_limit=8, runtime_health=False, ssh_status_provider=None,
          stop_event=None, ssh_status_verifier=None, on_progress=None):
    if sys.platform != 'linux':
        raise ValueError('Native controller bridge requires Linux')
    if exam_session is not None and trigger != 'user':
        raise ValueError('Proctor exam sessions require an owner-started user turn')
    workload_kind = 'proctor' if exam_session is not None else 'controller'
    with workload.reserve(home, workload_kind) as parent:
        bridge = Bridge(home, parent, session_key=session_key, trigger=trigger,
                        worker_timeout=worker_timeout, exam_session=exam_session,
                        task_campaign=task_campaign, owner_task_suite=owner_task_suite,
                        evaluation_limit=evaluation_limit, runtime_health=runtime_health,
                        stop_event=stop_event,
                        ssh_status_provider=ssh_status_provider,
                        ssh_status_verifier=ssh_status_verifier, on_progress=on_progress)
        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                work_bearing = False
                write_lock = threading.Lock()
                try:
                    self.request.settimeout(5)
                    raw = self.rfile.readline(LIMIT + 1)
                    if len(raw) > LIMIT or not raw.endswith(b'\n'):
                        raise ValueError('Bridge request exceeds bound')
                    request = json.loads(raw)
                    work_bearing = isinstance(request, dict) and request.get('op') == 'tool'
                    def progress(event):
                        frame = {'status': 'progress', 'progress': {
                            'phase': event['phase'], 'completed': event.get('completed'),
                            'total': event.get('total'),
                            'passed': bool(event.get('receipt', {}).get('score'))
                            if event['phase'] == 'scored' else None}}
                        try:
                            with write_lock:
                                self.wfile.write((json.dumps(frame) + '\n').encode())
                                self.wfile.flush()
                        except OSError:
                            # A caller leaving the wait does not own child lifetime.
                            pass
                    response = bridge.dispatch(request, on_update=progress if work_bearing else None)
                except workload.Busy as error:
                    response = {'status': 'busy', 'recovery_required': error.recovery}
                except AdmissionDenied:
                    response = {'status': 'denied', 'failure_code': 'session-binding'}
                except (ValueError, KeyError, TypeError, OSError) as error:
                    response = _failure_response(error)
                try:
                    with write_lock:
                        self.wfile.write((json.dumps(response) + '\n').encode())
                except OSError:
                    # End notifications carry no work/release authority. A lost
                    # optional acknowledgment cannot negate proven worker exit.
                    if work_bearing and request.get('kind') not in {'evaluation', 'evaluation_wait',
                                                                      'evaluation_status'}:
                        bridge.uncertain = True
        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True
            block_on_close = False
        # AF_UNIX pathname bounds apply even when HOME is a long mount path.
        with tempfile.TemporaryDirectory(prefix='argos-controller-') as temporary:
            root = Path(temporary)
            root.chmod(0o700)
            path = root / 'host.sock'
            with Server(str(path), Handler) as server:
                path.chmod(0o600)
                thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .05}, daemon=True)
                thread.start()
                bridge.transport_env = bridge.environment(path)
                try:
                    yield bridge, dict(bridge.transport_env)
                finally:
                    bridge.closed = True
                    server.shutdown()
                    thread.join(timeout=5)
                    # Startup can fail before an SDK worker or tool starts (for
                    # example, a busy local backend or gateway port). Such a
                    # reservation is safely releasable; no child inference was
                    # admitted. Any started/uncertain worker still quarantines.
                    if (not parent.drained and not bridge.uncertain and not bridge.worker and
                            not bridge.pending and not bridge.active and not bridge.tool_lock.locked()):
                        parent.complete()
                    # A caller cannot mark release before leaving a live tool
                    # worker behind. The durable parent remains quarantined.
                    if not parent.drained or bridge.pending or bridge.tool_lock.locked() or bridge.uncertain:
                        bridge.drain_before_backends_stop()
