"""Verified, owner-invoked recovery. Never unlink an OS lock or infer exit by age."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import secrets
import re
import signal
import subprocess
import time

from . import storage, workload
from .pull_jobs import read_json, write_json, worker_lock, WorkerBusy

MAX_RESETS = 2
IDLE_VRAM_MIB = 256


def spawn(home, role, command, **options):
    """Fence the spawn/register crash window with an unresolved launch intent."""
    root = storage.safe_local(Path(home) / '.local/state/argos-live/workload')
    reservation_path = root / 'reservation.json'
    intent_path = None
    if workload.current_boot_id() and reservation_path.exists():
        record = read_json(reservation_path)
        if record.get('state') == 'active':
            table = process_table()
            owner = table.get(record.get('pid'))
            ancestor, seen = os.getpid(), set()
            while ancestor in table and ancestor not in seen and ancestor != record.get('pid'):
                seen.add(ancestor)
                ancestor = table[ancestor]['ppid']
            if owner and ancestor == owner['pid']:
                if record.get('worker_identity') != {'boot_id': workload.current_boot_id(),
                                                    'start_ticks': owner['start_ticks']}:
                    raise ValueError('reservation-owner-unverified')
                directory = storage.safe_local(root / 'launches')
                directory.mkdir(mode=0o700, exist_ok=True)
                intent_path = directory / (secrets.token_hex(16) + '.json')
                intent = {'parent_id': record['id'], 'generation': record['generation'],
                          'role': role, 'state': 'prepared'}
                write_json(intent_path, intent)
    try:
        process = subprocess.Popen(command, **options)
    except OSError:
        if intent_path:
            write_json(intent_path, dict(intent, state='not-started'))
        raise
    if intent_path:
        try:
            try:
                if register_process(home, process.pid, role) is not True:
                    raise ValueError('launch-owner-no-longer-active')
                identity = workload.worker_identity(process.pid)
            except (OSError, ValueError):
                # A tiny worker can exit before /proc registration. Reap only
                # our Popen child, then independently prove group drainage.
                if process.poll() is None or not workload._process_group_drained(process.pid):
                    raise
                write_json(intent_path, dict(intent, state='exited-drained', pid=process.pid,
                                             returncode=process.returncode))
            else:
                write_json(intent_path, dict(intent, state='registered', pid=process.pid,
                                             worker_identity=identity))
        except BaseException:
            # Keep the unresolved intent. Normal caller cleanup is not entered
            # until this returns, so stop the exact newly launched process here.
            try:
                process.terminate()
                process.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                process.kill()
                process.wait(timeout=3)
            raise
    return process


def register_process(home, pid, role):
    """Record a birth-bound process launched by a live reservation's descendant."""
    if pid is None:
        return  # A test/launcher reporting failure before process creation.
    root = storage.safe_local(Path(home) / '.local/state/argos-live/workload')
    path = root / 'reservation.json'
    if not path.exists() or not workload.current_boot_id():
        return
    record = read_json(path)
    if record.get('state') != 'active':
        return
    table = process_table()
    owner = table.get(record.get('pid'))
    identity = record.get('worker_identity') or {}
    if not owner or identity != {'boot_id': workload.current_boot_id(), 'start_ticks': owner['start_ticks']}:
        raise ValueError('reservation-owner-unverified')
    ancestor, seen = os.getpid(), set()
    while ancestor in table and ancestor not in seen and ancestor != owner['pid']:
        seen.add(ancestor)
        ancestor = table[ancestor]['ppid']
    if ancestor != owner['pid']:
        return  # A separately owned assistant is not a campaign child.
    directory = storage.safe_local(root / 'processes')
    directory.mkdir(mode=0o700, exist_ok=True)
    process_identity = workload.worker_identity(pid)
    write_json(directory / f"{record['generation']}-{pid}-{process_identity['start_ticks']}.json",
               {'parent_id': record['id'], 'generation': record['generation'], 'pid': pid,
                'worker_identity': process_identity, 'role': role})
    return True


def successful_evaluation(home, run_id):
    """Reset the retry budget only after a durably validated complete run."""
    from .results import Store
    try:
        run = Store(Path(home) / '.local/share/argos-live/results').load(run_id)
    except (OSError, ValueError):
        return
    if run.get('state') == 'completed' and run.get('coverage', {}).get('complete') is True:
        write_json(Path(home) / '.local/state/argos-live/workload/soft-reset-counter.json',
                   {'consecutive': 0, 'successful_evaluation_id': run_id})


