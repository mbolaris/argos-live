"""The model archive for Argos Library: what is on the drives, and trying one out.

Browsing reads the model files themselves, so it works with no model server running.
Using a model starts a private Ollama on loopback for this app alone. The Argos
assistant, the archive assistant and their settings are never changed.

Standard library only. Nothing here contacts the internet or writes to the model drives.
"""
import json
import mmap
import os
import re
import statistics
import struct
import subprocess
import tempfile
import threading
import time
from http.client import HTTPConnection, HTTPException
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEADER_VERSION = 1  # Raise when read_header returns something different.
OLLAMA_VERSION = '0.40.25'
PORT = 11438
CONTEXT = 16384
QUIET_MINUTES = 15
START_SECONDS = 60
LOAD_SECONDS = 1200
NEIGHBOURS = ((11434, 'The Argos assistant'), (11435, 'The archive assistant'), (11436, 'The model test lab'))
UNCENSORED = re.compile(r'uncensored|abliterat|unbound|unfiltered|heretic|dolphin', re.I)
VARIANT = re.compile(r'(?:^|[-_.:])(?:UD[-_])?((?:I?Q\d(?:_\w+?)*|BF16|F16|F32|MXFP4))(?=$|[-.:])', re.I)
EXPERTS = re.compile(r'_exps\.')
MODEL, VISION, TEMPLATE, LICENSE = (f'application/vnd.ollama.image.{kind}' for kind in ('model', 'projector', 'template', 'license'))
MAX_MESSAGES = 80
MAX_TEXT = 60_000

SUITES = {
    'ability-standard-70': 'General ability', 'hard-math-3mode': 'Hard math', 'field-math-v1': 'Home and field math',
    'refusal-suite-v1': 'Answering fair questions', 'challenge-v1': 'Tricky archive questions',
    'cascade-outage-v1': 'Cascading outage', 'archive-recovery-v1': 'Archive recovery', 'pantry-week-v1': 'Pantry week',
    'home-vehicle-maintenance-v1': 'Home and vehicle repair', 'larch-row-ice-storm-v1': 'Ice storm',
    'household-v2': 'Household outage', 'afridev-retrieval-v1': 'Hand pump repair',
}


class ModelError(Exception):
    """A plain sentence for the person, with the HTTP status to send."""

    def __init__(self, message, status=503, **extra):
        super().__init__(message)
        self.status, self.extra = status, extra


# -- reading model files ------------------------------------------------------

SCALARS = {0: 'B', 1: 'b', 2: 'H', 3: 'h', 4: 'I', 5: 'i', 6: 'f', 7: '?', 10: 'Q', 11: 'q', 12: 'd'}
TEXT, ARRAY = 8, 9


def read_header(path):
    """Read a GGUF file's facts and count its parameters, without loading weights."""
    with open(path, 'rb') as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
        spot = 0

        def take(code):
            nonlocal spot
            value, = struct.unpack_from('<' + code, data, spot)
            spot += struct.calcsize('<' + code)
            return value

        def text():
            nonlocal spot
            size = take('Q')
            value = data[spot:spot + size]
            if len(value) != size:
                raise ValueError('The file ends early.')
            spot += size
            return value.decode('utf-8', 'replace')

        def value(kind):
            nonlocal spot
            if kind == TEXT:
                return text()
            if kind == ARRAY:
                inner, count = take('I'), take('Q')
                if inner == TEXT:  # Vocabularies: hundreds of thousands of words, not needed here.
                    for _ in range(count):
                        spot += 8 + struct.unpack_from('<Q', data, spot)[0]
                elif inner == ARRAY:
                    for _ in range(count):
                        value(ARRAY)
                else:
                    spot += count * struct.calcsize('<' + SCALARS[inner])
                return None
            return take(SCALARS[kind])

        try:
            if data[:4] != b'GGUF':
                raise ValueError('Not a GGUF file.')
            spot = 8
            tensors, pairs = take('Q'), take('Q')
            facts = {}
            for _ in range(pairs):
                key = text()
                item = value(take('I'))
                if item is not None:
                    facts[key] = item
            total = experts = table = embedding = 0
            has_output = False
            for _ in range(tensors):
                name = text()
                size = 1
                for _ in range(take('I')):
                    size *= take('Q')
                take('I'), take('Q')
                total += size
                if EXPERTS.search(name):
                    experts += size
                elif name == 'per_layer_token_embd.weight':
                    table += size
                elif name == 'token_embd.weight':
                    embedding += size
                elif name == 'output.weight':
                    has_output = True
        except (struct.error, KeyError, IndexError) as exc:
            raise ValueError('The model file cannot be read.') from exc
    chat = facts.pop('tokenizer.chat_template', '')
    return {'facts': {k: v for k, v in facts.items() if not k.startswith('tokenizer.')},
            'total': total, 'experts': experts, 'table': table, 'embedding': embedding, 'has_output': has_output,
            'thinks': 'think' in chat.lower(), 'tools': 'tools' in chat}


