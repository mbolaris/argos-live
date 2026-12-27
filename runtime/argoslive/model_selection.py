"""Reviewed local model selection with private crash recovery and startup rollback."""
import copy
import json
import os
import secrets
import time

from . import catalog, model_verify, starter, storage
from .lab import Controller as Workload
from .pull_jobs import read_json, write_json


def paths(home):
    return (storage.safe_local(home / '.config/argos-live/state.json'),
            storage.safe_local(home / '.openclaw/openclaw.json'),
            storage.safe_local(home / '.config/argos-live/model-selection.json'))


def selected_config(config, tag):
    """Select a row without erasing its owner-tuned reasoning/generation settings."""
    candidate = copy.deepcopy(config)
    provider = candidate['models']['providers']['ollama']
    rows = provider['models']
    matches = [row for row in rows if row.get('id') == tag]
    if len(matches) > 1 or not rows:
        raise ValueError('Model metadata needs review before selection')
    if not matches:
        row = copy.deepcopy(rows[0])
        row.update(id=tag, name=tag, input=['text'], reasoning=False)
        # A new model must not inherit another model's native generation controls.
        row.pop('params', None)
        rows.append(row)
    candidate['agents']['defaults']['model']['primary'] = 'ollama/' + tag
    return candidate


def when_unread(action, attempts=50, delay=.02):
    """Windows refuses to replace or delete a file another thread is reading; wait for the reader."""
    for remaining in range(attempts - 1, -1, -1):
        try:
            return action()
        except PermissionError:
            if os.name != 'nt' or not remaining:
                raise
            time.sleep(delay)


def replace_raw(path, raw):
    path = storage.safe_local(path)
    temporary = path.parent / ('.selection-' + secrets.token_hex(16))
    try:
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
        when_unread(lambda: os.replace(temporary, path))
        if os.name != 'nt':
            descriptor = os.open(path.parent, os.O_RDONLY)
            try:
                os.fsync(descriptor)
            finally:
                os.close(descriptor)
    finally:
        temporary.unlink(missing_ok=True)


def finish_journal(path):
    when_unread(path.unlink)
    if os.name != 'nt':
        descriptor = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(descriptor)
        finally:
            os.close(descriptor)


def acknowledge_selection(home, tag):
    """Record a completed owner model switch in the instruction journal.

    The instruction audit fails when evaluation settings differ from the ones the
    journal recorded; an owner switch made through this reviewed path is intended.
    Best effort: if recording fails, the audit reports the change and the owner
    can acknowledge it with `python3 -m argoslive.instruction_changes`.
    """
    try:
        from . import instruction_changes
        instruction_changes.acknowledge_configuration(
            home, f'Owner model selection: {tag}', source='model-selection')
    except Exception:  # Never undo a completed switch over a journal note.
        return False
    return True


def rollback_path(home):
    if not home:
        return None
    return storage.safe_local(home / '.config/argos-live/model-rollback.json')


def can_restore_previous(home):
    """Can the previous model selection be restored safely?"""
    if not home:
        return False, None
    rb = rollback_path(home)
    if not rb or not rb.exists():
        return False, None
    try:
        data = read_json(rb)
        if data.get('schema') != 'argos-model-rollback/1':
            return False, None
        state_path, config_path, _ = paths(home)
        # Verify no external owner edits have modified current files
        if (state_path.read_bytes() != data['raw_current']['state'].encode() or
                config_path.read_bytes() != data['raw_current']['config'].encode()):
            return False, None
        return True, data.get('previous_tag')
    except (OSError, ValueError, TypeError, KeyError):
        return False, None


def keep_current(home):
    """Confirm current model selection and discard the rollback journal."""
    if not home:
        return False
    rb = rollback_path(home)
    if rb and rb.exists():
        try:
            rb.unlink()
            return True
        except OSError:
            pass
    return False


def restore(home):
    """A pending switch is rolled back on next desktop launch, never replayed."""
    state, config, journal = paths(home)
    if not journal.exists():
        return False
    value = read_json(journal)
    if value.get('schema') != 'argos-model-selection/1':
        raise ValueError('Selection recovery requires review')
    for path, key in ((state, 'state'), (config, 'config')):
        current = read_json(path)
        if path.read_bytes() not in (value['raw'][key].encode(), value['candidate'][key].encode()):
            raise ValueError('Owner edits prevent automatic selection rollback')
    for path, key in ((config, 'config'), (state, 'state')):
        replace_raw(path, value['raw'][key].encode())
    finish_journal(journal)
    return True