def successful_controller(home, reservation):
    """A child evaluation cannot replenish a failing controller's reset budget."""
    if reservation.get('state') != 'released':
        return
    try:
        turn = read_json(Path(home) / '.local/state/argos-live/workload/controller-turn.json')
        if ((turn.get('parent_id'), turn.get('generation')) !=
                (reservation.get('id'), reservation.get('generation')) or
                turn.get('ended') is not True or turn.get('uncertain') is not False):
            return
        tools = turn.get('tools') or []
        evaluated = [(i, x.get('result_id')) for i, x in enumerate(tools)
                     if x.get('kind') == 'evaluation' and x.get('state') == 'completed']
        if evaluated and any(i > evaluated[-1][0] and x.get('kind') == 'audit' and
                             x.get('passed') is True and x.get('status') == 'verified'
                             for i, x in enumerate(tools)):
            successful_evaluation(home, evaluated[-1][1])
    except (OSError, ValueError, TypeError, AttributeError):
        return


def level(record):
    if record.get('state') != 'quarantined':
        return None
    value = record.get('quarantine_level', 'soft_quarantine')
    return value if value in ('soft_quarantine', 'hard_quarantine') else 'hard_quarantine'


def process_table():
    """No argv, environment, tokens, or model text in forensic artifacts."""
    rows = {}
    for entry in Path('/proc').iterdir():
        if not entry.name.isdigit():
            continue
        try:
            fields = (entry / 'stat').read_text().rsplit(') ', 1)[1].split()
            rows[int(entry.name)] = dict(pid=int(entry.name), ppid=int(fields[1]),
                group=int(fields[2]), session=int(fields[3]), start_ticks=fields[19],
                state=fields[0], uid=entry.stat().st_uid)
        except (FileNotFoundError, ProcessLookupError):
            continue
    return rows


class LinuxHost:
    def desktop_api(self, home, action=None):
        from .desktop import session_url, process_identity, NoRedirect
        from .owned_ollama import owns_port
        from urllib.parse import urlsplit
        from urllib.request import build_opener, ProxyHandler, Request
        path = storage.safe_local(home / '.local/state/argos-live/desktop-session.json')
        info = path.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_nlink != 1:
            raise ValueError('desktop-session-not-private')
        value = read_json(path)
        origin, token = session_url(value)
        pid = value.get('pid')
        if (type(pid) is not int or pid <= 1 or Path(f'/proc/{pid}').stat().st_uid != os.getuid() or
                process_identity(pid) != value.get('process_start') or
                not owns_port(pid, urlsplit(origin).port)):
            raise ValueError('desktop-session-not-owned')
        suffix = '/api/startup' if action is None else '/api/startup/stop'
        request = Request(origin + suffix, headers={'X-Argos-Token': token},
                          data=None if action is None else b'')
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=3) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('desktop-response-too-large')
        status = json.loads(raw)
        if not isinstance(status, dict) or status.get('schema') != 'argos-startup/1':
            raise ValueError('desktop-response-unverified')
        return status

    def stop_services(self, home):
        # Use the existing owner controller for warm model unloading and owned
        # service teardown. Never infer ownership from a listening port alone.
        if not (home / '.local/state/argos-live/desktop-session.json').exists():
            return  # Headless recovery still must pass all process/GPU gates.
        status = self.desktop_api(home)
        if status.get('active') is True:
            self.desktop_api(home, 'stop')
        deadline = time.monotonic() + 35
        while time.monotonic() < deadline:
            status = self.desktop_api(home)
            if status.get('active') is False and status.get('phase') in ('idle', 'stopped', 'failed'):
                return
            time.sleep(.2)
        raise ValueError('owned-service-stop-timeout')

    def processes(self):
        return process_table()

    def gpu(self):
        values = {}
        for key, query in (('memory', '--query-gpu=uuid,memory.used'),
                           ('compute', '--query-compute-apps=pid')):
            try:
                p = subprocess.run(['nvidia-smi', query, '--format=csv,noheader,nounits'],
                                   capture_output=True, text=True, timeout=10)
                values[key] = {'returncode': p.returncode, 'output': p.stdout[:8192],
                               'stderr': p.stderr[:2048]}
            except (OSError, subprocess.TimeoutExpired):
                values[key] = {'error': 'unavailable-or-timeout'}
        from .recovery_gpu import parse_xml
        try:
            p = subprocess.run(['nvidia-smi', '-q', '-x'], capture_output=True, timeout=10)
            values['detail'] = {'returncode': p.returncode}
            if p.returncode == 0:
                values['detail']['gpus'] = parse_xml(p.stdout)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            values['detail'] = {'returncode': 1, 'error': 'gpu-detail-unavailable-or-invalid'}
        return values

    def terminate(self, targets):
        # Signal only the captured births, including descendants in new sessions.
        # Never kill a recycled PID or use process names as authority.
        for sig, grace in ((signal.SIGTERM, 3), (signal.SIGKILL, 3)):
            for pid, row in targets.items():
                try:
                    current = self.processes().get(pid)
                    if current and current['start_ticks'] == row['start_ticks']:
                        if current['uid'] != os.getuid() or pid in (1, os.getpid()):
                            raise ValueError('unsafe-process-target')
                        os.kill(pid, sig)
                except ProcessLookupError:
                    pass
            deadline = time.monotonic() + grace
            while time.monotonic() < deadline:
                if drained(targets, self.processes()):
                    return
                time.sleep(.1)

    def health(self, home):
        from .web.status import snapshot
        value = snapshot(home)
        if (value.get('assistant') == 'ready' and
                value.get('model_storage', {}).get('state') == 'available' and
                value.get('ollama', {}).get('reachable') is True):
            return True
        # Recreate only scoped owned services through their normal pin/lease/
        # storage checks. Existing listeners are never adopted or killed. The
        # probe leaves a clean idle runtime; desktop startup owns its next run.
        from .startup import source
        from .starter import backend_owned as backend
        from .owned_gateway import owned as gateway
        from .model_context import configured_context_tokens
        target, model = source(home)
        with backend(target, port=11434,
                     context_tokens=configured_context_tokens(home / '.openclaw/openclaw.json', model),
                     lease_store=home / '.local/state/argos-live', timeout=60) as client:
            with gateway(home, timeout=60):
                return bool(client.version())


