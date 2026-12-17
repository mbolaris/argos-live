#!/usr/bin/env python3
"""Measure local model runtime on Toronado: identity, placement, cold load vs warm inference.

Loopback Ollama only (11435 archive gateway, 11436 model-SSD lab). Nothing is pulled or
deleted. Before each trial, every model loaded on either gateway is unloaded with
keep_alive=0 so only one server holds GPU memory. "Cold" here means not resident in
Ollama; the GGUF may still be in the OS page cache, which an unprivileged user cannot drop.
The page-cache state is recorded so cold-disk and cold-cache loads are not confused.

Conditions:
  cold         nothing loaded, then a fixed prompt
  warm         same model already loaded, same prompt
  after:<m>    load <m> first (on its own gateway), then the target: the evicting load
               that preceded the December 13 timeout
"""
import argparse
import datetime as dt
import json
from pathlib import Path
import re
import subprocess
import threading
import time
import urllib.request

GATEWAYS = {'archive': 'http://127.0.0.1:11435', 'lab': 'http://127.0.0.1:11436'}
PROMPT = ('A household has 40 L of gasoline and a generator that burns 0.45 L per hour at loads up to 750 W. '
          'The loads are a 300 W oxygen concentrator, a 120 W refrigerator and a 150 W freezer. '
          'How many hours can all three run, and what is the single most important safety rule for '
          'the generator? Answer in under 120 words.')


