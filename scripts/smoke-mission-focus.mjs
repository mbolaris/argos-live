// Integrated interaction and visual acceptance for the focused mission layout:
// Mission → Watch → Improve → approved experiment → matched retest → before/after → Keep/Restore.
// Fixture inference only; never evidence of model quality or physical Firefox acceptance.
import {createRequire} from 'node:module';
import {spawn} from 'node:child_process';
import {resolve} from 'node:path';
import {createInterface} from 'node:readline';
import {mkdir} from 'node:fs/promises';
import assert from 'node:assert/strict';
const require = createRequire(resolve(process.env.ARGOS_BROWSER_RUNTIME || 'tests/browser-runtime/package.json'));
const {chromium} = require('playwright-core');
const server = spawn(process.env.ARGOS_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'), ['-u', 'scripts/serve-journey-fixture.py'], {stdio:['pipe','pipe','inherit'],
  env:{...process.env, ARGOS_FIXTURE_STREAM_DELAY:'0.05'}});
let browser;
try {
  const url = await new Promise((done,reject) => {
    const timer=setTimeout(()=>reject(new Error('Fixture timeout')),25000);
    createInterface({input:server.stdout}).once('line',line=>{clearTimeout(timer);done(line.trim());});
    server.once('error',reject);
  });
  browser=await chromium.launch({headless:true});
  const page=await browser.newPage({viewport:{width:1280,height:900}});
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/style.css?*',async route=>{
    const response=await route.fetch();
    await route.fulfill({response,body:await response.text()+'\n.simulation-banner{position:fixed;bottom:0;left:0;right:0;z-index:10000;background:#453329;color:#ffe2b0;text-align:center;font:11px system-ui;padding:5px}'});
  });
  await mkdir('output/playwright/mission-focus',{recursive:true});
  const shot=async name=>{
    await page.evaluate(()=>{
      if(document.querySelector('.simulation-banner'))return;
      const banner=document.createElement('div');banner.className='simulation-banner';
      banner.textContent='SIMULATED PREVIEW · NOT REAL MODEL INFERENCE';document.body.prepend(banner);
    });
    await page.screenshot({path:`output/playwright/mission-focus/${name}.png`});
  };
  const both=async (name,prepare)=>{
    for (const [suffix,width,height] of [['desktop',1280,900],['phone',390,844]]) {
      await page.setViewportSize({width,height});
      if (prepare) await prepare();
      await shot(`${name}-${suffix}`);
    }
    await page.setViewportSize({width:1280,height:900});
  };
  const waitForResultNavigation=()=>page.waitForFunction(()=>
    document.getElementById('session-result').getAttribute('aria-disabled')==='false');
  const scrollTo=id=>page.evaluate(id=>{const el=document.getElementById(id);window.scrollTo(0,el.getBoundingClientRect().top+scrollY-12);},id);
  await page.goto(url + '&view=missions');
  await page.locator('#cc-next-go').waitFor({state:'visible'});
  await page.waitForFunction(()=>document.getElementById('cc-next-title').textContent==='Read this brief');
  for (const id of ['workbench','curriculum-map','full-skill-map','example-missions']) {
    assert.equal(await page.locator('#'+id).evaluate(el=>el.open),false,`${id} starts collapsed`);
  }
  assert.equal(await page.locator('#cc-receipt').isVisible(),false,'No empty result panel');
  assert.equal(await page.locator('#session-watch').getAttribute('aria-disabled'),'true');
  const ids=await page.locator('[id]').evaluateAll(nodes=>nodes.map(n=>n.id));
  assert.equal(new Set(ids).size,ids.length,'Unique control IDs');
  await both('mission');
  await page.setViewportSize({width:390,height:844});
  const start=await page.locator('#cc-next-go').boundingBox();
  assert.ok(start.y+start.height<=844,'Phone Start stays above fold');
  await page.setViewportSize({width:1280,height:900});

  // ---- Watch: passage beside the question, readable answer, plain progress, Stop.
  // A live answer and its highlight are on screen only briefly. A slow runner can miss both between
  // polls and then wait for a finished run, so record every change instead.
  await page.evaluate(()=>{
    const [raw,stream,passage,details]=['arena-current-raw','arena-current-stream','arena-current-passage','arena-source-details'].map(id=>document.getElementById(id));
    const seen=window.seenWhileWatching={answer:null,highlight:null};let preview='';
    new MutationObserver(records=>{
      for(const {target,addedNodes} of records){
        const nodes=[...addedNodes],text=nodes.map(n=>n.textContent).join('');
        if(target===stream)preview=text;
        const beside=passage.dataset.text||'';
        if(target===raw&&!seen.answer&&text.includes('"answer"')&&preview.length>2&&!preview.startsWith('{')&&beside.length>100&&details.open)seen.answer={passage:beside};
        const mark=target===passage&&nodes.find(n=>n.nodeName==='MARK');
        if(mark&&!seen.highlight&&text.includes(mark.textContent))seen.highlight={passage:text,quote:mark.textContent};
      }
    }).observe(document.getElementById('arena'),{childList:true,subtree:true});
  });
  await page.locator('#cc-next-go').click();
  await page.waitForFunction(()=>document.getElementById('command-center').dataset.watching==='true');
  assert.equal(await page.locator('#cc-next').isVisible(),false,'No competing mission while watching');
  assert.equal(await page.locator('#lab-cancel').isVisible(),true,'Stop remains in Watch');
  assert.equal(await page.locator('#arena-run-details').evaluate(el=>el.open),false,'Model/recipe details are on request');
  const answered=await page.waitForFunction(()=>window.seenWhileWatching.answer,null,{timeout:30000});
  const {passage}=await answered.jsonValue();
  assert.ok(!passage.includes('QUESTION:') && !passage.includes('Respond with'),'Passage excludes question and schema');
  assert.match(await page.locator('#arena-progress-label').textContent(),/^\d+ of \d+ responses done$/);
  // Highlight an exact returned quote once one arrives.
  const highlighted=await page.waitForFunction(()=>window.seenWhileWatching.highlight,null,{timeout:30000});
  const evidence=await highlighted.jsonValue();
  assert.ok(evidence.passage.includes(evidence.quote),
    'Highlighted text is an exact passage quotation');
  await both('watch',async()=>{
    // Phone keeps the passage one tap away; wide screens keep it open beside the question.
    const phone=(await page.viewportSize()).width<900;
    await page.locator('#arena-source-details').evaluate((el,phone)=>{el.open=!phone;},phone);
    await scrollTo('arena');
  });
  const passageBox=await page.locator('#arena-source-details').boundingBox();
  const questionBox=await page.locator('#arena-current-question').boundingBox();
  assert.ok(passageBox.x+passageBox.width<=questionBox.x+1,'Desktop passage sits beside the question');

  // ---- Improve: plain result, accurate counts, one evidence-based experiment, real debrief.
  await page.waitForFunction(()=>document.getElementById('arena-phase-badge').textContent==='COMPLETED',null,{timeout:60000});
  await page.waitForFunction(()=>document.getElementById('session-result').getAttribute('aria-disabled')==='false');
  await page.waitForFunction(()=>!document.getElementById('improve-next').hidden && !document.getElementById('cc-debrief').hidden,null,{timeout:20000});
  assert.equal(await page.locator('#cc-receipt-title').textContent(),'31 of 32 correct');
  assert.match(await page.locator('#cc-count-note').textContent(),/32 scored responses, including summaries checked for format and key facts/);
  assert.match(await page.locator('#arena-summary-detail').textContent(),/31 of 32 scored questions correct/);
  assert.equal(await page.locator('#improve-next').getAttribute('data-kind'),'format');
  assert.match(await page.locator('#improve-why').textContent(),/1 of 32 scored answer was in the wrong answer format/);
  assert.equal(await page.locator('#receipt-change').isHidden(),true,'Proposed experiment is not repeated');
  assert.match(await page.locator('#cc-debrief-note').textContent(),/^Written by fixture:latest after scoring\./);
  await page.locator('#session-result').click();
  await page.waitForFunction(()=>!document.getElementById('command-center').classList.contains('assistant-trial-offer-focus'));
  await both('result',()=>scrollTo('cc-receipt'));
  assert.match(await page.locator('#cc-debrief-facts').textContent(),/^Measured for this run: 31 of 32 correct/);

  // ---- Replay: every answer of the finished run, starting with the miss.
  await page.waitForFunction(()=>!document.getElementById('replay').hidden && document.querySelectorAll('#replay-grid .replay-chip').length===32);
  assert.equal(await page.locator('#replay-grid .replay-row').count(),8,'One row per passage');
  assert.equal(await page.locator('#replay-grid .replay-chip.selected').textContent(),'▲ Fact','Opens on the first miss');
  assert.match(await page.locator('#replay-verdict').textContent(),/^Not scorable/);
  assert.equal(await page.locator('#replay-breakdown').textContent(),'Why they missed (diagnostic, not a score): Not in the required answer format ×1');
  assert.equal(await page.locator('#replay-diagnosis').textContent(),'Diagnostic label (new, not a score): Not in the required answer format');
  assert.match(await page.locator('#replay-summary').textContent(),/^31 of 32 correct · 1 miss · 8 summaries scored with a format-and-facts proxy/);
  assert.ok((await page.locator('#replay-passage').textContent()).length>100,'Passage shown with the answer');
  await page.locator('#replay-next').click();
  assert.match(await page.locator('#replay-kind').textContent(),/^Answer with a supporting quote · 2 of 32$/);
  assert.equal(await page.locator('#replay-passage mark').count(),1,'Exact quote highlighted after the run');
  assert.equal(await page.locator('#replay-checks').isHidden(),true,'Checks are shown for misses only');
  await page.locator('#replay-grid .replay-chip.selected').focus();
  await page.keyboard.press('ArrowRight'); await page.keyboard.press('ArrowRight');
  assert.match(await page.locator('#replay-verdict').textContent(),/^Passed the saved two-sentence and key-fact proxy/);
  await page.locator('#replay-next-miss').click();
  assert.match(await page.locator('#replay-kind').textContent(),/· 1 of 32$/);
  await both('replay',()=>scrollTo('replay'));
  await page.reload();
  // Result navigation is disabled until async workspace hydration completes.
  // Owner-task-first flow no longer requires an assistant-trial offer to appear.
  await waitForResultNavigation();
  await page.locator('#session-result').click();
  await page.waitForFunction(()=>!document.getElementById('command-center').classList.contains('assistant-trial-offer-focus'));
  await page.waitForFunction(()=>!document.getElementById('replay').hidden && document.querySelectorAll('#replay-grid .replay-chip').length===32);
  assert.match(await page.locator('#replay-verdict').textContent(),/^Not scorable/,'Replay persists after reload');

  // ---- Approval before anything runs.
  let starts=0;page.on('request',r=>{if(r.url().endsWith('/api/lab/start-documents'))starts++;});
  await page.locator('#improve-go').click();
  await page.locator('#recipe-modal').waitFor({state:'visible'});
  assert.equal(starts,0,'Reviewing does not start the experiment');
  assert.equal(await page.locator('#recipe-modal .recipe-lead').textContent(),'Add one instruction, repeat the same test, compare results.');
  assert.equal(await page.locator('#recipe-modal .recipe-protection-notice').evaluate(el=>el.open),false,'Protection detail is collapsed');
  await both('approve');
  await page.locator('#recipe-close').click();
  assert.equal(starts,0,'Not now does not start the experiment');
  await page.locator('#improve-go').click();
  await page.locator('#recipe-run').click();
  await page.waitForFunction(()=>document.getElementById('command-center').dataset.watching==='true',null,{timeout:15000});
  assert.equal(starts,1,'Approval starts exactly one retest');

  // ---- Matched retest → before/after in Improve → Keep → Restore.
  await page.waitForFunction(()=>document.querySelector('#improve-comparison #experiment-recommendation'),null,{timeout:90000});
  await page.waitForFunction(()=>document.getElementById('command-center').dataset.watching==='false');
  assert.equal(await page.locator('#experiment-comparison .experiment-card').count(),0,'Comparison is not duplicated in records');
  const comparison=await page.locator('#improve-comparison').textContent();
  assert.match(comparison,/Correct answers\s*31 of 32 → 32 of 32/);
  assert.match(comparison,/Wrong answer format\s*1 → 0/);
  assert.equal(await page.locator('#exp-action-primary').textContent(),'Keep for lab tests');
  assert.equal(await page.locator('#exp-action-secondary').textContent(),'Restore standard instructions');
  assert.match(comparison,/Lab tests only\. Your everyday assistant doesn’t use this instruction/);
  assert.equal(await page.locator('#improve-next').isHidden(),true,'No new proposal over an undecided experiment');
  await page.locator('#session-result').click();
  await both('compare',()=>scrollTo('improve-comparison'));
  // The replay now shows the retest, marking the answer the experiment changed.
  await page.waitForFunction(()=>document.querySelectorAll('#replay-grid .replay-chip.changed').length===1);
  await page.locator('#replay-grid .replay-chip.changed').click();
  assert.match(await page.locator('#replay-before').textContent(),/^Before the experiment \(Not scorable\)/);
  assert.match(await page.locator('#replay-verdict').textContent(),/^Correct/);
  await both('replay-compare',()=>scrollTo('replay'));
  await page.locator('#exp-action-primary').click();
  await page.waitForFunction(()=>document.getElementById('recommendation-status').textContent.includes('Your everyday assistant is unchanged'));
  assert.equal((await page.evaluate(()=>api('/api/lab/recipes'))).selected?.preset,'concise');
  await both('kept',()=>scrollTo('improve-comparison'));
  await page.locator('#exp-action-secondary').click();
  await page.waitForFunction(()=>document.getElementById('recommendation-status').textContent.includes('Restored standard instructions'));
  assert.equal((await page.evaluate(()=>api('/api/lab/recipes'))).selected,null);
  // A decided experiment is history: after reload it no longer sits over the next decision.
  await page.reload();
  await waitForResultNavigation();
  await page.locator('#session-result').click();
  await page.waitForFunction(()=>!document.getElementById('command-center').classList.contains('assistant-trial-offer-focus'));
  await page.waitForFunction(()=>!document.getElementById('replay').hidden && document.querySelectorAll('#replay-grid .replay-chip').length===32);
  await page.waitForTimeout(4000);
  assert.equal(await page.locator('#improve-comparison .experiment-card').count(),0,'Decided comparison not shown again');

  // Jumping to a nested destination must reveal its closed ancestors.
  await page.locator('.setup-link').click();
  assert.equal(await page.locator('#workbench').evaluate(el=>el.open),true);
  await page.locator('#models-title').waitFor({state:'visible'});
  for (const width of [320,390,1280]) {
    await page.setViewportSize({width,height:844});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false,`No overflow at ${width}`);
  }
  // A new run's speed check never shows the previous run's passage (seen in shipped Firefox).
  assert.ok(await page.locator('#arena-current-passage').evaluate(el=>el.dataset.text.length>0),'Passage from the finished run is present');
  assert.equal(await page.evaluate(()=>{renderArenaState({total:0},true,'speed','fixture:latest',0);
    return document.getElementById('arena-source-details').hidden && !document.getElementById('arena-current-passage').dataset.text;}),true,
    'Speed check hides the previous passage');
  // Without the passage column the challenge uses the full card width (found on Toronado's Firefox).
  assert.ok(await page.evaluate(()=>{const card=document.getElementById('arena-live-card').getBoundingClientRect();
    const challenge=document.querySelector('#arena-live-card .arena-challenge').getBoundingClientRect();
    return challenge.width>card.width*0.8;}),'Speed check challenge spans the card');
  const finalIds=await page.locator('[id]').evaluateAll(nodes=>nodes.map(n=>n.id));
  assert.equal(new Set(finalIds).size,finalIds.length,'Unique control IDs after the experiment');
  assert.deepEqual(errors,[]);
  console.log('PASS: mission, watch with passage, plain result, replay of every answer (persists, marks changes), approved experiment, matched retest, before/after, keep and restore, decided comparison retired; fixture only.');
} finally {if(browser)await browser.close();server.stdin.end();server.kill();}