class Controller(Workload):
    budget_seconds = 1500

    def __init__(self, startup, *, verify=model_verify.verify, **options):
        super().__init__(startup, **options)
        self.verify = verify
        self.tag = None
        self.previous = None
        self.is_restoring = False
        self.recovery_blocked = False

    def start(self, *, tag, _delegated=False):
        if not isinstance(tag, str) or not any(e['tag'] == tag for e in catalog.load()['models']):
            raise ValueError('Choose an exact reviewed model')
        with self.startup.lock, self.lock:
            if self.closed or (self.startup.lab_active and not _delegated):
                raise ValueError('Another desktop workload is active')
            self.tag = tag
            self.is_restoring = False
            self.recovery_blocked = False
            return super().start(_delegated=_delegated)

    def start_restore(self, *, _delegated=False):
        home = getattr(self.startup, 'home', None)
        allowed, prev_tag = can_restore_previous(home)
        if not allowed or not prev_tag:
            raise ValueError('Previous model selection is not available for restoration or files were edited')
        with self.startup.lock, self.lock:
            if self.closed or (self.startup.lab_active and not _delegated):
                raise ValueError('Another desktop workload is active')
            self.tag = prev_tag
            self.is_restoring = True
            self.recovery_blocked = False
            return super().start(_delegated=_delegated)

    def wait_stopped(self):
        deadline = time.monotonic() + 180
        while self.startup.snapshot()['active']:
            if time.monotonic() >= deadline:
                raise ValueError('Assistant resources were not released')
            time.sleep(.1)

    def wait_ready(self):
        deadline = time.monotonic() + 900
        while True:
            value = self.startup.snapshot()
            if value['phase'] == 'ready' and value['model_reply_verified']:
                return
            if self.cancel_event.is_set() or value['phase'] in ('failed', 'stopped') or time.monotonic() >= deadline:
                raise ValueError('Selected assistant did not become ready')
            time.sleep(.1)

    def execute_restore(self):
        home = getattr(self.startup, 'home', None)
        if not home:
            raise ValueError('Startup home is required for restoration')
        rb = rollback_path(home)
        if not rb or not rb.exists():
            raise ValueError('No rollback transaction found')
        data = read_json(rb)
        if data.get('schema') != 'argos-model-rollback/1':
            raise ValueError('Invalid rollback transaction schema')
        state_path, config_path, journal = paths(home)
        if journal.exists():
            raise ValueError('An unfinished selection requires recovery')

        raw_current = data['raw_current']
        raw_prev = data['raw_previous']
        if (state_path.read_bytes() != raw_current['state'].encode('utf-8') or
                config_path.read_bytes() != raw_current['config'].encode('utf-8')):
            raise ValueError('Owner edits prevent automatic model restoration')

        # Write crash journal before modifying files
        write_json(journal, {
            'schema': 'argos-model-selection/1',
            'before': {'state': read_json(state_path), 'config': read_json(config_path)},
            'after': {'state': json.loads(raw_prev['state']), 'config': json.loads(raw_prev['config'])},
            'raw': {'state': raw_current['state'], 'config': raw_current['config']},
            'candidate': {'state': raw_prev['state'], 'config': raw_prev['config']},
        })
        try:
            self.report('stopping')
            self.startup.stop()
            self.wait_stopped()

            if (state_path.read_bytes() != raw_current['state'].encode('utf-8') or
                    config_path.read_bytes() != raw_current['config'].encode('utf-8')):
                raise ValueError('Configuration changed during shutdown')

            replace_raw(config_path, raw_prev['config'].encode('utf-8'))
            replace_raw(state_path, raw_prev['state'].encode('utf-8'))

            self.report('starting')
            with self.startup.lock:
                self.startup.start(_reserved=True)
                self.startup.chat_claimed = True
            self.wait_ready()

            if (state_path.read_bytes() != raw_prev['state'].encode('utf-8') or
                    config_path.read_bytes() != raw_prev['config'].encode('utf-8')):
                raise ValueError('Configuration changed during startup')

            finish_journal(journal)
            acknowledge_selection(home, data.get('previous_tag'))
            try:
                rb.unlink(missing_ok=True)
            except OSError:
                pass
            self.resume = False
            return 'completed'
        except Exception:
            self.report('restoring')
            try:
                self.startup.stop()
                self.wait_stopped()
                restore(home)
            except Exception:
                self.resume = False
                self.recovery_blocked = True
                raise
            return 'cancelled' if self.cancel_event.is_set() else 'rolled-back'

    def execute(self):
        if self.is_restoring:
            return self.execute_restore()
        # Validates the existing conversation policy before any configuration edit.
        self.startup.resolve_source(self.startup.home)
        state_path, config_path, journal = paths(self.startup.home)
        if journal.exists():
            raise ValueError('An unfinished selection requires recovery')
        before = {'state': read_json(state_path), 'config': read_json(config_path)}
        raw = {'state': state_path.read_bytes().decode('utf-8'), 'config': config_path.read_bytes().decode('utf-8')}
        if before['config'].get('agents', {}).get('list'):
            raise ValueError('Multi-agent profiles require separate model review')
        self.previous = before['state']['model']
        self.model = self.tag
        entry = next(e for e in catalog.load()['models'] if e['tag'] == self.tag)
        if 'text' not in entry['capabilities'] or entry['context_tokens'] < 32768:
            raise ValueError('Model does not support this conversation profile')
        self.report('verifying')
        if self.tag == starter.TAG:
            starter.read_only(starter.ROOT)
            kind = 'bundled'
        else:
            target = storage.validate_configured(before['state'])
            self.verify(target, entry, cancel=self.cancel_event)
            kind = 'managed'
        if self.cancel_event.is_set():
            return 'cancelled'
        after = copy.deepcopy(before)
        after['state'].update(model=self.tag, model_source=kind)
        after['config'] = selected_config(before['config'], self.tag)
        # Complete owner-only journal reaches durable storage before either file.
        candidate = {key: raw[key] if value == before[key] else json.dumps(value, sort_keys=True, indent=2) + '\n'
                     for key, value in after.items()}
        write_json(journal, {'schema': 'argos-model-selection/1', 'before': before, 'after': after,
                            'raw': raw, 'candidate': candidate})
        try:
            if state_path.read_bytes() != raw['state'].encode() or config_path.read_bytes() != raw['config'].encode():
                raise ValueError('Configuration changed during review')
            replace_raw(config_path, candidate['config'].encode())
            replace_raw(state_path, candidate['state'].encode())
            self.report('starting')
            with self.startup.lock:
                self.startup.start(_reserved=True)
                self.startup.chat_claimed = True
            self.wait_ready()
            # Do not commit across concurrent external edits.
            if read_json(state_path) != after['state'] or read_json(config_path) != after['config']:
                raise ValueError('Configuration changed during startup')
            if self.previous and self.previous != self.tag:
                home = getattr(self.startup, 'home', None)
                if home:
                    write_json(rollback_path(home), {
                        'schema': 'argos-model-rollback/1',
                        'previous_tag': self.previous,
                        'current_tag': self.tag,
                        'raw_previous': raw,
                        'raw_current': candidate,
                        'timestamp': time.time(),
                    })
            finish_journal(journal)
            acknowledge_selection(self.startup.home, self.tag)
            self.resume = False
            return 'completed'
        except Exception:
            self.report('restoring')
            try:
                self.startup.stop()
                self.wait_stopped()
                restore(self.startup.home)
            except Exception:
                self.resume = False
                self.recovery_blocked = True
                raise
            return 'cancelled' if self.cancel_event.is_set() else 'rolled-back'

    def restore_previous(self):
        """Restore the previous model using the saved rollback transaction."""
        return self.start_restore()

    def keep_current(self):
        """Acknowledge and keep the current model, removing rollback record."""
        home = getattr(self.startup, 'home', None)
        return keep_current(home)

    def snapshot(self):
        snap = super().snapshot()
        home = getattr(self.startup, 'home', None)
        allowed, prev_tag = can_restore_previous(home)
        snap['rollback_available'] = allowed
        snap['previous_model'] = prev_tag
        return snap

    def failure_outcome(self):
        return 'recovery-blocked' if self.recovery_blocked else super().failure_outcome()
