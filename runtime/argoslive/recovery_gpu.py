"""Bounded NVIDIA evidence for an idle compute device with an existing desktop."""
import os
import re
import xml.etree.ElementTree as ET

RESIDUAL_MIB = 256
GRAPHICS_MIB = 1536
UUID = re.compile(r'GPU-[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}')


def _mib(text):
    match = re.fullmatch(r'([0-9]{1,10}) MiB', text or '')
    if not match:
        raise ValueError('gpu-memory-unavailable')
    return int(match[1])


def parse_xml(raw):
    """Copy only UUIDs, memory and typed PIDs; never process names or raw XML."""
    if not isinstance(raw, bytes) or len(raw) > 1024**2 or b'<!ENTITY' in raw:
        raise ValueError('gpu-xml-invalid')
    try:
        root = ET.fromstring(raw)
        devices = root.findall('gpu')
        if root.tag != 'nvidia_smi_log' or not 1 <= len(devices) <= 16:
            raise ValueError('gpu-topology-invalid')
        rows = []
        for device in devices:
            uuid = device.findtext('uuid')
            if not isinstance(uuid, str) or not UUID.fullmatch(uuid):
                raise ValueError('gpu-uuid-invalid')
            node = device.find('processes')
            if node is None or (node.text or '').strip() or len(node) > 1024:
                raise ValueError('gpu-process-list-unavailable')
            processes = []
            for process in node:
                pid = process.findtext('pid')
                kind = process.findtext('type')
                if process.tag != 'process_info' or not re.fullmatch(r'[0-9]{1,10}', pid or '') or int(pid) <= 1:
                    raise ValueError('gpu-process-invalid')
                if kind not in {'G', 'C', 'C+G', 'M', 'M+C', 'M+C+G', 'O'}:
                    raise ValueError('gpu-process-kind-unavailable')
                processes.append({'pid': int(pid), 'type': kind,
                                  'used_mib': _mib(process.findtext('used_memory'))})
            if len({p['pid'] for p in processes}) != len(processes):
                raise ValueError('gpu-process-duplicate')
            rows.append({'uuid': uuid, 'used_mib': _mib(device.findtext('fb_memory_usage/used')),
                         'processes': processes})
        if len({row['uuid'] for row in rows}) != len(rows):
            raise ValueError('gpu-uuid-duplicate')
        return rows
    except (ET.ParseError, TypeError, AttributeError) as exc:
        raise ValueError('gpu-xml-invalid') from exc


def _memory(part):
    if part.get('returncode') != 0:
        raise ValueError('gpu-query-failed')
    rows = {}
    for line in part.get('output', '').splitlines():
        uuid, amount = (x.strip() for x in line.split(','))
        if not UUID.fullmatch(uuid) or uuid in rows or not re.fullmatch(r'[0-9]{1,10}', amount):
            raise ValueError('gpu-memory-invalid')
        rows[uuid] = int(amount)
    if not 1 <= len(rows) <= 16:
        raise ValueError('gpu-topology-invalid')
    return rows


def verify(value, *, baseline=None, before=None, current=None, owner_uid=None):
    """No caller-set limits. Graphics are accountable only across the same births."""
    try:
        if value['compute'].get('returncode') != 0 or value['compute'].get('output', '').strip():
            raise ValueError('gpu-compute-not-empty')
        memory = _memory(value['memory'])
        detail = value['detail']
        if detail.get('returncode') != 0:
            raise ValueError('gpu-detail-unavailable')
        devices = detail['gpus']
        if not isinstance(devices, list) or len(devices) != len(memory) or {x['uuid'] for x in devices} != set(memory):
            raise ValueError('gpu-topology-mismatch')
        # Validate normalized evidence as well as the real XML producer. This
        # prevents a malformed recorded/fixture object from weakening the gate.
        seen = set()
        facts = []
        if owner_uid is None:
            owner_uid = getattr(os, 'getuid', lambda: None)()
        for device in devices:
            uuid = device['uuid']
            if uuid in seen or type(device['used_mib']) is not int or device['used_mib'] < 0:
                raise ValueError('gpu-detail-invalid')
            seen.add(uuid)
            processes = device['processes']
            if not isinstance(processes, list) or len(processes) > 1024:
                raise ValueError('gpu-process-list-unavailable')
            seen_pids = set()
            graphics = 0
            for process in processes:
                pid, amount = process['pid'], process['used_mib']
                if (type(pid) is not int or pid <= 1 or pid in seen_pids or
                        type(amount) is not int or amount < 0 or process['type'] != 'G'):
                    raise ValueError('gpu-non-graphics-or-invalid-process')
                seen_pids.add(pid)
                # Even a small graphics context needs birth evidence. A process
                # name, recycled PID or newly created context is not authority.
                old = (before or {}).get(pid)
                now = (current or {}).get(pid)
                if (not old or not now or old.get('pid') != pid or now.get('pid') != pid or
                        old.get('state') not in ('R', 'S', 'D', 'T', 't', 'I', 'W', 'P', 'K') or
                        now.get('state') not in ('R', 'S', 'D', 'T', 't', 'I', 'W', 'P', 'K') or
                        not isinstance(old.get('start_ticks'), str) or
                        not re.fullmatch(r'[0-9]{1,20}', old['start_ticks']) or
                        old.get('start_ticks') != now.get('start_ticks') or
                        type(old.get('uid')) is not int or type(now.get('uid')) is not int or
                        old.get('uid') != now.get('uid') or old.get('uid') not in (0, owner_uid)):
                    raise ValueError('gpu-graphics-birth-unverified')
                prior = (baseline or {}).get('detail', {})
                prior_devices = prior.get('gpus', []) if prior.get('returncode') == 0 else []
                prior_ids = {x['uuid'] for x in prior_devices}
                if (len(prior_ids) != len(prior_devices) or prior_ids != set(memory) or
                        set(_memory(baseline['memory'])) != set(memory) or not any(
                        x['uuid'] == uuid and any(p.get('pid') == pid and p.get('type') == 'G'
                                                 for p in x.get('processes', [])) for x in prior_devices)):
                    raise ValueError('gpu-graphics-context-not-preexisting')
                graphics += amount
            if graphics > GRAPHICS_MIB:
                raise ValueError('gpu-graphics-cap-exceeded')
            total = max(memory[uuid], device['used_mib'])
            # Do not let double-counted or inconsistent process memory hide an
            # unaccounted allocation. Both observations must cover the sum.
            if graphics > min(memory[uuid], device['used_mib']):
                raise ValueError('gpu-graphics-accounting-inconsistent')
            residual = total - graphics
            if residual > RESIDUAL_MIB:
                raise ValueError('gpu-unexplained-memory')
            facts.append({'uuid': uuid, 'used_mib': total, 'graphics_mib': graphics,
                          'residual_mib': residual, 'graphics_pids': sorted(seen_pids)})
        return {'passed': True, 'reason': 'verified-idle-compute', 'gpus': facts,
                'residual_limit_mib': RESIDUAL_MIB, 'graphics_limit_mib': GRAPHICS_MIB}
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        reason = str(exc) if type(exc) is ValueError and re.fullmatch(r'gpu-[a-z-]+', str(exc)) else 'gpu-evidence-invalid'
        return {'passed': False, 'reason': reason}