def drained(targets, current):
    return not any(pid in current and current[pid]['start_ticks'] == row['start_ticks']
                   and current[pid]['state'] not in ('Z', 'X') for pid, row in targets.items())


def no_new_processes(before, after):
    # A worker can fork a new session during TERM handling. Its descendants
    # might no longer retain ancestry when the parent exits. Fail closed on
    # any new live same-user birth; never guess that an escaped CPU process is
    # harmless just because NVIDIA reports no compute work.
    return not any(row['state'] not in ('Z', 'X') and row['uid'] == os.getuid() and
                   (pid not in before or before[pid]['start_ticks'] != row['start_ticks'])
                   for pid, row in after.items())


def gpu_idle(value, *, baseline=None, before=None, current=None):
    if isinstance(value, dict) and 'detail' in value:
        from .recovery_gpu import verify
        return verify(value, baseline=baseline, before=before, current=current)['passed']
    try:
        memory, compute = value['memory'], value['compute']
        used = [int(x.strip()) for x in memory['output'].splitlines() if x.strip()]
        return (memory['returncode'] == compute['returncode'] == 0 and bool(used) and
                all(0 <= x <= IDLE_VRAM_MIB for x in used) and not compute['output'].strip())
    except (KeyError, TypeError, ValueError):
        return False


def targets_for(records, table, boot):
    targets = {}
    for record in records:
        pid, identity = record.get('pid'), record.get('worker_identity') or {}
        if type(pid) is not int or pid <= 1 or identity.get('boot_id') != boot:
            continue
        row = table.get(pid)
        if row and row['start_ticks'] == identity.get('start_ticks'):
            if row['uid'] != os.getuid() or pid == os.getpid():
                raise ValueError('unsafe-process-target')
            targets[pid] = row
    # Descendants and members of birth-verified dedicated sessions. Do not use
    # a dead leader's numeric group ID as authority over unrelated processes.
    changed = True
    while changed:
        changed = False
        sessions = {p for p, row in targets.items() if row['session'] == p}
        for pid, row in table.items():
            if pid not in targets and (row['ppid'] in targets or row['session'] in sessions):
                if row['uid'] != os.getuid() or pid in (1, os.getpid()):
                    raise ValueError('unsafe-process-target')
                targets[pid] = row
                changed = True
    return targets