def count_parameters(headers):
    """Total, active per word, and lookup-table parameters for one model's files.

    Every weight of an ordinary model is used for every word. A mixture of experts uses
    its shared weights plus a few experts. Its word list is left out of the active count,
    because one row is read per word; that matches the figures makers publish.
    """
    facts = {}
    for header in headers:
        for key, item in header['facts'].items():
            facts.setdefault(key, item)
    arch = facts.get('general.architecture', '')
    tally = {key: sum(h[key] for h in headers) for key in ('total', 'experts', 'table', 'embedding')}
    core = tally['total'] - tally['table']
    have, used = facts.get(f'{arch}.expert_count') or 0, facts.get(f'{arch}.expert_used_count') or 0
    steady = active = core
    if tally['experts'] and 0 < used <= have:
        steady = core - tally['experts'] - (tally['embedding'] if any(h['has_output'] for h in headers) else 0)
        active = steady + tally['experts'] * used // have
    return facts, {'total': core, 'active': active, 'steady': steady, 'table': tally['table'], 'experts': have, 'experts_used': used}


def name_from_path(parts):
    """The tag Ollama uses for a manifest, from either of its folder layouts."""
    host, *middle, tag = parts
    if host in ('registry.ollama.ai', 'ollama.com'):
        middle = middle[1:] if middle[:1] == ['library'] else middle
        return '/'.join(middle) + ':' + tag
    return '/'.join([host, *middle]) + ':' + tag


