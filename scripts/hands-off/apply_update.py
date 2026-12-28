"""Apply, health-check or roll back a runtime bundle on Toronado over the pinned SSH helper.

Standing orders order 3. Usage:  apply_update.py preflight|apply|health|rollback <receipt.json> <stamp>
Each step builds a stdlib-only script and runs it through the helper named by ARGOS_REMOTE_HELPER
(strict host-key pin; no passphrase involved). Nothing here reboots or touches the boot area.

preflight is read-only: no evaluation active, the assistant's model is one the health check can run,
Toronado's `openclaw --version` reports the bundle's
pinned host version, and the installed tree is the receipt's expected pre-update version. apply runs
the same checks before it stages, snapshots or restarts anything. health exits non-zero on failure;
it does not roll back by itself, so run rollback with the same receipt and stamp.
"""
import base64, json, os, pathlib, subprocess, sys
import runtime_update as ru

ROOT = ru.ROOT
def remote_helper():
    """The strict-pinned SSH helper; never a plain ssh call. Read only when a step contacts Toronado."""
    return pathlib.Path(os.environ['ARGOS_REMOTE_HELPER'])

COMMON = r'''
import json, os, pathlib, re, shutil, signal, subprocess, sys, time
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, Request, build_opener
HOME = pathlib.Path.home()
SESSION = HOME / '.local/state/argos-live/desktop-session.json'
INSTALLER = ARGS['installer']

def say(**v):
    print('STEP ' + json.dumps(v, sort_keys=True), flush=True)

def api(path, payload=None, timeout=20):
    s = json.loads(SESSION.read_text()); u = urlsplit(s['url'])
    headers = {'X-Argos-Token': parse_qs(u.query)['token'][0]}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode(); headers['Content-Type'] = 'application/json'
    with build_opener(ProxyHandler({})).open(Request(f'http://127.0.0.1:{u.port}{path}', data=data, headers=headers), timeout=timeout) as r:
        body = r.read()
    return r.status, body

def campaign():
    return json.loads(api('/api/proctor-campaign')[1])

def installer(action, **extra):
    payload = dict(tree=ARGS['tree'], state=ARGS['state'], prefix=ARGS['prefix'], stamp=ARGS['stamp'], action=action,
                   bundle_sha256=ARGS['bundle_sha256'], expect_before=ARGS['expect_before'], expect_after=ARGS['expect_after'], **extra)
    p = subprocess.run(['sudo', '-n', 'python3', '-c', INSTALLER, json.dumps(payload)], capture_output=True, text=True)
    rows = [json.loads(l.split(' ', 1)[1]) for l in p.stdout.splitlines() if l.startswith('ARGOS_RUNTIME_UPDATE ')]
    return p.returncode, (rows[-1] if rows else None), p.stderr.strip()[-400:]

def openclaw_version():
    exe = shutil.which('openclaw')
    if not exe:
        return 127, ''
    p = subprocess.run([exe, '--version'], capture_output=True, text=True, timeout=30)
    return p.returncode, p.stdout

def workload_recovery_refusal():
    """Read-only check of durable workload reservation state on Toronado."""
    res_path = HOME / '.local/state/argos-live/workload/reservation.json'
    if not res_path.exists():
        return None, {'workload_state': 'none'}
    try:
        res = json.loads(res_path.read_text())
    except Exception:
        return 'host workload reservation could not be read; refusing before any change', {'workload_state': 'unreadable'}
    if not isinstance(res, dict):
        return 'host workload reservation is invalid; refusing before any change', {'workload_state': 'invalid'}
    state = res.get('state')
    info = {'workload_state': state, 'generation': res.get('generation')}
    if state in (None, 'released'):
        return None, info
    if state == 'active':
        return 'a host workload reservation is active', info
    if state == 'quarantined':
        prior_boot = (res.get('worker_identity') or {}).get('boot_id')
        try:
            current_boot = pathlib.Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except Exception:
            current_boot = None
        info['prior_boot_id'] = prior_boot
        info['current_boot_id'] = current_boot
        boot_re = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
        if (isinstance(prior_boot, str) and boot_re.fullmatch(prior_boot) and
                isinstance(current_boot, str) and boot_re.fullmatch(current_boot) and
                prior_boot != current_boot):
            info['pending_reboot_recovery'] = True
            return None, info
        return 'host workload reservation is quarantined in this boot; recovery is required', info
    return f'host workload reservation is in unexpected state {state!r}', info

MODEL_PROBE = """
import json, pathlib, sys
sys.path.insert(0, sys.argv[1])
from argoslive.evaluation_context import configuration_from
home = pathlib.Path(sys.argv[2])
config = json.loads((home / '.openclaw/openclaw.json').read_text(encoding='utf-8'))
model = json.loads((home / '.config/argos-live/state.json').read_text(encoding='utf-8'))['model']
try:
    primary = configuration_from(config)['agents']['defaults']['model']['primary']
except (AttributeError, KeyError, TypeError, ValueError):
    primary = None
print(json.dumps({'supported': primary == 'ollama/' + model, 'needs': model}))
"""

def campaign_model_refusal():
    """The health step runs a campaign, so a model campaigns refuse must stop the update first.

    Uses the installed runtime's own rule, because a runtime older than this
    script reports can_start without considering the selected model."""
    try:
        p = subprocess.run([sys.executable, '-B', '-c', MODEL_PROBE,
                            str((pathlib.Path('/') / ARGS['tree']).parent), str(HOME)],
                           capture_output=True, text=True, timeout=30)
        found = json.loads(p.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 'the assistant model could not be checked'
    if found.get('supported') is True:
        return None
    return ('the health check cannot run with the model the assistant is set to; '
            f"with the owner's approval, select {found.get('needs')} for the assistant first")

def preflight_checks():
    """Read-only. None when it is safe to apply this bundle, else the first reason to refuse."""
    c = campaign()
    say(stage='preflight-idle', active=bool(c.get('active')), phase=c.get('phase'),
        can_start=c.get('can_start'), can_recover=c.get('can_recover'),
        recovery_required=c.get('recovery_required'), assistant_ready=c.get('assistant_ready'),
        storage_confirmed=c.get('storage_confirmed'))
    if c.get('active'):
        return 'an evaluation is active'
    if c.get('phase') == 'recovery-failed':
        return 'assistant recovery failed; recovery is required'
    if c.get('recovery_required') is True or c.get('can_recover') is True:
        return 'host workload requires recovery before deployment'
    if c.get('assistant_ready') is False:
        return 'assistant is not ready'
    if c.get('storage_confirmed') is False:
        return 'persistent storage is not confirmed'
    res_refusal, res_info = workload_recovery_refusal()
    say(stage='preflight-workload', **res_info, ok=res_refusal is None)
    if res_refusal:
        return res_refusal
    if c.get('can_start') is False and not res_info.get('pending_reboot_recovery'):
        return c.get('model_blocked_reason') or 'campaign start is blocked; host workload or assistant is not ready'
    refusal = campaign_model_refusal()
    say(stage='preflight-model', ok=refusal is None)
    if refusal:
        return refusal
    code, out = openclaw_version()
    refusal = host_pin_refusal(ARGS['openclaw_host_version'], code, out)
    say(stage='preflight-openclaw', pin=ARGS['openclaw_host_version'], reported=re.findall(r'\d{4}\.\d+\.\d+', out or ''), ok=refusal is None)
    if refusal:
        return refusal
    code, out, err = installer('state')
    ok = bool(out and out.get('current') == ARGS['expect_before'])
    say(stage='preflight-tree', matches_expected_before=ok, files=out and out.get('files'),
        current=out and out.get('current'), expected=ARGS['expect_before'], error=None if out else err)
    if not ok:
        return 'installed runtime is not the receipt\'s expected pre-update version'
    return None

def desktop_pids():
    p = subprocess.run(['pgrep', '-f', '^python3 /usr/local/bin/argos desktop$'], capture_output=True, text=True)
    return [int(x) for x in p.stdout.split()]

def restart_desktop():
    pids = desktop_pids()
    assert len(pids) == 1, f'expected one desktop process, found {pids}'
    pid = pids[0]
    env = dict(e.split(b'=', 1) for e in open(f'/proc/{pid}/environ', 'rb').read().split(b'\x00') if b'=' in e)
    env = {k.decode(): v.decode() for k, v in env.items()}
    old_mtime = SESSION.stat().st_mtime if SESSION.exists() else 0
    os.kill(pid, signal.SIGTERM)
    for _ in range(120):
        if not pathlib.Path(f'/proc/{pid}').exists():
            break
        time.sleep(1)
    else:
        raise SystemExit('desktop did not stop within 120 s; left running (no kill)')
    time.sleep(3)
    subprocess.Popen(['/usr/local/bin/argos', 'desktop'], env=env, cwd=str(HOME), start_new_session=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(120):
        time.sleep(2)
        try:
            if SESSION.exists() and SESSION.stat().st_mtime > old_mtime and campaign() is not None:
                return True
        except Exception:
            pass
    raise SystemExit('desktop did not come back within 240 s')
'''

