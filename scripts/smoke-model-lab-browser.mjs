// Browser check of Model Lab, the detailed test records at /?view=lab, against the real dashboard code:
// 1. The document trial starts once, streams answers and shows scored results.
// 2. Stopping keeps the finished answers and says the run is incomplete.
// 3. The page tells the truth about the assistant's recovery, also after a reload and with late replies.
// 4. A finished run is saved and listed, and test-only instructions can be put back to standard.
// 5. The page fits a narrow phone, and the download window recommends one drive.
// The model and the drives are fixtures (scripts/serve-journey-fixture.py). Not Firefox and not physical acceptance.

import { createRequire } from 'node:module';
import { spawn } from 'node:child_process';
import { resolve } from 'node:path';
import { createInterface } from 'node:readline';

const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'tests/browser-runtime/package.json'));
const { chromium } = require('playwright-core');

const defaultPython = process.platform === 'win32' ? 'py' : 'python3';
const pythonCmd = process.env.ARGOS_PYTHON || defaultPython;
const server = spawn(pythonCmd, ['-u', 'scripts/serve-journey-fixture.py'], {stdio: ['pipe', 'pipe', 'inherit']});
let browser;
const fail = (message) => { throw new Error(message); };

try {
  const url = await new Promise((done, reject) => {
    const timer = setTimeout(() => reject(new Error('Fixture server timed out')), 25000);
    createInterface({input: server.stdout}).once('line', line => { clearTimeout(timer); done(line.trim()); });
    server.once('error', reject);
  });

  browser = await chromium.launch({headless: true});

  // Mobile viewport: 390 x 844 (phone screen)
  const page = await browser.newPage({viewport: {width: 390, height: 844}});
  const errors = [];
  page.on('pageerror', e => errors.push('pageerror: ' + e.message));
  // 503: the assistant is not set up here. 409: the second start below is refused on purpose.
  page.on('console', m => { if (m.type() === 'error' && !/\b(503|409)\b/.test(m.text())) errors.push('console: ' + m.text()); });

  await page.goto(url + '&view=lab');
  if (await page.locator('#command-center').count()) fail('The old Guided missions page is still in the file');

  // The page also polls startup every 3 s and skips a refresh while one is in flight, so wait for that one first.
  const refreshStartupNow = () => page.evaluate(async () => {
    while (startupRefreshing) await new Promise(r => setTimeout(r, 20));
    await refreshStartup();
  });

  // One trial at a time.
  const startBtn = page.locator('#lab-start-documents');
  await startBtn.waitFor({state: 'visible'});
  await page.waitForFunction(() => !document.getElementById('lab-start-documents').disabled, null, {timeout: 30000});
  if (await page.locator('#arena').isVisible()) fail('The live view shows before any test has run');
  const docStarted = page.waitForResponse(r => r.url().endsWith('/api/lab/start-documents') && r.request().method() === 'POST');
  await startBtn.click();
  const startResp = await docStarted;
  if (!startResp.ok()) fail('Document start request failed');

  await page.waitForFunction(() => document.getElementById('lab-start-documents').disabled, null, {timeout: 5000});

  // Verify second concurrent start attempt fails (exactly one documents workload)
  const concurrentAttempt = await page.evaluate(async () => {
    try {
      const res = await fetch('/api/lab/start-documents', {method: 'POST', headers: {'X-Argos-Token': token || ''}});
      return {ok: res.ok, status: res.status};
    } catch (e) {
      return {ok: false, error: e.message};
    }
  });
  if (concurrentAttempt.ok) fail('Concurrent workload was unexpectedly permitted');
  console.log('[PASS] Single documents workload enforced; Start button disabled while busy');

  // Stream and arena item scoring
  await page.waitForFunction(() => {
    const list = document.querySelectorAll('#arena-receipts-list .arena-receipt-row');
    return list.length >= 1;
  }, null, {timeout: 60000});
  console.log('[PASS] Evaluated at least one challenge in documents trial');

  // Test cancellation with retained partial answers
  const cancelResp = page.waitForResponse(r => r.url().endsWith('/api/lab/cancel') && r.request().method() === 'POST');
  await page.locator('#lab-cancel').click();
  const cancelled = await cancelResp;
  if (!cancelled.ok()) fail('Cancel request failed');

  // Wait for terminal stopped state
  try {
    await page.waitForFunction(() => {
      const badge = document.getElementById('arena-phase-badge');
      return badge && badge.textContent.includes('STOPPED');
    }, null, {timeout: 30000});
  } catch (e) {
    const b = await page.locator('#arena-phase-badge').textContent();
    const h = await page.locator('#arena-summary-headline').textContent();
    const s = await page.locator('#lab-status').textContent();
    console.error(`DEBUG: Badge="${b}", Headline="${h}", Lab status="${s}"`);
    throw e;
  }

  const headline = (await page.locator('#arena-summary-headline').textContent()).trim();
  if (headline !== 'Stopped · incomplete') fail(`Expected 'Stopped · incomplete', got '${headline}'`);

  const detail = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (detail.includes('Assistant resumption ready')) {
    fail(`Unconditional 'Assistant resumption ready' found in summary detail: "${detail}"`);
  }
  if (!detail.includes('(incomplete)')) fail(`Summary detail missing '(incomplete)': "${detail}"`);
  if (!detail.includes('challenges evaluated')) fail(`Summary detail missing challenge count: "${detail}"`);
  console.log(`[PASS] Truthful cancellation summary detail: "${detail}"`);

  // Current stream ends with [Stopped · incomplete]
  const streamText = (await page.locator('#arena-current-stream').textContent()).trim();
  if (!streamText.includes('[Stopped · incomplete]')) {
    fail(`Stream text does not indicate stoppage: "${streamText}"`);
  }

  // Partial receipts table retained
  const receiptCount = await page.locator('#arena-receipts-list .arena-receipt-row').count();
  if (receiptCount < 1) fail('Partial receipts were lost on cancellation');
  console.log(`[PASS] Partial results preserved on cancellation (${receiptCount} receipts retained)`);

  // Test rendered assistant recovery transitions: ready -> new trial -> recovering -> ready/failed, including reload
  // Initial cancellation state shows in-progress recovery
  if (!detail.endsWith('Assistant recovery in progress.')) {
    fail(`Cancellation detail did not end with 'Assistant recovery in progress.': "${detail}"`);
  }
  console.log(`[PASS] Initial cancellation banner rendered in-progress recovery: "${detail}"`);

  // Transition recovering -> ready via real refreshStartup()
  await page.route('**/api/startup', route => {
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        schema: 'argos-startup/1',
        managed: true,
        phase: 'ready',
        message: 'Ready for conversation',
        active: false,
        model_reply_verified: true,
      }),
    });
  });
  await refreshStartupNow();
  const readyDetail = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (!readyDetail.endsWith('Assistant ready.')) {
    fail(`Rendered detail did not update to 'Assistant ready.': "${readyDetail}"`);
  }
  console.log(`[PASS] Rendered recovering -> ready transition: "${readyDetail}"`);

  // Start a NEW trial (ready -> new trial)
  await page.unroute('**/api/startup');
  const newTrialStarted = page.waitForResponse(r => r.url().endsWith('/api/lab/start-documents') && r.request().method() === 'POST');
  await page.evaluate(() => focusSection('lab-controls'));
  await page.locator('#lab-start-documents').click();
  await newTrialStarted;

  // Wait for new trial to evaluate at least one item
  await page.waitForFunction(() => {
    const rows = document.querySelectorAll('#arena-receipts-list .arena-receipt-row');
    return rows.length >= 1;
  }, null, {timeout: 30000});

  // Cancel the new trial with a delayed startup response (new trial -> recovering)
  // An older / delayed /api/startup response must NOT override newer recovery evidence from the current Lab run.
  const cancelResp2 = page.waitForResponse(r => r.url().endsWith('/api/lab/cancel') && r.request().method() === 'POST');
  // Send the startup request and cancel in one step, so no 3 s poll can come between them and the held reply really
  // is older. The page rightly accepts the reply to a request sent after the cancellation, so later ones tell the truth.
  await page.evaluate(async () => {
    const cancel = document.getElementById('lab-cancel');
    while (startupRefreshing || cancel.disabled) await new Promise(r => setTimeout(r, 20));
    const realFetch = window.fetch;
    const gate = new Promise(r => { window.deliverOldStartup = r; });
    let requests = 0;
    window.fetch = async (input, init) => {
      if (new URL(input?.url ?? input, location.href).pathname !== '/api/startup') return realFetch(input, init);
      const old = ++requests === 1;
      if (old) await gate;
      return Response.json({
        schema: 'argos-startup/1',
        managed: true,
        phase: old ? 'ready' : 'gateway', // Older startup response claiming ready
        message: old ? 'Ready for conversation' : 'Starting the assistant',
        active: !old,
        model_reply_verified: old,
      });
    };
    window.restoreFetch = () => { window.fetch = realFetch; };
    refreshStartup();
    cancel.click();
  });
  await cancelResp2;

  await page.waitForFunction(() => {
    const badge = document.getElementById('arena-phase-badge');
    return badge && badge.textContent.includes('STOPPED');
  }, null, {timeout: 30000});

  // Check the cancellation banner BEFORE that startup response arrives!
  const earlyDetail = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (earlyDetail.includes('Assistant ready.')) {
    fail(`Older startup response leaked into cancellation banner before startup response arrived: "${earlyDetail}"`);
  }
  if (!earlyDetail.endsWith('Assistant recovery in progress.')) {
    fail(`Before delayed startup response arrived, cancellation banner did not show in-progress recovery: "${earlyDetail}"`);
  }
  console.log(`[PASS] Cancellation banner correctly shows in-progress recovery before delayed startup response arrives: "${earlyDetail}"`);

  // Deliver the delayed older startup response
  // Record every change to the banner: the next poll corrects a wrong one within milliseconds, so one look can miss it.
  await page.evaluate(async () => {
    const detail = document.getElementById('arena-summary-detail');
    window.bannerTexts = [];
    const observer = new MutationObserver(() => window.bannerTexts.push(detail.textContent.trim()));
    observer.observe(detail, {childList: true, characterData: true, subtree: true});
    window.deliverOldStartup();
    while (startupRefreshing) await new Promise(r => setTimeout(r, 5));
    await new Promise(r => setTimeout(r, 100));
    observer.disconnect();
  });

  // Assert that the older /api/startup response did NOT override newer recovery evidence from the current Lab run
  const afterOlderDetail = (await page.locator('#arena-summary-detail').textContent()).trim();
  const wrongBanner = (await page.evaluate(() => window.bannerTexts)).find(text => text.includes('Assistant ready.'));
  if (wrongBanner) {
    fail(`Older /api/startup response overrode newer recovery evidence from current Lab run: "${wrongBanner}"`);
  }
  if (!afterOlderDetail.endsWith('Assistant recovery in progress.')) {
    fail(`Older /api/startup response overrode newer recovery evidence from current Lab run: "${afterOlderDetail}"`);
  }
  console.log('[PASS] Older /api/startup response did not override newer recovery evidence from current Lab run');

  // Transition recovering -> failed on the new trial
  await page.evaluate(() => { window.restoreFetch(); });
  await page.route('**/api/startup', route => {
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        schema: 'argos-startup/1',
        managed: true,
        phase: 'failed',
        message: 'Startup failed',
        active: false,
      }),
    });
  });
  await refreshStartupNow();
  const newFailedDetail = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (!newFailedDetail.endsWith('Assistant recovery failed.')) {
    fail(`Rendered detail did not update to 'Assistant recovery failed.': "${newFailedDetail}"`);
  }
  console.log(`[PASS] New trial recovery transitioned to failed: "${newFailedDetail}"`);

  // Test reload retains current run recovery and updates on reload
  await page.reload();
  await page.waitForFunction(() => {
    const detailEl = document.getElementById('arena-summary-detail');
    return detailEl && detailEl.textContent.includes('challenges evaluated');
  }, null, {timeout: 30000});

  await refreshStartupNow();
  const reloadedFailed = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (!reloadedFailed.endsWith('Assistant recovery failed.')) {
    fail(`After reload, expected 'Assistant recovery failed.', got: "${reloadedFailed}"`);
  }
  console.log(`[PASS] Recovery status preserved across page reload: "${reloadedFailed}"`);

  // Transition to ready after reload
  await page.route('**/api/startup', route => {
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({
        schema: 'argos-startup/1',
        managed: true,
        phase: 'ready',
        message: 'Ready for conversation',
        active: false,
        model_reply_verified: true,
      }),
    });
  });
  await refreshStartupNow();
  const reloadedReady = (await page.locator('#arena-summary-detail').textContent()).trim();
  if (!reloadedReady.endsWith('Assistant ready.')) {
    fail(`After reload, transition to ready failed: "${reloadedReady}"`);
  }
  console.log(`[PASS] Transition to ready succeeded after page reload: "${reloadedReady}"`);
  await page.unroute('**/api/startup');

  // A finished run is saved and listed.
  await page.waitForFunction(() => !document.getElementById('lab-start-documents').disabled, null, {timeout: 30000});
  await startBtn.click();
  await page.waitForFunction(() => document.getElementById('arena-summary-headline').textContent === 'Finished and saved' &&
    !document.getElementById('arena-summary-banner').hidden, null, {timeout: 120000});
  await page.locator('#arena-next-action').getByText('See the saved result').click();
  await page.waitForFunction(() => [...document.querySelectorAll('#benchmark-runs .card')].some(card => /\d+\/\d+ correct/.test(card.textContent)), null, {timeout: 30000});
  const list = await page.evaluate(() => [...document.querySelectorAll('.run-group')].map(group => ({
    test: group.dataset.test, runs: group.querySelectorAll('.run-row').length, line: group.querySelector('summary').textContent})));
  if (!list.length || new Set(list.map(group => group.test)).size !== list.length || list.some(group => !group.runs || !/^.+(1 run|\d+ runs) · latest /.test(group.line))) {
    fail('Saved tests are not one line per test: ' + JSON.stringify(list));
  }
  for (const id of ['settings-models-section', 'settings-storage-section', 'settings-assistant-card']) {
    if (await page.locator('#' + id).isVisible()) fail(`Model Lab repeats #${id} from Settings`);
  }
  console.log('[PASS] Finished run saved and listed, one line per test');

  // Test-only instructions can be put back to standard.
  await page.evaluate(() => post('/api/lab/recipe/select', {preset: 'concise'}).then(refreshLab));
  await page.waitForFunction(() => {
    const text = document.getElementById('lab-active-recipe')?.textContent || '';
    return text.includes('concise') || text.includes('Strict format');
  }, null, {timeout: 10000});
  const activeRecipeText = (await page.locator('#lab-active-recipe').textContent()).trim();
  if (!activeRecipeText.includes('concise') && !activeRecipeText.includes('Strict format')) {
    fail(`Active Lab recipe was not updated after selection: "${activeRecipeText}"`);
  }
  const restoreBtnHidden = await page.locator('#lab-recipe-restore').evaluate(el => el.hidden);
  if (restoreBtnHidden) fail('Restore button should be visible when non-standard recipe is active');
  console.log(`[PASS] Concise recipe selected as active Lab recipe: "${activeRecipeText}"`);

  await page.evaluate(() => focusSection('lab-controls'));
  await page.locator('#lab-recipe-restore').click();
  await page.waitForFunction(() =>
    document.getElementById('lab-active-recipe')?.textContent.includes('Standard calibration'),
  null, {timeout: 10000});
  const restoredRecipeText = (await page.locator('#lab-active-recipe').textContent()).trim();
  if (!restoredRecipeText.includes('Standard calibration')) {
    fail(`Active Lab recipe was not restored to standard: "${restoredRecipeText}"`);
  }
  const restoreBtnHiddenAfter = await page.locator('#lab-recipe-restore').evaluate(el => el.hidden);
  if (!restoreBtnHiddenAfter) fail('Restore button should be hidden after restoring standard recipe');

  // Mobile responsiveness check at 320px
  await page.setViewportSize({width: 320, height: 844});
  const overflow320 = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  if (overflow320) fail('Layout overflows at 320px viewport width');
  console.log('[PASS] Mobile responsiveness verified at 320px without layout overflow');

  // Arena hierarchy & Watch HUD compact layout: question/stream first, source collapsed, no vertical gap blowout
  const questionEl = page.locator('#arena-current-question');
  if (await questionEl.count() !== 1) fail('Expected #arena-current-question in DOM');
  const arenaHierarchyValid = await page.evaluate(() => {
    const q = document.getElementById('arena-current-question');
    const s = document.getElementById('arena-current-stream');
    const src = document.getElementById('arena-source-details');
    const passage = document.getElementById('arena-current-passage');
    const prompt = document.getElementById('arena-current-prompt');
    const details = document.getElementById('arena-run-details');
    const progress = document.querySelector('.watch-progress');
    const deck = document.getElementById('arena');
    if (!q || !s || !src || !passage || !prompt || !details || !progress || !deck) return false;
    const qBeforeS = (q.compareDocumentPosition(s) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
    // The passage leads the challenge; the full prompt stays inspectable inside it.
    const srcBeforeQ = (src.compareDocumentPosition(q) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0;
    const srcContains = src.contains(passage) && src.contains(prompt);
    // Model, recipe and elapsed time are on request; progress stays compact.
    const detailsCollapsed = details.open === false && details.contains(document.getElementById('arena-model'));
    const compact = progress.getBoundingClientRect().height <= 160 && parseFloat(window.getComputedStyle(deck).paddingTop) <= 16;
    const checks = {qBeforeS, srcBeforeQ, srcContains, detailsCollapsed, compact};
    return Object.values(checks).every(Boolean) || JSON.stringify(checks);
  });
  if (arenaHierarchyValid !== true) fail('Watch hierarchy or layout invalid: ' + arenaHierarchyValid);
  const sourceSummaryText = await page.locator('#arena-source-details > summary').textContent();
  if (!sourceSummaryText.includes('The passage')) fail(`Expected 'The passage' summary, got: "${sourceSummaryText}"`);
  console.log('[PASS] Watch hierarchy verified: passage, question, answer; run details collapsed; progress block <= 160px at 320px');

  // Storage hierarchy, compact strip & computed layout: compact strip (<150px), compact card (<300px), compact padding, collapsed path/policies, no read-only claims
  await page.evaluate(async () => {
    window.resetStorageForReview();
    const tag = 'qwen2.5:1.5b-instruct-q4_K_M';
    await window.reviewDownload({ tag }, tag);
  });
  await page.waitForFunction(() => document.getElementById('download-review')?.open);

  const storageHierarchyValid = await page.evaluate(() => {
    const modal = document.getElementById('download-review');
    const recCard = modal.querySelector('.destination-card.recommended');
    if (!recCard) return { valid: false, reason: 'No recommended destination card found' };
    if (!recCard.textContent.includes('Encrypted boot card') ||
        !recCard.textContent.includes('Encrypted · retained on reboot')) {
      return { valid: false, reason: 'Encrypted boot-card persistence is not identified in the model-download choice' };
    }

    // Compact strip with drive name, space, and button together
    const strip = recCard.querySelector('.dest-compact-strip');
    if (!strip) return { valid: false, reason: 'Missing .dest-compact-strip in recommended card' };

    const nameTitle = strip.querySelector('.dest-name-title');
    const spaceRow = strip.querySelector('.dest-space-row');
    const btn = strip.querySelector('.dest-select-btn');
    if (!nameTitle || !spaceRow || !btn) return { valid: false, reason: 'Compact strip missing name, space, or button' };

    // Drive name should be concise (not a raw path)
    if (nameTitle.textContent.includes('/') || nameTitle.textContent.includes('\\')) {
      return { valid: false, reason: `Drive name contains raw path characters: ${nameTitle.textContent}` };
    }

    // Recommended destination must be selectable
    if (btn.disabled) return { valid: false, reason: 'Recommended destination button is disabled' };

    // Path must be collapsed
    const pathDetails = recCard.querySelector('.dest-details-collapse');
    if (!pathDetails || pathDetails.open) return { valid: false, reason: 'Drive path details not collapsed' };

    // Policy guardrails must be collapsed
    const policyDetails = modal.querySelector('.storage-policy-collapse');
    if (!policyDetails || policyDetails.open) return { valid: false, reason: 'Policy guardrails not collapsed' };

    // No unsupported read-only claims
    if (modal.textContent.includes('mounted read-only')) {
      return { valid: false, reason: 'Unsupported read-only claim found in modal text' };
    }

    // Computed layout checks: strip < 150px, card < 300px, modal header/body padding <= 16px
    const stripHeight = strip.getBoundingClientRect().height;
    const cardHeight = recCard.getBoundingClientRect().height;
    const headerPadTop = parseFloat(window.getComputedStyle(modal.querySelector('.modal-sticky-header')).paddingTop);
    const bodyPadTop = parseFloat(window.getComputedStyle(modal.querySelector('.modal-scroll-body')).paddingTop);
    if (stripHeight > 150) return { valid: false, reason: `Strip height excessive: ${stripHeight}px > 150px` };
    if (cardHeight > 300) return { valid: false, reason: `Card height excessive: ${cardHeight}px > 300px` };
    if (headerPadTop > 16 || bodyPadTop > 16) return { valid: false, reason: `Modal padding excessive: header=${headerPadTop}px, body=${bodyPadTop}px` };

    return { valid: true };
  });

  if (!storageHierarchyValid.valid) {
    fail(`Storage hierarchy regression failed: ${storageHierarchyValid.reason}`);
  }
  console.log('[PASS] Storage hierarchy & computed layout verified: compact strip <= 150px, card <= 300px, collapsed path/policies, no read-only claims');

  if (errors.length) fail('Browser errors: ' + errors.join('; '));
  console.log('Model Lab checks passed.');
} finally {
  if (browser) await browser.close();
  server.kill();
}
