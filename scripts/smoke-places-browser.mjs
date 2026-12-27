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
    await page.goto(`http://127.0.0.1:${info[kind]}${name}${phone ? '' : '?token=' + info.token}${hash ? '#' + hash : ''}`);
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
      check(await nav.locator('[aria-current]').count() === 1, name + ' did not mark one place');
    }
  };
  const health = async () => {
    const page = await open('desktop', '/evolution');
    const light = page.locator('#argos-health');
    await light.getByText('All good').waitFor();
    await page.route('**/api/activity', async route => {
      const body = await (await route.fetch()).json();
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
    check(await page.locator('.answer.winner').count() === 1 && await page.locator('#scores tr').count() === 2, 'The vote was not shown');
    await fits(page, 'Face-off result');
    await page.getByRole('button', {name: 'Ask another question'}).click();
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
      '/arena': 'Compare models', '/evolution': 'Argos experiments', '/practice': 'Practice runs',
      '/settings': 'Settings', '/archive': 'Archive search', '/atlas': 'Archive map', '/controls': 'Phone controls'};
    const onlyDesktop = new Set(['/shakedown', '/monitor', '/settings', '/archive']);
    const onlyPhone = new Set(['/watch', '/controls']);
    await Promise.all(Object.entries(names).flatMap(([path, name]) => (onlyDesktop.has(path) ? ['desktop'] : onlyPhone.has(path) ? ['phone'] : ['desktop', 'phone']).map(async kind => {
      const page = await open(kind, path);
      await page.locator('h1:visible').getByText(name, {exact: true}).waitFor();
      check(await page.locator('h1:visible').count() === 1 && (await page.title()).startsWith(name), `${kind} ${path} does not use its menu name`);
      await fits(page, `${kind} ${path}`);
    })));
    const mission = await open('desktop', '/#mission');
    await mission.locator('h1:visible').getByText('Guided missions', {exact: true}).waitFor();
    check(await mission.locator('h1:visible').count() === 1, 'desktop /#mission does not show one Guided missions heading');
    await fits(mission, 'desktop /#mission');
    const results = await open('desktop', '/tests');
    await results.locator('#tests-last').getByText('Last test: Quick check with').waitFor();
    await results.locator('#sh-headline').getByText('Long jobs: 20 of 24 on the latest run. The best run before it was 17.', {exact: true}).waitFor();
    const ljStretches = await results.locator('#sh-stretches').textContent();
    for (const phrase of ['First runs saved', 'Every run after scored higher', 'Too few runs to tell', 'More than one thing changed', 'Answer limit 8,192 → 16,384 tokens', 'New instructions',
      'Closest comparison: setup 1, where only this differs: Answer limit 8,192 → 16,384 tokens. It scored ']) {
      check(ljStretches.includes(phrase), `Score history missing "${phrase}" on Long jobs`);
    }
    const dot = results.locator('#sh-chart .sh-point-btn[tabindex="0"]');
    await dot.focus();
    await dot.press('ArrowLeft');
    await results.locator('#sh-point-detail').getByText('Run 6 of 7').waitFor();
    await results.locator('.sh-pick', {hasText: 'Quick check'}).click();
    await results.locator('#sh-headline').getByText('Quick check: 13 of 20 on the latest run. The best run before it was 20.', {exact: true}).waitFor();
    const quickStretches = await results.locator('#sh-stretches').textContent();
    for (const phrase of ['First runs saved', 'Scores overlap', 'Every run after scored lower', 'Thinking off']) {
      check(quickStretches.includes(phrase), `Score history missing "${phrase}" on Quick check`);
    }
    const phoneResults = await open('phone', '/tests');
    await phoneResults.locator('#sh-headline').getByText('Long jobs: 20 of 24 on the latest run. The best run before it was 17.', {exact: true}).waitFor();
    await fits(phoneResults, 'phone /tests score history');
    const modelsPage = await open('desktop', '/models');
    check(await modelsPage.locator('#to-score-history a').textContent() === 'See score history', 'Models missing See score history link');
    const live = await open('phone', '/watch');
    check(await live.evaluate(() => ['quick', 'openclaw-quick', 'ability/quick/1.0.0'].every(name => argosWorkspace.formatSuiteTitle(name) === 'Quick check')), 'The quick test has two names');
    // A refused change may still have scored higher, so the page must not call it unhelpful.
    const page = await open('desktop', '/evolution');
    let verdict;
    await page.route('**/api/evolution/*', async route => {
      const body = await (await route.fetch()).json();
      body.meta = {...body.meta, title: 'Fixture change', synthetic_rehearsal: false};
      body.decision = {...body.decision, verdict};
      return route.fulfill({json: body});
    });
    for (const [value, words] of [['rejected', 'Fixture change: this change was not kept.'], ['kept', 'Fixture change: Argos kept this change.'],
      ['awaiting_owner', 'Fixture change: waiting for your decision.'], ['inconclusive', 'Fixture change: no clear improvement.']]) {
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
    await page.getByRole('button', {name: '8,192 tokens'}).click();
    await page.getByRole('button', {name: 'Off', exact: true}).click();
    check(await page.locator('.dials [aria-pressed="true"]').count() === 1, 'Tune-up allowed two changes at once');
    await go.click();
    await page.locator('#says').getByText('Worse.', {exact: true}).waitFor();
    check((await page.locator('#why').textContent()).includes('It got 12 of 20 right with your change and 20 without it.'), 'The verdict does not explain itself');
    await page.setViewportSize({width: 360, height: 740});
    await fits(page, 'Tune-up verdict');
    await page.getByRole('button', {name: 'Keep this change'}).click();
    await page.locator('#kept').getByText('thinking on → off').waitFor();
    await page.locator('#kept').getByRole('button', {name: 'Undo it'}).click();
    await page.locator('#setup').waitFor();
    await page.locator('#kept').waitFor({state: 'hidden'});
    await page.locator('#model').selectOption('qwen3.8:27b');
    await page.getByRole('button', {name: 'On (now)'}).waitFor();
    await fits(page, 'Tune-up');
  };
  const settings = async () => {
    const page = await open('desktop', '/settings');
    await page.locator('#assistant-status').waitFor({state: 'visible'});
    check(!await page.locator('.mission-heading').isVisible(), 'Settings still shows the long page');
  };
  await Promise.all([phonePlay(), desktopPlay(), homes(), health(), settings(), faceoff(), tuneup(), advanced()]);
  check(!errors.length, errors.join('\n'));
  console.log('PASS: four-place menu, honest model names, question handed to chat, 30 puzzles solved at 360 px, saved progress, one-click health light, blind face-off, tune-up kept and undone');
} finally {
  if (browser) await browser.close();
  server.stdin.end();
  server.kill();
}