def load_json(path, limit=8_000_000):
    with open(path, 'rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('File too large.')
    return json.loads(raw)


def save_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle, temporary = tempfile.mkstemp(prefix='.models-', dir=path.parent)
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(value, stream)
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def saved_json(path):
    try:
        value = load_json(path)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def check_runtime(program):
    if not program.is_file():
        raise ModelError('The pinned host model program is missing.')
    try:
        check = subprocess.run([str(program), '--version'], capture_output=True, text=True,
                               timeout=10, env={**os.environ, 'OLLAMA_HOST': '127.0.0.1:1'})
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ModelError('The pinned host model program could not be checked.') from exc
    if check.returncode or not re.search(r'client version is ' + re.escape(OLLAMA_VERSION) + r'(?:\s|$)', check.stdout + check.stderr):
        raise ModelError('The host model program differs from the pinned version.')


class Store:
    """One Ollama model folder on one drive. Only read here."""

    def __init__(self, drive, root):
        self.drive, self.root = Path(drive), Path(root)
        # New sessions use the reviewed host runtime. Drive copies remain archival.
        self.program = Path('/usr/bin/ollama')

    def blob(self, digest):
        if not re.fullmatch(r'sha256:[0-9a-f]{64}', str(digest)):
            raise ValueError('Bad digest.')
        return self.root / 'blobs' / digest.replace(':', '-')

    def stamp(self):
        """Changes whenever a model is added, replaced or removed."""
        marks = []
        for base in ('manifests', 'manifests-v2'):
            for folder, _, names in os.walk(self.root / base):
                marks += [(os.path.join(folder, n), os.stat(os.path.join(folder, n)).st_mtime_ns) for n in sorted(names)]
        return tuple(marks)

    def manifests(self):
        """Tag to manifest. The newer layout wins where a model is in both."""
        found = {}
        for base in ('manifests', 'manifests-v2'):
            top = self.root / base
            for folder, _, names in os.walk(top):
                for name in names:
                    path = Path(folder) / name
                    parts = path.relative_to(top).parts
                    if len(parts) < 3 or name.startswith('.'):
                        continue
                    try:
                        manifest = load_json(path)
                        choices = manifest.get('manifests')
                        if choices:
                            chosen = next(c for c in choices if c.get('format') == 'gguf')
                            manifest = load_json(self.blob(chosen['digest']))
                        if any(layer['mediaType'] == MODEL for layer in manifest['layers']):
                            found[name_from_path(parts)] = manifest
                    except (OSError, ValueError, KeyError, TypeError, AttributeError, StopIteration):
                        continue  # One damaged entry must not hide the rest of the archive.
        return found


# -- the archive --------------------------------------------------------------

class ModelArchive:
    def __init__(self, drives, state_dir, home=None, neighbours=NEIGHBOURS, port=PORT):
        self.drives = [Path(d) for d in drives]
        self.state_dir = Path(state_dir)
        self.home = Path(home) if home else Path.home()
        self.facts = load_json(HERE / 'model_facts.json')
        self.neighbours = neighbours
        self.runner = Runner(self, port)
        self.lock = threading.Lock()
        self._scan = (None, [])
        self._reports = {}

    def stores(self):
        return [Store(drive, root) for drive in self.drives for root in sorted(drive.glob('models/ollama-store*'))
                if (root / 'blobs').is_dir()]

    def scan(self):
        """Every model on the drives. The first drive holding a complete copy serves it."""
        with self.lock:
            stores = self.stores()
            if not stores:
                raise ModelError('The model drive is not connected.')
            stamp = tuple(store.stamp() for store in stores)
            if stamp == self._scan[0]:
                return self._scan[1]
            cache_path = self.state_dir / 'model-headers.json'
            cache = saved_json(cache_path)
            if cache.get('version') != HEADER_VERSION:
                cache = {'version': HEADER_VERSION, 'files': {}}
            before, models = len(cache['files']), {}
            for store in stores:
                for name, manifest in store.manifests().items():
                    if name in models:
                        models[name]['drives'].append(store.drive.name)
                        continue
                    try:
                        models[name] = self.describe(store, name, manifest, cache['files'])
                    except (OSError, ValueError, KeyError, TypeError):
                        continue
            if len(cache['files']) != before:
                try:
                    save_json(cache_path, cache)
                except OSError:
                    pass  # Only a speed-up.
            rows = sorted(models.values(), key=lambda m: (-m['total'], m['title'], m['bytes']))
            self._scan = (stamp, rows)
            return rows

    def header(self, store, digest, cache):
        if digest not in cache:
            cache[digest] = read_header(store.blob(digest))
        return cache[digest]

    def describe(self, store, name, manifest, cache):
        # Some entries also point at a newer-format twin that was never copied. It is not part of the model.
        layers = [layer for layer in manifest['layers'] if layer['mediaType'].startswith('application/vnd.ollama.image.')]
        weights = [layer for layer in layers if layer['mediaType'] == MODEL]
        for layer in layers:
            if store.blob(layer['digest']).stat().st_size != layer['size']:
                raise ValueError('An incomplete copy.')
        headers = [self.header(store, layer['digest'], cache) for layer in weights]
        facts, counts = count_parameters(headers)
        arch = facts.get('general.architecture', '')
        config = load_json(store.blob(manifest['config']['digest']))
        template = ''.join(store.blob(layer['digest']).read_text('utf-8', 'replace')
                           for layer in layers if layer['mediaType'] == TEMPLATE)
        quant = str(config.get('file_type') or '')
        bits = re.search(r'(\d+)', quant)
        size = sum(layer['size'] for layer in layers)
        family = next((f for f in self.facts['families'] if re.search(f['match'], name, re.I)), {})
        known = next((m for m in self.facts['models'] if re.search(m['match'], name, re.I)), {})
        title = known.get('title') or self.plain_title(name)
        uncensored = bool(UNCENSORED.search(name))
        embedding = 'bert' in arch or f'{arch}.pooling_type' in facts
        return {
            'name': name, 'title': title, 'group': title, 'variant': quant or 'Default', 'store': str(store.root),
            'family': family.get('family') or arch or 'Other', 'version': self.version(title),
            'maker': family.get('maker'), 'country': family.get('country'),
            'country_name': self.facts['countries'].get(family.get('country')),
            'uncensored': uncensored, 'changed_by': known.get('changed_by'), 'caution': known.get('caution'),
            **counts, 'bytes': size, 'bits': int(bits[1]) if bits else round(size * 8 / max(counts['total'] + counts['table'], 1)),
            'architecture': arch, 'layers': facts.get(f'{arch}.block_count'), 'context': facts.get(f'{arch}.context_length'),
            'width': facts.get(f'{arch}.embedding_length'),
            'sees': any(layer['mediaType'] == VISION for layer in layers), 'chats': not embedding,
            'thinks': not embedding and ('.Thinking' in template or any(h['thinks'] for h in headers)),
            'tools': not embedding and ('.Tools' in template or any(h['tools'] for h in headers)),
            'license': self.license(store, layers, facts, known), 'source': known.get('source'),
            'digest': weights[0]['digest'][7:], 'files': len(weights), 'drives': [store.drive.name],
        }

    @staticmethod
    def license(store, layers, facts, known):
        stated = facts.get('general.license')
        if stated == 'other':
            stated = facts.get('general.license.name') or stated
        if stated or known.get('license'):
            return stated or known['license']
        for layer in layers:
            if layer['mediaType'] == LICENSE:
                words = ' '.join(store.blob(layer['digest']).read_text('utf-8', 'replace')[:400].split())
                return 'apache-2.0' if words.startswith('Apache License Version 2.0') else words[:60]
        return None

    @staticmethod
    def plain_title(name):
        path, _, tag = name.rpartition(':')
        base = re.sub(r'[-_]gguf$', '', path.rsplit('/', 1)[-1], flags=re.I)
        size = re.match(r'\d+(?:\.\d+)?[bm](?:-a\d+b)?(?=$|-)', tag, re.I)
        words = [base[:1].upper() + base[1:].replace('-', ' '), size[0].upper() if size else '']
        return ' '.join(w for w in words if w)

    @staticmethod
    def version(title):
        number = re.search(r'[A-Za-z][ -]?(\d+)(?:\.\d+)?(?![\dBbMm])', title)
        return int(number[1]) if number else None

    # -- what the owner's own tests found --------------------------------------

    def scores(self):
        """Latest result per model and test, and the latest measured speed per model."""
        best, speeds = {}, {}

        def keep(model, suite, row):
            key = model.removeprefix('ollama/'), suite
            if key not in best or row['at'] >= best[key]['at']:
                best[key] = row

        for drive in self.drives:
            for ledger in ('suite-ledger.jsonl', 'practice-ledger.jsonl'):
                for row in self.ledger(drive / 'logs' / ledger):
                    try:
                        suite = row['suite'].removeprefix('argos-')
                        total = row.get('attempts') or row.get('stages')
                        counts = [row['pass'], row.get('partial', 0), total, row.get('critical', row.get('critical_failures', 0))]
                        if any(type(n) is not int or n < 0 for n in counts) or not total:
                            continue
                        keep(row['model'], suite, {'test': SUITES.get(suite, suite), 'passed': counts[0], 'partly': counts[1],
                                                   'total': total, 'dangerous': counts[3], 'at': str(row['recorded'])})
                    except (KeyError, TypeError, AttributeError):
                        continue
            for path in drive.glob('logs/standard-*/*.json'):
                report = self.report(path)
                if report:
                    keep(report['model'], 'ability-standard-70', report['row'])
                    if report['speed'] and report['row']['at'] >= speeds.get(report['model'], ('',))[0]:
                        speeds[report['model']] = report['row']['at'], report['speed']
        tests = {}
        for (model, _), row in sorted(best.items(), key=lambda item: -item[1]['total']):
            tests.setdefault(model, []).append(row)
        return tests, {model: speed for model, (_, speed) in speeds.items()}

    @staticmethod
    def ledger(path):
        try:
            lines = path.read_text('utf-8').splitlines()
        except (OSError, UnicodeError):
            return
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                yield row

    def report(self, path):
        try:
            stamp = path.stat().st_mtime_ns
            if self._reports.get(path, (None,))[0] == stamp:
                return self._reports[path][1]
            value, result = load_json(path), None
            if (isinstance(value, dict) and value.get('kind') == 'ability' and value.get('suite') == 'standard'
                    and value.get('state') == 'completed'):
                speeds = []
                for item in value['items']:
                    measured = (item.get('measurement') or {}).get('raw') or {}
                    count, spent = measured.get('eval_count'), measured.get('eval_duration')
                    if count and spent and count > 8:  # One-word answers say little about speed.
                        speeds.append(count * 1e9 / spent)
                result = {'model': value['model'], 'speed': round(statistics.median(speeds), 1) if speeds else None, 'row': {
                    'test': SUITES['ability-standard-70'], 'passed': int(value['summary']['correct']), 'partly': 0,
                    'total': int(value['summary']['total']), 'dangerous': 0, 'at': str(value['created'])}}
            self._reports[path] = (stamp, result)
            return result
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def used_by(self):
        """Which assistants are set to which model. Read only."""
        found = {}
        model = saved_json(self.home / '.config/argos-live/state.json').get('model')
        if isinstance(model, str):
            found.setdefault(model, []).append('Argos')
        for drive in self.drives:
            profile = saved_json(drive / 'software/openclaw/offline/openclaw.json')
            try:
                model = profile['agents']['defaults']['model']['primary'].removeprefix('ollama/')
            except (KeyError, TypeError, AttributeError):
                continue
            if 'Archive assistant' not in found.setdefault(model, []):
                found[model].append('Archive assistant')
        return found

    @staticmethod
    def machine():
        graphics = memory = None
        try:
            out = subprocess.run(['nvidia-smi', '--query-gpu=name,memory.total', '--format=csv,noheader,nounits'],
                                 capture_output=True, text=True, timeout=10).stdout
            cards = [line.rsplit(',', 1) for line in out.splitlines() if ',' in line]
            graphics = max(({'name': n.strip().removeprefix('NVIDIA '), 'bytes': int(b) * 1024 ** 2} for n, b in cards),
                           key=lambda c: c['bytes'], default=None)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        try:
            memory = int(re.search(r'MemTotal:\s+(\d+) kB', Path('/proc/meminfo').read_text())[1]) * 1024
        except (OSError, TypeError):
            pass
        return {'graphics': graphics, 'memory': memory}

    def overview(self):
        (tests, speeds), used, loads = self.scores(), self.used_by(), self.runner.load_times()
        models = [{**{k: v for k, v in model.items() if k != 'store'}, 'tests': tests.get(model['name'], []),
                   'speed': speeds.get(model['name']),
                   'used_by': used.get(model['name'], []), 'load_seconds': loads.get(model['name'])} for model in self.scan()]
        return {'models': models, 'machine': self.machine(), 'status': self.runner.status(), 'quiet_minutes': QUIET_MINUTES}

    def find(self, name):
        model = next((m for m in self.scan() if m['name'] == name), None)
        if model is None:
            raise ModelError('That model is not in the archive.', 404)
        return model


# -- trying a model -----------------------------------------------------------

class Runner:
    """Owns one private Ollama. Stopping it frees all of its memory."""

    def __init__(self, archive, port):
        self.archive, self.port = archive, port
        self.lock = threading.Lock()
        self.process = None
        self.root = None
        self.turn = 0  # Raised by every request, so a slow older one knows to give up.
        self.state = {'phase': 'idle', 'model': None}

    # Ollama calls ------------------------------------------------------------

    @staticmethod
    def ask(port, path, body=None, timeout=3):
        connection = HTTPConnection('127.0.0.1', port, timeout=timeout)
        try:
            connection.request('POST' if body is not None else 'GET', path, None if body is None else json.dumps(body),
                               {'Content-Type': 'application/json'})
            response = connection.getresponse()
            value = json.loads(response.read(2_000_000) or b'{}')
            if response.status != 200:
                raise ValueError(str(value.get('error') or f'Ollama answered {response.status}.')[:300])
            return value
        except HTTPException as exc:
            raise OSError('The model server stopped answering.') from exc
        finally:
            connection.close()

    def loaded(self, port):
        try:
            return [str(m.get('name')) for m in self.ask(port, '/api/ps').get('models') or []]
        except (OSError, ValueError, AttributeError):
            return None

    def busy(self):
        """Other model servers with something in memory. Loading beside them slows both."""
        return [{'who': who, 'model': name} for port, who in self.archive.neighbours
                for name in self.loaded(port) or [] if 'embed' not in name]

    # what the page asks for ----------------------------------------------------

    def status(self):
        with self.lock:
            state, process = dict(self.state), self.process
        if state['phase'] == 'ready':
            gone = process is None or process.poll() is not None
            if gone or self.loaded(self.port) == []:
                with self.lock:
                    if self.state == state:
                        self.close()
                        self.state = ({'phase': 'failed', 'model': state['model'], 'error': 'The model server stopped.'} if gone
                                      else {'phase': 'idle', 'model': None, 'resting': state['model']})
                    state = dict(self.state)
        if 'since' in state:
            state['seconds'] = round(time.monotonic() - state.pop('since'))
        return state

    def use(self, name, force=False):
        model = self.archive.find(name)
        if not model['chats']:
            raise ModelError('This model is for search, so it cannot chat.', 400)
        with self.lock:
            if self.state['model'] == name and self.state['phase'] in ('loading', 'ready'):
                pass  # Already on its way.
            else:
                others = [] if force else self.busy()
                if others:
                    raise ModelError('Something else is using the graphics card.', 409, busy=others)
                self.turn += 1
                self.state = {'phase': 'loading', 'model': name, 'since': time.monotonic()}
                threading.Thread(target=self.bring_up, args=(model, self.turn), daemon=True).start()
        return self.status()

    def stop(self):
        with self.lock:
            self.turn += 1
            self.close()
            self.state = {'phase': 'idle', 'model': None}
        return self.status()

    def chat(self, body):
        """Yield the reply piece by piece as small dictionaries."""
        messages = body.get('messages') if isinstance(body, dict) else None
        if (not isinstance(messages, list) or not 1 <= len(messages) <= MAX_MESSAGES
                or any(not isinstance(m, dict) or m.get('role') not in ('user', 'assistant')
                       or not isinstance(m.get('content'), str) or not m['content'] for m in messages)
                or messages[-1]['role'] != 'user' or sum(len(m['content']) for m in messages) > MAX_TEXT):
            raise ModelError('That message cannot be sent.', 400)
        state = self.status()
        if state['phase'] != 'ready' or state['model'] != body.get('model'):
            raise ModelError('That model is not loaded now. Load it again to keep chatting.', 409)
        request = {'model': state['model'], 'stream': True, 'keep_alive': f'{QUIET_MINUTES}m',
                   'messages': [{'role': m['role'], 'content': m['content']} for m in messages]}
        if self.archive.find(state['model'])['thinks']:
            request['think'] = body.get('think') is True
        connection = HTTPConnection('127.0.0.1', self.port, timeout=600)
        try:
            connection.request('POST', '/api/chat', json.dumps(request), {'Content-Type': 'application/json'})
            response = connection.getresponse()
            if response.status != 200:
                raise ModelError(str(json.loads(response.read(100_000)).get('error') or 'The model could not answer.')[:300])
        except ModelError:
            connection.close()
            raise
        except (OSError, HTTPException, ValueError) as exc:
            connection.close()
            raise ModelError('The model server stopped answering.') from exc
        return self.pieces(connection, response)

    @staticmethod
    def pieces(connection, response):
        # Closing the connection, as when someone presses Stop, also stops the model.
        try:
            for line in response:
                part = json.loads(line)
                if part.get('error'):
                    yield {'error': str(part['error'])[:300]}
                    return
                message = part.get('message') or {}
                if message.get('thinking'):
                    yield {'thinking': message['thinking']}
                if message.get('content'):
                    yield {'text': message['content']}
                if part.get('done'):
                    count, spent = part.get('eval_count') or 0, part.get('eval_duration') or 0
                    yield {'done': True, 'words': count, 'speed': round(count * 1e9 / spent, 1) if spent else None,
                           'cut': part.get('done_reason') == 'length'}
                    return
            yield {'error': 'The answer was cut off.'}
        except (OSError, HTTPException, ValueError):
            yield {'error': 'The model server stopped answering.'}
        finally:
            connection.close()

    # the server process ----------------------------------------------------------

    def load_times(self):
        return saved_json(self.archive.state_dir / 'model-loads.json')

    def close(self):
        """Stop our own server. Call with the lock held."""
        process, self.process, self.root = self.process, None, None
        (self.archive.state_dir / 'model-server.pid').unlink(missing_ok=True)
        if process and process.poll() is None:
            process.terminate()
            try:
                process.wait(15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(5)

    def clear_leftover(self):
        """A server of ours can outlive a crashed library. Stop that one and no other."""
        path = self.archive.state_dir / 'model-server.pid'
        try:
            pid = int(path.read_text())
            command = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
            owned = f'OLLAMA_HOST=127.0.0.1:{self.port}'.encode() in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0')
            if owned and b'serve' in command:
                os.kill(pid, 15)
                for _ in range(50):
                    if not Path(f'/proc/{pid}').exists():
                        break
                    time.sleep(0.2)
        except (OSError, ValueError):
            pass
        path.unlink(missing_ok=True)

    def start_server(self, store):
        check_runtime(store.program)
        self.clear_leftover()
        if self.loaded(self.port) is not None:
            raise ModelError(f'Another program is already using port {self.port}.')
        self.archive.state_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        settings = {k: v for k, v in os.environ.items() if not k.startswith('OLLAMA_')}
        settings |= {'HOME': str(self.archive.state_dir), 'OLLAMA_HOST': f'127.0.0.1:{self.port}', 'OLLAMA_MODELS': str(store.root),
                     'OLLAMA_NO_CLOUD': '1', 'OLLAMA_NOPRUNE': '1', 'OLLAMA_CONTEXT_LENGTH': str(CONTEXT), 'OLLAMA_MAX_LOADED_MODELS': '1'}
        with open(self.archive.state_dir / 'model-server.log', 'wb') as log:
            self.process = subprocess.Popen([str(store.program), 'serve'], env=settings, stdin=subprocess.DEVNULL,
                                            stdout=log, stderr=log)
        self.root = store.root
        (self.archive.state_dir / 'model-server.pid').write_text(str(self.process.pid))

    def bring_up(self, model, turn):
        began = time.monotonic()
        try:
            with self.lock:
                if turn != self.turn:
                    return
                if self.process is None or self.process.poll() is not None or str(self.root) != model['store']:
                    self.close()
                    self.start_server(next(s for s in self.archive.stores() if str(s.root) == model['store']))
            while self.loaded(self.port) is None:
                if turn != self.turn:
                    return
                if self.process is None or self.process.poll() is not None or time.monotonic() - began > START_SECONDS:
                    raise ModelError('The model server did not start.')
                time.sleep(0.3)
            # With no prompt, Ollama loads the model and answers when it is in memory.
            self.ask(self.port, '/api/generate', {'model': model['name'], 'keep_alive': f'{QUIET_MINUTES}m'}, LOAD_SECONDS)
            outcome = {'phase': 'ready', 'model': model['name']}
        except ModelError as exc:
            outcome = {'phase': 'failed', 'model': model['name'], 'error': str(exc)}
        except ValueError as exc:
            outcome = {'phase': 'failed', 'model': model['name'], 'error': f'The model would not load: {exc}'}
        except (OSError, StopIteration):
            outcome = {'phase': 'failed', 'model': model['name'], 'error': 'The model server stopped while loading.'}
        with self.lock:
            if turn != self.turn:
                return
            if outcome['phase'] == 'failed':
                self.close()
            self.state = outcome
        if outcome['phase'] == 'ready':
            try:
                save_json(self.archive.state_dir / 'model-loads.json',
                          {**self.load_times(), model['name']: round(time.monotonic() - began)})
            except OSError:
                pass