PREFLIGHT = r'''
refusal = preflight_checks()
say(stage='preflight', ok=refusal is None, reason=refusal)
if refusal:
    raise SystemExit('preflight refused: ' + refusal)
'''

APPLY = r'''
import base64
refusal = preflight_checks()
if refusal:
    raise SystemExit('refused before any change: ' + refusal)
say(stage='preflight', ok=True)
staging = pathlib.Path(ARGS['state']) / 'staging'
data = base64.b64decode(ARGS['bundle_b64'])
tmp = pathlib.Path('/tmp/argos-bundle-' + ARGS['stamp'])
tmp.write_bytes(data)
subprocess.run(['sudo', '-n', 'install', '-d', '-m', '0700', '-o', 'root', '-g', 'root', '/' + ARGS['state'], '/' + ARGS['state'] + '/staging'], check=True)
subprocess.run(['sudo', '-n', 'install', '-m', '0600', '-o', 'root', '-g', 'root', str(tmp), '/' + ARGS['state'] + '/staging/bundle-' + ARGS['bundle_sha256'][:16] + '.tar'], check=True)
tmp.unlink()
ARGS['tree'] = '/' + ARGS['tree'] if not ARGS['tree'].startswith('/') else ARGS['tree']
ARGS['state'] = '/' + ARGS['state'] if not ARGS['state'].startswith('/') else ARGS['state']
code, out, err = installer('apply')
say(stage='installed', code=code, out=out, err=err)
if code != 0:
    raise SystemExit('apply failed; the old runtime is untouched')
restart_desktop()
say(stage='desktop-restarted', phase=campaign().get('phase'))
'''

