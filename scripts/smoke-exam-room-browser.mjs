// Real browser against a disposable server seeded by the real Proctor engine.
// The script answers questions deterministically; it does not run a model.
import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';

const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'work/compatibility-runtime/package.json'));
const { chromium } = require('playwright-core');
await mkdir('work', {recursive: true});
const python = (process.env.ARGOS_PYTHON || 'python3').split(' ');
const server = spawn(python[0], [...python.slice(1), '-u', 'scripts/serve-exam-room-fixture.py', '--port', '0'],
  {stdio: ['ignore', 'pipe', 'inherit']});
let browser;
const checks = [];
function check(name, passed, detail = '') {
  checks.push({name, passed: Boolean(passed)});
  if (!passed) throw new Error(`${name}${detail ? `: ${detail}` : ''}`);
}
try {
  const lines = createInterface({input: server.stdout});
  const url = await new Promise((resolveURL, reject) => {
    const deadline = setTimeout(() => reject(new Error('Exam room fixture startup timed out')), 20000);
    lines.once('line', line => {
      clearTimeout(deadline);
      const found = line.match(/http:\/\/127\.0\.0\.1:\d+\/?\?token=[A-Za-z0-9_-]+/);
      if (found) resolveURL(found[0]); else reject(new Error('Fixture dashboard did not provide a session link'));
    });
    server.once('error', reject);
    server.once('exit', code => reject(new Error(`Exam room fixture exited (${code})`)));
  });
  browser = await chromium.launch({headless: true,
    ...(process.env.ARGOS_BROWSER_CHANNEL ? {channel: process.env.ARGOS_BROWSER_CHANNEL} : {})});
  const page = await browser.newPage({viewport: {width: 1200, height: 1100}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const pageUrl = new URL(url);
  pageUrl.pathname = '/shakedown';
  await page.goto(pageUrl.toString());
  await page.locator('#exam-room-status').waitFor({state: 'visible'});
  await page.waitForFunction(() => document.querySelector('#exam-room-active')?.hidden === false,
    null, {timeout: 10000});
  check('live section is visible', (await page.locator('#exam-live-title').textContent()).includes('Reading Writing'));
  check('timer is visible', /^\d+:\d{2}$/.test((await page.locator('#exam-room-clock').textContent()).trim()));
  check('palette marks answered, current and unanswered questions',
    (await page.locator('#exam-room-palette [data-state="answered"]').count()) === 1 &&
    (await page.locator('#exam-room-palette [data-state="current"]').count()) === 1 &&
    (await page.locator('#exam-room-palette [data-state="unanswered"]').count()) === 3);
  const section = (await page.locator('#exam-live-title').textContent()).trim();
  const current = (await page.locator('#exam-room-current').textContent()).trim();
  check('current prompt is shown', current.length > 20);
  check('accepted answer is shown with its question', await page.locator('#exam-room-latest').isVisible() &&
    (await page.locator('#exam-room-latest-answer').textContent()).includes('Answer:'));
  check('timeout is shown as a section break', await page.locator('#exam-room-break').isVisible() &&
    (await page.locator('#exam-room-break').textContent()).includes('SECTION TIME ENDED') &&
    (await page.locator('#exam-room-status').textContent()).includes('Another run is between sections'));
  check('practice and sealed results are separate',
    (await page.locator('#exam-room-practice .exam-result-card').count()) === 1 &&
    (await page.locator('#exam-room-sealed .exam-result-card').count()) === 1);
  check('section counts appear in both result groups',
    (await page.locator('#exam-room-practice .exam-section-scores li').count()) >= 2 &&
    (await page.locator('#exam-room-sealed .exam-section-scores li').count()) >= 2);
  check('reviewed miss map is visible', (await page.locator('#exam-room-misses li').count()) > 0);
  await page.locator('.exam-room').screenshot({path: 'work/exam-room-browser.png'});

  const token = pageUrl.searchParams.get('token');
  const projection = await page.evaluate(async sessionToken => {
    const response = await fetch('/api/shakedown/exam-room', {
      headers: {'X-Argos-Token': sessionToken}, cache: 'no-store'
    });
    return {status: response.status, body: await response.json()};
  }, token);
  for (const partition of ['practice', 'sealed']) {
    const ledgerMisses = projection.body.misses
      .filter(miss => miss.partition === partition)
      .reduce((total, miss) => total + miss.count, 0);
    const debrief = (await page.locator(`#exam-room-${partition} .exam-debrief`).first().textContent()).trim();
    check(`${partition} debrief tally matches its reviewed miss ledger`,
      ledgerMisses > 0 && debrief.includes(`${ledgerMisses} recorded misses`));
  }
  const keys = value => value && typeof value === 'object'
    ? Object.entries(value).flatMap(([key, nested]) => [key, ...keys(nested)]) : [];
  const privateNames = new Set(['session_id', 'examinee_token', 'token_hash', 'subject_json', 'answer_key', 'correct_answer']);
  check('API is authenticated', projection.status === 200);
  check('API omits private identities and keys', !keys(projection.body).some(key => privateNames.has(key)));
  const unauthorized = await page.evaluate(async () => (await fetch('/api/shakedown/exam-room')).status);
  check('missing token is rejected', unauthorized === 403);

  await page.locator('#exam-room-details').evaluate(node => { node.open = false; });
  check('disclaimer stays visible while details are collapsed', await page.locator('#exam-room-disclaimer').isVisible());
  await page.reload();
  await page.waitForFunction(() => document.querySelector('#exam-room-active')?.hidden === false,
    null, {timeout: 10000});
  check('refresh returns to the same section and question',
    (await page.locator('#exam-live-title').textContent()).trim() === section &&
    (await page.locator('#exam-room-current').textContent()).trim() === current);
  await page.setViewportSize({width: 390, height: 844});
  check('exam room fits a narrow viewport without page overflow',
    await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth));
  const pageText = (await page.locator('body').innerText()).toLowerCase();
  check('visible page uses raw results only', !['scaled score', 'percentile', 'pass/fail'].some(term => pageText.includes(term)));
  check('browser has no script errors', errors.length === 0, errors.join('; '));
  console.log(JSON.stringify({checks, result: 'passed'}));
} finally {
  if (browser) await browser.close();
  server.kill();
}
