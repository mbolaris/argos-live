"""The Toronado runtime installer: apply, rollback and its refusals, on a throwaway tree."""
import hashlib, importlib.util, io, json, os, pathlib, sys, tarfile, tempfile, types, unittest

HERE = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'hands-off'
os.environ.setdefault('ARGOS_HANDS_OFF_DIR', tempfile.mkdtemp())
spec = importlib.util.spec_from_file_location('runtime_update', HERE / 'runtime_update.py')
ru = importlib.util.module_from_spec(spec); spec.loader.exec_module(ru)
sys.modules.setdefault('runtime_update', ru)  # apply_update imports it by name
spec = importlib.util.spec_from_file_location('apply_update', HERE / 'apply_update.py')
au = importlib.util.module_from_spec(spec); spec.loader.exec_module(au)


def bundle(files):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as t:
        for name, data in files.items():
            info = tarfile.TarInfo(ru.PREFIX + name); info.size = len(data); t.addfile(info, io.BytesIO(data))
    return out.getvalue()


def digest_of(files):
    return ru.digest({k: hashlib.sha256(v).hexdigest() for k, v in sorted(files.items())})


class InstallerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = pathlib.Path(self.tmp.name)
        self.old, self.new = {'a.py': b'old\n', 'b.py': b'same\n'}, {'a.py': b'new\n', 'b.py': b'same\n', 'c.py': b'added\n'}
        tree = self.root / ru.TREE; tree.mkdir(parents=True)
        for k, v in self.old.items():
            (tree / k).write_bytes(v)
        self.data = bundle(self.new)
        self.sha = hashlib.sha256(self.data).hexdigest()
        staging = self.root / ru.STATE / 'staging'; staging.mkdir(parents=True)
        (staging / f'bundle-{self.sha[:16]}.tar').write_bytes(self.data)
        self.common = dict(bundle_sha256=self.sha, expect_before=digest_of(self.old), expect_after=digest_of(self.new))

    def tearDown(self):
        self.tmp.cleanup()

    def run_it(self, action, stamp='t1', **over):
        return ru.run_installer(self.root, action=action, stamp=stamp, **{**self.common, **over})

    def test_apply_then_rollback_restores_the_old_tree(self):
        code, out, err = self.run_it('apply')
        self.assertEqual(code, 0, err); self.assertEqual(out['after'], self.common['expect_after'])
        self.assertEqual((self.root / ru.TREE / 'c.py').read_bytes(), b'added\n')
        code, out, err = self.run_it('rollback')
        self.assertEqual(code, 0, err); self.assertEqual(out['restored'], self.common['expect_before'])
        self.assertFalse((self.root / ru.TREE / 'c.py').exists())

    def test_refuses_wrong_hash_and_unexpected_installed_version(self):
        self.assertNotEqual(self.run_it('apply', bundle_sha256='0' * 64)[0], 0)
        (self.root / ru.TREE / 'a.py').write_bytes(b'tampered\n')
        self.assertNotEqual(self.run_it('apply')[0], 0)
        self.assertEqual((self.root / ru.TREE / 'a.py').read_bytes(), b'tampered\n')

    def test_refuses_a_path_that_escapes_the_tree(self):
        evil = bundle({'../../escape.py': b'x'}); sha = hashlib.sha256(evil).hexdigest()
        (self.root / ru.STATE / 'staging' / f'bundle-{sha[:16]}.tar').write_bytes(evil)
        self.assertNotEqual(self.run_it('apply', bundle_sha256=sha)[0], 0)
        self.assertEqual(list(self.root.rglob('escape.py')), [])