def soft_reset(home, *, host=None):
    home = storage.safe_local(Path(home).resolve(strict=True))
    root = storage.safe_local(home / '.local/state/argos-live/workload')
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    host = host or LinuxHost()
    path = storage.safe_local(root / 'reservation.json')
    # Exclusion is held through snapshot, teardown, gates, receipt and commit.
    # Contention means an owner is still active; never kill it to steal its lock.
    with worker_lock(root), workload.child_lock(root):
        prior = read_json(path) if path.exists() else {}
        if prior.get('state') in (None, 'released'):
            return {'schema': 'argos-soft-reset/1', 'status': 'already_ready', 'gates': {}}
        boot = workload.current_boot_id()
        prior_boot = ((prior.get('worker_identity') or {}).get('boot_id') if
                      prior.get('quarantine_level') != 'hard_quarantine' else
                      prior.get('quarantine_boot_id', (prior.get('worker_identity') or {}).get('boot_id')))
        if (isinstance(boot, str) and workload.BOOT_ID_PATTERN.fullmatch(boot) and
                isinstance(prior_boot, str) and workload.BOOT_ID_PATTERN.fullmatch(prior_boot) and
                boot != prior_boot):
            return {'schema': 'argos-soft-reset/1', 'status': 'reboot_recovery_pending',
                    'failed_gate': 'use-normal-workload-admission', 'gates': {}}
        if level(prior) == 'hard_quarantine':
            return {'schema': 'argos-soft-reset/1', 'status': 'hard_quarantined',
                    'failed_gate': 'reboot-required', 'gates': {}}
        artifact_dir = storage.safe_local(root / 'recovery')
        artifact_dir.mkdir(mode=0o700, exist_ok=True)
        attempt = secrets.token_hex(16)
        snapshot_path = artifact_dir / (attempt + '-snapshot.json')
        receipt_path = artifact_dir / (attempt + '-receipt.json')
        receipt = {'schema': 'argos-soft-reset/1', 'id': attempt,
                   'reservation_id': prior.get('id'), 'generation': prior.get('generation'),
                   'created': datetime.now(timezone.utc).isoformat(), 'boot_id': boot,
                   'snapshot': str(snapshot_path), 'receipt': str(receipt_path), 'gates': {}}
        children = [read_json(p) for p in workload.child_root(root).glob('*.json')]
        children = [x for x in children if (x.get('parent_id'), x.get('generation')) ==
                    (prior.get('id'), prior.get('generation'))]
        worker_path = root / 'controller-worker.json'
        worker = read_json(worker_path) if worker_path.exists() else {}
        records = children[:]
        if prior.get('kind') in ('evaluation', 'proctor'):
            records.append(prior)
        if (worker.get('parent_id'), worker.get('generation')) == (prior.get('id'), prior.get('generation')):
            records.append(worker)
        registered = [read_json(p) for p in storage.safe_local(root / 'processes').glob('*.json')]
        registered = [row for row in registered if (row.get('parent_id'), row.get('generation')) ==
                      (prior.get('id'), prior.get('generation'))]
        records.extend(registered)
        launches = [read_json(p) for p in storage.safe_local(root / 'launches').glob('*.json')]
        launches = [row for row in launches if (row.get('parent_id'), row.get('generation')) ==
                    (prior.get('id'), prior.get('generation'))]
        # The reservation owner can be a desktop hosting unrelated chat. It is
        # never a kill target; an active orphan must have lost its owner first.
        table, before_gpu = host.processes(), host.gpu()
        write_json(snapshot_path, {'schema': 'argos-recovery-snapshot/1',
            'created': receipt['created'], 'boot_id': boot, 'reservation': prior,
            'children': [{k:v for k,v in row.items() if k != 'capability_sha256'} for row in children],
            'controller_worker': {k:v for k,v in worker.items() if k not in ('tools', 'session_key')},
            'registered_processes': registered,
            'launches': launches,
            'processes': list(table.values()), 'gpu': before_gpu})
        counter_path = root / 'soft-reset-counter.json'
        counter = read_json(counter_path) if counter_path.exists() else {}
        attempts = counter.get('consecutive', 0)
        gate = 'admission'
        try:
            if not boot or (prior.get('worker_identity') or {}).get('boot_id') != boot:
                raise ValueError('boot-boundary-unverified-use-normal-reboot-recovery')
            if any(not isinstance(row.get('id'), str) or not re.fullmatch('[a-f0-9]{32}', row['id'])
                   for row in [prior, *children]):
                raise ValueError('invalid-reservation-id')
            if prior.get('state') not in ('active', 'quarantined'):
                raise ValueError('unsupported-reservation-state')
            if prior.get('process_tracking') != 'journaled-launches/1':
                raise ValueError('legacy-process-provenance-unverified')
            if any(row.get('state') not in ('registered', 'not-started', 'exited-drained') for row in launches):
                raise ValueError('unresolved-process-launch')
            if prior.get('state') == 'active' and targets_for([prior], table, boot):
                raise ValueError('owner-still-alive')
            if type(attempts) is not int or not 0 <= attempts < MAX_RESETS:
                raise ValueError('consecutive-reset-limit')
            write_json(counter_path, {'consecutive': attempts + 1})
            # Persist escalation before any destructive work. A reset crash or
            # power loss cannot leave a retryable partially torn-down workload.
            prior.update(state='quarantined', quarantine_level='hard_quarantine',
                         quarantine_reason='soft-reset-interrupted', quarantine_boot_id=boot,
                         recovery_receipt=str(receipt_path))
            write_json(path, prior)
            if any(part.get('returncode') != 0 for part in before_gpu.values()) or not {'memory', 'compute'} <= set(before_gpu):
                gate = 'gpu'
                raise ValueError('gpu-diagnostics-unavailable')
            gate = 'process'
            host.stop_services(home)
            targets = targets_for(records, table, boot)
            host.terminate(targets)
            current = host.processes()
            if not drained(targets, current):
                raise ValueError('processes-still-alive')
            if not no_new_processes(table, current):
                raise ValueError('unproven-new-process-after-teardown')
            # Detached members of old dedicated worker sessions cannot be
            # signalled without birth evidence, but must still block recovery.
            worker_pids = {x.get('pid') for x in records if type(x.get('pid')) is int}
            if any(row['state'] not in ('Z', 'X') and
                   (row['session'] in worker_pids or row['group'] in worker_pids)
                   for row in current.values()):
                raise ValueError('unproven-orphan-process-group')
            receipt['gates'][gate] = True
            gate = 'gpu'
            after_gpu = host.gpu()
            receipt['gpu'] = after_gpu
            if 'detail' in after_gpu:
                from .recovery_gpu import verify
                receipt['gpu_verification'] = verify(after_gpu, baseline=before_gpu, before=table, current=current)
            if not gpu_idle(after_gpu, baseline=before_gpu, before=table, current=current):
                raise ValueError('gpu-not-verified-idle')
            receipt['gates'][gate] = True
            gate = 'lock_health'
            if not host.health(home):
                raise ValueError('runtime-not-healthy')
            receipt['gpu_after_health'] = host.gpu()
            after_health = host.processes()
            if 'detail' in receipt['gpu_after_health']:
                from .recovery_gpu import verify
                receipt['gpu_after_health_verification'] = verify(receipt['gpu_after_health'],
                    baseline=before_gpu, before=table, current=after_health)
            if not gpu_idle(receipt['gpu_after_health'], baseline=before_gpu, before=table, current=after_health):
                gate = 'gpu'
                raise ValueError('gpu-not-idle-after-health')
            if not no_new_processes(table, after_health):
                gate = 'process'
                raise ValueError('unproven-new-process-after-health')
            receipt['gates'][gate] = True
            receipt.update(status='ready', failed_gate=None)
            write_json(receipt_path, receipt)
            for child in children:
                child.update(state='released', recovery_reason='verified-soft-reset')
                write_json(root / 'child' / (child['id'] + '.json'), child)
            prior.update(state='released', phase='recovered-soft-reset',
                         quarantine_level=None, recovery_reason='verified-soft-reset')
            write_json(path, prior)
            return receipt
        except Exception as error:
            prior.update(state='quarantined', quarantine_level='hard_quarantine',
                         quarantine_reason='soft-reset-verification-failed', quarantine_boot_id=boot,
                         recovery_receipt=str(receipt_path))
            write_json(path, prior)
            receipt.update(status='hard_quarantined', failed_gate=gate,
                           error_type=type(error).__name__)
            receipt['reason'] = str(error) if type(error) is ValueError and re.fullmatch(
                '[a-z-]{1,96}', str(error)) else 'verification-error'
            receipt['gates'][gate] = False
            write_json(receipt_path, receipt)
            return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['soft-reset'])
    parser.add_argument('--home', type=Path, default=Path.home())
    args = parser.parse_args(argv)
    try:
        value = soft_reset(args.home)
    except WorkerBusy:
        value = {'schema': 'argos-soft-reset/1', 'status': 'busy', 'failed_gate': 'exclusion'}
    except (OSError, ValueError, TypeError):
        value = {'schema': 'argos-soft-reset/1', 'status': 'refused', 'failed_gate': 'diagnostics'}
    print(json.dumps(value, sort_keys=True))
    return 0 if value['status'] in ('ready', 'already_ready') else 1


if __name__ == '__main__':
    raise SystemExit(main())
