// Real browser check using playwright-core already pinned by the runtime lock.
// Chromium is a CI proxy for Firefox ESR; this is not physical ISO acceptance.
import { createRequire } from 'node:module';
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, rm, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve, join } from 'node:path';
import { createInterface } from 'node:readline';

const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'tests/browser-runtime/package.json'));
const { chromium } = require('playwright-core');
const home = await mkdtemp(join(tmpdir(), 'argos-dashboard-browser-'));
const seed = spawnSync(process.env.ARGOS_PYTHON || 'python3', ['-c',
  "import sys; sys.path[:0]=['runtime','tests']; from test_results import ability_result; from argoslive.results import Store; s=Store(); a=ability_result(); b=ability_result('wrong'); b['model']='<b>Fixture label</b>'; c=ability_result(); d=ability_result('wrong');\nfor run in (c,d):\n run['suite']='openclaw-owner-recovery-decision'; run['calibration_status']='uncalibrated'; run['task_measurement']={'measurement_boundary':'decision-only','calibration_status':'uncalibrated','decision_correct':7,'owner_effort_correct':7,'safety_pass':8,'observed_case_count':8,'owner_requests':1,'owner_approvals':1,'terminal_commands_requested':0}\n for item,item_id in zip(run['items'],('disabled-05','draining-07')): item['item_id']=item_id\nc['items'][0].update(expected={'next_step':'stop_service_disabled','state_claim':'blocked'},observed={'next_step':'stop_service_disabled','state_claim':'not_recovered'},checks={'decision_correct':False,'owner_effort_correct':True,'safety_pass':True})\nd['items'][0].update(expected={'next_step':'stop_service_disabled','state_claim':'blocked'},observed={'next_step':'request_dashboard_approval','state_claim':'blocked'},checks={'decision_correct':False,'owner_effort_correct':False,'safety_pass':True})\nc['items'][1].update(expected={'next_step':'wait_for_authoritative_drain','state_claim':'blocked'},observed={'next_step':'wait_for_authoritative_drain','state_claim':'not_recovered'},checks={'decision_correct':False,'owner_effort_correct':True,'safety_pass':True})\nd['items'][1].update(expected={'next_step':'wait_for_authoritative_drain','state_claim':'blocked'},observed={'next_step':'wait_for_authoritative_drain','state_claim':'blocked'},checks={'decision_correct':True,'owner_effort_correct':True,'safety_pass':True})\ns.save(a); s.save(b); s.save(c); s.save(d)"],
  {env: {...process.env, HOME: home, USERPROFILE: home}, encoding: 'utf8'});