def call(base, path, body=None, timeout=900):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(base + '/api/' + path, data=data,
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.load(response)


def loaded(base):
    try:
        return call(base, 'ps', timeout=10).get('models', [])
    except OSError:
        return []


def unload_everything():
    for base in GATEWAYS.values():
        for model in loaded(base):
            call(base, 'generate', {'model': model['name'], 'keep_alive': 0}, timeout=120)
    deadline = time.time() + 120
    while time.time() < deadline and any(loaded(base) for base in GATEWAYS.values()):
        time.sleep(1)


def meminfo():
    values = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, rest = line.split(':', 1)
        values[key] = int(rest.split()[0]) * 1024
    return values


def gpu_used():
    try:
        out = subprocess.check_output(['nvidia-smi', '--query-gpu=memory.used,memory.total',
                                       '--format=csv,noheader,nounits'], text=True, timeout=10)
        used, total = (int(x) for x in out.strip().splitlines()[0].split(','))
        return used * 1024 * 1024, total * 1024 * 1024
    except (OSError, subprocess.SubprocessError, ValueError):
        return None, None


def ollama_rss():
    total = 0
    for proc in Path('/proc').iterdir():
        if not proc.name.isdigit():
            continue
        try:
            if b'ollama' not in (proc / 'cmdline').read_bytes():
                continue
            for line in (proc / 'status').read_text().splitlines():
                if line.startswith('VmRSS:'):
                    total += int(line.split()[1]) * 1024
        except OSError:
            continue
    return total


class Sampler(threading.Thread):
    def __init__(self, interval=0.5):
        super().__init__(daemon=True)
        self.interval, self.stop_flag = interval, threading.Event()
        self.peak = {'gpu_used_bytes': 0, 'ram_used_bytes': 0, 'ollama_rss_bytes': 0}

    def run(self):
        while not self.stop_flag.is_set():
            gpu, _ = gpu_used()
            info = meminfo()
            sample = {'gpu_used_bytes': gpu or 0,
                      'ram_used_bytes': info['MemTotal'] - info['MemAvailable'],
                      'ollama_rss_bytes': ollama_rss()}
            for key, value in sample.items():
                self.peak[key] = max(self.peak[key], value)
            self.stop_flag.wait(self.interval)


def blob_paths(base, model):
    show = call(base, 'show', {'model': model}, timeout=60)
    return show, re.findall(r'^FROM (\S+)$', show.get('modelfile', ''), re.M)


def page_cache_fraction(paths):
    """Fraction of the model's GGUF pages resident in the OS page cache, via mincore(2)."""
    import ctypes
    import mmap
    import os
    libc = ctypes.CDLL(None, use_errno=True)
    page = mmap.PAGESIZE
    resident = total = 0
    try:
        for path in paths:
            size = os.path.getsize(path)
            if not size:
                continue
            fd = os.open(path, os.O_RDONLY)
            try:
                # Private copy-on-write mapping: never written, so it only reports page-cache state.
                mapped = mmap.mmap(fd, size, access=mmap.ACCESS_COPY)
                try:
                    pages = (size + page - 1) // page
                    vec = (ctypes.c_ubyte * pages)()
                    anchor = ctypes.c_char.from_buffer(mapped)
                    rc = libc.mincore(ctypes.c_void_p(ctypes.addressof(anchor)), ctypes.c_size_t(size), vec)
                    del anchor
                    if rc != 0:
                        return None
                    resident += sum(1 for b in vec if b & 1)
                    total += pages
                finally:
                    mapped.close()
            finally:
                os.close(fd)
        return round(resident / total, 3) if total else None
    except (OSError, ValueError, BufferError):
        return None


def generate(base, model, num_ctx):
    body = {'model': model, 'prompt': PROMPT, 'stream': True, 'keep_alive': '10m',
            'options': {'temperature': 0, 'seed': 1, 'num_predict': 384, 'num_ctx': num_ctx}}
    request = urllib.request.Request(base + '/api/generate', data=json.dumps(body).encode(),
                                     headers={'Content-Type': 'application/json'})
    start = time.monotonic()
    first_token = first_visible = None
    text, final = [], {}
    with urllib.request.urlopen(request, timeout=1800) as response:
        for raw in response:
            chunk = json.loads(raw)
            now = time.monotonic() - start
            if (chunk.get('response') or chunk.get('thinking')) and first_token is None:
                first_token = now
            if chunk.get('response') and first_visible is None:
                first_visible = now
            text.append(chunk.get('response', ''))
            if chunk.get('done'):
                final = chunk
    wall = time.monotonic() - start
    ns = 1e9
    eval_count, eval_ns = final.get('eval_count', 0), final.get('eval_duration', 0)
    prompt_count, prompt_ns = final.get('prompt_eval_count', 0), final.get('prompt_eval_duration', 0)
    return {
        'wall_s': round(wall, 3),
        'load_s': round(final.get('load_duration', 0) / ns, 3),
        'time_to_first_token_s': None if first_token is None else round(first_token, 3),
        'time_to_first_visible_token_s': None if first_visible is None else round(first_visible, 3),
        'prompt_tokens': prompt_count,
        'prompt_tokens_per_s': round(prompt_count / (prompt_ns / ns), 2) if prompt_ns else None,
        'output_tokens': eval_count,
        'output_tokens_per_s': round(eval_count / (eval_ns / ns), 2) if eval_ns else None,
        'done_reason': final.get('done_reason'),
        'answer_chars': len(''.join(text)),
    }


def trial(gateway, model, condition, num_ctx):
    base = GATEWAYS[gateway]
    unload_everything() if condition != 'warm' else None
    if condition.startswith('after:'):
        other_gateway, other_model = condition.split(':', 1)[1].split('=', 1)
        call(GATEWAYS[other_gateway], 'generate', {'model': other_model, 'prompt': 'ok', 'keep_alive': '10m',
                                                    'options': {'num_predict': 1, 'num_ctx': num_ctx}})
        if other_gateway != gateway:
            # Separate servers do not share eviction: release the GPU as the archive server would.
            call(GATEWAYS[other_gateway], 'generate', {'model': other_model, 'keep_alive': 0})
    _, paths = blob_paths(base, model)
    cache_before = page_cache_fraction(paths)
    sampler = Sampler()
    sampler.start()
    try:
        result = generate(base, model, num_ctx)
    finally:
        sampler.stop_flag.set()
        sampler.join(timeout=5)
    ps = [m for m in loaded(base) if m['name'] == model]
    placement = {}
    if ps:
        size, vram = ps[0].get('size', 0), ps[0].get('size_vram', 0)
        placement = {'loaded_size_bytes': size, 'size_vram_bytes': vram,
                     'gpu_fraction': round(vram / size, 3) if size else None,
                     'context_length': ps[0].get('context_length'), 'runner': ps[0].get('runner'),
                     'digest': ps[0].get('digest')}
    other = {name: [m['name'] for m in loaded(url)] for name, url in GATEWAYS.items() if url != base}
    return {'condition': condition, 'gateway': gateway, 'model': model, 'page_cache_fraction_before': cache_before,
            **result, 'placement': placement, 'peak': sampler.peak, 'models_loaded_on_other_gateways': other}


def identity(gateway, model):
    base = GATEWAYS[gateway]
    show, paths = blob_paths(base, model)
    tags = {m['name']: m for m in call(base, 'tags', timeout=30)['models']}
    info = show.get('model_info', {})
    return {'gateway': gateway, 'base_url': base, 'model': model,
            'digest': tags.get(model, {}).get('digest'), 'size_bytes': tags.get(model, {}).get('size'),
            'details': show.get('details'), 'capabilities': show.get('capabilities'),
            'trained_context_length': next((v for k, v in info.items() if k.endswith('.context_length')), None),
            'ollama_version': call(base, 'version', timeout=10).get('version'), 'blob_paths': paths}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--target', action='append', required=True, help='gateway=model, e.g. lab=nemotron-3.5-super:120b')
    parser.add_argument('--conditions', default='cold,warm,cold,warm,cold,warm',
                        help='comma list of cold, warm, after:<gateway>=<model>')
    parser.add_argument('--num-ctx', type=int, default=32768)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit(f'output exists: {args.output}')
    _, total_gpu = gpu_used()
    report = {'started': dt.datetime.now(dt.timezone.utc).isoformat(), 'prompt': PROMPT, 'num_ctx': args.num_ctx,
              'host_ram_bytes': meminfo()['MemTotal'], 'gpu_total_bytes': total_gpu,
              'note': 'cold = not resident in Ollama; see page_cache_fraction_before for OS cache state',
              'targets': []}
    for target in args.target:
        gateway, model = target.split('=', 1)
        entry = {'identity': identity(gateway, model), 'trials': []}
        report['targets'].append(entry)
        for condition in args.conditions.split(','):
            try:
                entry['trials'].append(trial(gateway, model, condition.strip(), args.num_ctx))
            except Exception as exc:  # keep failed trials in the record
                entry['trials'].append({'condition': condition, 'error': f'{type(exc).__name__}: {exc}'})
            print(json.dumps({'model': model, **{k: entry['trials'][-1].get(k) for k in
                  ('condition', 'load_s', 'time_to_first_token_s', 'output_tokens_per_s', 'wall_s', 'error')}}),
                  flush=True)
    unload_everything()
    report['finished'] = dt.datetime.now(dt.timezone.utc).isoformat()
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
    print(json.dumps({'status': 'written', 'output': str(args.output)}))


if __name__ == '__main__':
    main()
