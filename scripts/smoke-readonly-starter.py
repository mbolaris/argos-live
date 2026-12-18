#!/usr/bin/env python3
"""Hosted CI integration: real pinned Ollama on an unwritable public seed."""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'runtime'))
from argoslive import starter
from argoslive.bench_speed import placement
from argoslive.private_files import allocation_diagnostics, cpu_only_allocations
from argoslive.storage import safe_local

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--ollama', required=True, type=Path)
parser.add_argument('--seed', required=True, type=Path)
args = parser.parse_args()
seed = safe_local(args.seed.absolute())
scratch = safe_local(Path(os.environ.get('RUNNER_TEMP', '/missing')).absolute())
if (os.environ.get('GITHUB_ACTIONS') != 'true' or
        os.environ.get('RUNNER_ENVIRONMENT') != 'github-hosted' or
        scratch not in seed.parents or not seed.is_dir() or os.geteuid() == 0):
    raise SystemExit('Read-only fixture preparation requires an unprivileged hosted CI scratch directory')
starter.verify(seed)
files = [safe_local(path) for path in seed.rglob('*')]
for path in files:
    path.chmod(0o555 if path.is_dir() else 0o444)
seed.chmod(0o555)
def snapshot():
    return {str(path.relative_to(seed)): (path.stat().st_size, path.stat().st_mtime_ns)
            for path in seed.rglob('*') if path.is_file()}
before = snapshot()
started = time.monotonic()
# Request-level num_gpu=0 alone does not establish the daemon's backend on
# every hosted runner. Use the same explicit CPU fixture as native-chat.
with tempfile.TemporaryDirectory(prefix='argos-starter-diagnostics-', dir=scratch) as logs:
    log = Path(logs) / '.argos-daemon-lease' / 'ollama.log'
    with starter.serve(seed, executable=args.ollama.absolute(),
                       llm_library='cpu_avx2', disable_vulkan=True,
                       lease_store=logs) as client:
        client.timeout = 120
        answer = client.generate(starter.TAG, 'Say hello in one short sentence.',
                                 # CPU acceptance must request CPU explicitly;
                                 # Ollama otherwise chooses placement dynamically.
                                 # This affects only the hosted public fixture.
                                 options={'num_ctx': 2048, 'num_predict': 16, 'temperature': 0, 'seed': 1,
                                          'num_gpu': 0},
                                 think=False, keep_alive='5m')
        if not answer['text'].strip() or answer['final'].get('eval_count', 0) <= 0:
            raise SystemExit('Read-only starter did not produce a measured reply')
        observed = placement(client.ps()['models'], starter.TAG)
        evidence = 'ps'
        if observed['mode'] != 'CPU':
            # On AMX-capable runners Ollama counts CPU AMX weight buffers in size_vram.
            allocations = allocation_diagnostics(log)
            if not cpu_only_allocations(allocations):
                details = {'observed': observed, 'allocations': allocations}
                raise SystemExit('CPU inference was not established: ' + json.dumps(details))
            evidence = 'allocation_log'
        client.unload(starter.TAG)
if snapshot() != before:
    raise SystemExit('Read-only seed file inventory or metadata changed')
identity = starter.verify(seed)
print(json.dumps({'schema': 'argos-readonly-starter-smoke/1', **identity,
                  'elapsed_seconds': time.monotonic() - started, 'backend': 'CPU',
                  'cpu_evidence': evidence,
                  'seed_unchanged': True, 'weights_copied': False,
                  'requested_gpu_layers': 0,
                  'source_access': 'unwritable to unprivileged CI user',
                  'physical_acceptance': False}, indent=2))