ROLLBACK = r'''
ARGS['tree'] = '/' + ARGS['tree'] if not ARGS['tree'].startswith('/') else ARGS['tree']
ARGS['state'] = '/' + ARGS['state'] if not ARGS['state'].startswith('/') else ARGS['state']
code, out, err = installer('rollback')
say(stage='rolled-back', code=code, out=out, err=err)
if code == 0:
    restart_desktop()
    say(stage='desktop-restarted-on-old-runtime', phase=campaign().get('phase'))
'''

HEALTH = r'''
ARGS['tree'] = '/' + ARGS['tree'] if not ARGS['tree'].startswith('/') else ARGS['tree']
ARGS['state'] = '/' + ARGS['state'] if not ARGS['state'].startswith('/') else ARGS['state']
code, out, err = installer('state')
say(stage='tree', matches_bundle=bool(out and out.get('current') == ARGS['expect_after']), files=out and out.get('files'))
assert out and out.get('current') == ARGS['expect_after'], 'installed tree is not the bundle'
for path in ('/match.js', '/match.css', '/api/proctor-match/recent'):
    status, body = api(path)
    say(stage='route', path=path, status=status, bytes=len(body))
deadline = time.time() + 1200
while time.time() < deadline:
    c = campaign()
    # The first admitted host workload may be what records recovery of a
    # quarantined reservation from a previous kernel boot. The start handler
    # independently verifies readiness and persistent storage, so waiting for
    # can_start here would deadlock before that safe admission can occur.
    if c.get('assistant_ready') and not c.get('active'):
        break
    time.sleep(10)
else:
    raise SystemExit('assistant did not become ready in 20 minutes: ' + json.dumps({k: c.get(k) for k in ('phase', 'assistant_phase', 'failure_code', 'message')}))
say(stage='assistant-ready', model=c.get('model'))
payload = {
    'owner_task': (
        'Runtime update health check only. Run exactly one fresh quick-suite baseline evaluation on the '
        'fixed current model and settings. Log that run, then audit after the log. Do not edit, adopt, or change '
        'instructions, model, prompt, configuration, memory, or production. Do not run another evaluation. '
        'This is runtime health evidence, not a capability experiment.'
    ),
    'success_criteria': (
        'One complete quick-suite baseline run with host-verified metadata; a host-verified log receipt '
        'for that run ID; and a passed audit after the log. No edits or adoption. Report the practice score '
        'without a capability claim.'
    ),
    'measurement_suite': 'quick',
    'evaluation_limit': 1,
}
status, body = api('/api/proctor-campaign/start', payload, timeout=30)
say(stage='evaluation-started', status=status)
deadline = time.time() + 1200
while time.time() < deadline:
    time.sleep(15)
    c = campaign()
    if not c.get('active'):
        break
else:
    raise SystemExit('health campaign still active after 20 minutes')
result = c.get('result') or {}
say(stage='evaluation-finished', phase=c.get('phase'), failure_code=c.get('failure_code'),
    failure_stage=result.get('failure_stage'), status=result.get('status'), message=c.get('message'),
    result_keys=sorted(result)[:12])
ids = (result.get('campaign') or {}).get('saved_evaluation_ids') or []
campaign_result = result.get('campaign') or {}
missing = campaign_result.get('missing') or []
# A task campaign requires paired baselines and an explicit comparison before
# it can claim completion. Runtime health is narrower: accept exactly one
# host-verified, logged evaluation followed by a passed audit, while keeping
# the campaign's incomplete label and missing improvement evidence visible.
health_only_missing = {
    'two distinct saved baseline evaluations',
    'an explicit comparison of two saved baselines',
}
ok = (
    bool(result) and c.get('assistant_ready') is True and not c.get('active') and
    not c.get('failure_code') and len(ids) == 1 and
    # A near-perfect quick score leaves no room for a gain, so the runtime ends the campaign early.
    # On December 28, 2026 that healthy ending failed this check and the update was rolled back.
    campaign_result.get('outcome') in {'no_change_audited', 'no_room_for_a_gain'} and
    campaign_result.get('audit_status') == 'verified' and
    set(missing).issubset(health_only_missing) and
    result.get('status') in {'completed', 'incomplete'}
)
say(stage='health', ok=bool(ok), saved_evaluations=len(ids), status=result.get('status'),
    outcome=campaign_result.get('outcome'),
    audit_status=campaign_result.get('audit_status'), missing=missing)
if not ok:
    raise SystemExit('health check failed')
code, out, err = installer('finalize')
say(stage='finalized', code=code, out=out)
'''