class HostPinTests(unittest.TestCase):
    """A bundle must name the OpenClaw version Toronado runs, and that is checked before any change."""

    def test_refusal_rule(self):
        self.assertIsNone(ru.host_pin_refusal('2026.11.3', 0, 'OpenClaw 2026.11.3 (a1b2c3)\n'))
        # November 18, 2026: bundle pinned 2026.10.8, Toronado ran 2026.11.3.
        reason = ru.host_pin_refusal('2026.10.8', 0, 'OpenClaw 2026.11.3 (a1b2c3)\n')
        self.assertIn('2026.10.8', reason); self.assertIn('2026.11.3', reason)
        self.assertIn('failed', ru.host_pin_refusal('2026.11.3', 127, ''))
        self.assertIn('no OpenClaw host pin', ru.host_pin_refusal(None, 0, 'OpenClaw 2026.11.3'))
        self.assertIn('no version', ru.host_pin_refusal('2026.11.3', 0, 'garbled'))

    def test_locate_finds_the_commit_for_an_installed_tree(self):
        head = ru.git('rev-list', '-1', 'HEAD', '--', 'runtime/argoslive')
        found, scanned = ru.locate(ru.digest(ru.manifest_of(ru.tree_tar(head))), per_ref=2)
        self.assertGreater(scanned, 0)
        self.assertIn(head, [f['commit'] for f in found])
        self.assertEqual(ru.locate('0' * 64, per_ref=2)[0], [])

    def test_head_runtime_pin_matches_image_pin(self):
        host, image = ru.pins_at('HEAD')
        self.assertTrue(host)
        self.assertEqual(host, image)