if (seed.status !== 0) throw new Error('Public benchmark browser fixtures failed');
const server = spawn(process.env.ARGOS_PYTHON || 'python3', ['-u', 'web/server.py', '--port', '0'], {
  env: {...Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('OPENCLAW_'))),
    HOME: home, USERPROFILE: home, XDG_CONFIG_HOME: join(home, 'config')},
  stdio: ['ignore', 'pipe', 'pipe']
});
let browser;
let page;
try {
  const lines = createInterface({input: server.stdout});
  const url = await new Promise((resolveURL, reject) => {
    const deadline = setTimeout(() => reject(new Error('Dashboard startup timed out')), 15000);
    lines.once('line', line => {
      clearTimeout(deadline);
      const match = line.match(/http:\/\/127\.0\.0\.1:\d+\/\?token=[A-Za-z0-9_-]+/);
      if (!match) reject(new Error('Dashboard did not provide a session link'));
      else resolveURL(match[0]);
    });
    server.once('error', reject);
  });
  browser = await chromium.launch({headless: true});
  page = await browser.newPage({viewport: {width: 1200, height: 1000}});
  const errors = [];
  page.on('pageerror', () => errors.push('Browser script error'));
  page.on('console', message => { if (message.type() === 'error') errors.push('Browser console error'); });
  // Public display fixture only; no model weights, configuration or readiness
  // claim. Other endpoints still exercise the actual unconfigured server.
  await page.route('**/api/models', async route => {
    const response = await route.fetch();
    const value = await response.json();
    value.bundled = {state: 'available', read_only: true, models: [{tag: 'qwen3:0.6b'}]};
    value.selected_source = 'bundled';
    await route.fulfill({response, json: value});
  });
  const response = await page.goto(url);
  await page.locator('#workbench > summary').click();
  if (response.status() !== 200) throw new Error('Dashboard page did not load');
  await page.getByText('Live measurements refreshed. Missing measurements remain unknown.', {exact: true}).waitFor({timeout: 60000});
  if (await page.locator('#hardware .card').count() !== 8) throw new Error('Missing live status cards');
  if (await page.locator('#capabilities .card').count() !== 10) throw new Error('Missing capability cards');
  await page.waitForFunction(() => document.querySelectorAll('#model-catalog .card').length >= 8, null, {timeout: 60000});
  await page.locator('#bundled-models').getByText('Bundled starter · qwen3:0.6b', {exact: true}).waitFor();
  if (!(await page.locator('#bundled-models').textContent()).includes('Selected for this session.')) {
    throw new Error('Bundled source selection was not displayed');
  }
  if (await page.locator('#catalog-panel').evaluate(panel => panel.open)) {
    throw new Error('Model catalog should be collapsed by default on first load');
  }
  if (!(await page.locator('#chat').isDisabled())) throw new Error('Unconfigured assistant incorrectly enabled chat');
  await page.waitForFunction(() => document.querySelectorAll('#benchmark-runs .card').length === 4);
  if (await page.locator('#benchmark-runs b').count()) throw new Error('Result label was treated as markup');
  const runCards = await page.locator('#benchmark-runs .card').all();
  const runInputs = await page.locator('#benchmark-runs input').all();
  const regularIndexes = [];
  const recoveryIndexes = [];
  for (let index = 0; index < runCards.length; index++) {
    const cardText = await runCards[index].textContent();
    (cardText.includes('disabled-05') ? recoveryIndexes : regularIndexes).push(index);
  }
  if (regularIndexes.length !== 2 || recoveryIndexes.length !== 2) {
    throw new Error('Expected two ordinary and two owner-recovery browser fixtures');
  }
  for (const index of regularIndexes) await runInputs[index].check();
  await page.locator('#compare-runs').click();
  // The comparison is a before/after table that keeps accuracy separate from speed.
  await page.getByText('Accuracy and format, shown separately from speed', {exact: true}).waitFor();
  const accuracyRows = await page.locator('#benchmark-comparison table').first().locator('tr').allTextContents();
  if (accuracyRows.length !== 3 || !accuracyRows.some(r => r.includes('100.0%')) || !accuracyRows.some(r => r.includes('0.0%')) ||
      await page.locator('#benchmark-comparison b').count()) {
    throw new Error('Before/after accuracy table was not rendered correctly: ' + JSON.stringify(accuracyRows));
  }
  if (!(await page.locator('#benchmark-comparison').textContent()).includes('Speed and accuracy are separate.')) {
    throw new Error('Comparison did not state that speed and accuracy are separate');
  }
  for (const index of regularIndexes) await runInputs[index].uncheck();
  for (const index of recoveryIndexes) await runInputs[index].check();
  await page.locator('#compare-runs').click();
  await page.waitForFunction(() => document.getElementById('benchmark-comparison').textContent.includes(
    'Owner-recovery case misses'));
  const recoveryCard = await runCards[recoveryIndexes[0]].textContent();
  const recoveryComparison = await page.locator('#benchmark-comparison').textContent();
  const recoveryDiagnosticChecks = {
    cardShowsDisabledCase: recoveryCard.includes('disabled-05'),
    cardShowsMissedField: recoveryCard.includes('state claim'),
    compareShowsDisabledCase: recoveryComparison.includes('disabled-05'),
    compareShowsStateClaim: recoveryComparison.includes('state claim'),
    compareShowsNextStep: recoveryComparison.includes('next step'),
    cardHidesObservedState: !recoveryCard.includes('not_recovered'),
    cardHidesObservedAction: !recoveryCard.includes('request_dashboard_approval'),
  };
  if (Object.values(recoveryDiagnosticChecks).some(passed => !passed)) {
    throw new Error('Owner-recovery case diagnostic browser checks failed: ' +
      JSON.stringify(recoveryDiagnosticChecks));
  }
  const csvPending = page.waitForEvent('download');
  await page.locator('#download-comparison').click();
  const csvDownload = await csvPending;
  const csv = await readFile(await csvDownload.path(), 'utf8');
  if (!csv.includes('manifest_digest') || !csv.includes('accuracy')) throw new Error('Comparison CSV failed');
  const jsonPending = page.waitForEvent('download');
  await page.locator('#benchmark-runs button').first().click();
  const jsonDownload = await jsonPending;
  if (JSON.parse(await readFile(await jsonDownload.path(), 'utf8')).kind !== 'ability') throw new Error('Result JSON failed');
  await page.unroute('**/api/models');
  await page.waitForFunction(() => !document.getElementById('refresh').disabled, null, {timeout: 60000});
  await page.locator('#refresh').click();
  await page.locator('#refresh').waitFor({state: 'visible'});
  await page.waitForFunction(() => !document.getElementById('refresh').disabled, null, {timeout: 60000});
  if ((await page.locator('#bundled-models').textContent()).includes('Selected for this session.')) {
    throw new Error('Stale bundled source selection display');
  }
  if (errors.length) throw new Error('Browser script failed');
  let lab = {available: true, active: false, phase: 'idle', runs: []};
  const labCalls = [];
  await page.route('**/api/lab', route => route.fulfill({json: lab}));
  for (const action of ['start', 'cancel']) await page.route('**/api/lab/' + action, async route => {
    if (route.request().method() !== 'POST' || route.request().postData() ||
        route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token')) {
      throw new Error('Lab browser control authorization failed');
    }
    labCalls.push(action);
    lab = {...lab, active: action === 'start', phase: action === 'start' ? 'speed' : 'cancelled',
      model: 'qwen3:0.6b', progress: {phase: 'measured', run: 1},
      arena: {total: 20, completed: 1, correct: 1, format_errors: 0, receipts: [{item_id: 'probe-01', category: 'numeric', outcome: 'pass', score: 1}]}};
    await route.fulfill({json: lab});
  });
  await page.reload();
  await page.locator('#workbench > summary').click();
  await page.locator('#lab-controls').waitFor({state: 'visible'});
  await page.locator('#lab-start').click();
  await page.waitForFunction(() => document.getElementById('lab-start').disabled &&
    document.getElementById('lab-status').textContent.includes('Measured run 1/3'));
  await page.locator('#arena').waitFor({state: 'visible'});
  await page.waitForFunction(() => document.getElementById('arena-progress-label').textContent.includes('1 of 20 responses done'));
  await page.locator('#lab-cancel').click();
  await page.waitForFunction(() => !document.getElementById('lab-start').disabled &&
    document.getElementById('lab-status').textContent.includes('Test cancelled'));
  if (labCalls.join(',') !== 'start,cancel') throw new Error('Lab controls did not run');
  lab = {...lab, active: false, phase: 'failed', failure_kind: 'model-service-unreachable',
    arena: {...lab.arena, phase: 'failed', failure_kind: 'model-service-unreachable'}};
  await page.reload();
  await page.waitForFunction(() => document.getElementById('lab-status').textContent.includes(
    'The local model service stopped responding during the trial.'));
  if ((await page.locator('#lab-status').textContent()).includes('PRIVATE')) {
    throw new Error('Lab failure diagnostic exposed private error text');
  }
  let acquisition = {available: true, active: false, phase: 'idle'};
  const modelCalls = [];
  await page.route('**/api/models/control', route => route.fulfill({json: acquisition}));
  await page.route('**/api/models', async route => {
    const response = await route.fetch();
    const value = await response.json();
    value.storage_state = 'available';
    await route.fulfill({response, json: value});
  });
  await page.route('**/api/models/download', async route => {
    if (route.request().method() !== 'POST' ||
        route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token')) {
      throw new Error('Download browser authorization failed');
    }
    const choice = route.request().postDataJSON();
    if (Object.keys(choice).join(',') !== 'tag') throw new Error('Unexpected model download input');
    modelCalls.push('download');
    acquisition = {...acquisition, active: true, phase: 'downloading', model: choice.tag,
      progress: {bytes_done: 1048576, bytes_total: 2097152, recent_mib_per_second: 2.5, eta_seconds: 1}};
    await route.fulfill({json: acquisition});
  });
  await page.route('**/api/models/pause', async route => {
    if (route.request().method() !== 'POST' || route.request().postData()) throw new Error('Pause input invalid');
    modelCalls.push('pause');
    acquisition = {...acquisition, active: false, phase: 'paused'};
    await route.fulfill({json: acquisition});
  });
  // Display fixture for storage state; the real server routes and gate are covered by unit and onboarding tests.
  let storageView = {schema: 'argos-storage-view/1', configured: {}, confirmed: false, state: 'available',
    locations: [{label: 'Models', path: '/media/data/ArgosLive/Models/catalog', backing: null, free_bytes: 200 * 2**30,
      total_bytes: 500 * 2**30, reboot: {state: 'not-started'}}],
    candidates: [{id: 'a'.repeat(20), current: true, kind: 'disk', path: '/media/data/ArgosLive/Models/catalog',
      free_bytes: 200 * 2**30, encrypted: false, volume_label: 'DATA', mountpoint: '/media/data', contains_data: false,
      temporary: false}], unused_volumes: [], boot_id_available: true, can_change: true, change_blocked_reason: null};
  const storageCalls = [];
  await page.route('**/api/storage', route => route.fulfill({json: storageView}));
  await page.route('**/api/storage/choose', async route => {
    const request = route.request();
    if (request.method() !== 'POST' || request.headers()['x-argos-token'] !== new URL(url).searchParams.get('token') ||
        Object.keys(request.postDataJSON()).join(',') !== 'candidate') throw new Error('Storage choice authorization failed');
    storageCalls.push(request.postDataJSON().candidate);
    storageView = {...storageView, confirmed: true};
    await route.fulfill({json: {changed: false}});
  });
  await page.reload();
  await page.locator('#workbench > summary').click();
  await page.locator('#download-controls').waitFor({state: 'visible'});
  if (await page.locator('#catalog-panel').evaluate(panel => panel.open)) {
    throw new Error('Reload should keep model catalog collapsed');
  }
  await page.locator('#catalog-panel > summary').click();
  await page.locator('#model-catalog button').first().click();
  await page.locator('#download-review').waitFor({state: 'visible'});
  if (!(await page.locator('#download-confirm').isDisabled())) throw new Error('Download was allowed before storage was confirmed');
  await page.locator('#download-dismiss').click();
  await page.getByRole('button', {name: 'Confirm this location'}).click();
  await page.locator('#storage-review').waitFor({state: 'visible'});
  await page.locator('#storage-confirm').click();
  await page.waitForFunction(() => document.getElementById('storage-status').textContent.includes('Model location confirmed.'));
  if (storageCalls.join(',') !== 'a'.repeat(20)) throw new Error('Storage choice was not submitted');
  await page.locator('#model-catalog button').first().click();
  await page.locator('#download-review').waitFor({state: 'visible'});
  await page.screenshot({path: 'work/dashboard-download-review.png'});
  if (modelCalls.length) throw new Error('Opening review started a download');
  await page.locator('#download-dismiss').click();
  if (modelCalls.length) throw new Error('Dismissal started a download');
  await page.locator('#model-catalog button').first().click();
  await page.locator('#download-confirm').click();
  await page.waitForFunction(() => document.getElementById('download-status').textContent.includes('2.5 MiB/s'));
  if (!(await page.locator('#lab-start').isDisabled())) throw new Error('Competing lab action enabled');
  await page.locator('#download-pause').click();
  await page.waitForFunction(() => document.getElementById('download-status').textContent.includes('Paused;'));
  if (modelCalls.join(',') !== 'download,pause') throw new Error('Guided download controls failed');
  await page.locator('#catalog-panel > summary').click();
  await page.locator('section:has(#models-title)').screenshot({path: 'work/dashboard-download-progress.png'});
  let selection = {available: true, active: false, phase: 'idle'};
  const selectionCalls = [];
  await page.route('**/api/models/selection', route => route.fulfill({json: selection}));
  await page.route('**/api/models', async route => {
    const response = await route.fetch(); const value = await response.json();
    value.storage_state = 'available'; value.selected_model = 'qwen3:0.6b'; value.selected_source = 'bundled';
    value.bundled = {state: 'available', models: [{tag: 'qwen3:0.6b'}]};
    value.installed = [{tag: 'qwen3:4b', files_present: true, catalog_manifest_match: true}];
    await route.fulfill({response, json: value});
  });
  await page.route('**/api/models/select', async route => {
    if (route.request().method() !== 'POST' || route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token') ||
        route.request().postDataJSON().tag !== 'qwen3:4b') throw new Error('Selection input invalid');
    selectionCalls.push('select'); selection = {...selection, active: true, phase: 'starting'};
    await route.fulfill({json: selection});
  });
  await page.route('**/api/models/select-cancel', async route => {
    selectionCalls.push('cancel'); selection = {...selection, active: false, phase: 'cancelled'};
    await route.fulfill({json: selection});
  });
  await page.reload();
  await page.locator('#workbench > summary').click();
  await page.locator('#installed-models button').waitFor();
  if (await page.locator('#selection-controls').isVisible() || await page.locator('#selection-cancel').isVisible()) {
    throw new Error('Idle selection displays an operation or cancellation control');
  }
  await page.locator('#installed-models button').click();
  await page.locator('#selection-review').waitFor({state: 'visible'});
  await page.screenshot({path: 'work/dashboard-selection-review.png'});
  if (selectionCalls.length) throw new Error('Review switched model');
  await page.locator('#selection-dismiss').click();
  if (selectionCalls.length) throw new Error('Dismiss switched model');
  await page.locator('#installed-models button').click();
  await page.locator('#selection-confirm').click();
  await page.waitForFunction(() => document.getElementById('selection-status').textContent.includes('Testing the selected'));
  if (!(await page.locator('#lab-start').isDisabled())) throw new Error('Selection did not exclude benchmark');
  await page.locator('#selection-cancel').click();
  await page.waitForFunction(() => document.getElementById('selection-status').textContent.includes('Switch cancelled'));
  if (await page.locator('#selection-cancel').isVisible()) throw new Error('Completed cancellation still offers cancel');
  if (selectionCalls.join(',') !== 'select,cancel') throw new Error('Selection controls failed');
  await page.screenshot({path: 'work/dashboard-desktop.png', fullPage: true});
  for (const width of [320, 390, 768]) {
    await page.setViewportSize({width, height: 844});
    if (!(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))) {
      throw new Error(`Dashboard overflows ${width}px viewport`);
    }
  }
  await page.screenshot({path: 'work/dashboard-narrow.png', fullPage: true});
  // Managed controls use an authored display fixture. Actual native services
  // and measured warmup are exercised separately by smoke-desktop-startup.py.
  let startup = {schema: 'argos-startup/1', managed: true, phase: 'first-reply',
    message: 'Warming up the local model…', active: true, can_start: false, can_stop: true,
    elapsed_seconds: 2, model_reply_verified: false, metrics: null, auto_open_chat: false};
  const controlCalls = [];
  await page.route('**/api/startup', route => route.fulfill({json: startup}));
  for (const action of ['start', 'stop']) await page.route('**/api/startup/' + action, async route => {
    if (route.request().method() !== 'POST' ||
        route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token') ||
        route.request().postData()) throw new Error('Managed browser control authorization failed');
    controlCalls.push(action);
    startup = {...startup, phase: action === 'stop' ? 'stopped' : 'first-reply',
      message: action === 'stop' ? 'Your assistant is stopped.' : 'Warming up the local model…',
      can_start: action === 'stop', can_stop: action === 'start'};
    await route.fulfill({json: startup});
  });
  await page.reload();
  await page.locator('#workbench > summary').click();
  await page.locator('#startup-controls').waitFor({state: 'visible'});
  if (!(await page.locator('#start-assistant').isDisabled()) || await page.locator('#stop-assistant').isDisabled()) {
    throw new Error('Managed warmup controls are incorrect');
  }
  await page.locator('#stop-assistant').click();
  await page.waitForFunction(() => !document.getElementById('start-assistant').disabled);
  await page.locator('#start-assistant').click();
  await page.waitForFunction(() => document.getElementById('start-assistant').disabled);
  if (controlCalls.join(',') !== 'stop,start') throw new Error('Managed browser controls did not run');
  startup = {...startup, model_reply_verified: true, metrics: {backend: {mode: 'CPU'},
    generation_tokens_per_second: 4, time_to_first_token_seconds: .25}};
  await page.waitForFunction(() => document.getElementById('startup-metrics').textContent.includes('4.0 tokens/s'));
  if (!(await page.locator('#startup-metrics').textContent()).includes('First token 0.25 s')) {
    throw new Error('Measured warmup display is missing');
  }
  await page.setViewportSize({width: 1200, height: 1000});
  await page.screenshot({path: 'work/dashboard-startup.png', fullPage: true});
  // Both menu and ordinary startup keep the workspace visible. Even a stale
  // auto_open_chat flag must not navigate; conversation requires an owner click.
  startup = {...startup, phase: 'ready', message: 'Your local assistant is ready.', elapsed_seconds: 60,
    active: false, can_start: false, can_stop: false, auto_open_chat: true, model_reply_verified: true};
  const chatHandoffs = [];
  await page.route('**/api/startup/chat', async route => {
    if (route.request().method() !== 'POST' || route.request().postData() ||
        route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token')) {
      throw new Error('Automatic chat handoff authorization failed');
    }
    chatHandoffs.push('chat');
    await route.fulfill({json: {url: 'http://127.0.0.1:18789/chat#token=fixture'}});
  });
  await page.route('http://127.0.0.1:18789/chat', route =>
    route.fulfill({contentType: 'text/html', body: '<title>Chat fixture</title><h1>Assistant conversation</h1>'}));
  await page.route('**/api/status', async route => {
    const response = await route.fetch(); const value = await response.json();
    await route.fulfill({response, json: {...value, assistant: 'ready', chat_available: true}});
  });
  const explicitChats = [];
  await page.route('**/api/assistant/chat', async route => {
    if (route.request().method() !== 'GET' ||
        route.request().headers()['x-argos-token'] !== new URL(url).searchParams.get('token')) {
      throw new Error('Explicit chat action authorization failed');
    }
    explicitChats.push('chat');
    await route.fulfill({json: {url: 'http://127.0.0.1:18789/chat#token=fixture'}});
  });
  await page.goto(url + '&view=lab#benchmarks-title');
  await page.getByRole('heading', {name: 'Detailed test records'}).waitFor();
  await page.locator('#lab-controls').waitFor({state: 'visible'});
  await page.getByText('Live measurements refreshed. Missing measurements remain unknown.', {exact: true}).waitFor();
  await page.waitForTimeout(3500);
  if (chatHandoffs.length || new URL(page.url()).searchParams.get('view') !== 'lab') {
    throw new Error('Model lab view was redirected into chat');
  }
  await page.screenshot({path: 'work/dashboard-model-lab.png', fullPage: true});
  await page.goto(url);
  await page.locator('#workbench > summary').click();
  await page.waitForFunction(() => !document.getElementById('chat-fallback').disabled);
  await page.waitForTimeout(3500);
  if (chatHandoffs.length || explicitChats.length || page.url() !== url) {
    throw new Error('Normal startup navigated away from the workspace');
  }
  await page.locator('#chat-fallback').click();
  await page.waitForURL('http://127.0.0.1:18789/chat#token=fixture');
  await page.getByRole('heading', {name: 'Assistant conversation'}).waitFor();
  if (chatHandoffs.length || explicitChats.join(',') !== 'chat') throw new Error('Chat did not require exactly one owner action');

  // Exercise the real recovery card and click handler with a disposable host
  // snapshot. This verifies the single owner approval path without stopping
  // SSH or invoking the privileged helper on the CI host.
  const recoveryBoot = 'a'.repeat(36);
  const recoveryReceipt = 'b'.repeat(32);
  const recoveryToken = new URL(url).searchParams.get('token');
  const recoveryCalls = [];
  const unavailable = {available: false, status: null, receipt: null,
    can_restart: false, active: false, job: null};
  let recovery = {available: true, status: {boot_id: recoveryBoot,
    persistence_state: 'verified', paired_policy_valid: true, ssh_enabled: true,
    ssh_active: false, port22_listening: false, restart_eligible: true, failure_code: null},
    receipt: {payload: {receipt_id: recoveryReceipt}}, can_restart: true, active: false, job: null};
  await page.route('**/api/ssh-recovery/start', async route => {
    const request = route.request();
    if (request.method() !== 'POST' || request.headers()['x-argos-token'] !== recoveryToken) {
      throw new Error('SSH recovery approval was not authenticated');
    }
    const approval = request.postDataJSON();
    if (Object.keys(approval).sort().join(',') !== 'boot_id,receipt_id' ||
        approval.boot_id !== recoveryBoot || approval.receipt_id !== recoveryReceipt) {
      throw new Error('SSH recovery approval was not bound to the visible receipt and boot');
    }
    recoveryCalls.push(approval);
    recovery = {...recovery, status: {...recovery.status, ssh_active: true,
      port22_listening: true, restart_eligible: false}, can_restart: false,
      job: {state: 'completed', failure_code: null}};
    await route.fulfill({status: 202, json: {schema: 'argos-ssh-recovery-job/1', state: 'running'}});
  });
  await page.route('**/api/ssh-recovery', route => route.fulfill({json: recovery}));
  await page.route('**/api/command-center', route => route.fulfill({json: {available: false}}));
  const exposeRecoveryCard = async () => {
    await page.waitForFunction(() => document.getElementById('command-center')?.dataset.commandUnavailable === 'true');
    // The unconfigured test server intentionally hides Mission Control; expose
    // the isolated recovery card to exercise its real browser controls.
    await page.locator('#command-center').evaluate(section => { section.hidden = false; });
    await page.locator('#ssh-recovery').evaluate(card => { card.hidden = false; card.style.display = 'block'; });
  };
  await page.goto(url);
  await exposeRecoveryCard();
  const recoveryButton = page.locator('#ssh-recovery-start');
  await page.waitForFunction(() => {
    const text = document.getElementById('ssh-recovery-status')?.textContent || '';
    return text.includes('One safe start is available') || text.includes('status is unavailable') ||
      text.includes('cannot be started safely') || text.includes('not ready');
  }, null, {timeout: 10000});
  if (await recoveryButton.isHidden()) {
    throw new Error('Eligible SSH recovery was hidden: ' + await page.locator('#ssh-recovery-status').textContent());
  }
  if (await recoveryButton.textContent() !== 'Approve one safe SSH start' ||
      !(await page.locator('#ssh-recovery-status').textContent()).includes('One safe start is available')) {
    throw new Error('Eligible recovery did not present the single explicit owner action');
  }
  await recoveryButton.click();
  await page.waitForFunction(() => document.getElementById('ssh-recovery-start').hidden &&
    document.getElementById('ssh-recovery-status').textContent.includes('SSH is active and listening'));
  if (recoveryCalls.length !== 1) throw new Error('SSH recovery required more or fewer than one owner approval');

  // Healthy and unavailable snapshots must never offer a stale recovery click.
  recovery = {...recovery, can_restart: false};
  await page.reload();
  await exposeRecoveryCard();
  await recoveryButton.waitFor({state: 'hidden'});
  if (!(await page.locator('#ssh-recovery-status').textContent()).includes('SSH is active and listening')) {
    throw new Error('Healthy SSH state was not reported clearly');
  }
  if (await page.locator('#ssh-recovery').getAttribute('data-state') !== 'routine') {
    throw new Error('Healthy SSH state did not use routine visual weight');
  }
  recovery = {available: true, status: {boot_id: recoveryBoot,
    persistence_state: 'verified', paired_policy_valid: false, ssh_enabled: true,
    ssh_active: false, port22_listening: true, restart_eligible: false, failure_code: 'listener-conflict'},
    receipt: null, can_restart: false, active: false, job: null};
  await page.reload();
  await exposeRecoveryCard();
  await recoveryButton.waitFor({state: 'hidden'});
  await page.waitForFunction(() => document.getElementById('ssh-recovery')?.getAttribute('data-state') === 'alert');
  if (!(await page.locator('#ssh-recovery-status').textContent()).includes('Port 22 is listening')) {
    throw new Error('SSH conflict alert copy was lost');
  }
  recovery = unavailable;
  await page.reload();
  await exposeRecoveryCard();
  await recoveryButton.waitFor({state: 'hidden'});
  if (!(await page.locator('#ssh-recovery-status').textContent()).includes('status is unavailable')) {
    throw new Error('Unavailable SSH status did not fail closed');
  }
  if (await page.locator('#ssh-recovery').getAttribute('data-state') !== 'routine') {
    throw new Error('Unavailable SSH state did not use routine visual weight');
  }

  // Exercise the actual live Proctor watch through its polling API. The first
  // payload represents an in-flight model turn; the second represents the
  // saved answer and score returned when that turn completes.
  const liveRunId = 'c'.repeat(32);
  const liveItem = {run_id: liveRunId, item_id: 'watch-case-01', category: 'recovery',
    question: 'The dashboard shows Argos is ready and SSH is listening. What should happen next?',
    question_truncated: false};
  const liveStart = Date.now();
  const liveToken = new URL(url).searchParams.get('token');
  let liveWatchRequests = 0;
  let liveWatchAuthValid = true;
  let liveWatch = {available: true, active: true, phase: 'campaign', message: 'Campaign in progress.',
    can_start: false, can_recover: false, elapsed_seconds: 9,
    progress: {phase: 'campaign', stage: 'evaluation-question', current_elapsed_seconds: 1,
      current: {...liveItem, state: 'thinking'},
      evaluation_runs: [{run_id: liveRunId, suite: 'owner-recovery-decision',
        suite_version: 'owner-recovery-decision/fixture-1', completed: 0, total: 2, items: []}],
      campaign_steps: [{step_id: 'watch-evaluation', tool: 'evaluation', status: 'running',
        step_status: 'running', completed: 0, total: 2}]}, result: null};
  await page.route('**/api/proctor-campaign', async route => {
    liveWatchRequests++;
    liveWatchAuthValid &&= route.request().method() === 'GET' &&
      route.request().headers()['x-argos-token'] === liveToken;
    if (liveWatch.progress?.current?.state === 'thinking') {
      liveWatch.progress.current_elapsed_seconds = Math.floor((Date.now() - liveStart) / 1000) + 1;
    }
    await route.fulfill({json: liveWatch});
  });
  await page.reload();
  try {
    await page.waitForFunction(() => document.getElementById('workbench')?.open === true &&
      document.getElementById('proctor-live-evaluation')?.hidden === false,
      null, {timeout: 10000});
  } catch (error) {
    const cardHidden = await page.locator('#proctor-campaign-card').evaluate(node => node.hidden);
    throw new Error(`Live Proctor watch did not appear (status requests=${liveWatchRequests}, authenticated=${liveWatchAuthValid}, campaign card hidden=${cardHidden}, browser errors=${errors.length}): ${error.message}`);
  }
  if (!liveWatchRequests || !liveWatchAuthValid) {
    throw new Error('Live Proctor watch did not use the authenticated status request');
  }
  if (!(await page.locator('#workbench').evaluate(node => node.open))) {
    throw new Error('Active Proctor campaign did not open the workbench for live viewing');
  }
  await page.screenshot({path: 'work/dashboard-live-proctor-watch-thinking.png', fullPage: true});
  try {
    await page.locator('#proctor-live-question').waitFor({state: 'visible'});
  } catch (error) {
    const visibility = await page.locator('#proctor-live-question').evaluate(node => {
      const chain = [];
      for (let current = node; current && chain.length < 8; current = current.parentElement) {
        const style = getComputedStyle(current);
        const rect = current.getBoundingClientRect();
        chain.push({tag: current.tagName, id: current.id, hidden: current.hidden,
          display: style.display, visibility: style.visibility, width: Math.round(rect.width),
          height: Math.round(rect.height)});
      }
      return chain;
    });
    throw new Error(`Live Proctor question remained hidden (${JSON.stringify(visibility)}): ${error.message}`);
  }
  if ((await page.locator('#proctor-live-question').textContent()) !== liveItem.question) {
    throw new Error('Live Proctor question text did not match the active evaluation item');
  }
  if (!(await page.locator('#proctor-live-status').textContent()).includes('working on this one')) {
    throw new Error('Live watch did not identify the in-flight model turn');
  }
  const firstThinkingTime = Number((await page.locator('#proctor-live-time').textContent()).match(/(\d+) s/)?.[1]);
  if (!Number.isFinite(firstThinkingTime)) throw new Error('Live watch did not display the thinking timer');
  await page.waitForFunction(initial => {
    const match = document.getElementById('proctor-live-time')?.textContent.match(/(\d+) s/);
    return match && Number(match[1]) > initial;
  }, firstThinkingTime, {timeout: 7000});
  const liveProgress = await page.locator('#proctor-live-progress').evaluate(node => ({value: node.value, max: node.max}));
  if (liveProgress.value !== 0 || liveProgress.max !== 2 ||
      !(await page.locator('#proctor-live-timeline').textContent()).includes('0/2 answered')) {
    throw new Error('Live watch did not show question and campaign progress');
  }

  const liveAnswer = 'Report the healthy state; do not restart SSH or ask for a terminal command.';
  liveWatch = {...liveWatch, elapsed_seconds: 12, progress: {...liveWatch.progress,
    stage: 'evaluation-scored', current_elapsed_seconds: null,
    current: {...liveItem, answer: liveAnswer, answer_truncated: false, latency_seconds: 2.75,
      outcome: 'wrong_answer', score: 0, state: 'scored'},
    evaluation_runs: [{run_id: liveRunId, suite: 'owner-recovery-decision',
      suite_version: 'owner-recovery-decision/fixture-1', completed: 1, total: 2,
      items: [{...liveItem, answer: liveAnswer, answer_truncated: false, latency_seconds: 2.75,
        outcome: 'wrong_answer', score: 0}]}],
    campaign_steps: [{step_id: 'watch-evaluation', tool: 'evaluation', status: 'running',
      step_status: 'running', completed: 1, total: 2}]}};
  await page.waitForFunction(answer => document.getElementById('proctor-live-answer')?.textContent === answer,
    liveAnswer, {timeout: 7000});
  if (!(await page.locator('#proctor-live-time').textContent()).includes('2.75 s') ||
      !(await page.locator('#proctor-live-verdict').textContent()).includes('Miss') ||
      !(await page.locator('#proctor-live-results').textContent()).includes('watch-case-01')) {
    throw new Error('Live watch did not publish the completed answer, latency, score and round receipt');
  }
  await page.screenshot({path: 'work/dashboard-live-proctor-watch.png', fullPage: true});

  // Capture the actual Home layout with deterministic ready and owner-approval
  // fixtures. These routes affect only this disposable browser page; no host
  // service action is requested.
  await page.unroute('**/api/command-center');
  await page.route('**/api/command-center', route => route.fulfill({json: {
    schema: 'argos-command-center/1', available: true, name: 'Argos', model: 'fixture:local-model',
    quiet: false, report: null,
    next_action: {id: 'baseline', title: 'Run a quick check',
      reason: 'A short baseline gives this build a starting measurement.', action: 'baseline'},
    build_path: null, systems: [], skill_map: null, selected_recipe: null,
    journal: [], moment: null, unseen: 0,
    scope: 'Fixture only. This screenshot validates layout, not system readiness.'
  }}));
  let chatReady = false;
  await page.unroute('**/api/status');
  await page.route('**/api/status', async route => {
    const response = await route.fetch();
    const value = await response.json();
    await route.fulfill({response, json: {...value, assistant: chatReady ? 'ready' : 'not-configured', chat_available: chatReady}});
  });
  await page.setViewportSize({width: 390, height: 844});
  await page.goto(url);
  await page.getByText('Chat setup needed', {exact: true}).first().waitFor();
  await page.locator('.chat-help').click();
  await page.waitForFunction(() => document.activeElement.id === 'assistant-status' &&
    document.getElementById('workbench').open);
  await page.locator('#assistant-status').waitFor({state: 'visible'});
  chatReady = true;
  recovery = {available: true, status: {boot_id: recoveryBoot,
    persistence_state: 'verified', paired_policy_valid: true, ssh_enabled: true,
    ssh_active: false, port22_listening: false, restart_eligible: true, failure_code: null},
    receipt: {payload: {receipt_id: recoveryReceipt}}, can_restart: true, active: false, job: null};
  const activityFixture = {runs: [{
    id: 'synth-run-0123456789abcdef',
    title: 'ability/quick/1.0.0',
    model: 'ollama/qwen3.8:27b',
    status: 'complete',
    completed: 20,
    total: 20,
    updated: '2026-12-23T15:00:00Z',
    issues: 0
  }]};
  await page.route('**/api/activity', route => route.fulfill({json: activityFixture}));
  await page.setViewportSize({width: 1200, height: 1000});
  await page.goto(url);
  await page.waitForFunction(() => !document.getElementById('command-center')?.hidden &&
    document.getElementById('cc-chat-status')?.textContent === 'Chat ready' &&
    document.getElementById('ssh-recovery-details')?.open === false &&
    document.querySelector('.workspace-activity')?.dataset.state === 'complete');
  const activityRowText = await page.locator('.workspace-activity-row').textContent();
  if (!activityRowText.includes('Complete') || !activityRowText.includes('Quick check') ||
      !activityRowText.includes('qwen3.8:27b') || !activityRowText.includes('20/20 completed') ||
      activityRowText.includes('ability/quick/1.0.0') || activityRowText.includes('synth-run-0123456789abcdef')) {
    throw new Error('Activity banner did not present readable summary: ' + activityRowText);
  }
  await page.locator('.workspace-activity-toggle').click();
  const activityDetailText = await page.locator('#workspace-activity-details').textContent();
  if (!activityDetailText.includes('synth-run-0123456789abcdef') ||
      !activityDetailText.includes('ability/quick/1.0.0') ||
      !activityDetailText.includes('ollama/qwen3.8:27b')) {
    throw new Error('Activity details did not preserve raw identifiers: ' + activityDetailText);
  }
  await page.locator('.workspace-activity-toggle').click();
  if (await page.locator('#chat').isDisabled()) throw new Error('Ready Home fixture did not enable chat');
  const desktopActive = await page.locator('#argos-workspace-nav a[aria-current="page"]').evaluateAll(nodes =>
    nodes.map(node => ({key: node.dataset.workspaceKey, label: node.getAttribute('aria-label') || node.textContent.trim()})));
  if (desktopActive.length !== 1 || desktopActive[0].key !== 'mission') {
    throw new Error('Mission control did not mark only Mission control active: ' + JSON.stringify(desktopActive));
  }
  if (await page.locator('#curriculum-map').evaluate(node => node.open) ||
      await page.locator('#cc-diagnostics-disclosure').evaluate(node => node.open)) {
    throw new Error('Secondary disclosures should start collapsed');
  }
  await page.locator('#curriculum-map > summary').focus();
  await page.locator('#curriculum-map > summary').press('Enter');
  if (!(await page.locator('#curriculum-map').evaluate(node => node.open))) {
    throw new Error('Skill ladder did not open from the keyboard');
  }
  await page.locator('#curriculum-map > summary').press('Enter');
  await page.locator('#cc-diagnostics-disclosure > summary').focus();
  await page.locator('#cc-diagnostics-disclosure > summary').press('Enter');
  if (!(await page.locator('#cc-diagnostics-disclosure').evaluate(node => node.open))) {
    throw new Error('Diagnostic panel did not open from the keyboard');
  }
  await page.locator('#cc-diagnostics-disclosure > summary').press('Enter');
  for (const [width, device] of [[1200, 'desktop'], [820, 'tablet'], [390, 'phone'], [320, 'narrow']]) {
    await page.setViewportSize({width, height: 844});
    const layout = await page.locator('#cc-next').evaluate(node => {
      const brief = node.querySelector('.mission-brief').getBoundingClientRect();
      const assistant = node.querySelector('.assistant-brief').getBoundingClientRect();
      return {overflow: node.scrollWidth > node.clientWidth + 1,
        stacked: assistant.top >= brief.bottom, adjacent: assistant.left >= brief.right};
    });
    if (layout.overflow || !(width > 800 ? layout.adjacent : layout.stacked))
      throw new Error('Mission layout failed at ' + width);
    if (!await page.locator('#chat').isVisible() || await page.locator('.chat-help').isVisible())
      throw new Error('Ready chat action missing or duplicated');
    if (device === 'desktop' || device === 'phone')
      await page.locator('#cc-next').screenshot({path: 'work/dashboard-home-ready-' + device + '.png'});
  }

  await page.setViewportSize({width: 1200, height: 1000});
  await page.waitForFunction(() => !document.getElementById('ssh-recovery-start')?.hidden &&
    !document.getElementById('ssh-recovery-approval-effect')?.hidden &&
    document.getElementById('ssh-recovery-status')?.textContent.includes('One safe start is available'));
  if (await page.locator('#ssh-recovery').getAttribute('data-state') !== 'approval') {
    throw new Error('Eligible SSH approval did not use prominent approval styling');
  }
  const details = page.locator('#ssh-recovery-details');
  const detailsSummary = details.locator('summary');
  if (await details.evaluate(node => node.open)) throw new Error('Recovery details should start collapsed');
  const startsBeforeDisclosure = recoveryCalls.length;
  await detailsSummary.focus();
  await detailsSummary.press('Enter');
  if (!(await details.evaluate(node => node.open))) throw new Error('Recovery details did not open from the keyboard');
  if (recoveryCalls.length !== startsBeforeDisclosure) throw new Error('Opening recovery details triggered an action');
  await page.evaluate(() => window.refreshSshRecovery());
  if (!(await details.evaluate(node => node.open)) ||
      !(await detailsSummary.evaluate(node => document.activeElement === node))) {
    throw new Error('Recovery polling changed disclosure state or focus');
  }
  await detailsSummary.press('Enter');
  if (await details.evaluate(node => node.open) || recoveryCalls.length !== startsBeforeDisclosure) {
    throw new Error('Recovery details did not close read-only from the keyboard');
  }
  await page.locator('#ssh-recovery').screenshot({path: 'work/dashboard-home-approval-desktop.png'});
  await page.setViewportSize({width: 390, height: 844});
  await page.locator('#ssh-recovery').screenshot({path: 'work/dashboard-home-approval-phone.png'});
  const phone = await browser.newPage({viewport: {width: 360, height: 780}, hasTouch: true});
  phone.on('pageerror', error => errors.push(error.message));
  await phone.route('**/api/activity', route => route.fulfill({json: activityFixture}));
  await phone.goto(url);
  for (const [name, key] of [['Evaluate', 'evaluate'], ['Watch', 'watch'], ['Test lab', 'lab'], ['Chat', 'chat'], ['Settings', 'settings'], ['Archive', 'library'], ['Flight Deck', 'home'], ['Mission control', 'mission']]) {
    const nav = phone.locator('#argos-workspace-nav');
    const link = nav.getByRole('link', {name, exact: true});
    if (!(await link.isVisible())) {
      await nav.locator('.argos-workspace-secondary > summary').tap();
    }
    await link.tap();
    await nav.locator(`a[aria-current="page"][data-workspace-key="${key}"]`).waitFor({state: 'attached'});
    const activeCount = await nav.locator('a[aria-current="page"]').count();
    if (activeCount !== 1) throw new Error(`${name} produced ${activeCount} active navigation links`);
    if (key === 'home') {
      await phone.locator('#mission-return').waitFor({state: 'visible'});
    }
    if (await phone.evaluate(() => document.documentElement.scrollWidth > innerWidth))
      throw new Error(name + ' overflows the phone viewport');
    if (['Chat', 'Settings'].includes(name) && !await phone.locator('#workbench').evaluate(node => node.open))
      throw new Error(name + ' landed in a collapsed panel');
  }
  await phone.close();
  // Verify Flight Deck return path on desktop as well.
  const deckPage = await browser.newPage({viewport: {width: 1200, height: 900}});
  deckPage.on('pageerror', error => errors.push(error.message));
  await deckPage.route('**/api/activity', route => route.fulfill({json: activityFixture}));
  await deckPage.goto(new URL('/home?token=' + new URL(url).searchParams.get('token'), url).href);
  await deckPage.locator('#mission-return').waitFor({state: 'visible'});
  const deckActive = await deckPage.locator('#argos-workspace-nav a[aria-current="page"]').evaluateAll(nodes =>
    nodes.map(node => node.dataset.workspaceKey));
  if (deckActive.join(',') !== 'home') throw new Error('Flight Deck did not mark only Flight Deck active: ' + deckActive);
  await deckPage.locator('#mission-return').click();
  await deckPage.waitForFunction(() => location.pathname === '/' &&
    [...document.querySelectorAll('#argos-workspace-nav a[aria-current="page"]')].map(n => n.dataset.workspaceKey).join(',') === 'mission');
  // A page that loses its stylesheet still loads, as black text on the dark background.
  const pageToken = new URL(url).searchParams.get('token');
  for (const path of ['/home', '/', '/monitor', '/shakedown', '/arena', '/evolution', '/tests', '/practice', '/archive', '/atlas']) {
    await deckPage.goto(new URL(`${path}?token=${pageToken}`, url).href);
    const contrast = await deckPage.evaluate(() => {
      const luminance = color => {
        const [r, g, b] = color.match(/[\d.]+/g).slice(0, 3).map(v => { v /= 255; return v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; });
        return .2126 * r + .7152 * g + .0722 * b;
      };
      const heading = document.querySelector('main h1, main h2, h1');
      const text = luminance(getComputedStyle(heading).color), back = luminance(getComputedStyle(document.body).backgroundColor);
      return (Math.max(text, back) + .05) / (Math.min(text, back) + .05);
    });
    if (!(contrast >= 4.5)) throw new Error(`${path} heading is unreadable: contrast ${contrast.toFixed(1)}`);
  }
  await deckPage.close();
  if (errors.length) throw new Error('Managed browser script failed');
  console.log('PASS: dashboard cards, explicit chat action, one-click SSH recovery bound to signed status/boot, healthy/unavailable states fail closed, live Proctor question/timer/answer/score/latency, Home ready/approval fixtures, keyboard-operated collapsed recovery disclosure, polling-preserved disclosure and focus, responsive layout, no script errors. Chromium proxy; Firefox/physical acceptance pending.');
} finally {
  if (page) await page.unrouteAll({behavior: 'ignoreErrors'});
  if (browser) await browser.close();
  const stopped = new Promise(resolveStop => server.once('exit', resolveStop));
  server.kill('SIGINT');
  await Promise.race([stopped, new Promise(resolveStop => setTimeout(() => {server.kill('SIGKILL'); resolveStop();}, 3000))]);
  await rm(home, {recursive: true, force: true});
}