STEPS = {'preflight': PREFLIGHT, 'apply': APPLY, 'health': HEALTH, 'rollback': ROLLBACK}


def script_for(step, receipt, stamp):
    """The remote script for one step. Refuses locally, before contacting Toronado, when it can."""
    body = STEPS[step]
    # preflight is read-only, so it may check an unverified receipt; every change needs a verified one.
    if step != 'preflight' and receipt.get('verified') is not True:
        raise SystemExit('receipt is not verified; refusing')
    pin = receipt.get('openclaw_host_version')
    if step in ('preflight', 'apply') and not pin:
        raise SystemExit('receipt has no openclaw_host_version (built before the host-pin check); rebuild it')
    args = dict(installer=ru.INSTALLER, tree=ru.TREE, state=ru.STATE, prefix=ru.PREFIX, stamp=stamp,
                bundle_sha256=receipt['bundle_sha256'], expect_before=receipt['expect_before'],
                expect_after=receipt['expect_after'], openclaw_host_version=pin)
    if step == 'apply':
        args['bundle_b64'] = base64.b64encode((ROOT / receipt['file']).read_bytes()).decode()
    return 'ARGS = ' + json.dumps(args) + '\n' + ru.PIN_CHECK + COMMON + body


def run(step, receipt_path, stamp):
    receipt = json.loads(pathlib.Path(receipt_path).read_text())
    script = script_for(step, receipt, stamp)
    (ROOT / 'probes').mkdir(exist_ok=True)
    path = ROOT / 'probes' / f'{step}-{stamp}.py'
    path.write_text(script)
    p = subprocess.run([sys.executable, '-I', str(remote_helper()), str(path)], capture_output=True, text=True)
    sys.stdout.write(p.stdout)
    if p.returncode:
        sys.stdout.write(p.stderr[-1500:])
    return p.returncode


if __name__ == '__main__':
    raise SystemExit(run(sys.argv[1], sys.argv[2], sys.argv[3]))