class PreflightTests(unittest.TestCase):
    RECEIPT = {'verified': True, 'file': 'unused.tar', 'bundle_sha256': 'a' * 64, 'expect_before': 'b' * 64,
               'expect_after': 'c' * 64, 'openclaw_host_version': '2026.11.3'}

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = pathlib.Path(tmp.name)

    def remote(self, step='preflight', receipt=None, *, active=False, reported='OpenClaw 2026.11.3 (x)',
               current=None, campaign_extra=None, reservation=None, boot_id=None,
               model_refusal=None):
        """Load a step's remote script with Toronado stubbed out; return (namespace, calls, body)."""
        receipt = dict(self.RECEIPT if receipt is None else receipt)
        if step == 'apply':
            receipt['file'] = 'bundle-test.tar'; (ru.ROOT / receipt['file']).write_bytes(b'tar')
        script = au.script_for(step, receipt, 'test1')
        compile(script, step, 'exec')  # the whole remote script must at least parse
        body = au.STEPS[step]
        ns, calls = {}, []
        exec(compile(script[:-len(body)], 'setup', 'exec'), ns)  # ARGS, pin rule and helpers only
        fake_home = self.root / 'home'
        res_file = fake_home / '.local/state/argos-live/workload/reservation.json'
        res_file.parent.mkdir(parents=True, exist_ok=True)
        if reservation is not None:
            res_file.write_text(json.dumps(reservation))
        elif res_file.exists():
            res_file.unlink()
        ns['HOME'] = fake_home
        if boot_id is not None:
            fake_boot = self.root / 'boot_id'
            fake_boot.write_text(boot_id + '\n')
            orig_path = ns['pathlib'].Path
            class BootAwarePath(type(pathlib.Path())):
                def __new__(cls, *args, **kwargs):
                    if args == ('/proc/sys/kernel/random/boot_id',):
                        return fake_boot
                    return orig_path(*args, **kwargs)
            ns['pathlib'] = type(ns['pathlib'])('pathlib')
            for attr in dir(pathlib):
                if not attr.startswith('__'):
                    setattr(ns['pathlib'], attr, getattr(pathlib, attr))
            ns['pathlib'].Path = BootAwarePath
        ns['say'] = lambda **v: calls.append(('say', v))
        campaign_payload = {'active': active, 'phase': 'idle', **(campaign_extra or {})}
        ns['campaign'] = lambda: calls.append(('campaign',)) or dict(campaign_payload)
        ns['real_campaign_model_refusal'] = ns['campaign_model_refusal']
        ns['campaign_model_refusal'] = lambda: calls.append(('model',)) or model_refusal
        ns['openclaw_version'] = lambda: calls.append(('openclaw',)) or (0, reported)
        ns['installer'] = lambda action, **e: calls.append(('installer', action)) or (
            0, {'current': current or receipt['expect_before'], 'files': 3}, '')
        return ns, calls, body

    def test_preflight_passes_when_pin_and_tree_match(self):
        ns, calls, _ = self.remote()
        self.assertIsNone(ns['preflight_checks']())
        self.assertIn(('installer', 'state'), calls)

    def test_preflight_refuses_version_mismatch_before_touching_the_tree(self):
        ns, calls, _ = self.remote(receipt={**self.RECEIPT, 'openclaw_host_version': '2026.10.8'})
        reason = ns['preflight_checks']()
        self.assertIn('2026.10.8', reason)
        self.assertNotIn(('installer', 'state'), calls)

    def test_preflight_refuses_active_evaluation_and_unexpected_tree(self):
        ns, calls, _ = self.remote(active=True)
        self.assertIn('evaluation is active', ns['preflight_checks']())
        self.assertNotIn(('openclaw',), calls)
        ns, calls, _ = self.remote(current='d' * 64)
        self.assertIn('expected pre-update version', ns['preflight_checks']())

    def test_apply_stops_before_staging_on_a_pin_mismatch(self):
        ns, calls, body = self.remote('apply', {**self.RECEIPT, 'openclaw_host_version': '2026.10.8'})
        ns['subprocess'] = None  # any staging, install or restart call would fail loudly
        with self.assertRaises(SystemExit) as stop:
            exec(compile(body, 'apply', 'exec'), ns)
        self.assertIn('refused before any change', str(stop.exception))
        self.assertEqual([c for c in calls if c[0] == 'installer'], [])

    def health(self, **campaign):
        """Run the whole health step against a finished campaign; return its verdict and installer calls."""
        result = {'outcome': 'no_change_audited', 'audit_status': 'verified', 'missing': [],
                  'saved_evaluation_ids': ['a' * 32], **campaign}
        ns, calls, body = self.remote('health', current=self.RECEIPT['expect_after'], campaign_extra={
            'assistant_ready': True, 'phase': 'completed', 'result': {'status': 'completed', 'campaign': result}})
        ns['api'] = lambda *args, **kwargs: (200, b'{}')
        ns['time'] = types.SimpleNamespace(time=lambda: 0, sleep=lambda seconds: None)
        try:
            exec(compile(body, 'health', 'exec'), ns)
            failed = False
        except SystemExit:
            failed = True
        return failed, [c[1] for c in calls if c[0] == 'installer']

    def test_health_accepts_a_logged_and_audited_run_however_the_campaign_ends(self):
        for outcome in ('no_change_audited', 'no_room_for_a_gain'):
            with self.subTest(outcome=outcome):
                self.assertEqual(self.health(outcome=outcome), (False, ['state', 'finalize']))

    def test_health_still_refuses_incomplete_evidence_after_an_early_stop(self):
        for change in ({'audit_status': None}, {'saved_evaluation_ids': []}, {'saved_evaluation_ids': ['a' * 32, 'b' * 32]},
                       {'missing': ['host-verified log receipts for every saved evaluation']}, {'outcome': 'kept'}):
            with self.subTest(change=change):
                self.assertEqual(self.health(**{'outcome': 'no_room_for_a_gain', **change}), (True, ['state']))

    def test_local_refusals_need_no_toronado_contact(self):
        with self.assertRaises(SystemExit):
            au.script_for('apply', {**self.RECEIPT, 'verified': False}, 't')
        old = {k: v for k, v in self.RECEIPT.items() if k != 'openclaw_host_version'}
        for step in ('preflight', 'apply'):
            with self.assertRaises(SystemExit):
                au.script_for(step, old, 't')
        # Read-only preflight may check a receipt whose CI checks have not finished yet.
        self.assertIn('preflight_checks()', au.script_for('preflight', {**self.RECEIPT, 'verified': False}, 't'))
        # Rollback must still work for receipts that predate the pin.
        self.assertIn("installer('rollback')", au.script_for('rollback', old, 't'))

    def test_preflight_refuses_a_model_the_health_check_cannot_run(self):
        # December 24, 2026: an archive model was selected, the installed runtime still reported
        # can_start, and the update was applied before its health check could refuse.
        ns, calls, _ = self.remote(campaign_extra={'can_start': True}, model_refusal='unsupported model')
        self.assertEqual(ns['preflight_checks'](), 'unsupported model')
        self.assertNotIn(('installer', 'state'), calls)
        # A newer runtime reports the reason itself.
        ns, _, _ = self.remote(campaign_extra={'can_start': False, 'model_blocked_reason': 'pick another'})
        self.assertEqual(ns['preflight_checks'](), 'pick another')

    def test_model_probe_uses_the_installed_runtime_rule(self):
        ns, _, _ = self.remote()
        ns['ARGS']['tree'] = str(pathlib.Path(__file__).resolve().parents[1] / 'runtime/argoslive')
        self.assertIn('could not be checked', ns['real_campaign_model_refusal']())
        (ns['HOME'] / '.openclaw').mkdir(); (ns['HOME'] / '.config/argos-live').mkdir(parents=True)
        (ns['HOME'] / '.config/argos-live/state.json').write_text(json.dumps({'model': 'qwen-test'}))
        for default, chat, supported in (('ollama/qwen-test', 'ollama/qwen-test', True),
                                         ('ollama/qwen-test', 'ollama/other', True),
                                         ('ollama-archive/other:30b', 'ollama/qwen-test', False)):
            with self.subTest(default=default, chat=chat):
                (ns['HOME'] / '.openclaw/openclaw.json').write_text(json.dumps({
                    'agents': {'defaults': {'model': {'primary': default}},
                               'entries': {'main': {'model': chat}}},
                    'models': {'providers': {'ollama': {'api': 'ollama', 'baseUrl': 'http://127.0.0.1:11434',
                        'models': [{'id': 'qwen-test', 'name': 'qwen-test', 'contextWindow': 32768,
                                    'maxTokens': 4096, 'reasoning': True, 'input': ['text'],
                                    'params': {'num_ctx': 32768}}]}}}}))
                reason = ns['real_campaign_model_refusal']()
                if supported:
                    self.assertIsNone(reason)
                else:
                    self.assertIn("owner's approval, select qwen-test", reason)

    def test_preflight_refuses_idle_when_recovery_is_required(self):
        boot_a = '11111111-1111-1111-1111-111111111111'
        boot_b = '22222222-2222-2222-2222-222222222222'
        for label, extra in (
                ('recovery_required', {'recovery_required': True, 'can_start': False}),
                ('can_recover', {'can_recover': True, 'can_start': False}),
                ('recovery_failed_phase', {'phase': 'recovery-failed', 'can_start': False}),
                ('can_start_blocked', {'can_start': False}),
                ('assistant_not_ready', {'assistant_ready': False}),
                ('storage_unconfirmed', {'storage_confirmed': False})):
            with self.subTest(label=label):
                ns, calls, _ = self.remote(campaign_extra=extra)
                reason = ns['preflight_checks']()
                self.assertIsNotNone(reason)
                self.assertNotIn(('installer', 'state'), calls)

        # Even against an older runtime whose /api/proctor-campaign omits recovery_required,
        # a same-boot quarantine in reservation.json must still refuse when idle.
        ns, calls, _ = self.remote(
            campaign_extra={'can_start': False},
            reservation={'state': 'quarantined', 'generation': 1045,
                         'worker_identity': {'boot_id': boot_a}},
            boot_id=boot_a)
        reason = ns['preflight_checks']()
        self.assertIn('quarantined in this boot', reason)
        self.assertNotIn(('installer', 'state'), calls)

        # After a reboot (distinct boot_id), a prior-boot quarantine waiting for first admission is allowed.
        ns, calls, _ = self.remote(
            campaign_extra={'can_start': False, 'recovery_required': False,
                            'assistant_ready': True, 'storage_confirmed': True},
            reservation={'state': 'quarantined', 'generation': 1045,
                         'worker_identity': {'boot_id': boot_a}},
            boot_id=boot_b)
        self.assertIsNone(ns['preflight_checks']())
        self.assertIn(('installer', 'state'), calls)


class UpdateCheckLabelTests(unittest.TestCase):
    def test_the_dashboard_recognizes_the_health_check_by_its_first_words(self):
        """Self-improvement skips an update's check when it says what Argos tried last."""
        app = (HERE.parents[1] / 'runtime/argoslive/web/static/app.js').read_text(encoding='utf-8')
        words = 'Runtime update health check only.'
        self.assertIn(f"const UPDATE_CHECK = '{words}';", app)
        self.assertIn(f"'owner_task': (\n        '{words} ", (HERE / 'apply_update.py').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
