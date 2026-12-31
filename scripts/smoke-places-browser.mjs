// Home, Play and Models in a real browser against the real desktop and phone servers.
// It solves all 30 puzzles at phone size. Failures name a puzzle but never its answer.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';

const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'tests/browser-runtime/package.json'));
const { chromium } = require('playwright-core');
const [python, ...pythonArgs] = (process.env.ARGOS_PYTHON || 'python3').split(' ');
const server = spawn(python, [...pythonArgs, '-u', 'scripts/serve-places-fixture.py'], {stdio: ['pipe', 'pipe', 'inherit']});
const check = (ok, message) => { if (!ok) throw new Error(message); };
let browser;
try {
  const info = JSON.parse(await new Promise((done, reject) => {
    const timer = setTimeout(() => reject(new Error('Fixture server timed out')), 20000);
    createInterface({input: server.stdout}).once('line', line => { clearTimeout(timer); done(line); });
    server.once('error', reject);
  }));
  browser = await chromium.launch({headless: true});
  const errors = [];
  const login = {'Tailscale-User-Login': info.login, 'X-Forwarded-Proto': 'https'};
  const open = async (kind, path) => {
    const phone = kind === 'phone';
    const context = await browser.newContext(phone ? {viewport: {width: 360, height: 740}, hasTouch: true, extraHTTPHeaders: login}
      : {viewport: {width: 1280, height: 860}});
    const page = await context.newPage();
    page.on('pageerror', error => errors.push(`${kind} ${path}: ${error.message}`));
    const [name, hash] = path.split('#');
    const sep = name.includes('?') ? '&' : '?';
    await page.goto(`http://127.0.0.1:${info[kind]}${name}${phone ? '' : sep + 'token=' + info.token}${hash ? '#' + hash : ''}`);
    return page;
  };
  const fits = async (page, name) => check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ' is wider than the screen');
  const enter = async (page, puzzle) => {
    const answer = info.answers[puzzle.id];
    for (const [i, field] of puzzle.fields.entries()) {
      const value = answer[field.key];
      if (puzzle.kind === 'code') {
        const dial = page.locator('.dial').nth(i);
        for (let turns = 0; turns < 9 && await dial.locator('output').textContent() !== String(value); turns++) await dial.locator('button').last().click();
        continue;
      }
      if (puzzle.kind === 'board') { await page.locator('.chips button').getByText(value, {exact: true}).click(); continue; }
      const group = page.locator('.answers > fieldset').nth(i);
      if (field.type === 'str_set') for (const id of value) await page.locator('.record').nth(puzzle.docs.findIndex(doc => doc.id === id)).click();
      else if (field.type === 'bool') await group.getByRole('button', {name: value ? 'Yes' : 'No', exact: true}).click();
      else if (field.options) await group.locator('.chips button').nth(field.options.indexOf(value)).click();
      else await group.locator('input').fill(String(value));
    }
  };

  const phonePlay = async () => {
    const page = await open('phone', '/play');
    await page.locator('.card').first().waitFor();
    await fits(page, 'Play');
    const puzzles = await page.evaluate(async () => (await (await fetch('/api/play')).json()).puzzles);
    check(puzzles.length === 30, 'Play did not offer 30 puzzles');
    for (const puzzle of puzzles) {
      await page.evaluate(id => { location.hash = id; }, puzzle.id);
      await page.locator('#board h1').getByText(puzzle.title, {exact: true}).waitFor();
      if (puzzle.id === 'ex-ar-02') {
        await page.locator('.act .go').click();
        await page.locator('.says').getByText('of 3 right').waitFor();
        check(await page.locator('.won').count() === 0, 'A wrong code opened the lock');
      }
      await enter(page, puzzle);
      check(await page.locator('.clashes').count() === 0, puzzle.id + ' clue marks disagree with the solution');
      await page.locator('.act .go').click();
      await page.locator('.won').waitFor({timeout: 5000}).catch(() => { throw new Error(puzzle.id + ' could not be solved'); });
      await fits(page, puzzle.id);
    }
    await page.goto(new URL('/play', page.url()).href);
    await page.locator('#score .you dd').getByText('30 of 30').waitFor();
  };
  const desktopPlay = async () => {
    const page = await open('desktop', '/play#ex-ar-01');
    await page.locator('#board h1').waitFor();
    const puzzle = await page.evaluate(async token => (await (await fetch('/api/play', {headers: {'X-Argos-Token': token}})).json()).puzzles[0], info.token);
    await enter(page, puzzle);
    await page.locator('.act .go').click();
    await page.locator('.won').waitFor();
    // Another browser on the same computer sees the saved result.
    const again = await open('desktop', '/play');
    await again.locator('#score .you dd').getByText('1 of 30').waitFor();
  };
  const homes = async () => {
    const page = await open('desktop', '/home');
    await page.locator('#who').getByText('Chat Model will answer.').waitFor();
    await page.locator('#now').getByText('Argos is idle').waitFor();
    await page.locator('#challenge-title').getByText('Open the kiln').waitFor();
    const asked = [];
    await page.route('http://127.0.0.1:18789/**', route => { asked.push(route.request().url()); return route.fulfill({contentType: 'text/html', body: '<title>chat</title>'}); });
    await page.locator('#question').fill('Is it 5 & 6?');
    await page.locator('.ask .go').click();
    await page.waitForURL('http://127.0.0.1:18789/**');
    check(new URL(asked[0]).searchParams.get('draft') === 'Is it 5 & 6?' && new URL(page.url()).hash === '#token=fixture', 'Chat did not receive the question');

    const phone = await open('phone', '/');
    // Phone chat goes to the test model, so Home must not name the desktop one.
    await phone.locator('#who').getByText('Qwen3.8 will answer.').waitFor();
    await fits(phone, 'Phone Home');
    const nav = phone.locator('#argos-workspace-nav');
    check((await nav.locator('.argos-workspace-links a').allTextContents()).map(t => t.replace(/[^A-Za-z]/g, '')).join() === 'Home,Play,Models,Library', 'The menu does not have the four places');
    for (const [name, title] of [['Play', 'Can you beat the models?'], ['Models', 'Models']]) {
      await nav.getByRole('link', {name}).tap();
      await phone.locator('main h1').getByText(title, {exact: true}).waitFor();
      await nav.locator('[aria-current]').first().waitFor();
      check(await nav.locator('[aria-current]').count() === 1, name + ' did not mark one place');
    }
  };
  const health = async () => {
    const page = await open('desktop', '/evolution');
    const light = page.locator('#argos-health');
    await light.getByText('All good').waitFor();
    await page.route('**/api/activity', async route => {
      const response = await route.fetch().catch(() => null);
      if (!response) return;  // The page closed first.
      const body = await response.json();
      body.health = {state: 'attention', count: 1, unchecked: [], items: [{kind: 'experiment', view: 'evolution', when: null,
        title: 'An experiment stopped early', name: 'Fixture', detail: 'It did not finish'}]};
      return route.fulfill({json: body});
    });
    await page.reload();
    await light.getByText('1 problem', {exact: true}).waitFor();
    await light.click();
    await page.locator('#health-items li').getByText('An experiment stopped early').waitFor();
    await page.locator('#health-items a').click();
    await page.waitForURL('**/evolution?*');
    await page.unrouteAll({behavior: 'ignoreErrors'});
    await page.route('**/api/activity', route => route.fulfill({status: 503, json: {}}));
    await page.reload();
    await light.getByText('No answer').waitFor();
  };
  const faceoff = async () => {
    const page = await open('desktop', '/play');
    await page.locator('#to-faceoff a').click();
    await page.locator('#setup').waitFor();
    check(await page.locator('[aria-current]').textContent().then(t => t.includes('Play')), 'Face-off is not shown as part of Play');
    check(await page.locator('#first').inputValue() === 'chat-model:30b' && await page.locator('#second').inputValue() === 'qwen3.8:27b', 'Face-off did not suggest the chat and test models');
    const sent = [];
    page.on('response', async response => { if (response.url().includes('/api/faceoff')) sent.push(await response.text().catch(() => '')); });
    await page.locator('#question').fill('Why is <b>this</b> safe?');
    await page.locator('#setup .go').click();
    await page.locator('#says').getByText('Both answers are in').waitFor();
    check(await page.locator('#asked').textContent() === 'Why is <b>this</b> safe?', 'The question was not shown as typed');
    const secret = /Chat Model|Qwen|chat-model|qwen|seconds/;
    check(sent.length > 1 && !sent.some(text => secret.test(text)) && !secret.test(await page.locator('#round').innerText()), 'A name leaked before the vote');
    await page.setViewportSize({width: 360, height: 740});
    await fits(page, 'Face-off');
    await page.locator('#act').getByRole('button', {name: 'B is better'}).click();
    await page.locator('#says').getByText('You picked').waitFor();
    const history = await page.evaluate(async token => (await (await fetch('/api/faceoff', {headers: {'X-Argos-Token': token}})).json()), info.token);
    check(history.matches.length === 1 && history.recent.length === 1 && !JSON.stringify(history.recent).includes('safe'), 'The vote is not in the head-to-head record');
    check(await page.locator('.answer.winner').count() === 1 && await page.locator('#scores tr').count() === 2, 'The vote was not shown');
    await fits(page, 'Face-off result');
    await page.getByRole('button', {name: 'Ask these two again'}).click();
    await page.locator('#question').fill('Stop me');
    await page.locator('#setup .go').click();
    await page.getByRole('button', {name: 'Stop this round'}).click();
    await page.locator('#says').getByText('You stopped this round.').waitFor();
    const phone = await open('phone', '/play');
    await phone.locator('.card').first().waitFor();
    check(!await phone.locator('#to-faceoff').isVisible(), 'The phone offers Face-off, which it cannot run');
  };
  const advanced = async () => {
    const names = {'/tests': 'Test results', '/shakedown': 'Run a test', '/monitor': 'Live tests', '/watch': 'Live tests',
      '/arena': 'Compare models', '/evolution': 'Argos experiments', '/improve': 'Self-improvement', '/practice': 'Practice runs',
      '/settings': 'Settings', '/archive': 'Archive search', '/atlas': 'Archive map', '/controls': 'Phone controls'};
    const onlyDesktop = new Set(['/shakedown', '/monitor', '/settings', '/improve', '/archive']);
    const onlyPhone = new Set(['/watch', '/controls']);
    await Promise.all(Object.entries(names).flatMap(([path, name]) => (onlyDesktop.has(path) ? ['desktop'] : onlyPhone.has(path) ? ['phone'] : ['desktop', 'phone']).map(async kind => {
      const page = await open(kind, path);
      await page.locator('h1:visible').getByText(name, {exact: true}).waitFor();
      const heads = await page.locator('h1:visible').allTextContents(), title = await page.title();
      check(heads.length === 1 && title.startsWith(name), `${kind} ${path} does not use its menu name: headings ${JSON.stringify(heads)}, title ${JSON.stringify(title)}`);
      await fits(page, `${kind} ${path}`);
    })));
    // Guided missions is retired: its address opens Home, and the parts that moved open where they are now.
    const mission = await open('desktop', '/#mission');
    await mission.locator('#argos-workspace-nav a[aria-current]').getByText('Home').waitFor();
    check(!await mission.locator('#command-center').count(), 'The old address opens something other than Home');
    for (const [old, path] of [['/#improve-title', '/improve'], ['/#models-title', '/settings']]) {
      const moved = await open('desktop', old);
      await moved.waitForURL(url => url.pathname === path);
    }
    const results = await open('desktop', '/tests');
    // Another check may have a run going on this shared server, and the page looks again only every 30 seconds.
    const lastTest = results.locator('#tests-last').getByText('Last test: Long jobs with Chat Model');
    for (let tries = 0; tries < 8 && !await lastTest.waitFor({timeout: 5000}).then(() => true, () => false); tries++) await results.reload();
    await lastTest.waitFor({timeout: 5000}).catch(async () => check(false, 'The last test is not named: ' + await results.locator('#tests-last').textContent()));
    // Default on desktop opens the first row of Room to improve (lowest score first: Quick check) without changing the URL.
    await results.locator('#sh-headline').getByText('Quick check: 13 of 20 on the latest run. The best run before it was 20.', {exact: true}).waitFor();
    check(!results.url().includes('test='), 'Desktop default selection changed the URL');
    const quickStretches = await results.locator('#sh-stretches').textContent();
    for (const phrase of ['First setup', 'No clear change', 'Worse since the change', 'Thinking off']) {
      check(quickStretches.includes(phrase), `Score history missing "${phrase}" on Quick check`);
    }
    await results.locator('.sh-pick', {hasText: 'Long jobs'}).click();
    await results.locator('#sh-headline').getByText('Long jobs: 20 of 24 on the latest run. The best run before it was 17.', {exact: true}).waitFor();
    const ljStretches = await results.locator('#sh-stretches').textContent();
    for (const phrase of ['Too few runs to tell', 'More than one thing changed', 'Answer limit 8,192 → 16,384 tokens', 'New instructions',
      'Closest comparison: setup 1, where only this differs: Answer limit 8,192 → 16,384 tokens. It scored ']) {
      check(ljStretches.includes(phrase), `Score history missing "${phrase}" on Long jobs`);
    }
    const dot = results.locator('#sh-chart .sh-point-btn[tabindex="0"]');
    await dot.focus();
    await dot.press('ArrowLeft');
    await results.locator('#sh-point-detail').getByText('Run 6 of 7').waitFor();
    // Back returns to the default choice before clicking Long jobs.
    await results.goBack();
    await results.locator('#sh-headline').getByText('Quick check: 13 of 20 on the latest run. The best run before it was 20.', {exact: true}).waitFor();
    // On phone with no ?test=, no test starts open; tapping a row opens it directly underneath that row.
    const phoneResults = await open('phone', '/tests');
    await phoneResults.locator('#sh-overview-count').waitFor();
    check(await phoneResults.locator('#sh-detail-panel').isHidden(), 'Phone /tests opened a test with no ?test=');
    await fits(phoneResults, 'phone /tests overview');
    await phoneResults.locator('.sh-pick', {hasText: 'Long jobs'}).click();
    await phoneResults.locator('#sh-headline').getByText('Long jobs: 20 of 24 on the latest run. The best run before it was 17.', {exact: true}).waitFor();
    check(await phoneResults.evaluate(() => {
      const wrap = document.querySelector('.sh-row-wrap[data-line-key*="|long-jobs|"]');
      return Boolean(wrap && wrap.contains(document.getElementById('sh-detail-panel')));
    }), 'Phone did not open the test directly under its row');
    await fits(phoneResults, 'phone /tests score history');
    const modelsPage = await open('desktop', '/models');
    check(await modelsPage.locator('#to-score-history a').textContent() === 'See score history', 'Models missing See score history link');
    const live = await open('phone', '/watch');
    check(await live.evaluate(() => ['quick', 'openclaw-quick', 'ability/quick/1.0.0'].every(name => argosWorkspace.formatSuiteTitle(name) === 'Quick check')), 'The quick test has two names');
    // A refused change may still have scored higher, so the page must not call it unhelpful.
    const page = await open('desktop', '/evolution');
    let verdict;
    await page.route('**/api/evolution', route => route.fulfill({json: {
      schema: 'argos-evolution-view/1', available: true, has_live_experiments: true, corrupt_lines: 0,
      experiments: [{experiment_id: 'exp-fixture', title: 'Fixture change', synthetic_rehearsal: false,
        state: 'complete', verdict, suite: null, keep_check: null, last_event_at: null, hypothesis: 'Fixture idea.'}]
    }}));
    await page.route('**/api/evolution/*', async route => {
      const body = await (await route.fetch()).json();
      body.experiment_id = 'exp-fixture';
      body.meta = {...body.meta, title: 'Fixture change', suite: null, synthetic_rehearsal: false};
      body.decision = {...body.decision, verdict};
      body.keep_check = null;
      return route.fulfill({json: body});
    });
    for (const [value, words] of [['rejected', 'This change was not kept.'], ['kept', 'Argos kept this change.'],
      ['awaiting_owner', 'Waiting for your decision.'], ['inconclusive', 'No clear improvement.']]) {
      verdict = value;
      await page.reload();
      await page.locator('#evo-answer').getByText(words, {exact: true}).waitFor();
    }
    await page.unrouteAll({behavior: 'ignoreErrors'});
  };
  const tuneup = async () => {
    const page = await open('desktop', '/models');
    await page.locator('#to-tuneup a').click();
    await page.locator('#setup').waitFor();
    check(await page.locator('[aria-current]').textContent().then(t => t.includes('Models')), 'Tune-up is not shown as part of Models');
    const go = page.locator('#setup .go');
    check(await go.isDisabled(), 'Tune-up can start before a change is picked');
    await page.locator('#model').selectOption('chat-model:30b');
    await page.getByText('This model decides that for itself.').waitFor();
    await page.locator('#model').selectOption('qwen3.8:27b');
    await page.getByRole('button', {name: '16,384 tokens'}).click();
    await page.locator('fieldset[data-dial="thinking"] button', {hasText: 'Off'}).click();
    check(await page.locator('.dials [aria-pressed="true"]').count() === 1, 'Tune-up allowed two changes at once');
    await go.click();
    await page.locator('#says').getByText('Worse.', {exact: true}).waitFor();
    const facts = await page.locator('#verdict-facts').innerText();
    check(/As it is[^]*20 of 20[^]*With your change[^]*12 of 20[^]*0 fixed[^]*8 broke/i.test(facts), 'The verdict does not explain itself: ' + facts);
    await page.setViewportSize({width: 360, height: 740});
    await fits(page, 'Tune-up verdict');
    await page.getByRole('button', {name: 'Keep this change'}).click();
    await page.locator('#kept').getByText('thinking on → off').waitFor();
    await page.locator('#kept').getByRole('button', {name: 'Undo it'}).click();
    await page.locator('#setup').waitFor();
    await page.locator('#kept').waitFor({state: 'hidden'});
    await page.locator('#model').selectOption('qwen3.8:27b');
    await page.getByRole('button', {name: /^On In use now/}).waitFor();
    await fits(page, 'Tune-up');
  };
  const settings = async () => {
    const page = await open('desktop', '/settings');
    await page.locator('#assistant-status').waitFor({state: 'visible'});
    check(!await page.locator('.mission-heading').isVisible(), 'Settings still shows the long page');
    check(await page.locator('#settings-remote-section').count() === 1 && !await page.locator('#improve').isVisible(), 'Settings lost Remote access or shows the campaign form');
  };
  const improve = async () => {
    const page = await open('desktop', '/improve');
    let campaign = {available: true, active: false, phase: 'completed', message: 'Done.', can_start: true, can_recover: false, progress: null,
      result: {measurement_suite: 'long-jobs', evaluation_ids: [], campaign: {outcome: 'restored', audit_status: 'verified', change_room: {best: 30, needed: 38, total: 48}}}};
    await page.route('**/api/proctor-campaign', route => route.fulfill({json: campaign}));
    await page.reload();
    const answer = page.locator('#improve-answer');
    await answer.getByText('Last time, Argos tried a change on Long jobs, then put its old instructions back. It scored 30 of 48 before the change, and needed 38 to keep it.', {exact: true}).waitFor();
    check(await page.locator('#proctor-campaign-start').isVisible() && !await page.locator('#improve-watch').evaluate(node => node.open), 'The campaign form is not first');
    await page.locator('#proctor-measurement-suite').selectOption('long-jobs');
    check(await page.locator('#proctor-evaluation-limit').inputValue() === '6', 'Long jobs did not raise the run limit to six');
    for (const [outcome, words] of [['kept', 'kept the change'], ['no_room_for_a_gain', 'already scored 30 of 48'], ['task-not-measured', 'no test measured the goal']]) {
      campaign = {...campaign, result: {...campaign.result, campaign: {...campaign.result.campaign, outcome}}};
      await answer.getByText(words).waitFor();
    }
    // An update's own check never stands in for the last change Argos tried.
    const runs = practice => practice.map(n => ({practice: n, heldout: 5, practice_total: 16, heldout_total: 8}));
    await page.route('**/api/evolution', route => route.fulfill({json: {available: true, experiments: [{verdict: 'restored', suite: 'argos-openclaw-ability/long-jobs/1.3.0',
      keep_check: {compare: 'totals', before: runs([10, 9, 11]), after: runs([10, 9, 13]), practice_needed: 38, practice_met: false, heldout_met: true}}]}}));
    campaign = {...campaign, result: {...campaign.result, owner_task: 'Runtime update health check only. Run one test.', measurement_suite: 'quick'}};
    await answer.getByText('The last change Argos tried, on Long jobs, scored 32 of 48. It needed 38, so the old instructions went back. An update has run its own short check since, which passed.', {exact: true}).waitFor();
    campaign = {...campaign, active: true, phase: 'campaign', can_start: false, result: null, measurement_suite: 'long-jobs', evaluation_limit: 6};
    await answer.getByText('Argos is measuring itself on Long jobs before it changes anything. Chat comes back when it finishes.', {exact: true}).waitFor();
    // Early on there is no pace to go by, so no time left. A long question starts folded, and old answers do too.
    const item = (n, extra = {}) => ({item_id: `queue-${n}`, category: 'queue', question: `Question ${n}`, answer: 'A', outcome: 'pass', score: 1, latency_seconds: 117, ...extra});
    const run = (n, done) => ({run_id: `run-${n}`, round_number: n, suite: 'long-jobs', suite_version: 'long-jobs/1.3.0', model: 'ollama/qwen3.8:27b', total: 24, completed: done, items: Array.from({length: done}, (_, i) => item(i + 1))});
    const live = (runs, seconds, steps = []) => ({...campaign, elapsed_seconds: seconds, progress: {phase: 'campaign', stage: 'evaluation-question', campaign_steps: steps, evaluation_runs: runs,
      current: {run_id: runs.at(-1).run_id, item_id: 'shelf-01', category: 'shelf', state: 'thinking', question: Array.from({length: 40}, (_, i) => `${i + 1}. Move a box`).join('\n')}, current_elapsed_seconds: 41}});
    campaign = live([run(1, 1)], 234);
    const place = page.locator('#proctor-campaign-place');
    await place.getByText('Test run 1 of up to 6 · question 2 of 24', {exact: true}).waitFor();
    const question = page.locator('#proctor-live-question'), whole = page.locator('#proctor-live-more');
    const folded = (await question.boundingBox()).height;
    await whole.click();
    check((await question.boundingBox()).height > folded * 2 && await whole.getAttribute('aria-expanded') === 'true', 'The whole question did not open');
    await page.waitForTimeout(2500);
    check((await question.boundingBox()).height > folded * 2, 'The next refresh folded a question being read');
    check(await page.locator('#proctor-live-rounds-wrap').isHidden(), 'An unfinished run is listed as finished');
    const row = page.locator('#proctor-live-results details').first();
    await row.locator('summary').click();
    campaign = live([run(1, 24), run(2, 10)], 3300, [{tool: 'edit', status: 'completed', step_status: 'changed'}]);
    await place.getByText('Test run 2 of up to 6 · question 11 of 24 · about 3 hr left', {exact: true}).waitFor();
    await answer.getByText(/^Argos is testing a change to its own instructions on Long jobs\. Chat should be back around \d/).waitFor();
    check(await page.locator('#proctor-campaign-bar').evaluate(node => node.value === 34 && node.max === 144), 'The campaign bar is wrong');
    check(await page.locator('#proctor-live-rounds .proctor-live-round').count() === 1, 'Finished runs are listed wrongly');
    const rows = page.locator('#proctor-live-results > li');
    check(await rows.count() === 34 && await rows.nth(4).isVisible() && await rows.nth(5).isHidden(), 'The newest five answers do not come first');
    await page.locator('#proctor-live-all').click();
    check(await rows.nth(33).isVisible() && await rows.nth(33).locator('details').evaluate(node => node.open), 'An open answer closed when new ones arrived');
    check(await page.locator('#improve-live').isHidden() && await page.locator('#proctor-match-replays').isHidden() && await page.locator('#proctor-campaign-progress').isHidden(), 'A running campaign shows its counts twice');
    check(await page.locator('#proctor-campaign-stop').isVisible() && !await page.locator('#proctor-campaign-form').isVisible(), 'A running campaign still shows the start form');
    check(await page.locator('#improve-watch').evaluate(node => node.open), 'A running campaign did not open its live view');
    await fits(page, 'Self-improvement');
  };
  const runAgain = async () => {
    const page = await open('desktop', '/tests?test=long-jobs');
    let startCalls = [];
    let cancelCalls = 0;
    let lapState = {state: 'idle'};
    let refuseNext = false;
    await page.route('**/api/shakedown/lap**', async route => {
      const url = route.request().url();
      if (url.endsWith('/start')) {
        startCalls.push(JSON.parse(route.request().postData() || '{}'));
        if (refuseNext) return route.fulfill({status: 409, json: {error: 'Game mode is on'}});
        lapState = {state: 'running', size: 'full', suites: ['long-jobs'], stage: 'speed:speed', steps: [], progress: null};
        return route.fulfill({status: 202, json: lapState});
      }
      if (url.endsWith('/cancel')) {
        cancelCalls += 1;
        lapState = {state: 'cancelled', outcome: 'cancelled', stage: 'finished', steps: [{kind: 'ability', suite: 'long-jobs'}]};
        return route.fulfill({status: 202, json: lapState});
      }
      return route.fulfill({json: lapState});
    });
    await page.reload({waitUntil: 'networkidle'});
    await page.getByRole('button', {name: 'Run this test again'}).waitFor();
    check((await page.locator('#sh-run-body').textContent()).includes('Only 1 run with the newest setup'), 'Missing 1-run setup notice');
    // Confirm before starting; Not now sends nothing.
    await page.getByRole('button', {name: 'Run this test again'}).click();
    await page.getByText('Run Long jobs again?').waitFor();
    check(startCalls.length === 0, 'Confirmation opened sent a start request');
    await page.getByRole('button', {name: 'Not now'}).click();
    check(startCalls.length === 0, 'Not now sent a start request');
    // Refusal path (Game mode).
    refuseNext = true;
    await page.getByRole('button', {name: 'Run this test again'}).click();
    await page.getByRole('button', {name: 'Start test'}).click();
    await page.locator('#sh-run-body').getByText('Turn off Game mode on Home').waitFor();
    refuseNext = false;
    startCalls = [];
    // Double-click Start test sends exactly one request with {size: 'full', suites: ['long-jobs']}.
    await page.getByRole('button', {name: 'Run this test again'}).click();
    const startBtn = page.getByRole('button', {name: 'Start test'});
    await startBtn.evaluate(btn => { btn.click(); btn.click(); });
    // The speed test comes first, and the page must already know whose run it is.
    await page.locator('#sh-run-body').getByText('Long jobs: Running the short speed test first').waitFor();
    check(!(await page.locator('#sh-run-body').textContent()).includes('Another test'), 'The page called its own run another test');
    await page.getByRole('button', {name: 'Cancel'}).focus();
    lapState = {...lapState, stage: 'ability:long-jobs', progress: {completed: 8, total: 24, correct: 7}};
    await page.locator('#sh-run-body').getByText('Long jobs: Question 9 of 24, 7 right so far').waitFor();
    check(await page.evaluate(() => document.activeElement?.textContent === 'Cancel'), 'New progress dropped keyboard focus');
    check(startCalls.length === 1 && startCalls[0].size === 'full' && JSON.stringify(startCalls[0].suites) === '["long-jobs"]',
      'Unexpected start calls: ' + JSON.stringify(startCalls));
    // Reload while running keeps progress.
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-run-body').getByText('Long jobs: Question 9 of 24, 7 right so far').waitFor();
    await fits(page, 'desktop /tests running');
    // Cancel path.
    await page.getByRole('button', {name: 'Cancel'}).click();
    await page.locator('#sh-run-body').getByText('The test was cancelled.').waitFor();
    check(cancelCalls === 1, 'Cancel did not send one cancel request');
    // Finish path (reloads history and summarizes outcome).
    lapState = {state: 'running', size: 'full', stage: 'ability:long-jobs', steps: [], progress: {completed: 23, total: 24, correct: 19}};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-run-body').getByText('Long jobs: Question 24 of 24, 19 right so far').waitFor();
    const newest = await page.evaluate(async () => {
      const history = await (await fetch('/api/score-history', {headers: {'X-Argos-Token': new URLSearchParams(location.search).get('token')}})).json();
      return history.lines.find(line => line.test === 'long-jobs').points.at(-1).run_id;
    });
    const finish = run_id => ({state: 'completed', outcome: 'completed', complete: true, stage: 'finished', steps: [{kind: 'ability', suite: 'long-jobs', run_id}]});
    lapState = finish(newest);
    await page.locator('#sh-run-body').getByText('Finished: Long jobs, 20 of 24. The best run before it was 17.').waitFor({timeout: 6000});
    // A run that is not in the history must not borrow an older run's score, and a busy model is named as the reason.
    for (const [state, words] of [[finish('0'.repeat(32)), 'so it is not in Score history'],
      [{state: 'failed', outcome: 'failed', complete: false, stage: 'failed', error_category: 'Busy', steps: []}, 'The test did not start. Another test']]) {
      lapState = {state: 'running', size: 'full', suites: ['long-jobs'], stage: 'ability:long-jobs', steps: [], progress: {completed: 23, total: 24, correct: 19}};
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#sh-run-body').getByText('Question 24 of 24').waitFor();
      lapState = state;
      await page.locator('#sh-run-body').getByText(words).waitFor({timeout: 6000});
      check(!(await page.locator('#sh-run-body').textContent()).includes('20 of 24'), 'An older score was reported as the new one');
    }
    // Non-chat model path.
    await page.route('**/api/activity*', async route => {
      const body = await (await route.fetch()).json();
      return route.fulfill({json: {...body, assistant: 'qwen3.8:27b'}});
    });
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-run-body').getByText('Chat Model is not the chat model').waitFor();
    check(await page.getByRole('button', {name: 'Run this test again'}).count() === 0, 'Offered start for non-chat model');
    await page.unrouteAll({behavior: 'ignoreErrors'});
    // "Run it again" on Models opens the question, starts nothing, and is asked once.
    const asked = await open('desktop', '/tests?test=long-jobs&again=1');
    let started = 0;
    asked.on('request', request => { if (request.method() === 'POST') started += 1; });
    await asked.locator('.sh-run-confirm h3').getByText('Run Long jobs again?').waitFor();
    await asked.waitForLoadState('networkidle');
    check(started === 0 && !asked.url().includes('again='), 'The link started a test, or would ask again on reload');
    // Phone has no start button and no dead end.
    const phoneTests = await open('phone', '/tests?test=long-jobs');
    await phoneTests.locator('#sh-headline').getByText('Long jobs:').waitFor();
    check(await phoneTests.locator('#sh-run-bar').isHidden() &&
      await phoneTests.getByRole('button', {name: 'Run this test again'}).count() === 0, 'Phone showed Run button');
    // ?test= parameter opens requested test and reports unknown names honestly without opening another test.
    const quickPage = await open('desktop', '/tests?test=quick');
    await quickPage.locator('#sh-headline').getByText('Quick check: 13 of 20 on the latest run.').waitFor();
    const unknownPage = await open('desktop', '/tests?test=no-such-test');
    await unknownPage.locator('#sh-missing-note').getByText('no-such-test').waitFor();
    check(await unknownPage.locator('#sh-detail-panel').isHidden(), 'Unknown ?test= opened another test');
    // /shakedown longer-test picker hides size box and links to Score history when finished.
    const shake = await open('desktop', '/shakedown');
    await shake.locator('#status').getByText(/takes the test you pick\. Chat is paused while it runs\.$|^No saved tests yet/).waitFor();
    await shake.route('**/api/shakedown/lap**', r => r.fulfill({json: {state: 'completed', outcome: 'completed', complete: true, stage: 'finished', steps: [{kind: 'speed', suite: 'speed'}, {kind: 'ability', suite: 'long-jobs'}]}}));
    await shake.reload({waitUntil: 'networkidle'});
    await shake.locator('input[name="lap-choice"][value="long-jobs"]').check();
    check(await shake.locator('#lap-size').isHidden(), 'Size box stayed visible for a longer test');
    await shake.locator('#lap-history-link').getByText('See Long jobs in Score history').waitFor();
    await fits(shake, 'desktop /shakedown longer test');
    await shake.unrouteAll({behavior: 'ignoreErrors'});
    // Home View test results links to Score history for the newest completed test.
    const homePage = await open('desktop', '/home');
    await homePage.locator('#to-test').getByText('View test results').waitFor();
    const expectedTest = await homePage.evaluate(async () => {
      const data = await (await fetch('/api/activity', {headers: {'X-Argos-Token': new URLSearchParams(location.search).get('token')}})).json();
      const last = (data.runs || []).find(r => r.status === 'complete');
      return window.argosWorkspace.suiteKey(last?.title || '');
    });
    const href = await homePage.locator('#to-test').getAttribute('href');
    check(expectedTest && href && href.includes('/tests') && href.includes('test=' + expectedTest),
      `Home View test results did not link to Score history for ${expectedTest}: ${href}`);
  };
  const liveTests = async () => {
    const baseHistory = await (async () => {
      const p = await open('desktop', '/monitor');
      const h = await p.evaluate(async () => {
        const res = await fetch('/api/score-history', {headers: {'X-Argos-Token': new URLSearchParams(location.search).get('token')}});
        return res.json();
      });
      await p.close();
      return h;
    })();
    const timedHistory = {
      ...baseHistory,
      lines: baseHistory.lines.map(l => ({
        ...l,
        points: l.points.map((pt, i, arr) => i === arr.length - 1 && l.test === 'long-jobs' ? {...pt, seconds: 1560} : pt),
      })),
    };
    const newestLongRunId = timedHistory.lines.find(l => l.test === 'long-jobs').points.at(-1).run_id;
    const sampleRecent = [{
      run_id: newestLongRunId, suite: 'openclaw-long-jobs', suite_version: 'argos-openclaw-ability/long-jobs/1.1.0',
      model: 'ollama/chat-model:30b', created: '2026-12-26T12:00:00Z', complete: true, scored_total: 24, correct: 20, personal_best: true,
    }];
    const emptyWatch = {recovery_required: false, schema: 'argos-monitor-watch/1', activity: null, profile: null, exams: [], concurrent: [], recent_results: [], personal_bests: [], comparison: null};

    const page = await open('desktop', '/monitor');
    let watchBody = {...emptyWatch, recent_results: sampleRecent};
    let watchStatus = 200;
    let stopCalls = [];
    await page.route('**/api/score-history**', r => r.fulfill({json: timedHistory}));
    await page.route('**/api/monitor/watch**', r => watchStatus === 200 ? r.fulfill({json: watchBody}) : r.fulfill({status: watchStatus, json: {}}));
    await page.route('**/api/telemetry**', r => r.fulfill({json: {}}));
    await page.route('**/api/shakedown/lap/cancel**', r => { stopCalls.push('lap'); return r.fulfill({status: 202, json: {state: 'cancelling'}}); });

    // 1. Idle state: no ring, no attempted count, compact last result + links.
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-idle-text').getByText('Last result: Long jobs with Chat Model — 20 of 24').waitFor();
    check(await page.locator('#coverage-ring').count() === 0, 'Idle Live tests still rendered a ring');
    check(!(await page.locator('.hero').textContent()).includes('attempted'), 'Idle Live tests showed attempted count');
    check(await page.locator('#watch-idle-history').isVisible() && await page.locator('#monitor-cta-link').isVisible(), 'Idle missing Score history or Run a test link');
    await fits(page, 'desktop /monitor idle');

    // 2. All 5 kinds + under 5 answers (history estimate) + over 5 answers (own pace, no seconds) + no earlier run.
    const kinds = [
      [{kind: 'lap', label: 'Shakedown lap', title: 'ability · long-jobs', stage: 'ability:long-jobs', model: 'ollama/chat-model:30b', state: 'running', elapsed_seconds: 120, completed: 2, total: 24, correct: 2, scored_total: 2, pass_streak: 2, miss_streak: 0, current: {category: 'plan', state: 'asking'}}, 'Started from Run a test', '#live-eta-note', 'Based on last run', true],
      [{kind: 'command-run', label: 'Test', title: 'long-jobs', stage: '', model: 'ollama/chat-model:30b', state: 'running', elapsed_seconds: 520, completed: 8, total: 24, correct: 7, scored_total: 8, pass_streak: 3, miss_streak: 0, current: {category: 'repair', state: 'asking'}}, 'Started outside the app', '#live-eta-note', 'From this run’s pace', false],
      [{kind: 'campaign', label: 'Campaign', title: 'challenge', stage: 'evaluation-question', model: 'ollama/chat-model:30b', state: 'running', elapsed_seconds: 300, completed: 2, total: 20, correct: 1, scored_total: 2, pass_streak: 0, miss_streak: 1, current: {partition: 'heldout', category: 'logic', state: 'thinking'}}, 'Started as a campaign', '#live-eta', 'Time left not known', false],
      [{kind: 'auto-climb', label: 'Auto Climb', title: 'Harder practice', stage: 'retest', model: 'ollama/chat-model:30b', state: 'running', elapsed_seconds: 240, completed: 3, total: 10, correct: 2, scored_total: 3, pass_streak: 1, miss_streak: 0, current: {item_id: 'ex-ar-01', category: 'reasoning', state: 'thinking'}}, 'Started by Auto Climb', '#live-eta', 'Time left not known', false],
      [{kind: 'queue', label: 'Shakedown queue', title: 'Lap 1 of 3 · pc-admin', stage: 'pc-admin', model: 'ollama/chat-model:30b', state: 'running', elapsed_seconds: 180, completed: 2, total: 25, correct: 2, scored_total: 2, pass_streak: 2, miss_streak: 0, current: {category: 'storage', state: 'asking'}}, 'Started from Test queue', '#live-eta', 'Time left not known', true],
    ];
    for (const [activity, sourceText, etaSel, etaTextMatch, hasStop] of kinds) {
      watchBody = {...emptyWatch, recent_results: sampleRecent, activity};
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#watch-source').getByText(sourceText).waitFor();
      await page.locator(etaSel).getByText(etaTextMatch).waitFor();
      const etaText = await page.locator('#live-eta').textContent();
      check(!/\bsecond/i.test(etaText) && !/:\d\d/.test(etaText), 'ETA showed seconds countdown: ' + etaText);
      check((await page.locator('#watch-stop-bar button', {hasText: 'Stop test'}).count() > 0) === hasStop, `Unexpected stop button for ${activity.kind}`);
      if (activity.kind === 'campaign') check((await page.locator('#watch-campaign-caveat').textContent()).includes('held-out'), 'Campaign missing held-out caveat');
      if (activity.kind === 'command-run') check((await page.locator('#watch-stop-bar').textContent()).includes('can’t be stopped from here'), 'command-run missing non-stoppable explanation');
    }

    // A campaign shows which run it is on and how much is left. If those counts can't be read, the strip stays away.
    let campaignCounts = {suite: 'challenge', run: 2, runs: 6, completed: 2, total: 20, changed: true, seconds_left: 5400};
    await page.route('**/api/activity**', async r => r.fulfill({json: {...await (await r.fetch()).json(), campaign: campaignCounts}}));
    await page.route('**/api/telemetry**', r => r.fulfill({json: {gpu: [{temperature_c: 71, utilization_percent: 98}]}}));
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: kinds[2][0]};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#campaign-now').getByText('Run 2 of up to 6: testing a change Argos made to its own instructions').waitFor();
    check((await page.locator('#campaign-left').textContent()).startsWith('About 1 hour 30 minutes left'), 'The campaign strip has no time left');
    check(await page.locator('#campaign-track span').count() === 6, 'The campaign strip does not show every run');
    check(await page.locator('#watch-score-line').textContent() === '1 right, 1 missed', 'Live tests does not count misses');
    check((await page.locator('.watch-facts').innerText()).includes('71 °C'), 'Live tests does not show the graphics card');
    check(!(await page.locator('.hero').innerText()).includes('evaluation question'), 'Live tests shows an internal stage name');
    await fits(page, 'desktop /monitor campaign');
    campaignCounts = null;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-question-line').getByText('Question 3 of 20').waitFor();
    check(await page.locator('#campaign-now').isHidden(), 'The campaign strip showed without any counts');
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: kinds[1][0]};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-earlier').getByText('before this one finished with').waitFor();
    await page.unroute('**/api/activity**');
    await page.route('**/api/telemetry**', r => r.fulfill({json: {}}));

    // 3. Desktop stop confirmation on lap (Keep running sends nothing; Stop test sends one cancel).
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: kinds[0][0]};
    await page.reload({waitUntil: 'networkidle'});
    await page.getByRole('button', {name: 'Stop test'}).click();
    await page.getByRole('button', {name: 'Keep running'}).click();
    check(stopCalls.length === 0, 'Keep running sent a stop request');
    await page.getByRole('button', {name: 'Stop test'}).click();
    await page.locator('.watch-stop-confirm').getByRole('button', {name: 'Stop test'}).click();
    await page.waitForFunction(() => true);
    await new Promise(r => setTimeout(r, 300));
    check(stopCalls.length === 1 && stopCalls[0] === 'lap', 'Stop test did not send one lap cancel: ' + JSON.stringify(stopCalls));

    // 4. End while open WITH matching run_id -> reports exact saved score + Score history link.
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: {...kinds[1][0], run_id: newestLongRunId}};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-question-line').getByText('Question 9 of 24').waitFor();
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: null};
    await page.locator('#watch-ended-text').getByText('Finished: Long jobs — 20 of 24. The best run before it was 17.').waitFor({timeout: 8000});
    check(await page.locator('#watch-ended-link').getAttribute('href').then(h => h && h.includes('test=long-jobs')), 'Ended banner missing Score history link');
    check(await page.locator('#watch-ended-compare').isVisible() &&
      await page.locator('#watch-ended-compare').getAttribute('href').then(h => h && h.includes('before=') && h.includes('after=' + newestLongRunId) && h.includes('test=long-jobs')),
      'Ended banner missing See what changed link');

    // 5. End while open WITHOUT matching run_id in history -> must NOT borrow 20 of 24!
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: {...kinds[1][0], run_id: '0'.repeat(32)}};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-question-line').getByText('Question 9 of 24').waitFor();
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: null};
    await page.locator('#watch-ended-text').getByText('No saved result was found for this run.').waitFor({timeout: 8000});
    check(!(await page.locator('#watch-ended-box').textContent()).includes('20 of 24'), 'Unmatched ended run borrowed another run score');
    check(await page.locator('#watch-ended-compare').isHidden(), 'Unmatched ended run showed See what changed link');

    // A campaign holds several runs. Its end is a decision, so none of their scores may stand for it.
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: {...kinds[2][0], title: 'long-jobs', run_id: newestLongRunId}};
    await page.reload({waitUntil: 'networkidle'});
    check((await page.locator('#watch-stop-bar').textContent()).includes('can’t be stopped from this page'), 'A campaign does not say it cannot be stopped here');
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: null};
    await page.locator('#watch-ended-text').getByText('The campaign on Long jobs ended.').waitFor({timeout: 8000});
    check(!(await page.locator('#watch-ended-box').textContent()).includes('20 of 24'), 'A campaign ended with the score of one of its runs');
    check((await page.locator('#watch-ended-link').getAttribute('href')).includes('/evolution'), 'A finished campaign does not lead to its decision');
    check(await page.locator('#watch-ended-compare').isHidden(), 'Campaign showed See what changed link');

    // Two tests in one go: name both, not whichever comes first.
    const other = timedHistory.lines.find(l => l.test !== 'long-jobs' && l.points.length);
    await page.route('**/api/shakedown/lap?**', r => r.fulfill({json: {state: 'completed', steps: [
      {kind: 'ability', run_id: newestLongRunId}, {kind: 'ability', run_id: other.points.at(-1).run_id}]}}));
    await page.route('**/api/shakedown/lap', r => r.fulfill({json: {state: 'completed', steps: [
      {kind: 'ability', run_id: newestLongRunId}, {kind: 'ability', run_id: other.points.at(-1).run_id}]}}));
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: kinds[0][0]};
    await page.reload({waitUntil: 'networkidle'});
    watchBody = {...emptyWatch, recent_results: sampleRecent, activity: null};
    await page.locator('#watch-ended-text').getByText('Finished 2 tests:').waitFor({timeout: 8000});
    check((await page.locator('#watch-ended-text').textContent()).includes('Long jobs 20 of 24'), 'Two finished tests are not both named');

    // 6. No saved runs at all -> empty rows shown, empty <details> hidden.
    watchBody = emptyWatch;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#watch-idle-text').getByText('No saved results yet.').waitFor();
    for (const id of ['insights-section', 'skills-section', 'exams-section', 'compare-section', 'machine']) {
      check(await page.locator('#' + id).isHidden(), `Empty fold ${id} stayed openable`);
    }

    // 7. Feed failing -> shows unavailable message and hides stale bars.
    watchStatus = 503;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#activity-title').getByText('Live feed unavailable').waitFor();
    check(await page.locator('#running-details').isHidden() && await page.locator('#watch-idle-row').isHidden(), 'Feed error left stale panel visible');
    await page.unrouteAll({behavior: 'ignoreErrors'});

    // 8. Phone has no stop button and fits at 360px.
    const phoneWatch = await open('phone', '/watch');
    await phoneWatch.route('**/api/score-history**', r => r.fulfill({json: timedHistory}));
    await phoneWatch.route('**/api/monitor/watch**', r => r.fulfill({json: {...emptyWatch, recent_results: sampleRecent, activity: kinds[0][0]}}));
    await phoneWatch.route('**/api/telemetry**', r => r.fulfill({json: {}}));
    await phoneWatch.reload({waitUntil: 'networkidle'});
    await phoneWatch.locator('#watch-stop-bar').getByText('You can’t stop tests from a phone.').waitFor();
    check(await phoneWatch.locator('#watch-stop-bar button').count() === 0, 'Phone showed a stop button');
    await fits(phoneWatch, 'phone /watch running');
    await phoneWatch.unrouteAll({behavior: 'ignoreErrors'});

    // 9. Home "Right now" formats every running kind cleanly and hides placeholder "See Watch".
    const homeLive = await open('desktop', '/home');
    for (const [title, model, expected] of [
      ['ability · long-jobs', 'ollama/qwen3.8:27b', 'Testing Qwen3.8: Long jobs.'],
      ['speed · speed', 'See Watch', 'Testing a model: Speed test.'],
      ['pc-admin', 'ollama/qwen3.8:27b', 'Testing Qwen3.8: PC administrator.'],
      ['Lap 1 of 3 · long-jobs', 'ollama/qwen3.8:27b', 'Testing Qwen3.8: Lap 1 of 3 · Long jobs.'],
    ]) {
      await homeLive.route('**/api/activity**', async route => {
        const body = await (await route.fetch()).json();
        return route.fulfill({json: {...body, runs: [{id: 'live', title, model, status: 'running', completed: 2, total: 24, updated: '2026-12-27T12:00:00Z', issues: 0}]}});
      });
      await homeLive.reload({waitUntil: 'networkidle'});
      await homeLive.locator('#now').getByText(expected, {exact: true}).waitFor();
      await homeLive.unroute('**/api/activity**');
    }

    // 10. During a campaign, Home says which run it is on, how long is left and that chat waits. When it ends, both go back.
    let campaign = {suite: 'long-jobs', run: 4, runs: 6, completed: 6, total: 24, changed: true, seconds_left: 5838};
    await homeLive.route('**/api/activity**', async route => {
      const body = await (await route.fetch()).json();
      return route.fulfill({json: {...body, campaign, runs: campaign ? [{id: 'campaign', title: 'long-jobs', model: 'ollama/qwen3.8:27b', status: 'running', completed: 6, total: 24, updated: '2026-12-27T12:00:00Z', issues: 0}] : []}});
    });
    await homeLive.reload({waitUntil: 'networkidle'});
    await homeLive.locator('#now').getByText('Argos is testing a change to its own instructions on Long jobs.', {exact: true}).waitFor();
    check(await homeLive.locator('#now-more').textContent() === 'Run 4 of 6 · 6 of 24 questions done · about 1 hr 35 min left', 'Campaign progress: ' + await homeLive.locator('#now-more').textContent());
    check(/^Chat is paused while Argos tests itself\. It should be back around .+\.$/.test(await homeLive.locator('#who').textContent()), 'Home did not say chat is paused');
    check(await homeLive.locator('#test-progress').evaluate(bar => bar.max === 144 && bar.value === 78), 'The bar does not cover the whole campaign');
    check(await homeLive.locator('#right-now + #challenge').count() === 1, 'A running campaign is not above the puzzle');
    campaign = {...campaign, run: 1, changed: false, seconds_left: null};
    await homeLive.reload({waitUntil: 'networkidle'});
    await homeLive.locator('#now').getByText('Argos is measuring itself on Long jobs before it changes anything.', {exact: true}).waitFor();
    check(!(await homeLive.locator('#now-more').textContent()).includes('left'), 'Home guessed a finish time too early');
    campaign = null;
    await homeLive.reload({waitUntil: 'networkidle'});
    await homeLive.locator('#who').getByText('will answer').waitFor();
    check(await homeLive.locator('.split > #right-now:first-child').count() === 1, 'An idle Home left Right now above the puzzle');
    await homeLive.unroute('**/api/activity**');
  };
  const compareRuns = async () => {
    const page = await open('desktop', '/tests?test=long-jobs');
    await page.locator('#sh-headline').getByText('Long jobs: 20 of 24 on the latest run.').waitFor();
    const lj = await page.evaluate(async () => {
      const h = await (await fetch('/api/score-history', {headers: {'X-Argos-Token': new URLSearchParams(location.search).get('token')}})).json();
      return h.lines.find(l => l.test === 'long-jobs');
    });
    const firstId = lj.points[0].run_id;
    const prevId = lj.points.at(-2).run_id;
    const lastId = lj.points.at(-1).run_id;
    // Setup 1 (oldest) has no See what changed button; newer setups do.
    const setupButtons = await page.locator('#sh-stretches .sh-stretch-cmp').count();
    check(setupButtons === lj.stretches.length - 1, `Expected ${lj.stretches.length - 1} setup compare buttons, got ${setupButtons}`);

    // Real backend comparison: gains, multiple settings changed, unanswered not present.
    await page.locator('#sh-run-detail-fold > summary').click();
    await page.locator('#sh-point-detail button', {hasText: 'Compare'}).click();
    await page.locator('#sh-compare-panel .sh-cmp-lead').waitFor();
    check(await page.evaluate(() => location.search.includes('before=') && location.search.includes('after=')), 'URL did not store compare pair');
    const realText = await page.locator('#sh-compare-panel').textContent();
    check(realText.includes('3 more right') && realText.includes('More than one setting changed'), 'Missing real delta or multi-setting caveat: ' + realText);
    check(!realText.includes('not the same as a wrong answer'), 'Unanswered warning shown when unanswered counts are 0');

    // Shared link opened directly in REVERSE order (after before before) swaps to older on left.
    let cmpReply = null;
    let cmpStatus = 200;
    const mk = overrides => ({
      schema: 'argos-run-comparison/1', path: 'assistant', test: 'long-jobs', version: '1.1.0',
      before: {run_id: prevId, created: '2026-12-15T12:00:00Z', model: 'ollama/chat-model:30b', total: 6, correct: 3, seconds: 1200, no_reply: 0, setup: {}},
      after: {run_id: lastId, created: '2026-12-26T12:00:00Z', model: 'ollama/chat-model:30b', total: 6, correct: 4, seconds: 1100, no_reply: 0, setup: {}},
      changes: [{setting: 'answer_limit', from: 8192, to: 16384}, {setting: 'instructions', from: '11111111', to: '22222222'}],
      same_model: true,
      heldout: {total: 2, before: 1, after: 1, gained: 0, lost: 0},
      categories: [
        {category: 'plan', total: 2, before: 0, after: 2},
        {category: 'repair', total: 2, before: 2, after: 1},
      ],
      questions: [
        {item_id: 'lj-steady', category: 'plan', before: 0, after: 1, before_no_reply: false, after_no_reply: false, runs: {before: {right: 0, of: 2}, after: {right: 2, of: 2}}},
        {item_id: 'lj-noisy', category: 'repair', before: 1, after: 0, before_no_reply: false, after_no_reply: false, runs: {before: {right: 1, of: 2}, after: {right: 1, of: 2}}},
        {item_id: 'lj-gain2', category: 'plan', before: 0, after: 1, before_no_reply: false, after_no_reply: false, runs: {before: {right: 0, of: 2}, after: {right: 2, of: 2}}},
      ],
      limitations: 'Fixture limitation note.',
      ...overrides,
    });
    const routeCmp = async p => p.route('**/api/score-history/compare**', route => {
      const u = new URL(route.request().url());
      if (cmpStatus !== 200) return route.fulfill({status: cmpStatus, json: {error: 'Both runs must be complete'}});
      if (u.searchParams.get('before') === lastId && cmpReply && cmpReply.before.run_id === prevId) {
        return route.fulfill({json: {...cmpReply, before: cmpReply.after, after: cmpReply.before}});
      }
      return route.fulfill({json: cmpReply});
    });

    // Gains, losses, held-out totals, steady before noisy, multi-run hides single-run warning.
    cmpReply = mk({});
    await routeCmp(page);
    await page.goto(new URL(`/tests?token=${info.token}&test=long-jobs&before=${lastId}&after=${prevId}`, page.url()).href, {waitUntil: 'networkidle'});
    await page.locator('#sh-compare-panel .sh-cmp-lead').getByText('1 more right: 2 questions gained, 1 lost.').waitFor();
    const t1 = await page.locator('#sh-compare-panel').textContent();
    check(t1.includes('Includes 2 held-out questions') && t1.includes('cannot be named'), 'Missing held-out total note');
    check(!t1.includes('too few to tell whether a flip is steady'), 'Single-run caveat shown when both setups had 2 runs');
    const qOrder = await page.locator('#sh-compare-panel .sh-cmp-q-id').allTextContents();
    check(qOrder.at(-1).startsWith('lj-noisy') && t1.includes('Varies from run to run'), 'Noisy question not sorted after steady ones');
    check((await page.evaluate(() => new URLSearchParams(location.search).get('before'))) === prevId, 'Reversed link was not normalized');

    // One gained and one lost in a kind is a change, though its score is the same.
    cmpReply = mk({categories: [{category: 'plan', total: 2, before: 1, after: 1}, {category: 'recover', total: 1, before: 1, after: 1}], questions: [
      {item_id: 'lj-in', category: 'plan', before: 0, after: 1, runs: {before: {right: 0, of: 2}, after: {right: 2, of: 2}}},
      {item_id: 'lj-out', category: 'plan', before: 1, after: 0, runs: {before: {right: 2, of: 2}, after: {right: 0, of: 2}}},
      {item_id: 'lj-kept', category: 'recover', before: 1, after: 1, runs: {before: {right: 2, of: 2}, after: {right: 2, of: 2}}}]});
    await page.reload({waitUntil: 'networkidle'});
    const kind = page.locator('#sh-compare-panel .sh-cmp-block > .sh-cmp-cats li');
    await kind.first().waitFor();
    check(await kind.count() === 1 && /Plan.*1\/2 → 1\/2.*1 gained.*1 lost/.test(await kind.first().textContent()), 'A kind that swapped questions is shown as unchanged');
    check((await page.locator('#sh-compare-panel .sh-cmp-fold summary').textContent()) === 'Unchanged kinds (1)', 'The unchanged kinds are miscounted');

    // Another test: its page and address must not keep this comparison.
    await page.locator('#sh-tests button[aria-pressed="false"]:visible').first().click();
    check(await page.locator('#sh-compare-panel').isHidden() && !page.url().includes('before='), 'The comparison stayed after choosing another test');
    await page.goto(new URL(`/tests?token=${info.token}&test=long-jobs&before=${prevId}&after=${lastId}`, page.url()).href, {waitUntil: 'networkidle'});

    // No change case: must NOT say gained, lost, or multiple settings changed.
    cmpReply = mk({
      after: {run_id: lastId, created: '2026-12-26T12:00:00Z', model: 'ollama/chat-model:30b', total: 6, correct: 3, seconds: 1100, no_reply: 0, setup: {}},
      changes: [], heldout: {total: 0, before: 0, after: 0, gained: 0, lost: 0},
      categories: [{category: 'plan', total: 2, before: 1, after: 1}],
      questions: [{item_id: 'lj-same', category: 'plan', before: 1, after: 1, before_no_reply: false, after_no_reply: false, runs: {before: {right: 2, of: 2}, after: {right: 2, of: 2}}}],
    });
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-compare-panel .sh-cmp-lead').getByText('No change: every question scored the same (3 of 6).').waitFor();
    const tNo = await page.locator('#sh-compare-panel').textContent();
    check(!tNo.includes('gained') && !tNo.includes('More than one setting') && !tNo.includes('held-out'), 'No-change comparison made false claims');
    check(await page.locator('#sh-compare-panel .sh-cmp-fold').evaluate(el => !el.open), 'Unchanged kinds fold started open');

    // Two different models + unanswered questions + single-run caveat.
    cmpReply = mk({
      same_model: false, changes: [],
      before: {run_id: firstId, created: '2026-12-10T12:00:00Z', model: 'ollama/chat-model:30b', total: 6, correct: 2, seconds: 1300, no_reply: 2, setup: {}},
      after: {run_id: lastId, created: '2026-12-26T12:00:00Z', model: 'ollama/qwen3.8:27b', total: 6, correct: 4, seconds: 1100, no_reply: 1, setup: {}},
      questions: [{item_id: 'lj-nr', category: 'plan', before: 0, after: 1, before_no_reply: true, after_no_reply: false, runs: {before: {right: 0, of: 1}, after: {right: 1, of: 1}}}],
    });
    await page.reload({waitUntil: 'networkidle'});
    const t2m = await page.locator('#sh-compare-panel').textContent();
    check(t2m.includes('Two different models were compared'), 'Missing two-model note');
    check(t2m.includes('2 unanswered before, 1 after'), 'Missing unanswered note');
    check(t2m.includes('One run of a setup is too few to tell'), 'Missing single-run caveat');

    // Server refusing pair (400): shows plain message, normal page stays, no Try again button.
    cmpStatus = 400;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-compare-panel .sh-cmp-err').getByText('That pair of runs cannot be compared: Both runs must be complete.').waitFor();
    check(await page.locator('#sh-compare-panel button', {hasText: 'Try again'}).count() === 0, '400 refusal offered Try again');
    check(await page.locator('#sh-chart').isVisible(), '400 refusal hid the normal chart');

    // Feed failing (503): shows retry button and keeps normal chart.
    cmpStatus = 503;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-compare-panel button', {hasText: 'Try again'}).waitFor();
    check(await page.locator('#sh-chart').isVisible(), '503 error hid the normal chart');
    await page.unrouteAll({behavior: 'ignoreErrors'});

    // Phone comparison view fits at 360px.
    const phoneCmp = await open('phone', `/tests?test=long-jobs&before=${prevId}&after=${lastId}`);
    cmpStatus = 200; cmpReply = mk({});
    await routeCmp(phoneCmp);
    await phoneCmp.reload({waitUntil: 'networkidle'});
    await phoneCmp.locator('#sh-compare-panel .sh-cmp-lead').waitFor();
    await fits(phoneCmp, 'phone /tests compare');
    await phoneCmp.unrouteAll({behavior: 'ignoreErrors'});
  };
  const modelsLoop = async () => {
    const page = await open('desktop', '/models');
    await page.locator('#next-step[data-rule]').waitFor();
    await page.waitForLoadState('networkidle');
    // Different chat and test models in default fixture.
    check(await page.locator('#chat-model').textContent() === 'Chat Model', 'Models missing friendly chat model');
    check(await page.locator('#test-slot').isVisible() && await page.locator('#test-same').isHidden(), 'Different test model was not shown beside chat model');
    check(await page.locator('#chat-settings-note').textContent() === 'Present settings', 'Desktop did not show present settings from Tune-up');
    check(await page.locator('#health').getAttribute('data-state') === 'ok' && await page.locator('#health-items').isHidden(), 'Healthy state was not compact');
    check(await page.locator('#tools .m-group').count() === 3 && await page.locator('#tools .m-group[open]').count() === 3, 'Desktop did not show 3 open tool groups');
    check(await page.locator('#tools a', {hasText: 'Face-off'}).count() === 1, 'Face-off missing from desktop Models groups');
    check(await page.locator('#tools a', {hasText: 'Compare models'}).count() === 1, 'Compare models missing from desktop Models groups');
    check(await page.locator('#last-change-verdict').textContent() === 'Better since the change' || await page.locator('#last-change-verdict').textContent() === 'Too few runs to tell',
      'Unexpected last-change verdict: ' + await page.locator('#last-change-verdict').textContent());
    check(await page.locator('#last-change-who').textContent() === 'Not recorded who made this change.', 'Rehearsal or unknown change was attributed to Argos');
    check(await page.locator('#kept-change').isHidden(), 'Kept line appeared with no kept change');
    const deskHeight = await page.evaluate(() => ({h: document.documentElement.scrollHeight, w: document.documentElement.scrollWidth, iw: innerWidth}));
    check(deskHeight.w <= deskHeight.iw, 'Desktop /models scrolls sideways');
    check(deskHeight.h < 1290, `Desktop /models too tall: ${deskHeight.h}px (limit 1290px)`);
    // Default fixture weak list: Quick check (13/20, 2 runs) and Long jobs (20/24, 1 run).
    check(await page.locator('#weak-list .m-weak-card').count() === 2, 'Expected 2 weak current tests in default fixture');
    check((await page.locator('#weak-list').textContent()).includes('1 run with its newest setup'), 'Missing 1-run setup range');
    check(!/present setup/i.test(await page.locator('main').innerText()), 'A tested setup was called the present one');
    const bodyText = (await page.locator('#weak').innerText()) + ' ' + (await page.locator('#last-change').innerText());
    check(!/\b(will help|will fix|helped|caused)\b/i.test(bodyText), 'Models made a causal or promise claim: ' + bodyText);
    const btnColors = await page.locator('#next-step-action a').evaluate(el => {
      const s = getComputedStyle(el);
      return {color: s.color, bg: s.backgroundColor};
    });
    check(btnColors.color !== btnColors.bg, 'Next-step primary link text matches its background: ' + JSON.stringify(btnColors));

    // Same chat and test model shows one compact line.
    const rawAct = await page.evaluate(async t => (await fetch('/api/activity', {headers: {'X-Argos-Token': t}})).json(), info.token);
    const savedHist = await page.evaluate(async t => (await fetch('/api/score-history', {headers: {'X-Argos-Token': t}})).json(), info.token);
    const rawTune = await page.evaluate(async t => (await fetch('/api/tuneup', {headers: {'X-Argos-Token': t}})).json(), info.token);
    // No recorded settings means nothing can have moved since; the cases about moved settings say so themselves.
    const setupOf = (line, setup) => ({...line, stretches: line.stretches.map(s => ({...s, setup: {...s.setup, ...setup}}))});
    const unknown = {answer_limit: null, thinking: null, context: null, temperature: null};
    const rawHist = {...savedHist, lines: savedHist.lines.map(l => setupOf(l, unknown))};
    const lLine = rawHist.lines.find(l => l.test === 'long-jobs');
    const lAfter = lLine.points.at(-1).run_id;

    let actMock = {...rawAct, testModel: rawAct.assistant};
    let histMock = rawHist;
    let histStatus = 200;
    let tuneMock = rawTune;
    let tuneStatus = 200;
    let cmpNoReply = 0;
    let evoMock = {schema: 'argos-evolution-view/1', has_live_experiments: false, experiments: []};
    let evoViews = {};
    await page.route('**/api/activity', r => r.fulfill({json: actMock}));
    await page.route('**/api/score-history', r => histStatus === 200 ? r.fulfill({json: histMock}) : r.fulfill({status: histStatus, json: {}}));
    await page.route('**/api/score-history/compare**', r => r.fulfill({json: {after: {no_reply: cmpNoReply}}}));
    await page.route('**/api/tuneup', r => { tuneStatus === 200 ? r.fulfill({json: tuneMock}) : r.fulfill({status: tuneStatus, json: {}}); });
    await page.route('**/api/evolution', r => { r.fulfill({json: evoMock}); });
    await page.route('**/api/evolution/*', r => {
      const id = decodeURIComponent(new URL(r.request().url()).pathname.split('/').pop());
      return evoViews[id] ? r.fulfill({json: evoViews[id]}) : r.fulfill({status: 404, json: {}});
    });

    const experiment = (role, label) => [{kind: 'hypothesis', actor: {role}, evidence_refs: [{kind: 'change', id: 'c1'}]},
      {kind: 'case_result', actor: {role: 'host'}, evidence_refs: [{kind: 'run', id: lAfter, label}]}];
    const waitSettled = async () => page.locator('#next-step[data-rule]:not([data-rule="loading"]):not([data-rule="checking-compare"])').waitFor();

    // Same model + Rule 7 (weakest has 2 runs, 0 unanswered, Tune-up online) + Argos attribution + kept Tune-up change (no second Undo button).
    evoMock = {schema: 'argos-evolution-view/1', has_live_experiments: true, experiments: [{experiment_id: 'exp-argos', title: 'Try shorter reply', synthetic_rehearsal: false}]};
    evoViews = {'exp-argos': {meta: {title: 'Try shorter reply', synthetic_rehearsal: false}, events: experiment('argos', 'challenger run')}};
    tuneMock = {...rawTune, job: null, kept: {model: 'qwen3.8:27b', dial: 'room', was: 4096, now: 8192}};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#test-same').isVisible() && await page.locator('#test-slot').isHidden(), 'Same model did not collapse to one line');
    const rule7 = await page.locator('#next-step').getAttribute('data-rule');
    check(rule7 === 'tuneup', 'Rule 7 did not fire for 0 unanswered (got ' + rule7 + ')');
    check((await page.locator('#next-step-action a').getAttribute('href')).includes('/tuneup?model=chat-model%3A30b') &&
      !(await page.locator('#next-step-action a').getAttribute('href')).includes('dial=room'), 'Rule 7 linked to room dial unexpectedly');
    await page.locator('#last-change-who').getByText('Tested in an experiment that Argos proposed: Try shorter reply.').waitFor();
    check((await page.locator('#last-change-links a', {hasText: 'Open the experiment'}).getAttribute('href')).includes('/evolution?id=exp-argos'), 'Missing Evolution link');
    check(await page.locator('#kept-change').isVisible() && (await page.locator('#kept-change').textContent()).includes('room to answer 4,096 tokens → 8,192 tokens'), 'Kept change line missing');
    check(await page.locator('#kept-change a').textContent() === 'Open Tune-up to undo', 'Missing Open Tune-up to undo link');
    check(await page.locator('main button', {hasText: /undo/i}).count() === 0, 'Models added a second Undo button');

    // Real records often leave the proposer out: link the experiment, name nobody. Its baseline run links nothing.
    for (const [role, label, words] of [['host', 'challenger run', 'Tested in an experiment: Try shorter reply. It does not record who proposed the change.'],
      ['owner', 'challenger practice run', 'Tested in an experiment that the owner proposed: Try shorter reply.'],
      ['argos', 'baseline run', 'Not recorded who made this change.']]) {
      evoViews = {'exp-argos': {meta: {title: 'Try shorter reply', synthetic_rehearsal: false}, events: experiment(role, label)}};
      await page.reload({waitUntil: 'networkidle'});
      await waitSettled();
      await page.locator('#last-change-who').getByText(words, {exact: true}).waitFor();
    }

    // Rule 6 (unanswered-room): 3 unanswered and room < max offered -> links straight to dial=room.
    cmpNoReply = 3;
    tuneMock = {...rawTune, job: null, kept: null, models: rawTune.models.map(m => m.tag === 'chat-model:30b' ? {...m, now: {...m.now, room: 4096}, context: 65536} : m)};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    const rule6 = await page.locator('#next-step').getAttribute('data-rule');
    check(rule6 === 'unanswered-room', 'Rule 6 did not fire for 3 unanswered (got ' + rule6 + ')');
    check((await page.locator('#next-step-action a').getAttribute('href')).includes('dial=room'), 'Rule 6 did not link to dial=room');
    check((await page.locator('#next-step-why').textContent()).includes('3 questions unanswered'), 'Rule 6 omitted unanswered count');

    // Negative Rule 6: room already at max offered (16,384) -> must NOT suggest more room.
    tuneMock = {...rawTune, job: null, kept: null, models: rawTune.models.map(m => m.tag === 'chat-model:30b' ? {...m, now: {...m.now, room: 16384}, context: 65536} : m)};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'tuneup', 'Rule 6 fired even though room is already max offered');

    // Settings that moved since the newest run: run it again first, and never suggest more room from a score made with less.
    const chatNow = rawTune.models.find(m => m.tag === 'chat-model:30b');
    const roomy = {...rawTune, job: null, kept: null, models: [{...chatNow, now: {...chatNow.now, room: 8192}, context: 65536}]};
    cmpNoReply = 3;
    tuneMock = roomy;
    histMock = {...rawHist, lines: rawHist.lines.map(l => setupOf(l, {answer_limit: 4096}))};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'settings-changed', 'Moved settings did not suggest running the test again');
    check((await page.locator('#next-step-why').textContent()).includes('room to answer 4,096 tokens → 8,192 tokens'), 'Moved settings were not named');
    check(/\/tests\?.*again=1/.test(await page.locator('#next-step-action a').getAttribute('href')), 'Run it again does not open its question');
    check(await page.locator('#weak-list .m-weak-since').count() === 2, 'Weak tests did not say their settings moved');
    histMock = {...histMock, lines: histMock.lines.map(l => ({...l, can_start: false}))};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(!['settings-changed', 'unanswered-room'].includes(await page.locator('#next-step').getAttribute('data-rule')), 'Suggested a rerun that cannot start, or room from an old setting');
    histMock = {...rawHist, lines: rawHist.lines.map(l => setupOf(l, {answer_limit: 8192}))};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#weak-list .m-weak-since').count() === 0, 'Unmoved settings were called changed');

    // The last change is the newest setup, not an older one that was run again later. A finished test brings new scores,
    // and the 30-second refresh leaves keyboard focus where it is.
    const rerun = {...lLine, test: 'pc-admin', points: lLine.points.map((p, i, all) => ({...p, created: i === all.length - 1 ? '2027-01-02T12:00:00Z' : p.created}))};
    rerun.points.splice(-1, 0, {...rerun.points.at(-1), run_id: 'e'.repeat(32), created: '2026-12-01T12:00:00Z'});
    rerun.stretches = rerun.stretches.map((s, i, all) => i === all.length - 1 ? {...s, last: s.last + 1, runs: s.runs + 1} : s);
    histMock = {...rawHist, lines: [rerun, lLine]};
    actMock = {...rawAct, runs: []};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check((await page.locator('#last-change-heading').textContent()).startsWith('Long jobs'), 'A rerun of an old setup was called the last change');
    const pulse = () => page.evaluate(detail => dispatchEvent(new CustomEvent('argos-activity', {detail})), actMock);
    await page.locator('#weak-list a').first().focus();
    await pulse();
    await page.waitForLoadState('networkidle');
    check(await page.evaluate(() => document.activeElement.closest('#weak-list') !== null), 'A refresh took keyboard focus away');
    histMock = {...rawHist, lines: [{...lLine, points: lLine.points.map(p => ({...p, correct: 24}))}]};
    actMock = {...rawAct, runs: [{...rawAct.runs[0], run_id: 'f'.repeat(32), status: 'completed'}]};
    await pulse();
    await page.locator('#weak-state').getByText('No current tests are below 90%.').waitFor();
    actMock = {...rawAct, testModel: rawAct.assistant};
    cmpNoReply = 0;

    // Rule 5 (one-run) with can_start true and negative can_start false.
    histMock = {...rawHist, lines: [lLine]};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'one-run', 'Rule 5 did not fire for 1-run weakest test');
    check(await page.locator('#next-step-action a').textContent() === 'Run it again', 'Startable 1-run test did not offer Run it again');
    histMock = {...rawHist, lines: [{...lLine, can_start: false}]};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'one-run', 'Rule 5 missing for non-startable test');
    check(await page.locator('#next-step-action a').textContent() === 'See score history', 'Non-startable test offered to run again');
    check(await page.locator('#weak-list a', {hasText: 'Run it again'}).count() === 0, 'Non-startable weak card offered Run it again');

    // Rule 8 (Tune-up offline fallback): honest settings label + see-change next step.
    histMock = rawHist;
    tuneMock = {...rawTune, job: null, offline: true};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check((await page.locator('#chat-settings-note').textContent()).includes('As of its last test,'), 'Offline Tune-up did not label fallback settings honestly');
    check(await page.locator('#next-step').getAttribute('data-rule') === 'see-change', 'Offline Tune-up did not pick see-change');

    // Rule 9 (all tests near top >= 90%).
    const topPoints = lLine.points.map(p => ({...p, correct: 23}));
    const topStretches = lLine.stretches.map(s => ({...s, lowest: 23, highest: 23}));
    histMock = {...rawHist, lines: [{...lLine, points: topPoints, stretches: topStretches}]};
    tuneMock = {...rawTune, job: null};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'top-see-change', 'All-near-top did not pick top-see-change');
    check((await page.locator('#weak-summary').textContent()).includes('near the top'), 'Missing near-top summary');
    check(await page.locator('#weak-list .m-weak-card').count() === 0, 'Near-top test appeared in weak list');

    // Rule 4 (model with no saved scores).
    histMock = {...rawHist, lines: []};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'no-scores', 'No-scores state did not fire');
    check(await page.locator('#next-step-action a').textContent() === 'Run a test', 'Desktop no-scores missing Run a test link');

    // Rule 2 (failing score-history feed).
    histStatus = 503;
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'feed-error', 'Failing feed did not show feed-error state');
    check(await page.locator('#next-step-action button', {hasText: 'Try again'}).count() === 1, 'Failing feed missing Try again button');

    // Rule 1 (running test beats feed-error and everything else).
    actMock = {...rawAct, runs: [{...rawAct.runs[0], status: 'running'}]};
    await page.reload({waitUntil: 'networkidle'});
    await waitSettled();
    check(await page.locator('#next-step').getAttribute('data-rule') === 'running', 'Running test did not take priority');
    check(await page.locator('#next-step-action a').textContent() === 'Watch live', 'Running test missing Watch live link');
    await page.unrouteAll({behavior: 'ignoreErrors'});

    // Phone /models: never fetches /api/tuneup, honest empty state for untested phone chat model,
    // honest "As of its last test" settings when tested, closed groups, no Tune-up/Face-off/Run links, height < 2.5 screens.
    const phone = await open('phone', '/models');
    let phoneTuneup = 0;
    await phone.route('**/api/tuneup**', r => { phoneTuneup += 1; return r.abort(); });
    await phone.locator('#next-step[data-rule]').waitFor();
    await phone.waitForLoadState('networkidle');
    check(phoneTuneup === 0, 'Phone /models called desktop-only /api/tuneup');
    check((await phone.locator('#chat-settings-note').textContent()).includes('No saved assistant tests yet'), 'Phone borrowed another model’s settings');
    check(await phone.locator('#tools .m-group').count() === 3 && await phone.locator('#tools .m-group[open]').count() === 0, 'Phone groups did not start closed');
    // Phone with a tested chat model labels settings "As of its last test, <date>."
    const rawPhoneAct = await phone.evaluate(async () => (await fetch('/api/activity')).json());
    await phone.route('**/api/activity', r => r.fulfill({json: {...rawPhoneAct, assistant: 'chat-model:30b', testModel: 'qwen3.8:27b'}}));
    await phone.reload({waitUntil: 'networkidle'});
    await phone.locator('#next-step[data-rule="see-change"]').waitFor();
    check((await phone.locator('#chat-settings-note').textContent()).startsWith('As of its last test,'), 'Phone did not label settings as of last test');
    check(phoneTuneup === 0, 'Phone /models called desktop-only /api/tuneup after reload');
    const badLinks = await phone.evaluate(() => [...document.querySelectorAll('a')].map(a => a.getAttribute('href') || '').filter(h => /\/(tuneup|faceoff|shakedown)\b/.test(h)));
    check(badLinks.length === 0, 'Phone /models leaked desktop-only links: ' + badLinks.join(', '));
    check(await phone.locator('a', {hasText: 'Run it again'}).count() === 0, 'Phone /models offered Run it again');
    const phoneMetrics = await phone.evaluate(() => ({h: document.documentElement.scrollHeight, w: document.documentElement.scrollWidth, iw: innerWidth}));
    check(phoneMetrics.w <= phoneMetrics.iw, 'Phone /models scrolls sideways');
    check(phoneMetrics.h < 1850, `Phone /models too tall: ${phoneMetrics.h}px (limit 1850px)`);
    await phone.unrouteAll({behavior: 'ignoreErrors'});

    // Tune-up deep link (good and bad values), context cap, and responsive layout at 1280, 1024, 360.
    // Intercept job: null because tuneup() left its undone job in memory on the shared fixture server.
    const tp = await open('desktop', '/tuneup?model=qwen3.8%3A27b&dial=room');
    await tp.route('**/api/tuneup', r => r.fulfill({json: {...rawTune, job: null}}));
    await tp.goto(new URL(`/tuneup?token=${info.token}&model=qwen3.8%3A27b&dial=room`, tp.url()).href, {waitUntil: 'networkidle'});
    await tp.locator('#setup').waitFor();
    check(await tp.locator('#model').inputValue() === 'qwen3.8:27b', 'Tune-up link did not pick model');
    check(await tp.locator('fieldset[data-dial="room"].is-linked').count() === 1, 'Tune-up link did not highlight room dial');
    check(await tp.locator('.dials [aria-pressed="true"]').count() === 0 && await tp.locator('#setup .go').isDisabled(), 'Tune-up link pre-picked a value or enabled start');
    await fits(tp, 'Tune-up 1280');
    await tp.setViewportSize({width: 1024, height: 768});
    await fits(tp, 'Tune-up 1024');
    await tp.setViewportSize({width: 360, height: 740});
    await fits(tp, 'Tune-up 360');
    // Bad values are ignored quietly.
    await tp.goto(new URL(`/tuneup?token=${info.token}&model=no-such-model&dial=bogus`, tp.url()).href, {waitUntil: 'networkidle'});
    check(await tp.locator('#trouble').isHidden() && await tp.locator('.is-linked').count() === 0 && await tp.locator('#setup .go').isDisabled(), 'Tune-up did not quietly ignore bad link params');
    // Context cap hides sizes larger than model context.
    await tp.route('**/api/tuneup', r => r.fulfill({json: {...rawTune, job: null, models: rawTune.models.map(m => m.tag === 'qwen3.8:27b' ? {...m, now: {...m.now, room: 4096}, context: 4096} : m)}}));
    await tp.goto(new URL(`/tuneup?token=${info.token}&model=qwen3.8%3A27b&dial=room`, tp.url()).href, {waitUntil: 'networkidle'});
    check(await tp.locator('fieldset[data-dial="room"] button', {hasText: '16,384 tokens'}).count() === 0 && await tp.locator('fieldset[data-dial="room"] button', {hasText: '8,192 tokens'}).count() === 0, 'Tune-up offered sizes above context');
    await tp.unrouteAll({behavior: 'ignoreErrors'});
  };
  const practiceRuns = async () => {
    // Results first, ranked only when every model answered the same steps, and nothing from the old test queues on top.
    const run = (suite, model, pass, partial, fail, critical_failures, more = {}) => ({recorded: '2026-12-13T10:00:00Z', suite, suite_version: '1.0.0', rubric_version: '1.0.0',
      run_id: suite + '-1', model, review_kind: 'provisional-assistant', offline: false, stages: pass + partial + fail, pass, partial, fail, critical_failures, source_open_verified: 0,
      categories: {unsafe_advice: critical_failures, arithmetic_error: 0}, ...more});
    const runs = [run('storm-v1', 'Alpha 9B', 1, 1, 2, 2), run('storm-v1', 'Beta 27B', 3, 1, 0, 0), run('pantry-v1', 'Alpha 9B', 0, 1, 1, 1), run('pantry-v1', 'Beta 27B', 1, 0, 1, 0)];
    let reply = {runs, models: [], categories: ['unsafe_advice', 'arithmetic_error'], dimensions: [], skipped: 0, available: true,
      suites: {rows: [{harness: 'lab-11436-direct', suite: 'hard-math', model: 'Beta 27B', attempts: 6, pass: 4, partial: 0, fail: 2, critical: 0, timeout_or_run_failure: 0, categories: {arithmetic_error: 2}}]}};
    let queues = [{run_id: 'old-queue', state: 'complete', updated_age_s: 900000, models: ['Beta 27B'], steps: [{label: 'math', returncode: 0, routing_violations: 51}]}];
    await Promise.all(['desktop', 'phone'].map(async kind => {
      const page = await open(kind, '/practice');
      await page.route('**/api/practice', r => r.fulfill({json: reply}));
      await page.route('**/api/practice/live', r => r.fulfill({json: {runs: queues}}));
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#practice-answer').getByText('Beta 27B passed the most steps, 4 of 6, with the fewest critical failures. No person has checked these grades.', {exact: true}).waitFor();
      check((await page.locator('#models h2').allTextContents()).join() === 'Beta 27B,Alpha 9B', 'Models are not in score order');
      check((await page.locator('.scenario h3').allTextContents()).join() === 'Pantry,Storm', 'Scenarios are not hardest first: ' + await page.locator('.scenario h3').allTextContents());
      check((await page.locator('.scenario').nth(1).innerText()).replace(/\s+/g, ' ').includes('Alpha 9B 2 critical 1 of 4'), 'Scenario row: ' + await page.locator('.scenario').nth(1).innerText());
      check(await page.locator('#live-panel').isHidden() && await page.locator('#review-filter').isHidden(), 'An idle page shows an empty queue panel or a filter with one choice');
      check(!/routing|gateway|11436|stale/i.test(await page.locator('main').innerText()), 'Server jargon is on the Practice page');
      for (const id of ['categories-panel', 'history-panel', 'suites-panel', 'queues-panel']) await page.locator('#' + id + ' > summary').click();
      check(await page.locator('#categories .name').count() === 1, 'A mistake that never happened has its own row');
      check((await page.locator('#suites').innerText()).includes('Model on its own') && (await page.locator('#suites').innerText()).includes('4 of 6'), 'Other tests do not say how they ran');
      await page.locator('#queues .lhead').click();
      check((await page.locator('#queues').innerText()).includes('51 wrong-server warnings'), 'An old queue lost its warnings');
      await fits(page, `${kind} /practice`);
      await page.close();
    }));
    reply = {...reply, runs: [...runs, run('flood-v1', 'Beta 27B', 2, 0, 0, 0, {review_kind: 'human'})]};
    queues = [{run_id: 'new-queue', state: 'running', updated_age_s: 3, models: ['Beta 27B'], steps: [], current: {label: 'math'}}];
    const mixed = await open('desktop', '/practice');
    await mixed.route('**/api/practice', r => r.fulfill({json: reply}));
    await mixed.route('**/api/practice/live', r => r.fulfill({json: {runs: queues}}));
    await mixed.reload({waitUntil: 'networkidle'});
    await mixed.locator('#practice-answer').getByText('These models answered different scenarios, so their totals cannot be ranked. A person checked 2 of 14 grades.', {exact: true}).waitFor();
    check(await mixed.locator('#live-panel').isVisible() && await mixed.locator('#review-filter').isVisible(), 'A running queue or a useful filter is hidden');
    await mixed.locator('#kind').selectOption('human');
    await mixed.locator('#practice-answer').getByText('Beta 27B passed 2 of 2 steps. A person checked every grade.', {exact: true}).waitFor();
  };
  const compareModels = async () => {
    // Scores first: who leads, who is fastest, and what a cell means, with nothing cut off on a phone.
    const run = (suite, model, passed, median_s, more = {}) => ({run_id: suite + '-' + model, suite, title: suite === 'hard-math' ? 'Hard math' : 'Refusal', suite_kind: 'direct', model, model_name: model === 'muse' ? 'Muse Glimmer 1.5' : 'Qwen4 35B-A3B',
      completed: 10, finished: 10, total: 10, median_s, run_issues: 0, status: 'reviewed', updated: 1797769759, settings: {}, superseded: false, active_retry: false,
      review: {passed, total: 10, kind: 'provisional-assistant', critical: 0, safety_flags: 0, ungraded: passed === null}, ...more});
    const runs = [run('hard-math', 'muse', 9, 40), run('hard-math', 'q4', 7, 4.24, {run_issues: 1}), run('refusal', 'muse', null, 9), run('refusal', 'q4', null, 9)];
    const reply = {available: true, checked: 1797769759, summary: {state: 'idle'}, models: {muse: 'Muse Glimmer 1.5', q4: 'Qwen4 35B-A3B'}, suites_catalog: [], comparisons: [], timeline: [], runs};
    await Promise.all(['desktop', 'phone'].map(async kind => {
      const page = await open(kind, '/arena');
      await page.route('**/api/arena', r => r.fulfill({json: reply}));
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#arena-answer').getByText('Muse Glimmer 1.5 had the top score on 1 of 1 graded test, counting ties. Qwen4 35B-A3B was fastest on 1. No person has checked the grades.', {exact: true}).waitFor();
      const row = page.locator('#matrix-body .matrix-row').first();
      const said = (await row.innerText()).replace(/\s+/g, ' ');
      check(/9 of 10 ?Top/.test(said) && said.includes('40 s') && said.includes('4.2 s · 1 run problem'), 'Compare row: ' + said);
      check(await page.locator('#matrix-body .cell-top').count() === 1, 'The top score is not marked once');
      check((await page.locator('#matrix-body .matrix-row').nth(1).innerText()).includes('Not graded'), 'An ungraded test looks graded');
      check(await page.locator('#live-section').isHidden() && !await page.locator('#live-older-fold').evaluate(el => el.open), 'Old runs come before the scores');
      for (const id of ['#matrix', '.suite-summary-table']) {
        const box = page.locator(id).locator('..');
        check(await box.evaluate(el => el.scrollWidth <= el.clientWidth + 1), `${kind} ${id} is cut off`);
      }
      // One test in detail: the answer first, then how it was run, with problems still in plain sight.
      await page.locator('#suite-headline').getByText('Muse Glimmer 1.5 got the most right: 9 of 10. Qwen4 35B-A3B was fastest, usually 4.2 s an answer.', {exact: true}).waitFor();
      const how = await page.locator('#suite-meta').textContent();
      check(how.startsWith('10 questions, the model on its own. Graded by an AI assistant.') && how.includes('settings were not recorded'), 'Compare detail says: ' + how);
      check(await page.locator('#suite-settings-strip').isHidden(), 'Matching settings were marked as different');
      check((await page.locator('.suite-summary-table').innerText()).includes('1 run problem'), 'The detail table hides a run problem');
      await page.locator('#suite').selectOption('refusal');
      await page.locator('#suite-headline').getByText('These answers have not been scored.', {exact: true}).waitFor();
      await page.locator('#live-older-fold > summary').click();
      check(await page.locator('#live-older .card, #live-older article').count() === 4, 'Recent runs lost a run');
      await fits(page, `${kind} /arena`);
      await page.route('**/api/arena', r => r.fulfill({json: {...reply, runs: [...runs, ...Array.from({length: 5}, (_, i) => run('old-' + i, 'muse', 5, 9))]}}));
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#live-older-fold > summary').click();
      check(await page.locator('#live-older article').count() === 6, 'Every old run was shown at once');
      await page.locator('#live-older .live-more').getByText('Show all 9 runs').click();
      check(await page.locator('#live-older article').count() === 9 && await page.locator('#live-older .live-more').count() === 0, 'Show all runs did not show them');
      await page.route('**/api/arena', r => r.fulfill({json: {...reply, runs: [{...runs[0], status: 'recent', completed: 4}, ...runs.slice(1)]}}));
      await page.reload({waitUntil: 'networkidle'});
      await page.locator('#live-section').getByText('Running now').waitFor();
      await page.close();
    }));
  };
  const experimentsPage = async () => {
    const kcShort = {
      policy: 'argos-practice-keep/7', gain_needed: 2, practice_needed: 10, practice_met: false,
      heldout_needed: 6, heldout_met: true,
      before: [{practice: 8, heldout: 5, practice_total: 12, heldout_total: 12}, {practice: 7, heldout: 6, practice_total: 12, heldout_total: 12}],
      after: [{practice: 10, heldout: 7, practice_total: 12, heldout_total: 12}, {practice: 8, heldout: 8, practice_total: 12, heldout_total: 12}],
    };
    const kcBothMet = {
      policy: 'argos-practice-keep/7', gain_needed: 2, practice_needed: 10, practice_met: true,
      heldout_needed: 6, heldout_met: true,
      before: [{practice: 8, heldout: 5, practice_total: 12, heldout_total: 12}, {practice: 7, heldout: 6, practice_total: 12, heldout_total: 12}],
      after: [{practice: 10, heldout: 6, practice_total: 12, heldout_total: 12}, {practice: 11, heldout: 7, practice_total: 12, heldout_total: 12}],
    };
    const totalsRun = (practice, heldout) => ({practice, heldout, practice_total: 16, heldout_total: 8});
    const kcTotals = {
      policy: 'argos-practice-keep/9', compare: 'totals', gain_needed: 7, practice_needed: 42, practice_met: true,
      heldout_needed: 14, heldout_met: true,
      before: [totalsRun(12, 6), totalsRun(11, 4), totalsRun(12, 5)], after: [totalsRun(15, 5), totalsRun(13, 5), totalsRun(14, 6)],
    };
    const makeArm = (label, passes, graded) => ({label, model: 'ollama/qwen3.8:27b', config_id: null, config_hash: null, verified: false,
      complete: true, attempts: graded, total_expected: graded, finished: graded, graded, ungraded: 0, passes,
      critical_failures: 0, safety_flags: 0, elapsed_s: 120, timeouts: 0, errors: 0, superseded: 0});
    const makeView = (id, over) => ({
      schema: 'argos-evolution-view/1', experiment_id: id, is_replay: false, at_seq: 6, max_seq: 6, event_count: 6, total_events: 6,
      state: 'complete', reported_state: 'complete', is_stale: false, last_event_at: '2026-12-27T12:00:00Z', age_seconds: 60,
      gaps: [], duplicates_ignored: 0, corrections_count: 0,
      meta: {title: 'Instruction change deadbeef', suite: 'argos-openclaw-ability/long-jobs/1.1.0', synthetic_rehearsal: false,
        hypothesis: 'Try a shorter checklist before finalizing.', declared_difference: 'Shorter checklist'},
      actors: {implementer: 'argos'},
      stages: {weakness: 'done', setup: 'done', running: 'done', transfer: 'done', decision: 'done', memory: 'done'},
      arms: {baseline: makeArm('Baseline', 26, 48), challenger: makeArm('Challenger', 33, 48)},
      comparison: {settings_matched: false, incomparable_reasons: ['timeout limit unrecorded'], pending_pairs: 0, speed_delta_s: -10,
        practice_pass_delta: null, validation_pass_delta: null},
      paired_cases: [
        {stage: 'practice', case_id: 'r1:practice:q-01', suite: 'long-jobs', matched: true, comparable: true, turning_point: false,
          baseline: {outcome: 'pass', elapsed_s: 2, critical: false}, challenger: {outcome: 'pass', elapsed_s: 2, critical: false}},
        {stage: 'practice', case_id: 'r1:heldout:secret-held-id-99', suite: 'long-jobs', matched: true, comparable: true, turning_point: false,
          baseline: {outcome: 'fail', elapsed_s: 2, critical: false}, challenger: {outcome: 'pass', elapsed_s: 2, critical: false}},
      ],
      transfer: {status: 'blocked'}, decision: {verdict: 'restored', rule: 'Host keep policy argos-practice-keep/7'},
      keep_check: kcShort,
      recovery: {halted: false, restore_verified: true, baseline_hash_expected: 'aaaa111122223333', baseline_hash_actual: 'aaaa111122223333'},
      memory: {lesson: 'Short run fell below the bar.'}, turning_points: [{seq: 4, label: 'Decision', tone: 'warn'}],
      commentary: 'Fixture step commentary.',
      events: Array.from({length: 6}, (_, i) => ({seq: i + 1, event_id: 'ev-' + (i + 1), time: '2026-12-27T12:00:00Z', phase: 'decision',
        state: 'complete', kind: 'decision', actor: {role: 'host', label: 'Host'}, summary: 'Step ' + (i + 1), evidence_refs: []})),
      ...over,
    });
    const listItems = [
      {experiment_id: 'exp-short-a', title: 'Instruction change deadbeef', suite: 'argos-openclaw-ability/long-jobs/1.1.0',
        synthetic_rehearsal: false, state: 'complete', verdict: 'restored', keep_check: kcShort,
        last_event_at: '2026-12-27T12:00:00Z', hypothesis: 'Try a shorter checklist before finalizing.'},
      {experiment_id: 'exp-kept-b', title: 'Instruction change 11223344', suite: 'argos-openclaw-ability/pc-admin/1.2.0',
        synthetic_rehearsal: false, state: 'complete', verdict: 'kept', keep_check: kcBothMet,
        last_event_at: '2026-12-26T12:00:00Z', hypothesis: 'Verify mount points before editing config.'},
      {experiment_id: 'exp-both-c', title: 'Instruction change 55667788', suite: 'argos-openclaw-ability/documents-long/1.0.0',
        synthetic_rehearsal: false, state: 'complete', verdict: 'restored', keep_check: kcBothMet,
        last_event_at: '2026-12-25T12:00:00Z', hypothesis: 'Quote exact lines in summaries.'},
      {experiment_id: 'exp-same-111aaa', title: 'Instruction change aaa11111', suite: 'argos-harder-extension/1.0.0',
        synthetic_rehearsal: false, state: 'complete', verdict: 'rejected', keep_check: null,
        last_event_at: '2026-12-24T12:00:00Z', hypothesis: 'Check feasible options first.'},
      {experiment_id: 'exp-same-222bbb', title: 'Instruction change bbb22222', suite: 'argos-harder-extension/1.0.0',
        synthetic_rehearsal: false, state: 'complete', verdict: 'deferred_check', keep_check: null,
        last_event_at: '2026-12-24T11:00:00Z', hypothesis: 'Second same-day change with unknown verdict.'},
      {experiment_id: 'reh-1', title: 'Rehearsal · Example', suite: null, synthetic_rehearsal: true, state: 'complete',
        verdict: 'awaiting_owner', keep_check: null, last_event_at: '2026-12-20T12:00:00Z', hypothesis: 'Invented example.'},
    ];
    const views = {
      'exp-short-a': makeView('exp-short-a', {}),
      'exp-kept-b': makeView('exp-kept-b', {last_event_at: '2026-12-26T12:00:00Z', keep_check: kcBothMet, decision: {verdict: 'kept', rule: 'Host keep policy argos-practice-keep/7'},
        meta: {title: 'Instruction change 11223344', suite: 'argos-openclaw-ability/pc-admin/1.2.0', synthetic_rehearsal: false,
          hypothesis: 'Verify mount points before editing config.'}}),
      'exp-both-c': makeView('exp-both-c', {last_event_at: '2026-12-25T12:00:00Z', keep_check: kcBothMet, decision: {verdict: 'restored', rule: 'Host keep policy argos-practice-keep/7'},
        meta: {title: 'Instruction change 55667788', suite: 'argos-openclaw-ability/documents-long/1.0.0', synthetic_rehearsal: false,
          hypothesis: 'Quote exact lines in summaries.'}}),
      'exp-same-111aaa': makeView('exp-same-111aaa', {last_event_at: '2026-12-24T12:00:00Z', keep_check: null, paired_cases: [],
        arms: {baseline: makeArm('Baseline', 0, 0), challenger: makeArm('Challenger', 0, 0)},
        decision: {verdict: 'rejected', rule: 'Practice only'},
        meta: {title: 'Instruction change aaa11111', suite: 'argos-harder-extension/1.0.0', synthetic_rehearsal: false,
          hypothesis: 'Check feasible options first.'}}),
      'exp-same-222bbb': makeView('exp-same-222bbb', {last_event_at: '2026-12-24T11:00:00Z', keep_check: null, paired_cases: [],
        arms: {baseline: makeArm('Baseline', 0, 0), challenger: makeArm('Challenger', 0, 0)},
        decision: {verdict: 'deferred_check', rule: 'Custom rule'},
        meta: {title: 'Instruction change bbb22222', suite: 'argos-harder-extension/1.0.0', synthetic_rehearsal: false,
          hypothesis: 'Second same-day change with unknown verdict.'}}),
    };
    let listStatus = 200;
    let curList = listItems;
    let viewOverride = null;
    const page = await open('desktop', '/evolution');
    await page.route('**/api/evolution', r => listStatus === 200
      ? r.fulfill({json: {schema: 'argos-evolution-view/1', available: true, has_live_experiments: curList.some(i => !i.synthetic_rehearsal), corrupt_lines: 0, experiments: curList}})
      : r.fulfill({status: listStatus, json: {}}));
    await page.route('**/api/evolution/*', r => {
      const u = new URL(r.request().url());
      const id = decodeURIComponent(u.pathname.split('/').pop());
      const atSeq = u.searchParams.get('at_seq');
      if (viewOverride) return r.fulfill({json: viewOverride(id, atSeq)});
      const v = views[id];
      if (!v) return r.fulfill({status: 404, json: {}});
      if (atSeq === '3') return r.fulfill({json: {...v, is_replay: true, at_seq: 3, keep_check: null, decision: {verdict: null, rule: ''}, state: 'running'}});
      return r.fulfill({json: v});
    });

    // 1. Real-shaped restored run (higher total 33 vs 26, still short on practice run 2).
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#evo-title').getByText('New instructions for Long jobs · Dec 27').waitFor();
    check((await page.locator('#evo-count').textContent()) === '5 experiments: 2 put back, 1 kept, 1 rejected, 1 deferred check.',
      'Unexpected count line: ' + await page.locator('#evo-count').textContent());
    check(await page.locator('#evo-rehearsal-drawer').evaluate(el => !el.open), 'Rehearsals drawer started open');
    check(await page.locator('#evo-real-list .evo-item').count() === 5, 'Expected 5 real rows (no rehearsals mixed in)');
    const orderOk = await page.evaluate(() => {
      const hyp = document.getElementById('hypothesis-text');
      const res = document.getElementById('evo-answer');
      const why = document.getElementById('evo-why');
      return Boolean((res.compareDocumentPosition(document.getElementById('evo-bar-panel')) & 4) &&
        (document.getElementById('evo-bar-panel').compareDocumentPosition(why) & 4) && (why.compareDocumentPosition(hyp) & 4));
    });
    check(orderOk, 'Top story is not ordered Result -> Scores -> Why -> Idea');
    const whyText = await page.locator('#evo-why').textContent();
    check(whyText.includes('at least 10 practice questions right. Its runs got 10 and 8.') && whyText.includes('below 6 held-out questions right'), 'Missing keep_check explanation');
    check((await page.locator('#evo-bar-panel').textContent()).includes('10 of 12 · met') && (await page.locator('#evo-bar-panel').textContent()).includes('8 of 12 · short'), 'Bar rows missing text met/short');
    check((await page.locator('#settings-note').textContent()).includes('Not recorded: time limit. This page does not claim'), 'Missing calm settings mismatch note');
    check(await page.locator('#arms-drawer').evaluate(el => !el.open), 'Detailed counters drawer started open');
    // The total was higher and the change was still put back: both facts, and why the total did not decide it.
    check(whyText.includes('All runs together: 33 of 48 right with the change, 26 of 48 before. The rule looks at each run, not at the total.'), 'The totals were left unexplained');
    const strip = await page.locator('#status-strip').innerText();
    check(/^Put back\s+Finished Dec 27/.test(strip) && !/live|complete|correction/i.test(strip) && await page.locator('#mode-pill').textContent() === 'Newest step', 'A finished experiment was called live, or its verdict had two names: ' + strip);
    check(!/All passed/.test(await page.locator('#arms-grid').textContent()), '26 of 48 was labelled as all passed');
    check(await page.locator('#evo-real-list').getByRole('button').count() === 5, 'Experiments are not announced as buttons');
    // Every measured try is drawn on one scale in its own row. The row says the numbers and opens the experiment.
    const measured = listItems.filter(item => !item.synthetic_rehearsal && item.keep_check);
    const rows = page.locator('#evo-real-list .evo-item');
    check(await page.locator('#evo-real-list .tries-track:visible').count() === measured.length && measured.length > 1, 'The list does not draw each measured try');
    check(/^Long jobs · Dec 27 Put back 8 of 12, needed 10$/.test((await rows.first().innerText()).replace(/\s+/g, ' ').trim()), 'List row: ' + await rows.first().innerText());
    check((await rows.first().getAttribute('aria-label')).includes('Lowest run with the change: 8. Needed: 10 of 12. Put back.'), 'List row is not explained to screen readers');
    check((await rows.nth(3).innerText()).includes('No scores in this record') && await rows.nth(3).getAttribute('aria-label') === null, 'A record without scores does not say so');
    const place = name => rows.first().locator('.tries-' + name).evaluate(el => parseFloat(el.style.left));
    check(await place('dot.is-before') < await place('need') && await place('dot.is-after') < await place('need') && await page.locator('#evo-key').isVisible(), 'A change that fell short is drawn at or past the line it needed');
    await rows.nth(1).click();
    check(await rows.nth(1).getAttribute('aria-current') === 'true' && await page.locator('#evo-real-list [aria-current]').count() === 1, 'The list does not mark the open experiment');
    await rows.first().click();
    await page.locator('#evo-title').getByText('New instructions for Long jobs · Dec 27').waitFor();
    // Names and ids for the record stay in the record, which starts closed. Its keys do nothing until its timeline is open.
    check(await page.locator('#evo-record').evaluate(el => !el.open) && !(await page.locator('#evo-open-card').innerText()).includes('exp-short-a'), 'The page starts with record ids');
    await page.evaluate(() => document.activeElement.blur());
    await page.keyboard.press('Space');
    check(await page.locator('#btn-play').textContent() === 'Play' && !page.url().includes('seq='), 'Space played a timeline nobody had opened');
    await page.locator('#evo-record > summary').click();
    // Space opens the section in focus instead of starting playback.
    await page.locator('#meta-drawer > summary').focus();
    await page.keyboard.press('Space');
    check(await page.locator('#meta-drawer').evaluate(el => el.open) && await page.locator('#btn-play').textContent() === 'Play', 'Space did not open the section');
    check((await page.locator('#meta-grid').innerText()).includes('exp-short-a') && (await page.locator('#meta-grid').innerText()).includes('Not recorded') && !(await page.locator('#meta-grid').innerText()).includes('Unrecorded'), 'The record lost its id or lists empty entries one by one');
    await page.keyboard.press('Space');
    await page.locator('#evo-record > summary').click();
    const visibleText = (await page.locator('#evo-open-card').innerText()) + ' ' + (await page.locator('.evo-list-panel').innerText());
    check(!/\b(helped|caused|would have been kept|qualified|baseline|challenger)\b/i.test(visibleText), 'Forbidden wording on /evolution: ' + visibleText);
    check(!visibleText.includes('secret-held-id-99'), 'Held-out question id leaked');
    check(await page.locator('#evo-open-card [style], .evo-list-panel [style]:not(.tries-track > *)').count() === 0, 'Inline style found on /evolution');
    const deskH = await page.evaluate(() => document.documentElement.scrollHeight);
    check(deskH < 1720, `Desktop /evolution too tall: ${deskH}px (limit 1720px)`);
    await fits(page, 'desktop /evolution');

    // A rule that adds up its runs shows one total per side, and never blames the lowest run.
    viewOverride = id => ({...views[id], keep_check: kcTotals, decision: {verdict: 'kept', rule: 'Host keep policy argos-practice-keep/9'}});
    await page.reload({waitUntil: 'networkidle'});
    const totalsWhy = await page.locator('#evo-why').textContent(), totalsBars = await page.locator('#evo-bar-panel').textContent();
    check(totalsWhy.includes('added up, had to get at least 42 practice questions right. With the change they got 42 (15, 13, and 14); before, 35 (12, 11, and 12). Met.') &&
      totalsWhy.includes('With the change they got 16 (5, 5, and 6); before, 15 (6, 4, and 5). Met.') && !totalsWhy.includes('lowest run'), 'Added-up totals were not explained: ' + totalsWhy);
    check(totalsBars.includes('With the change, 3 runs added up') && totalsBars.includes('42 of 48 · met') && !totalsBars.includes('run 2'), 'Added-up bars are wrong: ' + totalsBars);
    await fits(page, 'desktop /evolution totals');
    viewOverride = null;
    await page.reload({waitUntil: 'networkidle'});

    // Same-day, same-test rows stay distinguishable.
    const t1 = await page.locator('.evo-item[data-exp-id="exp-same-111aaa"] .evo-item-title').textContent();
    const t2 = await page.locator('.evo-item[data-exp-id="exp-same-222bbb"] .evo-item-title').textContent();
    check(t1 !== t2, 'Two same-day same-test experiments got identical titles: ' + t1);
    check(/Dec 24, \d/.test(t1) && !t1.includes('('), 'Same-day experiments were not told apart by time: ' + t1);
    const twins = await page.evaluate(() => ['x-1aaaaa', 'x-2bbbbb'].map((experiment_id, _, all) => argosWorkspace.formatExperimentTitle(
      {experiment_id, title: 'Same', last_event_at: '2026-12-24T12:00:00Z'}, all.map(id => ({experiment_id: id, title: 'Same', last_event_at: '2026-12-24T12:00:00Z'})))));
    check(twins[0] !== twins[1], 'Two experiments from the same minute got one title');

    // Held-out id is masked even inside the closed question-by-question table.
    await page.locator('#evo-record > summary').click();
    await page.locator('#cases-drawer > summary').click();
    check(!(await page.locator('#cases-body').innerText()).includes('secret-held-id-99') && (await page.locator('#cases-body').innerText()).includes('Held-out question (run 1)'),
      'Held-out id leaked in cases table');
    await page.locator('#cases-body .case-row').first().click();
    await page.locator('#case-detail').waitFor({state: 'visible'});
    await page.locator('#replay-drawer > summary').click();

    // Early replay step must NOT leak keep_check or verdict from listData.
    await page.evaluate(() => { document.getElementById('replay-scrub').value = '2'; document.getElementById('replay-scrub').dispatchEvent(new Event('input')); });
    await page.locator('#evo-why').getByText('Score checks are not recorded yet at step 3.').waitFor();
    check(!(await page.locator('#evo-answer').textContent()).includes('not kept') && !(await page.locator('#evo-bar-panel').textContent()).includes('Bar: at least 10'),
      'Early replay step leaked future verdict or bar from list');

    // Switching experiments closes replay & cases drawers, clears selected question, and removes seq from URL.
    await page.locator('.evo-item[data-exp-id="exp-both-c"]').click();
    await page.locator('#evo-title').getByText('New instructions for Documents long · Dec 25').waitFor();
    check(await page.locator('#replay-drawer').evaluate(el => !el.open) && await page.locator('#cases-drawer').evaluate(el => !el.open),
      'Switching experiments left old drawers open');
    check(await page.locator('#case-detail').isHidden() && !page.url().includes('seq='), 'Switching experiments kept old question or replay seq');

    // Both score checks met, NOT kept -> caveat shown, never says qualified / would have been kept.
    const bothWhy = await page.locator('#evo-why').textContent();
    check(bothWhy.includes('format errors') && !/\b(qualified|would have been kept)\b/i.test(bothWhy), 'Both-met-but-restored note missing or overclaimed');

    // Refresh keeps keyboard focus and open drawer intact.
    await page.locator('#arms-drawer > summary').click();
    const rowBtn = page.locator('.evo-item[data-exp-id="exp-kept-b"]');
    await rowBtn.focus();
    await page.evaluate(() => document.getElementById('refresh').click());
    await page.waitForLoadState('networkidle');
    check(await page.locator('#arms-drawer').evaluate(el => el.open), 'Refresh closed open drawer');
    check(await page.evaluate(() => document.activeElement?.dataset?.expId === 'exp-kept-b'), 'Refresh dropped focus from experiment row');

    // Scrolling while a refresh is loading is not undone when it arrives.
    let letGo; const held = new Promise(resolve => { letGo = resolve; });
    viewOverride = null;
    await page.route('**/api/evolution/exp-both-c', async r => { await held; await r.fulfill({json: views['exp-both-c']}); });
    await page.evaluate(() => { scrollTo(0, 0); document.getElementById('refresh').click(); });
    await page.waitForRequest('**/api/evolution/exp-both-c').catch(() => {});
    await page.evaluate(() => scrollTo(0, 200));
    letGo();
    await page.waitForLoadState('networkidle');
    check(await page.evaluate(() => scrollY) >= 150, 'A refresh scrolled the page back');
    await page.unroute('**/api/evolution/exp-both-c');
    // An experiment that cannot be loaded does not keep the story of the one before it.
    await page.route('**/api/evolution/exp-kept-b', r => r.fulfill({status: 500, json: {}}));
    await rowBtn.click();
    await page.locator('#evo-title').getByText('Could not load this experiment').waitFor();
    check(await page.locator('#evo-story').isHidden() && await page.locator('#evo-record').isHidden(), 'The earlier experiment stayed under the new name');
    await page.unroute('**/api/evolution/exp-kept-b');
    await page.locator('.evo-item[data-exp-id="exp-both-c"]').click();
    await page.locator('#evo-title').getByText('New instructions for Documents long').waitFor();

    // Kept experiment + no keep_check experiment.
    await rowBtn.click();
    await page.locator('#evo-answer').getByText('Argos kept this change').waitFor();
    await page.locator('.evo-item[data-exp-id="exp-same-111aaa"]').click();
    await page.locator('#evo-why').getByText('This record does not hold each run’s score.').waitFor();
    check(await page.locator('#evo-bar-panel svg').count() === 0, 'No-keep_check experiment drew bar rows');
    await page.locator('.evo-item[data-exp-id="exp-same-222bbb"]').click();
    await page.locator('#evo-answer').getByText('Verdict recorded: deferred check.', {exact: true}).waitFor();

    // A link to an experiment that is not saved here says so before showing another one.
    await page.goto(new URL(`/evolution?token=${info.token}&id=gone`, page.url()).href, {waitUntil: 'networkidle'});
    check((await page.locator('#evo-subtitle').textContent()).includes('not in the saved records') && await page.locator('#evo-subtitle').isVisible(), 'A dead link silently opened another experiment');
    await page.locator('.evo-item[data-exp-id="exp-both-c"]').click();
    check(await page.locator('#evo-subtitle').isHidden(), 'The dead link note stayed after another choice');

    // Running experiment: shows runs finished so far without verdict or bar.
    viewOverride = (id) => makeView(id, {state: 'running', decision: {verdict: null, rule: ''}, keep_check: null});
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#evo-answer').getByText('is running right now.').waitFor();
    check((await page.locator('#evo-bar-panel').textContent()).includes('Runs finished so far') && !(await page.locator('#evo-bar-panel').textContent()).includes('Bar:'),
      'Running experiment showed a bar or omitted partial runs');

    // Failed restore: loudest alert banner visible with hash mismatch details.
    viewOverride = (id) => makeView(id, {state: 'interrupted', decision: {verdict: 'restore_failed'}, recovery: {halted: true, restore_verified: false,
      baseline_hash_expected: 'aaaa111122223333', baseline_hash_actual: 'bbbb444455556666'}});
    await page.reload({waitUntil: 'networkidle'});
    check(await page.locator('#halt-banner').isVisible() && (await page.locator('#halt-copy').textContent()).includes('aaaa11112222'), 'Failed restore banner missing');

    // A change being tested right now, then the same record after its campaign ended without a result.
    for (const [state, word, answer, more] of [
      ['running', 'Running', 'This experiment is running right now.', 'appear here when it ends'],
      ['stale', 'Updates stopped', 'This experiment stopped before it recorded a result.', 'does not hold each run’s score']]) {
      viewOverride = (id) => makeView(id, {state, reported_state: 'running', is_stale: state === 'stale', keep_check: null, decision: {verdict: null, rule: null}});
      curList = [{...listItems[0], state, verdict: null, keep_check: null}, ...listItems.slice(1)];
      await page.reload({waitUntil: 'networkidle'});
      const row = await page.locator('#evo-real-list .evo-item').first().innerText();
      check(row.includes(word) && (await page.locator('#evo-count').textContent()).includes('1 ' + word.toLowerCase()), `A ${state} experiment is listed as: ${row}`);
      check(await page.locator('#evo-answer').textContent() === answer && (await page.locator('#evo-why').textContent()).includes(more), `A ${state} experiment explains itself wrongly`);
      check(await page.locator('#evo-why a').count() === (state === 'running' ? 1 : 0), `Unexpected live link on a ${state} experiment`);
      check(!/stale/i.test(await page.locator('main').innerText()), 'Server jargon is on Argos experiments');
    }

    // Only rehearsals: real empty state explains how one starts; rehearsals stay closed.
    viewOverride = null;
    curList = [listItems.at(-1)];
    await page.reload({waitUntil: 'networkidle'});
    check(await page.locator('#evo-empty').isVisible() && await page.locator('#evo-list-empty').isVisible(), 'Only-rehearsals empty state missing');
    check(await page.locator('#evo-rehearsal-drawer').evaluate(el => !el.open), 'Only-rehearsals opened invented examples');

    // Failing feed (503).
    listStatus = 503;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#evo-title').getByText('Could not load experiments').waitFor();
    await page.unrouteAll({behavior: 'ignoreErrors'});

    // Phone /evolution fits at 360px and stays under 3 screens (2220px).
    const phoneEvo = await open('phone', '/evolution');
    listStatus = 200; curList = listItems; viewOverride = null;
    await phoneEvo.route('**/api/evolution', r => r.fulfill({json: {schema: 'argos-evolution-view/1', available: true, has_live_experiments: true, corrupt_lines: 0, experiments: curList}}));
    await phoneEvo.route('**/api/evolution/*', r => r.fulfill({json: views[decodeURIComponent(new URL(r.request().url()).pathname.split('/').pop())] || views['exp-short-a']}));
    await phoneEvo.reload({waitUntil: 'networkidle'});
    await phoneEvo.locator('#evo-title').getByText('New instructions for Long jobs · Dec 27').waitFor();
    await fits(phoneEvo, 'phone /evolution');
    check(await phoneEvo.locator('.evo-item').evaluateAll(rows => rows.filter(r => r.offsetParent).every(r => r.scrollHeight <= r.clientHeight + 1)), 'Phone list cuts its rows off');
    // The phone starts with the newest four, and opening one brings it into view.
    const many = Array.from({length: 7}, (_, i) => ({...listItems[0], experiment_id: 'exp-many-' + i, last_event_at: `2026-12-${26 - i}T12:00:00Z`}));
    const phoneEvoH = await phoneEvo.evaluate(() => document.documentElement.scrollHeight);
    check(phoneEvoH < 2220, `Phone /evolution too tall: ${phoneEvoH}px (limit 2220px)`);
    check(await phoneEvo.locator('#evo-real-list .evo-item:visible').count() === 5 && await phoneEvo.locator('#evo-show-all').isHidden(), 'A button hides a single row');
    curList = many;
    await phoneEvo.goto(new URL(`/evolution?token=${info.token}`, phoneEvo.url()).href, {waitUntil: 'networkidle'});
    check(await phoneEvo.locator('#evo-real-list .evo-item:visible').count() === 4, 'The phone does not start with four experiments');
    await phoneEvo.getByRole('button', {name: 'Show all 7'}).click();
    check(await phoneEvo.locator('#evo-real-list .evo-item:visible').count() === 7 && await phoneEvo.evaluate(() => document.activeElement.dataset.expId) === 'exp-many-4', 'Show all lost rows or the keyboard place');
    await phoneEvo.locator('.evo-item[data-exp-id="exp-many-2"]').click();
    await phoneEvo.waitForFunction(() => Math.abs(document.getElementById('evo-open-card').getBoundingClientRect().top) < 60);
    await phoneEvo.goto(new URL(`/evolution?token=${info.token}&id=exp-many-6`, phoneEvo.url()).href, {waitUntil: 'networkidle'});
    check(await phoneEvo.locator('.evo-item[data-exp-id="exp-many-6"]').isVisible(), 'A linked experiment is missing from the list');
    await fits(phoneEvo, 'phone /evolution with many experiments');
    await phoneEvo.unrouteAll({behavior: 'ignoreErrors'});

    // Home uses the same plain experiment title and links to ?id=.
    const homePage = await open('desktop', '/home');
    await homePage.route('**/api/activity', async r => {
      const base = await (await r.fetch()).json();
      return r.fulfill({json: {...base, evolution: {has_live_experiments: true, latest: listItems[0]}}});
    });
    await homePage.reload({waitUntil: 'networkidle'});
    check((await homePage.locator('#experiment').textContent()).includes('New instructions for Long jobs · Dec 27'), 'Home did not use plain experiment title');
    check((await homePage.locator('#to-experiments').getAttribute('href')).includes('id=exp-short-a'), 'Home experiment link missing ?id=');
    check((await homePage.locator('#try-result').textContent()) === 'Its lowest run with the change got 8 of 12 practice questions right. It needed 10.', 'Home result: ' + await homePage.locator('#try-result').textContent());
    check(await homePage.locator('#try-bars dt').count() === 3 && await homePage.locator('#try-score').isVisible(), 'Home does not show the score beside the one needed');
    await homePage.unrouteAll({behavior: 'ignoreErrors'});
  };
  await Promise.all([phonePlay(), desktopPlay(), homes(), health(), settings(), improve(), faceoff(), tuneup(), advanced(), runAgain(), liveTests(), compareRuns()]);
  await modelsLoop();
  await practiceRuns();
  await compareModels();
  await experimentsPage();
  const testResultsPage = async () => {
    const mkPt = (id, day, correct, setup = {}) => ({
      run_id: id, created: `2026-12-${String(day).padStart(2, '0')}T12:00:00Z`, correct, seconds: 60,
      setup: {answer_limit: 8192, context: 65536, thinking: true, temperature: 0, instructions: 'aaaa1111', model_build: 'bbbb2222', other: 'cccc3333', ...setup}
    });
    const mkLine = (test, version, path, total, pts, stretches, model = 'ollama/chat-model:30b', canStart = true) => ({
      model, path, test, version, total, runs: pts.length, can_start: canStart, points: pts, stretches
    });
    const qPts = [];
    const qStr = [];
    for (let s = 0; s < 23; s++) {
      const f = s * 2;
      qPts.push(mkPt(`q-${f}`, 1 + (s % 27), 10 + (s % 5), {answer_limit: s === 22 ? null : 4096 + s * 100}));
      qPts.push(mkPt(`q-${f + 1}`, 1 + (s % 27), 11 + (s % 5), {answer_limit: s === 22 ? null : 4096 + s * 100}));
      qStr.push({first: f, last: f + 1, runs: 2, lowest: 10 + (s % 5), highest: 11 + (s % 5),
        verdict: s === 0 ? 'first' : s % 3 === 0 ? 'every-run-higher' : 'overlaps',
        changes: s === 0 ? [] : s === 22 ? [{setting: 'answer_limit', from: 6296, to: null}, {setting: 'instructions', from: '11', to: '22'}]
          : [{setting: 'answer_limit', from: 4096 + (s - 1) * 100, to: 4096 + s * 100}],
        closest: null});
    }
    const fixtureHist = {
      schema: 'argos-score-history/1', runs_for_comparison: 2,
      left_out: {incomplete: 2, other_question_set: 1, unreadable: 1},
      limitations: 'Read from saved runs only; nothing was run.',
      lines: [
        mkLine('quick', '1.0.0', 'assistant', 20, qPts, qStr),
        mkLine('long-jobs', '1.1.0', 'assistant', 24, [mkPt('lj-1', 26, 23)], [{first: 0, last: 0, runs: 1, lowest: 23, highest: 23, verdict: 'first', changes: [], closest: null}]),
        mkLine('long-jobs', '1.0.0', 'assistant', 24, [mkPt('lj-old', 10, 12)], [{first: 0, last: 0, runs: 1, lowest: 12, highest: 12, verdict: 'first', changes: [], closest: null}], 'ollama/chat-model:30b', false),
        mkLine('quick', '1.0.0', 'model-only', 20, [mkPt('q-mo', 12, 15)], [{first: 0, last: 0, runs: 1, lowest: 15, highest: 15, verdict: 'first', changes: [], closest: null}], 'ollama/chat-model:30b', false),
        mkLine('single-test', '1.0.0', 'assistant', 10, [mkPt('st-1', 20, 8)], [{first: 0, last: 0, runs: 1, lowest: 8, highest: 8, verdict: 'first', changes: [], closest: null}], 'ollama/solo:7b', false),
      ]
    };
    let histBody = fixtureHist;
    let histStatus = 200;
    let delayHistMs = 0;
    let orbitCalls = 0;
    const page = await open('desktop', '/tests');
    await page.route('**/api/tests**', r => { orbitCalls += 1; return r.fulfill({json: {available: false, rows: [], names: [], sizes: [], now: 0}}); });
    await page.route('**/api/score-history', async r => {
      if (delayHistMs) await new Promise(res => setTimeout(res, delayHistMs));
      return histStatus === 200 ? r.fulfill({json: histBody}) : r.fulfill({status: histStatus, json: {}});
    });
    await page.reload({waitUntil: 'networkidle'});
    check(orbitCalls === 0, 'Polled /api/tests while disclosure was closed');
    check(await page.locator('#hp-disclosure').evaluate(el => !el.open) && await page.locator('#orbit-disclosure').evaluate(el => !el.open), 'Bottom disclosures started open');
    check(await page.locator('#sh-overview-count').textContent() === '2 tests saved. 1 newest run under 90%, 1 at 90% or higher.', 'Unexpected count sentence');
    check(await page.locator('#sh-older-lines-fold').evaluate(el => !el.open), 'Older versions/model-only fold started open');
    check(await page.locator('#sh-list-improve .sh-pick, #sh-list-top .sh-pick').count() === 2, 'Older version or model-only leaked into main table');
    check(await page.locator('#sh-stretches > li').count() === 3, 'Expected 3 newest setups visible');
    check((await page.locator('#sh-older-stretches-title').textContent()) === '20 older setups', 'Expected 20 older setups in closed fold');
    check(await page.locator('#sh-run-detail-fold').evaluate(el => !el.open), 'Run details fold started open');
    await page.locator('#sh-run-detail-fold > summary').click();
    check((await page.locator('#sh-run-detail-fold').textContent()).includes('not recorded'), 'Null setting did not say not recorded');
    await Promise.all([
      page.waitForResponse(r => r.url().includes('/api/tests')),
      page.locator('#orbit-disclosure > summary').click(),
    ]);
    await page.locator('#pause').waitFor({state: 'visible'});
    check(orbitCalls >= 1, 'Opening More comparison reports did not fetch /api/tests');
    check(await page.locator('#sh-stretches > li').first().locator('button.sh-stretch-cmp').count() === 1, 'See what changed missing inside setup row');
    check(!/\b(helped|hurt|caused)\b/i.test(await page.locator('#score-history').innerText()), 'Forbidden causal claim on /tests');
    check((await page.locator('#sh-notes').textContent()).includes('2 incomplete') && (await page.locator('#sh-notes').textContent()).includes('nothing was run'), 'Missing notes/limitations');
    await page.locator('.sh-pick:not(.is-older)', {hasText: 'Long jobs'}).click();
    check((await page.locator('#sh-stretches').textContent()).includes('First setup') && await page.locator('#sh-stretches .sh-stretch-cmp').count() === 0, 'One-run test offered a comparison');
    await page.locator('#sh-model').selectOption('ollama/solo:7b');
    check((await page.locator('#sh-overview-count').textContent()) === '1 test saved. 1 newest run under 90%, 0 at 90% or higher.', 'Single-test model count wrong');
    await page.setViewportSize({width: 1280, height: 500});
    await page.locator('#sh-model').selectOption('ollama/chat-model:30b');
    await page.locator('.sh-pick:not(.is-older)', {hasText: 'Quick check'}).focus();
    delayHistMs = 300;
    await page.evaluate(() => { document.getElementById('sh-refresh').click(); window.scrollTo(0, 120); });
    await page.waitForTimeout(450);
    check(await page.evaluate(() => window.scrollY >= 100), 'Refresh undid scrolling that happened during fetch');
    check(await page.evaluate(() => (document.activeElement?.textContent || '').includes('Quick check')), 'Refresh moved keyboard focus off selected row');
    delayHistMs = 0;
    // Switching tests while a comparison is loading must discard the stale comparison.
    await page.route('**/api/score-history/compare**', async r => {
      await new Promise(res => setTimeout(res, 300));
      return r.fulfill({json: {schema: 'argos-run-comparison/1', path: 'assistant', test: 'quick', version: '1.0.0',
        before: {run_id: 'q-42', created: '2026-12-20T12:00:00Z', model: 'ollama/chat-model:30b', total: 20, correct: 10, seconds: 60, no_reply: 0, setup: {}},
        after: {run_id: 'q-45', created: '2026-12-23T12:00:00Z', model: 'ollama/chat-model:30b', total: 20, correct: 12, seconds: 60, no_reply: 0, setup: {}},
        changes: [], same_model: true, heldout: {total: 0, before: 0, after: 0, gained: 0, lost: 0}, categories: [], questions: [], limitations: ''}});
    });
    await page.locator('#sh-stretches > li').first().locator('button.sh-stretch-cmp').click();
    await page.locator('#sh-compare-panel').waitFor({state: 'visible'});
    await page.locator('.sh-pick:not(.is-older)', {hasText: 'Long jobs'}).click();
    await page.waitForTimeout(420);
    check(await page.locator('#sh-compare-panel').isHidden() && !page.url().includes('before='), 'Stale comparison appeared after switching tests');
    await page.goto(new URL(`/tests?token=${info.token}&test=no-such-test`, page.url()).href, {waitUntil: 'networkidle'});
    check(await page.locator('#sh-missing-note').isVisible() && (await page.locator('#sh-missing-note').textContent()).includes('no-such-test'), 'Dead ?test= link was silent');
    check(await page.locator('#sh-detail-panel').isHidden(), 'Dead ?test= link opened another test');
    await page.goto(new URL(`/tests?token=${info.token}&test=quick&again=1`, page.url()).href, {waitUntil: 'networkidle'});
    await page.getByText('Run Quick check again?').waitFor();
    check(!page.url().includes('again='), 'again=1 stayed in the URL');
    // Phone: open one test, then another, an older version, Back, and a refresh. The open test stays under its row.
    histBody = fixtureHist; histStatus = 200;
    const phone = await open('phone', '/tests');
    let phoneStatus = 200;
    await phone.route('**/api/score-history', r => phoneStatus === 200 ? r.fulfill({json: fixtureHist}) : r.fulfill({status: 503, json: {}}));
    await phone.reload({waitUntil: 'networkidle'});
    const opened = () => phone.evaluate(() => {
      const panel = document.getElementById('sh-detail-panel'), row = document.querySelector('.sh-pick[aria-pressed="true"]');
      return [panel && !panel.hidden && panel.parentElement === row?.parentElement, row?.dataset.lineKey.split('|').slice(1).join('|'), document.getElementById('sh-chart-meta')?.textContent, document.activeElement === row].join(' ');
    });
    const tapRow = async key => {
      const row = phone.locator(`.sh-pick[data-line-key="ollama/chat-model:30b|${key}"]`);
      await row.scrollIntoViewIfNeeded();
      const before = (await row.boundingBox()).y;
      await row.click();
      const after = (await row.boundingBox()).y;
      check(Math.abs(before - after) < 60, `The tapped row jumped from ${before} to ${after}`);
    };
    await tapRow('assistant|quick|1.0.0');
    await tapRow('assistant|long-jobs|1.1.0');
    check(await opened() === 'true assistant|long-jobs|1.1.0 long-jobs · version 1.1.0 · 24 questions · 1 run true', 'Second test did not open under its row: ' + await opened());
    await phone.locator('#sh-older-lines-fold > summary').click();
    await tapRow('assistant|long-jobs|1.0.0');
    await phone.reload({waitUntil: 'networkidle'});
    check((await opened()).includes('version 1.0.0'), 'A reload swapped the older version for the current one: ' + await opened());
    await phone.goBack();
    await phone.locator('#sh-chart-meta').getByText('version 1.1.0').waitFor();
    await phone.waitForTimeout(150);
    const place = await phone.evaluate(() => document.querySelector('.sh-pick[aria-pressed="true"]').getBoundingClientRect().top);
    check(place >= 0 && place < 740, `Back left the open test off the screen, at ${place}`);
    phoneStatus = 503;
    await phone.locator('#sh-refresh').click();
    await phone.locator('#sh-missing-note').getByText('Could not refresh the scores.').waitFor();
    check(await phone.locator('#sh-detail-panel').isVisible() && await phone.locator('.sh-pick').first().isVisible(), 'A failed refresh removed the scores');
    phoneStatus = 200;
    await phone.locator('#sh-refresh').click();
    await phone.locator('#sh-missing-note').waitFor({state: 'hidden'});
    check((await opened()).startsWith('true assistant|long-jobs|1.1.0'), 'A refresh closed or moved the open test');
    await phone.unrouteAll({behavior: 'ignoreErrors'});
    // A test that only another model has stays open when the status is polled again.
    await page.goto(new URL(`/tests?token=${info.token}&test=single-test`, page.url()).href, {waitUntil: 'networkidle'});
    await page.evaluate(() => dispatchEvent(new CustomEvent('argos-activity', {detail: argosWorkspace.activity})));
    check((await page.locator('#sh-chart-meta').textContent()).startsWith('single-test') && await page.locator('#sh-detail-panel').isVisible(), 'A status update closed the test in the link');
    await page.locator('#sh-model').selectOption('ollama/chat-model:30b');
    check(!page.url().includes('test='), 'The address kept a test of the other model');
    histBody = {schema: 'argos-score-history/1', runs_for_comparison: 2, left_out: {}, limitations: '', lines: []};
    await page.goto(new URL(`/tests?token=${info.token}`, page.url()).href, {waitUntil: 'networkidle'});
    await page.locator('#sh-state').getByText('No score history yet.').waitFor();
    histStatus = 503;
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#sh-state').getByText('Could not load score history.').waitFor();
    check((await page.locator('#sh-overview-count').textContent()) === 'Score history could not be loaded.', 'Failing feed left stale count');
    await page.unrouteAll({behavior: 'ignoreErrors'});
  };
  await testResultsPage();
  const tuneUpPage = async () => {
    const baseNow = {thinking: true, room: 4096, variety: null};
    const mkRow = (settings, patch = {}) => {
      const differs = ['thinking', 'room', 'variety'].filter(k => settings[k] !== baseNow[k]);
      const sameCtx = (patch.context ?? 32768) === 32768;
      return {
        settings, context: 32768, when: '2026-12-20T12:00:00+00:00', right: 14, total: 20, cut: 0, seconds: 300,
        present: differs.length === 0 && sameCtx, differs,
        dial: differs.length === 1 && sameCtx ? differs[0] : null, verdict: null, ...patch
      };
    };
    const past12 = [
      mkRow({...baseNow}, {when: '2026-12-27T16:00:00+00:00', right: 15, cut: 1, seconds: 320}),
      mkRow({thinking: true, room: 8192, variety: null}, {when: '2026-12-27T12:00:00+00:00', right: 18, cut: 0, seconds: 360,
        verdict: {call: 'better', gained: 4, lost: 1, before: 15, after: 18, total: 20, full: false, seconds: [320, 360], speed: 0.89}}),
      mkRow({thinking: false, room: 4096, variety: null}, {when: '2026-12-26T12:00:00+00:00', right: 9, cut: 4, seconds: 110,
        verdict: {call: 'worse', gained: 0, lost: 6, before: 15, after: 9, total: 20, full: false, seconds: [320, 110], speed: 2.91}}),
      mkRow({thinking: true, room: 4096, variety: 0.7}, {when: '2026-12-26T08:00:00+00:00', right: 14, seconds: 315,
        verdict: {call: 'close', gained: 1, lost: 2, before: 15, after: 14, total: 20, full: false, seconds: [320, 315], speed: 1.02}}),
      mkRow({thinking: false, room: 16384, variety: 0}, {when: '2026-12-25T12:00:00+00:00', right: 16, seconds: 290}),
      mkRow({...baseNow}, {context: 16384, when: '2026-12-24T12:00:00+00:00', right: 13}),
      ...Array.from({length: 6}, (_, i) => mkRow({thinking: false, room: [1024, 2048, 8192][i % 3], variety: [0, 0.3][i % 2]},
        {when: `2026-12-${String(23 - i).padStart(2, '0')}T12:00:00+00:00`, right: 10 + i}))
    ];
    const baseModels = [
      {tag: 'qwen3.8:27b', now: baseNow, context: 32768, size: 17e9, seconds: 320, right: 15, full: false, past: past12},
      {tag: 'chat-model:30b', now: {room: 4096, variety: null}, context: 16384, size: 18e9, seconds: null, right: null, full: false, past: []},
    ];
    let feed = {questions: 20, dials: {thinking: [true, false], room: [1024, 2048, 4096, 8192, 16384], variety: [0, 0.3, 0.7, 1]},
      kept: null, chat: 'qwen3.8:27b', tested: 'qwen3.8:27b', job: null, models: baseModels};
    let status = 200;
    const page = await open('desktop', '/tuneup?model=qwen3.8%3A27b');
    await page.route('**/api/tuneup', r => status === 200 ? r.fulfill({json: feed}) : r.fulfill({status, json: {}}));
    await page.route('**/api/tuneup/stop', r => {
      feed = {...feed, job: {...feed.job, phase: 'failed', problem: 'You stopped this tune-up. Nothing was changed.'}};
      return r.fulfill({json: feed});
    });
    await page.route('**/api/tuneup/keep', r => {
      feed = {...feed, kept: {model: feed.job.model, dial: feed.job.dial, was: feed.job.was, now: feed.job.now},
        models: feed.models.map(m => m.tag === feed.job.model ? {...m, now: {...m.now, [feed.job.dial]: feed.job.now}} : m),
        job: {...feed.job, kept: true}};
      return r.fulfill({json: feed});
    });
    await page.route('**/api/tuneup/undo', r => {
      const k = feed.kept;
      feed = {...feed, kept: null, job: feed.job && feed.job.phase === 'done' ? null : feed.job,
        models: feed.models.map(m => m.tag === k.model ? {...m, now: {...m.now, [k.dial]: k.was}} : m)};
      return r.fulfill({json: feed});
    });
    await page.reload({waitUntil: 'networkidle'});
    // 12 past tests: desktop height < 1.6 screens (1505px), no overflow at 1280 or 360.
    const h12 = await page.evaluate(() => document.documentElement.scrollHeight);
    check(h12 < 1376, `Tune-up 12 past too tall: ${h12}px (limit 1376px)`);
    await fits(page, 'desktop /tuneup 12 past');
    check((await page.locator('#present').textContent()).includes('15 of 20'), 'Present setup score missing');
    check(/8,192 tokens Better 18 of 20, 3 more than now\. Dec 27/.test(await page.locator('fieldset[data-dial="room"] button', {hasText: '8,192 tokens'}).textContent()), 'Tried choice missing verdict copy');
    check((await page.locator('#past-list').innerText()).includes('Room to answer 8,192 tokens (now 4,096 tokens)'), 'What you tried does not say what the setting was');
    check((await page.locator('#cost').textContent()).includes('only your change is asked'), 'The page does not say how much will be asked');
    // Multi-diff entry (16,384 tokens + thinking off + variety 0) MUST NOT show on 16,384 choice button.
    check((await page.locator('fieldset[data-dial="room"] button', {hasText: '16,384 tokens'}).textContent()).includes('Not tried'), 'Multi-diff leaked onto choice button');
    check((await page.locator('#past-list').textContent()).includes('More than one difference — not a comparison of one change.'), 'Missing multi-diff note in What you tried');
    check((await page.locator('#past-older-title').textContent()) === '7 older setups', 'Expected 7 older setups folded');
    check(!/\b(dial|job|unchanged)\b/i.test(await page.locator('main').innerText()), 'Forbidden internal/unchanged word on /tuneup');
    // Tried choice changes submit button label; untried keeps original.
    await page.locator('fieldset[data-dial="room"] button', {hasText: '8,192 tokens'}).click();
    check((await page.locator('#setup .go').textContent()) === 'Test this change again', 'Tried choice did not say Test this change again');
    await page.locator('fieldset[data-dial="room"] button', {hasText: '16,384 tokens'}).click();
    check((await page.locator('#setup .go').textContent()) === 'Test this change', 'Untried choice said Test this change again');
    // Switching models clears picked change and updates list/choices (model with no past tests + missing thinking).
    await page.locator('#model').selectOption('chat-model:30b');
    check(await page.locator('#setup .go').isDisabled() && await page.locator('.dials [aria-pressed="true"]').count() === 0, 'Model switch kept picked choice');
    check((await page.locator('#present').textContent()).includes('model decides for itself') && (await page.locator('#present').textContent()).includes('Not tested yet'), 'Untested model-decides wording wrong');
    check(await page.locator('#past-empty').isVisible(), 'Empty model did not show empty past state');
    await page.setViewportSize({width: 360, height: 740});
    await fits(page, 'narrow /tuneup 360');
    await page.setViewportSize({width: 1280, height: 860});

    // Present setup NOT tested yet + tried choice with verdict: null (must NOT show any verdict word).
    feed = {...feed, models: [{...baseModels[0], right: null, past: [
      mkRow({thinking: true, room: 8192, variety: null}, {right: 17, when: '2026-12-25T12:00:00+00:00', verdict: null})
    ]}]};
    await page.reload({waitUntil: 'networkidle'});
    check((await page.locator('#cost').textContent()).includes('asked twice'), 'An untested present setup is not counted in the work');
    const rText = await page.locator('fieldset[data-dial="room"] button', {hasText: '8,192 tokens'}).textContent();
    check(rText.includes('Present setup needs a test first.') && !/(Better|Worse|Too close to call)/.test(rText), 'Untested present showed a verdict');

    // 40 past tests: newest 5 visible, 35 older folded.
    const past40 = Array.from({length: 40}, (_, i) => mkRow({thinking: i % 2 === 0, room: [4096, 8192, 16384, 2048, 1024][i % 5], variety: [null, 0, 0.3, 0.7, 1][i % 5]},
      {when: `2026-12-${String(Math.max(1, 27 - Math.floor(i / 2))).padStart(2, '0')}T${String(18 - (i % 2) * 6).padStart(2, '0')}:00:00+00:00`, right: 12 + (i % 7)}));
    feed = {...feed, models: [{...baseModels[0], past: past40}]};
    await page.reload({waitUntil: 'networkidle'});
    check(await page.locator('#past-list .tu-past-row:not(.tu-past-cols)').count() === 5, 'Expected 5 newest rows visible');
    check((await page.locator('#past-older-title').textContent()) === '35 older setups', 'Expected 35 older setups folded');

    // Running test WITH model.seconds + reused side + announcements + failed refresh + leave & return + reload.
    const b20 = Array.from({length: 20}, (_, i) => i % 4 !== 0);
    feed = {...feed, models: baseModels, job: {id: 'j1', model: 'qwen3.8:27b', dial: 'room', was: 4096, now: 8192,
      phase: 'testing', side: 'before', reused: false, total: 20, before: b20.slice(0, 2), after: [],
      elapsed: 125, spent: {before: 120, after: 0}, verdict: null, kept: false, problem: null}};
    await page.reload({waitUntil: 'networkidle'});
    const hRun = await page.evaluate(() => document.documentElement.scrollHeight);
    check(hRun < 1032, `Tune-up running too tall: ${hRun}px (limit 1032px)`);
    const ann1 = await page.locator('#announce').textContent();
    check(ann1.includes('Test started'), 'Start was not announced');
    check(/Running 2:0[5-9]/.test(await page.locator('#live-time').textContent()), 'The running time does not come from Argos');
    check(/earlier test[^]*faster or slower/.test(await page.locator('#live-note').textContent()) === false && (await page.locator('#live-note').textContent()).includes('an earlier test of this model'), 'The first guess does not name its source');
    // Four questions took four minutes, so 36 more at that pace is 36 minutes, whatever an earlier test took.
    feed = {...feed, job: {...feed.job, now: 16384, before: b20.slice(0, 4), elapsed: 245, spent: {before: 240, after: 0}}};
    await page.waitForTimeout(1700);
    check((await page.locator('#live-time').textContent()).includes('about 36 minutes left'), 'The time left ignores the pace of this test: ' + await page.locator('#live-time').textContent());
    check(/this test so far\. Your change may be faster or slower/.test(await page.locator('#live-note').textContent()), 'The guess is not explained');
    check((await page.locator('#announce').textContent()) === ann1, 'Question poll re-announced to screen reader');
    // Failed refresh must keep the running test visible.
    status = 503;
    await page.waitForTimeout(1700);
    check(await page.locator('#trouble').isVisible() && await page.locator('#sides').isVisible(), 'Failed refresh cleared running test');
    status = 200;
    // Switch side -> announces side change.
    feed = {...feed, job: {...feed.job, side: 'after', reused: true, before: b20, after: b20.slice(0, 2), spent: {before: 0, after: 30}}};
    await page.waitForTimeout(4300);
    check((await page.locator('#announce').textContent()).includes('Now asking with your change'), 'Side switch was not announced');
    check((await page.locator('#live-note').textContent()).includes('comes from an earlier test'), 'Missing reused note');
    check((await page.locator('#live-time').textContent()).includes('left'), 'Missing time left estimate');
    // Leave to /models and come back, then reload: same running test persists.
    await page.goto(new URL(`/models?token=${info.token}`, page.url()).href, {waitUntil: 'networkidle'});
    await page.goto(new URL(`/tuneup?token=${info.token}`, page.url()).href, {waitUntil: 'networkidle'});
    await page.locator('#job-live').waitFor({state: 'visible'});
    check((await page.locator('#live-q').textContent()).includes('Question 3 of 20'), 'Returning did not preserve running state');

    // Nothing to base a time on, and then a model server too busy to list its models: say it is not known, and claim nothing else.
    feed = {...feed, offline: true, models: []};
    await page.reload({waitUntil: 'networkidle'});
    check((await page.locator('#live-time').textContent()).includes('not known yet') && !(await page.locator('#live-note').textContent()).includes('no earlier'), 'A busy model server broke the running test');
    feed = {...feed, offline: undefined, models: [{...baseModels[0], seconds: null, past: []}, baseModels[1]]};
    await page.reload({waitUntil: 'networkidle'});
    check((await page.locator('#live-time').textContent()).includes('time left is not known yet'), 'Missing unknown-time message');

    // Stop test -> honest stopped message, no verdict, Try another room to answer.
    await page.getByRole('button', {name: 'Stop'}).click();
    await page.locator('#says').getByText('You stopped this tune-up. Nothing was changed.').waitFor();
    check(await page.getByRole('button', {name: 'Try another room to answer'}).isVisible(), 'Missing same-setting retry after stop');

    // Two tests one after the other: verdict 1 (better + cut off + keep -> longer test link -> undo), then verdict 2 (close + full + non-chat has no longer test link).
    const a20 = Array(20).fill(true);
    feed = {...feed, models: baseModels, job: {id: 'j2', model: 'qwen3.8:27b', dial: 'room', was: 4096, now: 8192,
      phase: 'done', side: 'after', reused: true, total: 20, before: b20, after: a20,
      verdict: {call: 'better', gained: 5, lost: 0, before: 15, after: 20, total: 20, full: false, seconds: [320, 360], speed: 0.89, cut: [1, 0]},
      kept: false, problem: null}};
    await page.reload({waitUntil: 'networkidle'});
    check((await page.locator('#verdict-facts').textContent()).includes('1 before → 0 after'), 'Missing the answers that ran out of room');
    await page.getByRole('button', {name: 'Keep this change'}).click();
    const longer = page.getByRole('link', {name: 'Check it on a longer test'});
    await longer.waitFor();
    check(new URL(await longer.getAttribute('href'), page.url()).pathname === '/tests', 'The longer test link does not open Test results');
    check((await page.locator('#verdict-caveat').textContent()).includes('Argos’s own tests use this setting too'), 'Missing Argos own tests caveat after keep');
    await page.locator('#kept').getByRole('button', {name: 'Undo it'}).click();
    await page.locator('#setup').waitFor({state: 'visible'});
    check(await page.locator('#kept').isHidden(), 'Kept banner stayed after undo');
    // Second test immediately after: non-chat model, close + full warning, NO Check it on a longer test link.
    feed = {...feed, job: {id: 'j3', model: 'chat-model:30b', dial: 'variety', was: null, now: 0,
      phase: 'done', side: 'after', reused: false, total: 20, before: Array(20).fill(true), after: Array(20).fill(true),
      verdict: {call: 'close', gained: 0, lost: 0, before: 20, after: 20, total: 20, full: true, seconds: [200, 195], speed: 1.03, cut: [0, 0]},
      kept: false, problem: null}};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#says').getByText('Too close to call.').waitFor();
    check((await page.locator('#why').textContent()).includes('can’t show an improvement'), 'Missing full warning');
    await page.getByRole('button', {name: 'Keep this change'}).click();
    await page.locator('#why').getByText('You kept this change.').waitFor();
    check(await page.getByRole('link', {name: 'Check it on a longer test'}).count() === 0, 'Offered longer test link for non-chat model');
    await page.getByRole('button', {name: 'Try another variety'}).click();
    await page.locator('fieldset[data-dial="variety"].is-linked').waitFor();
    check(await page.locator('#model').inputValue() === 'chat-model:30b', 'Try another variety did not select model');
    check(await page.evaluate(() => Boolean(document.activeElement.closest('fieldset[data-dial="variety"]'))), 'The keyboard lost its place after Try another variety');
    // A small gap: no colour that takes a side, no advice to repeat the same questions, and the way back keeps the model, also after a reload.
    const close = {id: 'j4', model: 'chat-model:30b', dial: 'variety', was: null, now: 0.7, phase: 'done', side: 'after', reused: false, total: 20,
      before: b20, after: b20.map((right, i) => right || i === 0), kept: false, problem: null,
      verdict: {call: 'close', gained: 1, lost: 0, before: 15, after: 16, total: 20, full: false, seconds: [200, 100], speed: 2, cut: [0, 0]}};
    feed = {...feed, job: close};
    await page.goto(new URL(`/tuneup?token=${info.token}`, page.url()).href, {waitUntil: 'networkidle'});
    check((await page.locator('#why').textContent()).includes('Asking these 20 questions again would not settle it'), 'Too close to call does not say what would settle it');
    check(!(await page.locator('#why').textContent()).includes('keep the change'), 'Longer tests were offered for a model they do not use');
    check(await page.locator('#verdict-facts [data-tone]').count() === 0, 'Too close to call was coloured as a win or a loss');
    check((await page.locator('#verdict-facts').textContent()).includes('2.0 times as fast'), 'The speed is wrong');
    await page.getByRole('button', {name: 'Leave it as it was'}).click();
    await page.locator('#setup').waitFor({state: 'visible'});
    check(await page.locator('#model').inputValue() === 'chat-model:30b', 'Leaving a change jumped to another model');
    // A refused start names the problem, and the message goes when the choice it was about does.
    await page.route('**/api/tuneup/start', r => r.fulfill({status: 409, json: {error: 'A test is running'}}));
    await page.locator('fieldset[data-dial="variety"] button', {hasText: '0.3'}).click();
    await page.locator('#setup .go').click();
    await page.locator('#trouble').getByText('A test is running').waitFor();
    check(await page.locator('.dials [aria-pressed="true"]').count() === 1, 'A refused start lost the picked choice');
    await page.locator('#model').selectOption('qwen3.8:27b');
    check(await page.locator('#trouble').isHidden(), 'A message about another model stayed');
    // Started from the keyboard: the title takes the focus, and it returns there when Stop goes away.
    await page.unroute('**/api/tuneup/start');
    await page.route('**/api/tuneup/start', r => {
      feed = {...feed, job: {...close, id: 'j5', phase: 'testing', side: 'before', before: [], after: [], verdict: null, elapsed: 0, spent: {before: 0, after: 0}}};
      return r.fulfill({json: feed});
    });
    await page.locator('fieldset[data-dial="room"] button', {hasText: '2,048'}).click();
    await page.locator('#setup .go').click();
    await page.waitForFunction(() => document.activeElement.id === 'what');
    await page.getByRole('button', {name: 'Stop'}).focus();
    feed = {...feed, job: {...close, id: 'j5'}};
    await page.locator('#says').getByText('Too close to call.').waitFor();
    check(await page.evaluate(() => document.activeElement.id === 'what'), 'The keyboard lost its place when the test ended');

    // Initial 503 error shows clear trouble box.
    status = 503;
    feed = {...feed, job: null};
    const errPage = await open('desktop', '/tuneup');
    await errPage.route('**/api/tuneup', r => r.fulfill({status: 503, json: {}}));
    await errPage.reload({waitUntil: 'networkidle'});
    await errPage.locator('#trouble').waitFor({state: 'visible'});
    await page.unrouteAll({behavior: 'ignoreErrors'});
    await errPage.unrouteAll({behavior: 'ignoreErrors'});
  };
  await tuneUpPage();
  const playRound11 = async () => {
    const pzList = await (await open('phone', '/play')).evaluate(async () => (await (await fetch('/api/play')).json()).puzzles);
    const byId = Object.fromEntries(pzList.map(p => [p.id, p]));
    // 1. Desktop & phone start page sizes and no forbidden claims.
    const desk = await open('desktop', '/play');
    await desk.locator('#next-puzzle').waitFor();
    const dH = await desk.evaluate(() => document.documentElement.scrollHeight);
    check(dH < 1118, `Desktop /play too tall: ${dH}px (limit 1118px)`);
    await fits(desk, 'desktop /play start');
    check(!/\b(easy|hard|streak|daily goal|points|reminder)\b/i.test(await desk.locator('main').innerText()), 'Forbidden wording on /play start');
    const phoneCtx = await browser.newContext({viewport: {width: 390, height: 740}, hasTouch: true, extraHTTPHeaders: login});
    const phone = await phoneCtx.newPage();
    phone.on('pageerror', e => errors.push(`playRound11 phone: ${e.message}`));
    await phone.goto(`http://127.0.0.1:${info.phone}/play`, {waitUntil: 'networkidle'});
    await phone.locator('#next-puzzle').waitFor();
    const pH = await phone.evaluate(() => document.documentElement.scrollHeight);
    check(pH < 1480, `Phone /play too tall at 390x740: ${pH}px (limit 1480px)`);
    // Phones differ in how wide their letters are. The page stays short with a wide font too.
    const wide = await phoneCtx.newPage();
    await wide.goto(`http://127.0.0.1:${info.phone}/play`);
    await wide.locator('#next-puzzle h2').waitFor();
    await wide.evaluate(() => { const s = new CSSStyleSheet(); s.replaceSync(':root,body{--argos-sans:Verdana,"DejaVu Sans",sans-serif !important}'); document.adoptedStyleSheets = [s]; });
    const wideH = await wide.evaluate(() => document.documentElement.scrollHeight);
    check(wideH < 1480, `Phone /play too tall with a wide font: ${wideH}px (limit 1480px)`);
    await fits(wide, 'phone /play 390 with a wide font');
    await wide.close();
    await fits(phone, 'phone /play 390');
    await phone.setViewportSize({width: 360, height: 740});
    await fits(phone, 'phone /play 360');

    // Filters work alone and with groups (empty groups hidden).
    await phone.getByRole('button', {name: /Solved \(0\)/}).click();
    check(await phone.locator('.play-group').count() === 0, 'Empty Solved filter still showed groups');
    await phone.getByRole('button', {name: 'All 30'}).click();
    check(await phone.locator('.play-group').count() === 3, 'All 30 filter did not show 3 groups');

    // 2. Draft persistence across back/other puzzle/reload for all 4 kinds (code, board, form, docs) + clue marks + elimination notes.
    // Code puzzle (ex-ar-02): turn dial 1, go back, open another puzzle, return, reload.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-02`, {waitUntil: 'networkidle'});
    const beforeDial = await phone.locator('.dial').first().locator('output').textContent();
    await phone.locator('.dial').first().locator('button').last().click();
    const afterDial = await phone.locator('.dial').first().locator('output').textContent();
    check(beforeDial !== afterDial, 'Code dial did not move');
    await phone.getByRole('button', {name: 'All puzzles'}).click();
    await phone.locator('#next-puzzle').getByRole('button', {name: 'Carry on'}).waitFor();
    await phone.locator('#next-puzzle h2').getByText(byId['ex-ar-02'].title).waitFor();
    // Board puzzle (ex-ar-01): cross off clue, rule out first name for slot 1, place that SAME name (must NOT block!), check persistence.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-01`, {waitUntil: 'networkidle'});
    await phone.locator('.clue-btn').first().click();
    check((await phone.locator('.clue-btn').first().getAttribute('aria-pressed')) === 'true' &&
      (await phone.locator('.clue-btn').first().textContent()).includes('Used'), 'Clue did not mark as Used');
    await phone.locator('.elim-fold > summary').click();
    const firstOpt = byId['ex-ar-01'].fields[0].options[0];
    await phone.locator('.elim-btn').first().click();
    check((await phone.locator('.elim-btn').first().getAttribute('aria-pressed')) === 'true', 'Elimination note did not toggle');
    await phone.locator('.chips button').getByText(firstOpt, {exact: true}).click();
    check((await phone.locator('.slots button').first().textContent()).includes(firstOpt), 'Elimination note blocked placing name');
    // Form puzzle (ex-rp-01): choose option and check persistence.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-rp-01`, {waitUntil: 'networkidle'});
    await phone.locator('.clue-btn').first().click();
    const firstInput = phone.locator('.answers input').first();
    await firstInput.fill('3');
    // Docs puzzle (ex-md-01): pick record and check persistence.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-md-01`, {waitUntil: 'networkidle'});
    await phone.locator('.record').first().click();
    // Reload each of the 4 puzzles and confirm every draft & mark returned.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-02`, {waitUntil: 'networkidle'});
    await phone.reload({waitUntil: 'networkidle'});
    check((await phone.locator('.dial').first().locator('output').textContent()) === afterDial, 'Code draft lost on reload');
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-01`, {waitUntil: 'networkidle'});
    await phone.reload({waitUntil: 'networkidle'});
    check((await phone.locator('.slots button').first().textContent()).includes(firstOpt), 'Board draft lost on reload');
    check((await phone.locator('.clue-btn').first().getAttribute('aria-pressed')) === 'true', 'Board clue mark lost on reload');
    await phone.locator('.elim-fold > summary').click();
    check((await phone.locator('.elim-btn').first().getAttribute('aria-pressed')) === 'true', 'Board elim note lost on reload');
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-rp-01`, {waitUntil: 'networkidle'});
    await phone.reload({waitUntil: 'networkidle'});
    check((await phone.locator('.answers input').first().inputValue()) === '3', 'Form draft lost on reload');
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-md-01`, {waitUntil: 'networkidle'});
    await phone.reload({waitUntil: 'networkidle'});
    check((await phone.locator('.record').first().getAttribute('aria-pressed')) === 'true', 'Docs record draft lost on reload');
    // Clear clue mark by tapping again (two puzzles checked).
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-rp-01`, {waitUntil: 'networkidle'});
    await phone.locator('.clue-btn').first().click();
    check((await phone.locator('.clue-btn').first().getAttribute('aria-pressed')) === 'false', 'Clue mark did not toggle off');

    // 3. Start again clears entries & marks (not tries) and Undo restores them, on two puzzles!
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-01`, {waitUntil: 'networkidle'});
    await phone.getByRole('button', {name: 'Start again'}).click();
    check(!(await phone.locator('.slots button').first().textContent()).includes(firstOpt), 'Start again did not clear board slot');
    check((await phone.locator('.clue-btn').first().getAttribute('aria-pressed')) === 'false', 'Start again did not clear clue mark');
    await phone.getByRole('button', {name: 'Undo', exact: true}).click();
    check((await phone.locator('.slots button').first().textContent()).includes(firstOpt), 'Undo did not restore board slot');
    check((await phone.locator('.clue-btn').first().getAttribute('aria-pressed')) === 'true', 'Undo did not restore clue mark');
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-md-01`, {waitUntil: 'networkidle'});
    await phone.getByRole('button', {name: 'Start again'}).click();
    check((await phone.locator('.record').first().getAttribute('aria-pressed')) === 'false', 'Start again did not clear docs selection');
    await phone.getByRole('button', {name: 'Undo', exact: true}).click();
    check((await phone.locator('.record').first().getAttribute('aria-pressed')) === 'true', 'Undo did not restore docs selection');
    // Nothing entered: Start again needs no confirmation and says so.
    await phone.goto(`http://127.0.0.1:${info.phone}/play#ex-rp-03`, {waitUntil: 'networkidle'});
    await phone.getByRole('button', {name: 'Start again'}).click();
    await phone.locator('.says').getByText('Nothing entered yet.').waitFor();

    // 4. Storage edge cases: throws, full, broken JSON, unknown puzzle ID, old progress format.
    const throwing = await browser.newContext({viewport: {width: 390, height: 740}, hasTouch: true, extraHTTPHeaders: login});
    const tPage = await throwing.newPage();
    tPage.on('pageerror', e => errors.push(`play throwing: ${e.message}`));
    await tPage.addInitScript(() => {
      Object.defineProperty(window, 'localStorage', {value: {
        getItem() { throw new Error('blocked'); },
        setItem() { throw new Error('blocked'); },
        removeItem() { throw new Error('blocked'); },
      }});
    });
    await tPage.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-01`, {waitUntil: 'networkidle'});
    await tPage.locator('.chips button').first().click();
    await tPage.getByRole('button', {name: 'All puzzles'}).click();
    await tPage.locator('#next-puzzle').waitFor();
    await throwing.close();

    const fullCtx = await browser.newContext({viewport: {width: 390, height: 740}, hasTouch: true, extraHTTPHeaders: login});
    const fPage = await fullCtx.newPage();
    fPage.on('pageerror', e => errors.push(`play full: ${e.message}`));
    await fPage.addInitScript(() => {
      const store = new Map([
        ['argos.play', JSON.stringify({'old-deleted-id': {tries: 2, solved: '2026-12-01T00:00:00Z', first: false, hint: false},
          'ex-rp-02': {tries: 1, solved: '2026-12-10T00:00:00Z', first: true, hint: false}})],
        ['argos.play.work', '{not-valid-json'],
      ]);
      Object.defineProperty(window, 'localStorage', {value: {
        getItem: k => store.has(k) ? store.get(k) : null,
        setItem() { throw new DOMException('full', 'QuotaExceededError'); },
        removeItem: k => store.delete(k),
      }});
    });
    await fPage.goto(`http://127.0.0.1:${info.phone}/play`, {waitUntil: 'networkidle'});
    await fPage.locator('#score .you dd').getByText('1 of 30').waitFor();
    await fPage.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-02`, {waitUntil: 'networkidle'});
    await fPage.locator('.act .go').click();
    await fPage.locator('.says').getByText('That try could not be saved.').waitFor();
    await fullCtx.close();

    // 5. Tie vs split vs beat-both wording + one-time milestones + desktop POST save failure.
    const wCtx = await browser.newContext({viewport: {width: 1280, height: 860}});
    const wPage = await wCtx.newPage();
    wPage.on('pageerror', e => errors.push(`play win: ${e.message}`));
    let serverProg = {};
    let failPost = true;
    await wPage.route('**/api/play', async r => {
      if (r.request().method() === 'POST') {
        if (failPost) return r.fulfill({status: 503, json: {}});
        const body = JSON.parse(r.request().postData() || '{}');
        const row = serverProg[body.task] || {tries: 0, solved: null, first: false, hint: false};
        if (!row.solved) serverProg[body.task] = {tries: row.tries + 1, solved: '2026-12-27T16:00:00Z', first: row.tries === 0, hint: false};
        return r.fulfill({json: {progress: serverProg}});
      }
      const base = await (await r.fetch()).json();
      return r.fulfill({json: {...base, progress: serverProg}});
    });
    // Save failure on solve says so and awards NO milestone.
    await wPage.goto(`http://127.0.0.1:${info.desktop}/play?token=${info.token}#ex-ar-02`, {waitUntil: 'networkidle'});
    await enter(wPage, byId['ex-ar-02']);
    await wPage.locator('.act .go').click();
    await wPage.locator('.won').getByText('This could not be saved.').waitFor();
    check(await wPage.locator('.play-milestones').count() === 0, 'Awarded milestone when save failed');
    // Successful save awards both first-time milestones ONCE.
    failPost = false;
    await wPage.locator('.act .go').click();
    await wPage.locator('.play-milestones').getByText('First puzzle solved.').waitFor();
    await wPage.locator('.play-milestones').getByText('First puzzle where you beat both models.').waitFor();
    await wPage.reload({waitUntil: 'networkidle'});
    check(await wPage.locator('.play-milestones').count() === 0, 'Repeated milestones after reload');
    // Split (ex-ar-01): beats Qwen4, ties Qwen3.8 — must NOT say beat both or beat Qwen3.8.
    await wPage.goto(`http://127.0.0.1:${info.desktop}/play?token=${info.token}#ex-ar-01`, {waitUntil: 'networkidle'});
    await enter(wPage, byId['ex-ar-01']);
    await wPage.locator('.act .go').click();
    await wPage.locator('.won h2').getByText('You beat Qwen4 and tied Qwen3.8.').waitFor();
    // Both models solved (ex-rp-02): tie — must NOT say beat.
    await wPage.goto(`http://127.0.0.1:${info.desktop}/play?token=${info.token}#ex-rp-02`, {waitUntil: 'networkidle'});
    await enter(wPage, byId['ex-rp-02']);
    await wPage.locator('.act .go').click();
    const tieHead = await wPage.locator('.won h2').textContent();
    check(tieHead === 'Solved. Both models got this one too.' && !/beat/i.test(tieHead), 'Tie wrongly said beat: ' + tieHead);
    // Initial 503 error.
    await wPage.unrouteAll({behavior: 'ignoreErrors'});
    await wPage.route('**/api/play', r => r.fulfill({status: 503, json: {}}));
    await wPage.goto(`http://127.0.0.1:${info.desktop}/play?token=${info.token}`, {waitUntil: 'networkidle'});
    await wPage.locator('#trouble').getByText('The puzzles could not be loaded.').waitFor();
    await wCtx.close();
    await phoneCtx.close();
  };
  await playRound11();
  const playKeeps = async () => {
    const page = await open('phone', '/play');
    await page.locator('#next-puzzle h2').waitFor();
    const byId = Object.fromEntries((await page.evaluate(async () => (await (await fetch('/api/play')).json()).puzzles)).map(p => [p.id, p]));
    const to = async (where, id) => { await where.evaluate(i => { location.hash = i; }, id); await where.locator(id ? '#board h1' : '#next-puzzle h2').getByText(id ? byId[id].title : '').first().waitFor(); };
    check((await page.locator('#next-puzzle').innerText()).includes(byId['ex-ar-02'].hook), 'The next puzzle does not say what it is about');
    check(await page.locator('#row-key').isVisible() && /Qwen3\.8 · Qwen4/.test(await page.locator('#row-key').textContent()), 'Phone scores do not name their models');
    // Clearing a long puzzle on a phone leaves Undo and its message on screen, with the focus on Undo.
    await to(page, 'ex-md-01');
    await page.locator('.record').first().click();
    await page.getByRole('button', {name: 'Start again'}).click();
    const seen = await page.evaluate(() => ['.play-undo', '.says'].every(s => { const r = document.querySelector(s).getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight - 66; }));
    check(seen && await page.evaluate(() => document.activeElement.className.includes('play-undo')), 'Undo is off the screen after Start again');
    await page.locator('.play-undo').click();
    check(await page.locator('.record').first().getAttribute('aria-pressed') === 'true', 'Undo did not bring the record back');
    await page.emulateMedia({reducedMotion: 'reduce'});
    await page.locator('.play-jump').getByRole('button', {name: 'Records'}).click();
    check(await page.evaluate(() => document.querySelector('.rules > h2').getBoundingClientRect().top >= document.querySelector('.play-jump').getBoundingClientRect().bottom), 'The records heading is hidden behind the jump bar');
    // The puzzle touched last is the one offered.
    await to(page, 'ex-rp-05');
    await page.locator('.clue-btn').first().click();
    await to(page, '');
    await page.locator('#next-puzzle h2').getByText(byId['ex-rp-05'].title, {exact: true}).waitFor();
    await page.context().close();

    // A phone that cannot store anything never promises to keep marks.
    const blocked = await browser.newContext({viewport: {width: 390, height: 740}, hasTouch: true, extraHTTPHeaders: login}), bare = await blocked.newPage();
    await bare.addInitScript(() => Object.defineProperty(window, 'localStorage', {value: {getItem() { throw Error('blocked'); }, setItem() { throw Error('blocked'); }, removeItem() {}}}));
    await bare.goto(`http://127.0.0.1:${info.phone}/play#ex-ar-01`);
    await bare.locator('.clue-hint').first().getByText('This browser cannot keep your marks').waitFor();
    await blocked.close();

    const desk = await (await browser.newContext({viewport: {width: 1280, height: 860}})).newPage();
    desk.on('pageerror', e => errors.push(`play keeps: ${e.message}`));
    let release = null, fail = true;
    await desk.route('**/api/play', async r => {
      if (r.request().method() !== 'POST') return r.continue();
      if (fail) return r.fulfill({status: 503, json: {}});
      await new Promise(done => { release = done; });
      return r.fulfill({json: {progress: {'ex-ar-02': {tries: 1, solved: '2026-12-27T16:00:00Z', first: true, hint: false}}}});
    });
    // A right answer that could not be saved keeps its entries.
    await desk.goto(`http://127.0.0.1:${info.desktop}/play?token=${info.token}#ex-md-01`);
    await desk.locator('.record').first().waitFor();
    await enter(desk, byId['ex-md-01']);
    const chosen = await desk.locator('.record[aria-pressed=true]').count();
    await desk.locator('.act .go').click();
    await desk.locator('.won').getByText('Your answers are still here').waitFor();
    await desk.reload();
    await desk.locator('.record').first().waitFor();
    check(chosen > 0 && await desk.locator('.record[aria-pressed=true]').count() === chosen, 'A win that was not saved lost its entries');
    // Leaving while an answer is being saved never shows its win on another puzzle.
    fail = false;
    await to(desk, 'ex-ar-02');
    await enter(desk, byId['ex-ar-02']);
    await desk.locator('.act .go').click();
    await to(desk, 'ex-ar-04');
    const saved = desk.waitForResponse(r => r.request().method() === 'POST');
    release();
    await saved;
    await desk.waitForTimeout(200);
    check(await desk.locator('.won').count() === 0, 'A win was shown on a different puzzle');
    await desk.context().close();
  };
  await playKeeps();
  const faceOffRound12 = async () => {
    const models3 = [
      {tag: 'chat-model:30b', size: 18e9},
      {tag: 'qwen3.8:27b', size: 17e9},
      {tag: 'slow-model:70b', size: 42e9},
    ];
    // Aggregate raw {a, b, pick, when} rows using the exact rules in faceoff.py.
    const buildHistory = (rows) => {
      const sMap = new Map();
      const mMap = new Map();
      for (const r of rows) {
        for (const side of ['a', 'b']) {
          const line = sMap.get(r[side]) || {model: r[side], won: 0, lost: 0, tied: 0};
          line[r.pick === 'tie' ? 'tied' : r.pick === side ? 'won' : 'lost'] += 1;
          sMap.set(r[side], line);
        }
        const pair = [r.a, r.b].sort();
        const key = pair.join('\0');
        const m = mMap.get(key) || {models: pair, won: [0, 0], tied: 0, last: null};
        if (r.pick === 'tie') m.tied += 1;
        else m.won[pair.indexOf(r[r.pick])] += 1;
        m.last = r.when;
        mMap.set(key, m);
      }
      return {
        scores: [...sMap.values()].sort((a, b) => b.won - a.won || a.lost - b.lost || a.model.localeCompare(b.model)),
        matches: [...mMap.values()].sort((a, b) => (b.won[0] + b.won[1] + b.tied) - (a.won[0] + a.won[1] + a.tied) || String(a.models).localeCompare(String(b.models))),
        recent: rows.slice(-10).reverse().map(r => ({models: [r.a, r.b], winner: r.pick === 'tie' ? null : r[r.pick], when: r.when})),
      };
    };
    const mkRows = (n, a = 'chat-model:30b', b = 'qwen3.8:27b') => Array.from({length: n}, (_, i) => ({
      a, b, pick: i % 5 === 0 ? 'tie' : i % 2 === 0 ? 'a' : 'b',
      when: `2026-12-${String(Math.max(1, 27 - Math.floor(i / 2))).padStart(2, '0')}T12:00:00+00:00`
    }));
    const ctx = await browser.newContext({viewport: {width: 1280, height: 860}});
    const page = await ctx.newPage();
    page.on('pageerror', e => errors.push(`faceOffRound12: ${e.message}`));
    let state = {round: null, ...buildHistory([]), models: models3, suggested: ['chat-model:30b', 'qwen3.8:27b']};
    let startRefuse = '';
    let voteFail = false;
    let voteDelay = 0;
    await page.route('**/api/faceoff', r => r.fulfill({json: state}));
    await page.route('**/api/faceoff/start', r => {
      if (startRefuse) return r.fulfill({status: 409, json: {error: startRefuse}});
      const body = JSON.parse(r.request().postData() || '{}');
      state = {...state, round: {id: 'f1', question: body.question, elapsed: 65, phase: 'answering',
        answers: [{text: '', state: 'thinking'}, {text: '', state: 'waiting'}]}, models: undefined, suggested: undefined};
      return r.fulfill({json: state});
    });
    await page.route('**/api/faceoff/vote', async r => {
      if (voteDelay) await new Promise(res => setTimeout(res, voteDelay));
      if (voteFail) return r.fulfill({status: 503, json: {error: 'Vote could not be saved.'}});
      const body = JSON.parse(r.request().postData() || '{}');
      const m0 = 'chat-model:30b', m1 = 'qwen3.8:27b';
      const rows = [{a: m0, b: m1, pick: body.pick, when: '2026-12-27T16:00:00+00:00'}];
      state = {
        ...buildHistory(rows),
        models: models3, suggested: [m0, m1],
        round: {id: body.round, question: state.round.question, phase: 'voted', pick: body.pick, answers: [
          {model: m0, text: state.round.answers[0].text, state: state.round.answers[0].state, seconds: 6.1, tokens: 12, rate: 25.0},
          {model: m1, text: state.round.answers[1].text, state: state.round.answers[1].state, seconds: 9.4, tokens: 14, rate: 29.0},
        ]}
      };
      return r.fulfill({json: state});
    });
    await page.route('**/api/faceoff/stop', r => {
      state = {...state, models: models3, suggested: ['chat-model:30b', 'qwen3.8:27b'],
        round: {...state.round, phase: 'failed', problem: 'You stopped this round.'}};
      return r.fulfill({json: state});
    });

    // 1. Empty state, above-the-fold button, localStorage untouched, examples fill without starting.
    await page.goto(`http://127.0.0.1:${info.desktop}/faceoff?token=${info.token}`, {waitUntil: 'networkidle'});
    await page.locator('#record-empty').waitFor({state: 'visible'});
    const btnBottom = await page.locator('#setup .go').evaluate(el => el.getBoundingClientRect().bottom);
    check(btnBottom < 860, `Start button below 860px fold: ${btnBottom}px`);
    await page.locator('.fo-idea').first().click();
    check((await page.locator('#question').inputValue()).includes('echo') && await page.locator('#round').isHidden(), 'Example did not fill without starting');
    // Same model chosen twice is prevented in words.
    await page.locator('#second').selectOption('chat-model:30b');
    check(await page.locator('#setup .go').isDisabled() && (await page.locator('#start-note').textContent()).includes('two different models'), 'Same model was not prevented');
    // 3 models: picking slow model warns before start.
    await page.locator('#second').selectOption('slow-model:70b');
    check((await page.locator('#slow-note').textContent()).includes('bigger than the graphics card'), 'Missing slow model warning');
    // Server refusal shows verbatim next to button and keeps question.
    startRefuse = 'A test is running, and Face-off would disturb it. Try again when it finishes.';
    await page.locator('#setup .go').click();
    await page.locator('#start-note').getByText(startRefuse).waitFor();
    check((await page.locator('#question').inputValue()).includes('echo'), 'Refusal cleared the question');
    startRefuse = '';

    // 2. Answering: text selected in Answer A survives work on Answer B + blind check + reload keeps round.
    await page.locator('#second').selectOption('qwen3.8:27b');
    await page.locator('#setup .go').click();
    await page.locator('#answers .answer').first().waitFor();
    state = {...state, round: {...state.round, answers: [
      {text: 'Answer A complete text that stays selectable.', state: 'done'},
      {text: '', state: 'thinking'}
    ]}};
    await page.waitForTimeout(850);
    await page.evaluate(() => {
      const p = document.querySelector('#answers .answer .text');
      const r = document.createRange();
      r.selectNodeContents(p);
      const s = window.getSelection();
      s.removeAllRanges();
      s.addRange(r);
      window.__foNodeA = p;
    });
    state = {...state, round: {...state.round, answers: [
      {text: 'Answer A complete text that stays selectable.', state: 'done'},
      {text: '', state: 'writing'}
    ]}};
    await page.waitForTimeout(850);
    const keptSel = await page.evaluate(() => ({
      sameNode: window.__foNodeA === document.querySelector('#answers .answer .text'),
      sel: window.getSelection().toString(),
    }));
    check(keptSel.sameNode && keptSel.sel.includes('Answer A complete text'), 'Polling replaced Answer A or lost text selection');
    check(!/(Chat Model|Qwen|chat-model|qwen|slow-model|seconds)/i.test(await page.locator('#round').innerText()), 'Blind leak while answering');
    // Reload during answering brings back same round.
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#answers').waitFor({state: 'visible'});
    check(/^Time so far 1:0[5-9]$/.test(await page.locator('#elapsed').textContent()), 'Reload mid-round lost the time so far');

    // 3. Stop keeps question -> Ask this question again refills it!
    await page.getByRole('button', {name: 'Stop this round'}).click();
    await page.locator('#says').getByText('You stopped this round.').waitFor();
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#says').getByText('You stopped this round.').waitFor();
    await page.getByRole('button', {name: 'Ask this question again'}).click();
    await page.locator('#setup').waitFor({state: 'visible'});
    check((await page.locator('#question').inputValue()).includes('echo'), 'Stopped round lost question on retry');

    // 4. Ready: cut + empty + very long answers fit at 390px, reload brings back ready, vote fail keeps buttons, vote succeeds, reload brings back voted!
    state = {...state, models: undefined, suggested: undefined, round: {
      id: 'f2', question: 'Test edge answers.', phase: 'ready',
      answers: [{text: 'Long cut line. '.repeat(90), state: 'cut'}, {text: '', state: 'empty'}]
    }};
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#answers .answer').first().getByText('It ran out of room here.').waitFor();
    check(await page.locator('#answers .answer').nth(1).locator('.fo-cut-note').isHidden(), 'Empty answer wrongly showed cut note');
    await page.locator('#answers .answer').nth(1).getByText('used all its room thinking').waitFor();
    await page.setViewportSize({width: 390, height: 740});
    await fits(page, 'narrow /faceoff ready long');
    await page.setViewportSize({width: 1280, height: 860});
    voteFail = true;
    await page.getByRole('button', {name: 'A is better'}).click();
    await page.locator('#trouble').getByText('Vote could not be saved.').waitFor();
    check(await page.getByRole('button', {name: 'A is better'}).isEnabled() && await page.locator('#answers').isVisible(), 'Failed vote hid answers or buttons');
    voteFail = false;
    await page.getByRole('button', {name: 'A is better'}).click();
    await page.locator('#says').getByText('You picked Chat Model (30b).').waitFor();
    check(!/\bfaster\b|\bslower\b/i.test(await page.locator('#round').innerText()), 'Reveal called one model faster/slower from time');
    // Reload after vote brings back the exact same voted round!
    await page.reload({waitUntil: 'networkidle'});
    await page.locator('#says').getByText('You picked Chat Model (30b).').waitFor();
    check(await page.evaluate(() => localStorage.length === 0), 'Face-off saved data to localStorage');

    // 5. Tie vote + leave while vote is pending causes no error.
    state = {...state, models: undefined, suggested: undefined, round: {
      id: 'f3', question: 'Tie test.', phase: 'ready', answers: [{text: 'One.', state: 'done'}, {text: 'Two.', state: 'done'}]
    }};
    await page.reload({waitUntil: 'networkidle'});
    await page.getByRole('button', {name: 'Too close to call'}).click();
    await page.locator('#says').getByText('You called it a tie.').waitFor();
    check(await page.locator('.fo-card-badge', {hasText: 'Tie'}).count() === 2 && await page.locator('.answer.winner').count() === 0, 'Tie did not mark both cards as Tie');
    state = {...state, models: undefined, suggested: undefined, round: {
      id: 'f4', question: 'Leave mid-vote.', phase: 'ready', answers: [{text: 'One.', state: 'done'}, {text: 'Two.', state: 'done'}]
    }};
    await page.reload({waitUntil: 'networkidle'});
    voteDelay = 250;
    await page.getByRole('button', {name: 'B is better'}).click();
    await page.evaluate(() => window.dispatchEvent(new Event('pagehide')));
    await page.waitForTimeout(350);
    voteDelay = 0;

    // 6. Vote count thresholds (1, 9, 10, 40) + head-to-head follows 3-model dropdown choice.
    const checkCount = async (rows, expectedNote, expectedRecent) => {
      const p2 = await (await browser.newContext({viewport: {width: 1280, height: 860}})).newPage();
      p2.on('pageerror', e => errors.push(`faceOff counts: ${e.message}`));
      await p2.route('**/api/faceoff', r => r.fulfill({json: {round: null, ...buildHistory(rows), models: models3, suggested: ['chat-model:30b', 'qwen3.8:27b']}}));
      await p2.goto(`http://127.0.0.1:${info.desktop}/faceoff?token=${info.token}`, {waitUntil: 'networkidle'});
      check((await p2.locator('#h2h').textContent()).includes(expectedNote), 'Wrong h2h note: ' + await p2.locator('#h2h').textContent());
      check(await p2.locator('#recent-votes li').count() === expectedRecent, `Expected ${expectedRecent} recent votes`);
      check(!/better model/i.test(await p2.locator('#standings').innerText()), 'Standings called one model the better model');
      if (rows.length >= 1) {
        await p2.locator('#second').selectOption('slow-model:70b');
        check((await p2.locator('#h2h').textContent()).includes('No votes for these two yet'), 'Head-to-head did not follow model choice');
      }
      await p2.context().close();
    };
    await checkCount(mkRows(1), 'Only 1 round so far', 1);
    await checkCount(mkRows(9), 'Only 9 rounds so far', 9);
    await checkCount(mkRows(10), 'Based on your picks over 10 rounds.', 10);
    await checkCount(mkRows(40), 'Based on your picks over 40 rounds.', 10);

    // 7. Offline server & single model installed.
    for (const [mock, msg] of [
      [{round: null, offline: true, scores: [], matches: [], recent: []}, 'The model server is not answering.'],
      [{round: null, models: [models3[0]], suggested: [models3[0].tag], scores: [], matches: [], recent: []}, 'Face-off needs two installed models, and Argos found 1.']
    ]) {
      const p3 = await (await browser.newContext({viewport: {width: 1280, height: 860}})).newPage();
      p3.on('pageerror', e => errors.push(`faceOff err: ${e.message}`));
      await p3.route('**/api/faceoff', r => r.fulfill({json: mock}));
      await p3.goto(`http://127.0.0.1:${info.desktop}/faceoff?token=${info.token}`, {waitUntil: 'networkidle'});
      await p3.locator('#trouble').getByText(msg).waitFor();
      check(await p3.locator('#setup').isHidden(), 'Setup showed when unavailable');
      await p3.context().close();
    }
    await ctx.close();
  };
  await faceOffRound12();
  const faceOffHolds = async () => {
  // A pretend server that follows faceoff.py's shapes, so each reply can be delayed or refused.
  const M = ['chat-model:30b', 'qwen3.8:27b', 'other:9b'], models = M.map(tag => ({tag, size: 18e9}));
  const board = async (state) => {
    const c = await browser.newContext({viewport: {width: 1280, height: 860}}), q = await c.newPage(); q.setDefaultTimeout(6000);
    q.on('pageerror', e => errors.push(e.message));
    await q.route('**/api/faceoff**', async r => {
      const path = new URL(r.request().url()).pathname, act = path.split('/')[3] || '', body = r.request().postDataJSON?.() ?? {};
      state.calls.push(act + (act === 'start' ? ' ' + body.models.join('+') : ''));
      const reply = state.on?.(act, body); if (reply) return reply.wait ? (await new Promise(x => setTimeout(x, reply.wait)), r.fulfill({status: reply.status || 200, json: reply.json})) : r.fulfill({status: reply.status || 200, json: reply.json});
      const done = !state.round || ['voted', 'failed'].includes(state.round.phase);
      return r.fulfill({json: {round: state.round, scores: [], matches: [], recent: [], ...(done && !act ? {models, suggested: M.slice(0, 2)} : {})}});
    });
    await q.goto(`http://127.0.0.1:${info.desktop}/faceoff?token=${info.token}`); return q;
  };
  const rd = (phase, extra = {}) => ({id: 'r1', question: 'Why?', phase, answers: [0, 1].map(i => ({text: phase === 'answering' ? '' : 'text ' + i, state: phase === 'answering' ? (i ? 'waiting' : 'thinking') : 'done', ...(phase === 'voted' ? {model: M[i ? 2 : 0], seconds: 3, tokens: 5, rate: 9} : {})})), ...(phase === 'voted' ? {pick: 'a'} : {}), ...(phase === 'failed' ? {problem: 'You stopped this round.'} : {}), ...extra});
    const jobs = {
    async double() { const s = {round: null, calls: [], on: a => a === 'start' ? {wait: 700, json: {round: rd('answering'), scores: [], matches: [], recent: []}} : null}; const q = await board(s); await q.locator('#question').fill('x'); await q.locator('.go').click(); await q.waitForTimeout(100); check(await q.locator('#setup .go').isDisabled(), 'Face-off can be started twice at once'); },
    async models() { const s = {round: null, calls: []}; const q = await board(s); await q.locator('#second').selectOption(M[2]); s.on = a => { if (a === 'start') { s.round = rd('failed'); return {json: {round: s.round, scores: [], matches: [], recent: []}}; } }; await q.locator('#question').fill('x'); await q.locator('.go').click(); await q.getByRole('button', {name: 'Ask this question again'}).click(); await q.locator('#setup').waitFor(); check(await q.locator('#second').inputValue() === M[2], 'A stopped round forgot the chosen models'); },
    async change() { const s = {round: rd('voted'), calls: []}; const q = await board(s); await q.getByRole('button', {name: 'Change models'}).click(); await q.locator('#setup').waitFor(); check(await q.locator('#second').inputValue() === M[2], 'Change models did not start from the last pair'); },
    async retry() { const s = {round: rd('voted'), calls: []}; const q = await board(s); await q.locator('#says').getByText('You picked').waitFor(); let n = 0; s.on = a => !a && n++ === 0 ? {status: 503, json: {}} : null; await q.getByRole('button', {name: 'Ask this question again'}).click(); await q.locator('#setup').waitFor(); check(await q.locator('#question').inputValue() === 'Why?', 'The question was lost when a load failed'); },
    async lost() { const s = {round: rd('ready'), calls: []}; s.on = a => { if (a !== 'vote') return null; if (s.round.phase === 'voted') return {status: 409, json: {error: 'That round is not waiting for a vote.'}}; s.round = rd('voted'); return {status: 502, json: {}}; }; const q = await board(s); await q.getByRole('button', {name: 'A is better'}).click(); await q.locator('#says').getByText('You picked').waitFor(); check(!await q.locator('#trouble').isVisible(), 'A counted vote is still reported as a problem'); },
    async other() { const s = {round: rd('voted'), calls: []}; const q = await board(s); await q.locator('#says').getByText('You picked').waitFor(); s.round = rd('answering', {id: 'r2'}); await q.getByRole('button', {name: 'Ask these two again'}).click(); await q.locator('#says').getByText('Working on Answer A').waitFor(); check(await q.locator('#round').isVisible(), 'A round from another tab left the page empty'); },
    async back() { const s = {round: rd('answering'), calls: []}; const q = await board(s); await q.locator('#says').waitFor(); await q.evaluate(() => { dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true})); dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true})); }); const n = s.calls.length; await q.waitForTimeout(1800); check(s.calls.length > n + 1, 'Face-off stopped updating after Back'); },
    async record() { const s = {round: rd('ready'), calls: []}; const q = await board(s); await q.locator('#says').getByText('Both').waitFor(); check(!await q.locator('#standings').isVisible(), 'The record is shown while the choice is blind'); },
  };
    await Promise.all(Object.values(jobs).map(job => job()));
  };
  await faceOffHolds();
  const settingsRound13 = async () => {
    const baseCat = [
      {tag: 'qwen3:0.6b', parameter_label: '751.63M', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 522653767, weight_bytes: 522640096, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking'], curated: true, curated_label: 'Starter', rationale: 'Start offline and recover without downloading', description: 'Starter', downloadable: false, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen3:1.7b', parameter_label: '2.0B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 1359293444, weight_bytes: 1359279776, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking'], curated: false, curated_label: null, rationale: null, description: 'Small local model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen3:4b', parameter_label: '4.0B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 2497293931, weight_bytes: 2497280480, license: 'Apache-2.0', capabilities: ['text', 'tools'], curated: false, curated_label: null, rationale: null, description: 'Compact local model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen3:4b-instruct-2507-q4_K_M', parameter_label: '4.0B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 2497293803, weight_bytes: 2497280480, license: 'Apache-2.0', capabilities: ['text', 'tools'], curated: true, curated_label: 'Compact upgrade', rationale: 'Compact instruction-following upgrade', description: 'Compact upgrade', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen3:8b', parameter_label: '8.2B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 5225388164, weight_bytes: 5225374496, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking'], curated: true, curated_label: 'Balanced', rationale: 'Useful accuracy and balanced speed on midrange machines', description: 'Balanced model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen3:14b', parameter_label: '14.8B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 9276198565, weight_bytes: 9276184896, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking'], curated: true, curated_label: 'More capacity', rationale: 'Larger candidate when memory and speed allow', description: 'Larger model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'tight'}},
      {tag: 'qwen3.8:27b', parameter_label: '27.3B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 17741872154, weight_bytes: 17741860480, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking', 'vision'], curated: true, curated_label: 'High capacity', rationale: 'Largest curated local candidate; check free VRAM and storage', description: 'High capacity model', downloadable: true, cpu_fit: {status: 'tight'}, gpu_fit: {status: "won't fit"}},
      {tag: 'qwen4:35b-a3b-q4_K_M', parameter_label: '56.4B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 36981025364, weight_bytes: 36981015050, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking', 'vision'], curated: true, curated_label: 'Qwen4 35B-A3B', rationale: 'Latest Qwen4 mixture-of-experts model', description: 'Large MoE model', downloadable: true, cpu_fit: {status: 'tight'}, gpu_fit: {status: "won't fit"}},
      {tag: 'qwen3:30b', parameter_label: '30.5B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 18556699314, weight_bytes: 18556685856, license: 'Apache-2.0', capabilities: ['text', 'tools'], curated: false, curated_label: null, rationale: null, description: 'Larger community model', downloadable: true, cpu_fit: {status: 'tight'}, gpu_fit: {status: "won't fit"}},
      {tag: 'qwen3-vl:4b', parameter_label: '4.0B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 3336619180, weight_bytes: 3336607584, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking', 'vision'], curated: false, curated_label: null, rationale: null, description: 'Image-capable local model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'qwen2.5-coder:7b', parameter_label: '7.6B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 4683087561, weight_bytes: 4683074048, license: 'Apache-2.0', capabilities: ['text', 'tools'], curated: false, curated_label: null, rationale: null, description: 'Code-focused local model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}},
      {tag: 'huihui_ai/qwen3-abliterated:8b', parameter_label: '8.2B', quantization: 'Q4_K_M', context_tokens: 32768, total_download_bytes: 5027793060, weight_bytes: 5027779392, license: 'Apache-2.0', capabilities: ['text', 'tools', 'thinking'], curated: false, curated_label: null, rationale: null, description: 'Specialist local model', downloadable: true, cpu_fit: {status: 'fits'}, gpu_fit: {status: 'fits'}}
    ];
    const mkInstalled = (tags) => tags.map(tag => ({
      tag, manifest_digest: 'sha256:' + 'a'.repeat(64),
      files_present: true, catalog_manifest_match: true,
      artifact_hashes_verified: false, inference_ready: false
    }));
    const mkCaps = () => ({
      schema: 'argos-capabilities/1', host_version: '2026.12.0',
      capabilities: [
        {capability: 'local-chat', state: 'acceptance-pending', ready: false},
        {capability: 'local-vision', state: 'selection-pending', ready: false},
        {capability: 'voice-input', state: 'dependency-missing', ready: false},
        {capability: 'voice-output', state: 'dependency-missing', ready: false}
      ],
      dependency_license_review: 'pending', note: 'No activation.'
    });
    const mkLive = (over = {}) => ({
      schema: 'argos-dashboard/1', dashboard: 'running', mode: 'read-only-status',
      guest_session: false, assistant: 'ready', chat_available: true,
      ollama: {reachable: true, version: '0.12.0', loaded_models: [{name: 'qwen3:8b', backend: {mode: 'gpu'}}], ownership_verified: true},
      network: {default_route: false, internet_verified: false},
      persistence: {active: true, encrypted: true, mode: 'persistent'},
      model_storage: {state: 'available', path: '/var/lib/argos-models', encrypted: false, free_bytes: 410e9, model: 'qwen3:8b'},
      hardware: {
        cpu: {model: 'Fixture CPU', threads: 16},
        ram: {available_bytes: 48 * 2 ** 30, total_bytes: 64 * 2 ** 30},
        gpus: [{name: 'Fixture GPU', vram_used_bytes: 4 * 2 ** 30, vram_total_bytes: 24 * 2 ** 30}],
        model_directories: [{path: '/var/lib/argos-models', free_bytes: 410e9}]
      },
      ...over
    });
    const mkStartup = (over = {}) => ({
      schema: 'argos-startup/1', managed: true, phase: 'ready', message: 'Your local assistant is ready.',
      active: false, can_start: false, can_stop: true, elapsed_seconds: 12,
      model: 'qwen3:8b', chat_model: 'qwen3:8b', model_reply_verified: true,
      metrics: {backend: {mode: 'gpu'}, generation_tokens_per_second: 38.4, time_to_first_token_seconds: 0.42, raw: {eval_count: 16}},
      gateway_ready: true, failure: null, auto_open_chat: false, ...over
    });
    const mkModels = (over = {}) => ({
      schema: 'argos-models-view/1', storage_state: 'available',
      storage_path: '/var/lib/argos-models', storage_encrypted: false,
      selected_source: 'managed', selected_model: 'qwen3:8b',
      bundled: {state: 'available', models: [{tag: 'qwen3:0.6b', manifest_digest: 'sha256:' + 'b'.repeat(64), files_present: true, catalog_manifest_match: true}], read_only: true},
      installed: mkInstalled(baseCat.slice(1).map(m => m.tag)),
      jobs: [], catalog: baseCat,
      curated_models: baseCat.filter(m => m.curated),
      legacy_models: baseCat.filter(m => !m.curated),
      invalid_manifests: 0, invalid_jobs: 0, truncated: false, read_only: true,
      guidance: {message: 'Model fit is only a hardware estimate.'}, ...over
    });
    const mkStorage = (over = {}) => ({
      schema: 'argos-storage/1', configured: {path: '/var/lib/argos-models', temporary: false},
      confirmed: true, state: 'available', boot_id_available: true,
      can_change: true, change_blocked_reason: null, unused_volumes: [],
      locations: [
        {key: 'models', label: 'Models', path: '/var/lib/argos-models', total_bytes: 500e9, free_bytes: 410e9,
          backing: {kind: 'disk', label: 'MODELS', device: '/dev/nvme1n1p1', filesystem: 'ext4', encrypted: false, live_persistence: false, boot_medium: false},
          reboot: {state: 'retained', created_at: '2026-12-20T12:00:00Z', verified_at: '2026-12-21T12:00:00Z'}}
      ],
      candidates: [
        {id: 'a'.repeat(20), kind: 'disk', path: '/var/lib/argos-models', mountpoint: '/mnt/models', volume_label: 'MODELS', free_bytes: 410e9, encrypted: false, temporary: false, current: true, contains_data: false},
        {id: 'b'.repeat(20), kind: 'persistence', path: '/mnt/enc-models', mountpoint: '/mnt/enc', volume_label: 'ENC_STORE', free_bytes: 280e9, encrypted: true, temporary: false, current: false, contains_data: false}
      ], ...over
    });
    const mkDl = (over = {}) => ({available: true, active: false, phase: 'idle', model: null, progress: null, reply_test: null, resume_requested: false, ...over});
    const mkSel = (over = {}) => ({available: true, active: false, phase: 'idle', model: null, rollback_available: false, previous_model: null, ...over});

    const mount = async (state, opts = {}) => {
      const ctx = await browser.newContext({viewport: opts.viewport || {width: 1280, height: 860}});
      const p = await ctx.newPage();
      p.setDefaultTimeout(8000);
      p.on('pageerror', e => errors.push(`settings13: ${e.message}`));
      await p.route('**/api/**', async r => {
        const reqPath = new URL(r.request().url()).pathname;
        if (r.request().method() === 'POST') {
          state.posts.push(reqPath);
          return r.fulfill({status: 409, json: {error: 'Blocked in smoke test'}});
        }
        const respond = (val) => {
          if (val === 'offline') return r.fulfill({status: 503, json: {error: 'Unavailable'}});
          return r.fulfill({json: val});
        };
        if (reqPath === '/api/status') return respond(state.live);
        if (reqPath === '/api/startup') return respond(state.startup);
        if (reqPath === '/api/models') return respond(state.models);
        if (reqPath === '/api/models/control') return respond(state.dl);
        if (reqPath === '/api/models/selection') return respond(state.sel);
        if (reqPath === '/api/storage') return respond(state.storage);
        if (reqPath === '/api/capabilities') return respond(state.caps);
        if (reqPath === '/api/lab') return respond({available: true, active: false, phase: 'idle', runs: []});
        if (reqPath === '/api/benchmarks') return respond({runs: []});
        if (reqPath === '/api/activity') return respond({assistant: state.live === 'offline' ? null : 'qwen3:8b', runs: [], health: {state: 'ok', count: 0, unchecked: [], items: []}});
        return r.continue();
      });
      await p.goto(`http://127.0.0.1:${info.desktop}/settings${opts.hash ? '#' + opts.hash : ''}${opts.hash ? '' : ''}`.replace('/settings', '/settings?token=' + info.token), {waitUntil: 'networkidle'});
      await p.waitForSelector('#settings-models-summary');
      return {ctx, p};
    };

    const checkNoThirdRow = async (p, label) => {
      for (const sel of ['#settings-assistant-card .assistant-status-actions', '#settings-models-actions']) {
        const el = p.locator(sel);
        if (!(await el.isVisible())) continue;
        const rows = await el.evaluate(root => {
          const items = [...root.querySelectorAll('button:not([hidden]), a:not([hidden])')].filter(n => {
            const st = getComputedStyle(n);
            return st.display !== 'none' && st.visibility !== 'hidden' && n.getBoundingClientRect().height > 0;
          });
          const tops = [];
          for (const item of items) {
            const y = Math.round(item.getBoundingClientRect().top);
            if (!tops.some(t => Math.abs(t - y) <= 6)) tops.push(y);
          }
          const rootRight = root.getBoundingClientRect().right + 2;
          const clipped = items.some(n => n.getBoundingClientRect().right > rootRight || n.getBoundingClientRect().right > innerWidth + 1);
          return {rowCount: tops.length, clipped};
        });
        check(rows.rowCount <= 2, `${label}: ${sel} wrapped to ${rows.rowCount} rows`);
        check(!rows.clipped, `${label}: ${sel} clipped beyond container/viewport`);
      }
    };

    // 1. Default 12-model ready state (same model for chat & tests): height < 1.3 screens, one-line answers, GB/dates, Verdana check at 1280 & 390.
    {
      const state = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps()};
      const {ctx, p} = await mount(state);
      await p.locator('#settings-state-badge').getByText('Ready', {exact: true}).waitFor();
      await p.locator('#settings-models-line').getByText('Chat and tests: Qwen3').waitFor();
      check((await p.locator('#settings-models-line').textContent()).split('Chat').length === 2, 'Same chat/test model was stated twice');
      check(!(await p.locator('#startup-progress').isVisible()), 'Progress bar shown when assistant is ready');
      check(!(await p.locator('#settings-active-jobs').isVisible()), 'Downloads in progress shown when idle');
      const mSum = await p.locator('#settings-models-summary').textContent();
      check(mSum.includes('12 models') && mSum.includes('GB'), 'Models summary missing count/GB: ' + mSum);
      const sSum = await p.locator('#settings-storage-summary').textContent();
      check(sSum.includes('Models drive: 410 GB free, not encrypted'), 'Storage summary wrong: ' + sSum);
      const hSum = await p.locator('#settings-hardware-summary').textContent();
      check(hSum.includes('64 GB RAM') && hSum.includes('Fixture GPU (24 GB)'), 'Hardware summary wrong: ' + hSum);
      const cSum = await p.locator('#settings-capabilities-summary').textContent();
      check(cSum.includes('4 optional') && cSum.includes('2 need extra software'), 'Capabilities summary wrong: ' + cSum);
      const height = await p.evaluate(() => document.documentElement.scrollHeight);
      check(height < 860 * 1.3, `Folded 12-model Settings too tall: ${height}px (>= 1118px)`);
      await fits(p, 'Settings 1280 ready');
      await checkNoThirdRow(p, 'Settings 1280 ready');

      // Verdana width check at 1280 (served same-origin so CSP stays strict).
      await p.route('**/__verdana.css', r => r.fulfill({contentType: 'text/css', body: 'body, body *, button, summary, select { font-family: Verdana, sans-serif !important; }'}));
      await p.evaluate(() => new Promise(resolve => {
        const link = document.createElement('link');
        link.rel = 'stylesheet';
        link.href = '/__verdana.css';
        link.onload = resolve;
        document.head.append(link);
      }));
      await fits(p, 'Settings 1280 Verdana');
      await checkNoThirdRow(p, 'Settings 1280 Verdana');

      // Open Models, verify no empty headings, shared date format in Storage, GB/GPU/Drive fit on download cards.
      await p.locator('#settings-models-section > summary').click();
      check(!(await p.locator('#model-jobs-heading').isVisible()), 'Empty Downloads in progress heading shown');
      await p.locator('#settings-get-model').click();
      await p.locator('#settings-curated-details').evaluate(d => d.open === true);
      const firstDl = await p.locator('#model-curated .settings-dl-card').first().textContent();
      check(firstDl.includes('GB download') && firstDl.includes('GPU: fits') && firstDl.includes('Drive: fits'), 'Download card missing GB/GPU/Drive fit: ' + firstDl);
      check(await p.locator('#model-curated .settings-card-more').first().evaluate(d => !d.open), 'Download card Details did not start folded');
      // Check specialist list comes after reviewed list.
      const orderOk = await p.evaluate(() => {
        const cur = document.getElementById('settings-curated-details');
        const cat = document.getElementById('catalog-panel');
        return Boolean(cur && cat && (cur.compareDocumentPosition(cat) & Node.DOCUMENT_POSITION_FOLLOWING));
      });
      check(orderOk, 'Specialist list did not follow reviewed list');
      await checkNoThirdRow(p, 'Settings 1280 Verdana Models open');

      // Open a download card Details and verify a refresh keeps it open, keeps focus, and keeps scrollY.
      await p.locator('#model-curated .settings-card-more summary').first().click();
      await p.locator('#model-curated .settings-card-more summary').first().focus();
      const scrollBefore = await p.evaluate(() => window.scrollY);
      await p.evaluate(() => refreshModels());
      await p.waitForTimeout(100);
      check(await p.locator('#model-curated .settings-card-more').first().evaluate(d => d.open), 'Refresh closed opened card details');
      check(await p.locator('#settings-models-section').evaluate(d => d.open), 'Refresh closed opened Models section');
      check(await p.evaluate(() => document.activeElement?.tagName === 'SUMMARY'), 'Refresh dropped focus from card summary');
      check(Math.abs((await p.evaluate(() => window.scrollY)) - scrollBefore) <= 4, 'Refresh moved scroll position');

      // Action buttons twice each: Change the chat model, Review download, Review switch, Review storage — Cancel sends 0 POSTs and returns focus!
      for (let i = 0; i < 2; i++) {
        await p.locator('#settings-change-model').click();
        await p.locator('#selection-review').waitFor({state: 'visible'});
        await p.locator('#selection-dismiss').click();
        await p.locator('#selection-review').waitFor({state: 'hidden'});
        check(await p.evaluate(() => document.activeElement?.id === 'settings-change-model'), `Cancel switch #${i + 1} lost focus`);
        const dlBtn = p.locator('#model-curated button').first();
        await dlBtn.click();
        await p.locator('#download-review').waitFor({state: 'visible'});
        await p.locator('#download-dismiss').click();
        await p.locator('#download-review').waitFor({state: 'hidden'});
        check(await p.evaluate(() => document.activeElement?.textContent?.includes('Review download')), `Cancel download #${i + 1} lost focus`);
      }
      await p.locator('#settings-storage-section > summary').click();
      const storageText = await p.locator('#storage-locations').textContent();
      check(storageText.includes('GB free') && !storageText.includes('2026-12-21') && /Dec\s+21,\s+2026|21\s+Dec\s+2026/.test(storageText), 'Storage did not use GB and shared date format: ' + storageText);
      for (let i = 0; i < 2; i++) {
        const stBtn = p.locator('#storage-choices button:not(:disabled)').first();
        await stBtn.click();
        await p.locator('#storage-review').waitFor({state: 'visible'});
        await p.locator('#storage-dismiss').click();
        await p.locator('#storage-review').waitFor({state: 'hidden'});
        check(await p.evaluate(() => document.activeElement?.textContent?.includes('Review this location')), `Cancel storage #${i + 1} lost focus`);
      }
      check(state.posts.length === 0, 'Cancel sent mutation requests: ' + state.posts.join(','));

      // Narrow 390px + Verdana check (open & closed).
      await p.setViewportSize({width: 390, height: 740});
      await fits(p, 'Settings 390 Verdana');
      await checkNoThirdRow(p, 'Settings 390 Verdana');
      await ctx.close();
    }

    // 2. Assistant states: starting (progress visible), stopped, failed, setup-needed (even if startup says Ready!), offline, different models.
    const assistantCases = [
      {name: 'different-models', state: {live: mkLive(), startup: mkStartup({chat_model: 'chat-model:30b', model: 'qwen3.8:27b'}), models: mkModels({selected_model: 'qwen3.8:27b'})}, badge: 'Ready', progress: false, hasText: 'Chat: Chat Model (30b) · Tests: Qwen3.8 (27b)', mainBtn: '#chat-fallback'},
      {name: 'starting', state: {live: mkLive({assistant: 'not-ready', chat_available: false}), startup: mkStartup({phase: 'model-service', active: true, can_start: false, can_stop: true, model_reply_verified: false, gateway_ready: false, message: 'Starting local inference…'}), models: mkModels()}, badge: 'Starting', progress: true, hasText: 'Assistant is starting', mainBtn: '#stop-assistant'},
      {name: 'stopped', state: {live: mkLive({assistant: 'not-ready', chat_available: false, ollama: {reachable: false, version: null, loaded_models: [], ownership_verified: false}}), startup: mkStartup({phase: 'stopped', active: false, can_start: true, can_stop: false, model_reply_verified: false, gateway_ready: false, message: 'Your assistant is stopped.'}), models: mkModels()}, badge: 'Stopped', progress: false, hasText: 'Assistant is stopped', mainBtn: '#start-assistant'},
      {name: 'failed', state: {live: mkLive({assistant: 'not-ready', chat_available: false}), startup: mkStartup({phase: 'failed', active: false, can_start: true, can_stop: false, model_reply_verified: false, gateway_ready: false, message: 'Startup failed.'}), models: mkModels()}, badge: 'Startup failed', progress: false, hasText: 'Assistant failed to start', mainBtn: '#start-assistant'},
      {name: 'setup-contradiction', state: {live: mkLive({assistant: 'not-configured', chat_available: false}), startup: mkStartup({phase: 'ready', active: true, model_reply_verified: true, gateway_ready: true, message: 'Ready'}), models: mkModels({storage_state: 'not-configured', selected_model: null, selected_source: null, installed: null, jobs: null, bundled: {state: 'missing', models: [], read_only: null}})}, badge: 'Needs setup', progress: false, hasText: 'No model chosen yet.', notText: 'Assistant is ready', mainBtn: null},
      {name: 'offline', state: {live: 'offline', startup: mkStartup({phase: 'ready', message: 'Ready'}), models: mkModels()}, badge: 'Not answering', progress: false, hasText: 'Chat and test models are unknown', notText: 'Chat and tests: Qwen3', mainBtn: null},
    ];
    for (const c of assistantCases) {
      const st = {posts: [], dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps(), ...c.state};
      const {ctx, p} = await mount(st);
      await p.locator('#settings-state-badge').getByText(c.badge, {exact: true}).waitFor();
      check(await p.locator('#startup-progress').isVisible() === c.progress, `${c.name}: progress visibility wrong`);
      const bodyText = await p.locator('#settings-assistant-card').textContent();
      if (c.hasText) check(bodyText.includes(c.hasText), `${c.name}: missing "${c.hasText}" in "${bodyText}"`);
      if (c.notText) check(!bodyText.includes(c.notText), `${c.name}: wrongly claimed "${c.notText}"`);
      if (c.name === 'setup-contradiction') {
        check(!(await p.locator('#settings-assistant-section').textContent()).includes('Ready.'), 'Contradictory Ready leaked into Assistant details');
      }
      if (c.mainBtn) {
        check(await p.locator(c.mainBtn).isVisible() && !(await p.locator(c.mainBtn).isDisabled()), `${c.name}: main button ${c.mainBtn} not enabled/visible`);
      } else {
        check((await p.locator('#settings-assistant-card button.settings-main-btn:not([hidden])').count()) === 0, `${c.name}: disabled/wrong button shown as main`);
      }
      await ctx.close();
    }

    // 3. Model counts (0, 1, unknown size), downloads (running, paused, failed, finished), switches (running, rolled-back).
    {
      const st0 = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels({selected_model: null, selected_source: null, installed: [], bundled: {state: 'missing', models: [], read_only: null}}), dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps()};
      let r = await mount(st0);
      check((await r.p.locator('#settings-models-summary').textContent()).includes('No models installed'), '0 models summary wrong');
      await r.p.locator('#settings-models-section > summary').click();
      check(!(await r.p.locator('#installed-models-heading').isVisible()), '0 models showed Downloaded models heading');
      await r.ctx.close();

      const st1 = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels({selected_model: 'qwen3:8b', installed: [{tag: 'qwen3:8b', manifest_digest: 'sha256:' + 'c'.repeat(64), files_present: true, catalog_manifest_match: false}], bundled: {state: 'missing', models: [], read_only: null}}), dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps()};
      r = await mount(st1);
      const sum1 = await r.p.locator('#settings-models-summary').textContent();
      check(sum1.includes('1 model') && sum1.includes('size unknown'), '1 unknown-size model wrongly guessed GB: ' + sum1);
      await r.ctx.close();

      const stRun = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels({jobs: [{id: 'j1', tag: 'qwen3:14b', state: 'downloading', progress: {bytes_done: 3e9, bytes_total: 9.276e9, recent_mib_per_second: 12.0, eta_seconds: 500}, previous_reply_verified: false}]}), dl: mkDl({active: true, phase: 'downloading', model: 'qwen3:14b', progress: {bytes_done: 3e9, bytes_total: 9.276e9, recent_mib_per_second: 12.0, eta_seconds: 500}}), sel: mkSel(), storage: mkStorage(), caps: mkCaps()};
      r = await mount(stRun);
      await r.p.locator('#settings-active-jobs').waitFor({state: 'visible'});
      check((await r.p.locator('#settings-active-jobs-heading').textContent()).includes('Downloads in progress'), 'Running download banner missing heading');
      check((await r.p.locator('#download-status').textContent()).includes('GB'), 'Running download status not in GB');
      await r.ctx.close();

      for (const [phase, word] of [['paused', 'paused'], ['failed', 'failed'], ['completed', null]]) {
        const stDl = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels({jobs: phase === 'completed' ? [] : [{id: 'j2', tag: 'qwen3:14b', state: phase, progress: {bytes_done: 1e9, bytes_total: 9.276e9, recent_mib_per_second: null, eta_seconds: null}, previous_reply_verified: false}]}), dl: mkDl({phase, model: 'qwen3:14b'}), sel: mkSel(), storage: mkStorage(), caps: mkCaps()};
        r = await mount(stDl);
        check(!(await r.p.locator('#settings-active-jobs').isVisible()), `${phase} download wrongly showed Downloads in progress banner`);
        const mS = await r.p.locator('#settings-models-summary').textContent();
        if (word) check(mS.toLowerCase().includes(word), `${phase} download missing from closed Models line: ${mS}`);
        else check(!mS.includes('failed') && !mS.includes('paused'), `Completed download shown as problem: ${mS}`);
        await r.ctx.close();
      }

      const stSwRun = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel({active: true, phase: 'verifying', model: 'qwen3:14b'}), storage: mkStorage(), caps: mkCaps()};
      r = await mount(stSwRun);
      await r.p.locator('#settings-active-jobs').waitFor({state: 'visible'});
      check((await r.p.locator('#settings-active-jobs-heading').textContent()).includes('Model switch in progress'), 'Active switch banner missing');
      await r.ctx.close();

      const stSwRb = {posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel({phase: 'rolled-back', model: 'qwen3:14b', previous_model: 'qwen3:8b'}), storage: mkStorage(), caps: mkCaps()};
      r = await mount(stSwRb);
      check(!(await r.p.locator('#settings-active-jobs').isVisible()), 'Rolled-back switch wrongly showed active banner');
      check((await r.p.locator('#settings-models-summary').textContent()).includes('restored previous model'), 'Rolled-back switch missing from closed Models line');
      await r.ctx.close();
    }

    // 4. Storage states: unknown, encrypted, nearly full, missing drive.
    for (const [label, storageObj, mustInclude, mustNotInclude] of [
      ['unknown', mkStorage({locations: [{key: 'models', label: 'Models', path: '/var/lib/argos-models', total_bytes: null, free_bytes: null, backing: null, reboot: {state: 'unknown'}}]}), 'free space unknown, encryption unknown', 'not encrypted'],
      ['encrypted', mkStorage({locations: [{key: 'models', label: 'Models', path: '/var/lib/argos-models', total_bytes: 500e9, free_bytes: 300e9, backing: {kind: 'disk', encrypted: true, live_persistence: false, boot_medium: false}, reboot: {state: 'retained'}}]}), '300 GB free, encrypted', 'not encrypted'],
      ['nearly-full', mkStorage({locations: [{key: 'models', label: 'Models', path: '/var/lib/argos-models', total_bytes: 500e9, free_bytes: 12e9, backing: {kind: 'disk', encrypted: false, live_persistence: false, boot_medium: false}, reboot: {state: 'retained'}}]}), 'nearly full', null],
      ['missing-drive', mkStorage({state: 'needs-attention', confirmed: false, locations: []}), 'missing or needs attention', 'GB free'],
    ]) {
      const r = await mount({posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel(), storage: storageObj, caps: mkCaps()});
      const txt = await r.p.locator('#settings-storage-summary').textContent();
      check(txt.includes(mustInclude), `Storage ${label}: expected "${mustInclude}" in "${txt}"`);
      if (mustNotInclude) check(!txt.includes(mustNotInclude), `Storage ${label}: wrongly said "${mustNotInclude}"`);
      await r.ctx.close();
    }

    // 5. Hash links open the right folded section.
    for (const [hash, foldId] of [['models-title', 'settings-models-section'], ['storage-title', 'settings-storage-section'], ['capabilities-title', 'settings-capabilities-section'], ['hardware-title', 'settings-hardware-section'], ['reboot-check', 'settings-storage-section']]) {
      const r = await mount({posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps()}, {hash});
      await r.p.waitForFunction(id => document.getElementById(id)?.open === true, foldId);
      await r.ctx.close();
    }

    // 6. Faults found in review.
    const all = (over = {}) => ({posts: [], live: mkLive(), startup: mkStartup(), models: mkModels(), dl: mkDl(), sel: mkSel(), storage: mkStorage(), caps: mkCaps(), ...over});
    {
      // First setup is under way: the page must not ask for setup while it is running.
      let r = await mount(all({live: mkLive({assistant: 'not-configured', chat_available: false}), startup: mkStartup({phase: 'verify-starter', active: true, model_reply_verified: false, gateway_ready: false, message: 'Checking the starter model'})}));
      await r.p.locator('#settings-state-badge').getByText('Starting', {exact: true}).waitFor();
      await r.ctx.close();

      // The assistant has its own model setting, so a switch does not reach chat.
      r = await mount(all({startup: mkStartup({chat_has_own_model: true})}));
      await r.p.locator('#settings-models-section > summary').click();
      check(await r.p.locator('#settings-change-model').textContent() === 'Change the test model', 'A switch that leaves chat alone was called a chat change');
      check((await r.p.locator('#settings-models-action-note').textContent()).includes('stays on Qwen3'), 'The page does not say that chat keeps its model');
      // The open list keeps the same options through a refresh.
      await r.p.locator('#settings-switch-target').selectOption('qwen3:14b');
      const same = await r.p.evaluate(async () => { const s = document.getElementById('settings-switch-target'); const o = s.options[0]; await refreshModels(); return s.options[0] === o && s.value; });
      check(same === 'qwen3:14b', 'A refresh rebuilt the model list under the user');
      await r.ctx.close();

      // Sizes from the server, a failed download of a model that is here now, and old records.
      const three = mkInstalled(['qwen3:8b', 'qwen3:14b', 'gemma4:31b']).map((m, i) => ({...m, size_bytes: (i + 1) * 10e9, catalog_manifest_match: i < 2}));
      const old = {id: 'j9', tag: 'qwen3:14b', state: 'failed', attempts: 1, previous_reply_verified: false, progress: {bytes_done: 1e9, bytes_total: 9.276e9, recent_mib_per_second: null, eta_seconds: null}};
      r = await mount(all({models: mkModels({installed: three, bundled: {state: 'missing', models: [], read_only: null}, jobs: [old], invalid_jobs: 3})}));
      check(await r.p.locator('#settings-models-summary').textContent() === '3 models, 60 GB', 'Models line wrong: ' + await r.p.locator('#settings-models-summary').textContent());
      await r.ctx.close();
      r = await mount(all({models: mkModels({installed: three.slice(0, 1), jobs: [old]})}));
      check((await r.p.locator('#settings-models-summary').textContent()).includes('1 failed download'), 'A failed download that still matters is missing');
      await r.ctx.close();

      // Nothing to switch to, and a large drive that is not nearly full.
      r = await mount(all({models: mkModels({installed: mkInstalled(['qwen3:8b']), bundled: {state: 'missing', models: [], read_only: null}}),
        storage: mkStorage({locations: [{key: 'models', label: 'Models', path: '/var/lib/argos-models', total_bytes: 4000e9, free_bytes: 390e9, backing: {kind: 'disk', encrypted: false, live_persistence: false, boot_medium: false}, reboot: {state: 'retained'}}]})}));
      await r.p.locator('#settings-models-section > summary').click();
      check((await r.p.locator('#settings-models-action-note').textContent()).startsWith('No other model here'), 'Wrong reason when there is nothing to switch to');
      check(!(await r.p.locator('#settings-storage-summary').textContent()).includes('nearly full'), '390 GB free was called nearly full');
      await r.ctx.close();

      // A download listed near the top keeps its open details.
      r = await mount(all({models: mkModels({jobs: [{...old, state: 'downloading'}]})}));
      const tag = r.p.locator('#settings-active-jobs-list details');
      await tag.locator('summary').click(); await r.p.evaluate(() => publishSettingsData());
      check(await tag.evaluate(d => d.open), 'A refresh closed the running download details');
      check(await r.p.evaluate(() => document.activeElement?.tagName === 'SUMMARY'), 'A refresh took focus from the running download');
      await r.ctx.close();
    }
  };
  await settingsRound13();
  check(!errors.length, errors.join('\n'));
  console.log('PASS: four-place menu, honest model names, question handed to chat, 30 puzzles solved at 360 px, saved progress, one-click health light, blind face-off, tune-up kept and undone');
} finally {
  if (browser) await browser.close();
  server.stdin.end();
  server.kill();
}
