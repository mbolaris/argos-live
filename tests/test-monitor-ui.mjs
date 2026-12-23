import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/monitor.js', import.meta.url), 'utf8');
const helpers = [
  source.slice(source.indexOf('const safe ='), source.indexOf('const byId =')),
  source.slice(source.indexOf('const clockScopes ='), source.indexOf('async function api(')),
].join('\n');
const api = runInNewContext(`${helpers}\n({ safe, safeId, createEtaTracker, resetEtaTracker, markEtaHidden, updateEtaTracker, formatScoreFields, summarizeTroubleSpots })`);

test('updateEtaTracker estimates conservatively for current stage only and uses plain language', () => {
  const tracker = api.createEtaTracker();
  const base = {
    kind: 'campaign', title: 'challenge', stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0', state: 'running', completed: 4, total: 20, elapsed_seconds: 900,
  };

  // First sample ignores inflated full-campaign elapsed_seconds and uses plain wording.
  const first = api.updateEtaTracker(tracker, base, 1000);
  assert.equal(first.text, '—');
  assert.equal(first.note, 'Learning this stage’s pace');
  assert.equal(api.updateEtaTracker(tracker, {...base, completed: 6}, 11000).text, '—');

  // Third sample -> 2 advances over 20s, consistent 5 s/item, 12 remaining (~60s).
  const est = api.updateEtaTracker(tracker, {...base, completed: 8, elapsed_seconds: 920}, 21000);
  assert.match(est.text, /\(est\.\)/);
  assert.ok(!est.text.includes('2700'));
  assert.match(est.note, /Current stage only/i);

  // Scope change (model changed) resets samples and suppresses ETA.
  const swapped = api.updateEtaTracker(tracker, {...base, model: 'qwen4:35b-a3b-q4_K_M', completed: 9, elapsed_seconds: 925}, 26000);
  assert.equal(swapped.text, '—');
  assert.equal(swapped.note, 'Learning this stage’s pace');

  // Speed stage, conflict, and missing total all suppress ETA.
  assert.equal(api.updateEtaTracker(tracker, {...base, stage: 'speed:short', completed: 2, total: 6}, 31000).text, '—');
  assert.equal(api.updateEtaTracker(tracker, base, 36000, {hasConflict: true}).text, '—');
  assert.equal(api.updateEtaTracker(tracker, {...base, total: null}, 51000).text, '—');

  // Inconsistent pace (1s/item then 10s/item) suppresses ETA.
  const noisy = api.createEtaTracker();
  api.updateEtaTracker(noisy, {...base, completed: 0, elapsed_seconds: 100}, 0);
  api.updateEtaTracker(noisy, {...base, completed: 10, elapsed_seconds: 110}, 10000);
  const varied = api.updateEtaTracker(noisy, {...base, completed: 11, elapsed_seconds: 120}, 20000);
  assert.equal(varied.text, '—');
  assert.match(varied.note, /varies/i);
});

test('updateEtaTracker resets when elapsed_seconds decreases even with identical title, model, and count', () => {
  const tracker = api.createEtaTracker();
  const base = {
    kind: 'campaign', title: 'challenge', stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0', state: 'running', completed: 8, total: 20, elapsed_seconds: 300,
  };
  api.updateEtaTracker(tracker, {...base, completed: 4, elapsed_seconds: 280}, 0);
  api.updateEtaTracker(tracker, {...base, completed: 6, elapsed_seconds: 290}, 10000);
  assert.match(api.updateEtaTracker(tracker, base, 20000).text, /\(est\.\)/);

  // Restarted run has the exact same kind/title/stage/model/total/completed, but clock drops.
  const reset = api.updateEtaTracker(tracker, {...base, elapsed_seconds: 5}, 25000);
  assert.equal(reset.text, '—');
  assert.match(reset.note, /Timer reset/i);

  // Next single advance is still only 1 interval (must relearn from scratch, not reuse old samples).
  assert.equal(api.updateEtaTracker(tracker, {...base, completed: 10, elapsed_seconds: 15}, 35000).text, '—');
  // Second fresh advance restores estimate cleanly.
  assert.match(api.updateEtaTracker(tracker, {...base, completed: 12, elapsed_seconds: 25}, 45000).text, /\(est\.\)/);
});

test('updateEtaTracker resets on waiting/paused states and stale return from a hidden tab', () => {
  const base = {
    kind: 'lap', title: 'ability · quick', stage: 'ability:quick',
    model: 'qwen4:9b-q8_0', state: 'running', completed: 4, total: 20, elapsed_seconds: 100,
  };

  for (const state of ['waiting', 'waiting:model', 'paused', 'paused-by-user', 'cancelling']) {
    const tracker = api.createEtaTracker();
    api.updateEtaTracker(tracker, base, 0);
    api.updateEtaTracker(tracker, {...base, completed: 6, elapsed_seconds: 110}, 10000);
    assert.match(api.updateEtaTracker(tracker, {...base, completed: 8, elapsed_seconds: 120}, 20000).text, /\(est\.\)/);

    const blocked = api.updateEtaTracker(tracker, {...base, state, completed: 8, elapsed_seconds: 125}, 25000);
    assert.equal(blocked.text, '—');
    // Returning to running must relearn from scratch, not reuse pre-pause samples.
    assert.equal(api.updateEtaTracker(tracker, {...base, completed: 10, elapsed_seconds: 130}, 30000).text, '—');
    assert.equal(api.updateEtaTracker(tracker, {...base, completed: 12, elapsed_seconds: 140}, 40000).text, '—');
    assert.match(api.updateEtaTracker(tracker, {...base, completed: 14, elapsed_seconds: 150}, 50000).text, /\(est\.\)/);
  }

  // Hidden tab return resets even if elapsed wall-clock gap is under 20s.
  const tabTracker = api.createEtaTracker();
  api.updateEtaTracker(tabTracker, base, 0);
  api.updateEtaTracker(tabTracker, {...base, completed: 6, elapsed_seconds: 110}, 10000);
  assert.match(api.updateEtaTracker(tabTracker, {...base, completed: 8, elapsed_seconds: 120}, 20000).text, /\(est\.\)/);
  api.markEtaHidden(tabTracker);
  const resumed = api.updateEtaTracker(tabTracker, {...base, completed: 10, elapsed_seconds: 128}, 28000);
  assert.equal(resumed.text, '—');
  assert.match(resumed.note, /tab/i);
  assert.equal(api.updateEtaTracker(tabTracker, {...base, completed: 12, elapsed_seconds: 138}, 38000).text, '—');
  assert.match(api.updateEtaTracker(tabTracker, {...base, completed: 14, elapsed_seconds: 148}, 48000).text, /\(est\.\)/);

  // Stale gap (>20s) without visibility event also resets.
  const gapTracker = api.createEtaTracker();
  api.updateEtaTracker(gapTracker, base, 0);
  api.updateEtaTracker(gapTracker, {...base, completed: 6, elapsed_seconds: 110}, 10000);
  assert.match(api.updateEtaTracker(gapTracker, {...base, completed: 8, elapsed_seconds: 120}, 20000).text, /\(est\.\)/);
  const afterGap = api.updateEtaTracker(gapTracker, {...base, completed: 10, elapsed_seconds: 145}, 45000);
  assert.equal(afterGap.text, '—');
  assert.match(afterGap.note, /pause|relearning/i);
});

test('updateEtaTracker prevents a stall from poisoning subsequent estimates', () => {
  const tracker = api.createEtaTracker();
  const base = {
    kind: 'campaign', title: 'challenge', stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0', state: 'running', completed: 4, total: 30, elapsed_seconds: 100,
  };
  api.updateEtaTracker(tracker, base, 0);
  api.updateEtaTracker(tracker, {...base, completed: 6, elapsed_seconds: 110}, 10000);
  assert.match(api.updateEtaTracker(tracker, {...base, completed: 8, elapsed_seconds: 120}, 20000).text, /\(est\.\)/);

  // Regular 10s polls with no progress past the 90s stall threshold.
  let stalledResult;
  for (let t = 30000; t <= 120000; t += 10000) {
    stalledResult = api.updateEtaTracker(tracker, {...base, completed: 8, elapsed_seconds: 100 + t / 1000}, t);
  }
  assert.equal(stalledResult.text, '—');
  assert.match(stalledResult.note, /No recent progress/i);

  // Resuming at 130s must NOT turn the 110s stall into a poisoned 55s/item sample.
  const resumed = api.updateEtaTracker(tracker, {...base, completed: 10, elapsed_seconds: 230}, 130000);
  assert.equal(resumed.text, '—');
  assert.match(resumed.note, /resumed/i);
  assert.equal(api.updateEtaTracker(tracker, {...base, completed: 12, elapsed_seconds: 240}, 140000).text, '—');

  // After 2 fresh post-stall intervals (5 s/item, 16 remaining -> ~80s = ~1–2 min, NOT ~15 min!).
  const recovered = api.updateEtaTracker(tracker, {...base, completed: 14, elapsed_seconds: 250}, 150000);
  assert.equal(recovered.text, '~1–2 min (est.)');

  // Also test progress resuming directly on the poll that crosses stallMs.
  const edge = api.createEtaTracker();
  api.updateEtaTracker(edge, base, 0);
  api.updateEtaTracker(edge, {...base, completed: 6, elapsed_seconds: 110}, 10000);
  api.updateEtaTracker(edge, {...base, completed: 8, elapsed_seconds: 120}, 20000);
  for (let t = 30000; t <= 105000; t += 15000) {
    api.updateEtaTracker(edge, {...base, completed: 8, elapsed_seconds: 100 + t / 1000}, t);
  }
  const edgeResume = api.updateEtaTracker(edge, {...base, completed: 10, elapsed_seconds: 220}, 120000);
  assert.equal(edgeResume.text, '—');
  assert.match(edgeResume.note, /resumed/i);
  assert.equal(api.updateEtaTracker(edge, {...base, completed: 12, elapsed_seconds: 230}, 130000).text, '—');
  assert.equal(api.updateEtaTracker(edge, {...base, completed: 14, elapsed_seconds: 240}, 140000).text, '~1–2 min (est.)');
});

test('formatScoreFields separates completed, graded, and correct and distinguishes missing from zero', () => {
  const split = api.formatScoreFields({
    stage: 'evaluation-question', completed: 12, total: 20, scored_total: 10, correct: 8,
  });
  assert.equal(split.completedText, '12 / 20 items');
  assert.equal(split.barText, '12 / 20 items');
  assert.equal(split.gradedText, '10 graded');
  assert.equal(split.correctText, '8 / 10 graded');

  const explicitZero = api.formatScoreFields({
    stage: 'evaluation-question', completed: 2, total: 10, scored_total: 0, correct: 0,
  });
  assert.equal(explicitZero.gradedText, '0 graded');
  assert.equal(explicitZero.correctText, 'No graded items yet');

  const missing = api.formatScoreFields({
    stage: 'evaluation-question', completed: null, total: null, scored_total: null, correct: null,
  });
  assert.equal(missing.completedText, 'Not reported');
  assert.equal(missing.barText, 'Not reported');
  assert.equal(missing.gradedText, 'Not reported');
  assert.equal(missing.correctText, 'Not reported');

  const missingCorrect = api.formatScoreFields({
    stage: 'evaluation-question', completed: 5, total: 10, scored_total: 5, correct: null,
  });
  assert.equal(missingCorrect.gradedText, '5 graded');
  assert.equal(missingCorrect.correctText, 'Not reported');

  const speed = api.formatScoreFields({
    stage: 'speed:short', completed: 2, total: 6, scored_total: null, correct: null,
  });
  assert.equal(speed.completedText, '2 / 6 steps');
  assert.equal(speed.gradedText, 'N/A (speed step)');
  assert.equal(speed.correctText, 'No accuracy score');
});

test('summarizeTroubleSpots uses only real watch fields (aggregate misses, reported streak, saved skill misses)', () => {
  const profile = {
    model: 'community/qwen4-long-variant-tag:35b-a3b-instruct-q4_K_M',
    skills: [
      {label: 'Grade 7 · Multistep percentages', correct: 3, answered: 5, total: 5, form: 'challenge', partial: false},
      {label: 'Apply a logical rule', correct: 8, answered: 8, total: 8, form: 'challenge', partial: false},
    ],
  };
  const aggregate = api.summarizeTroubleSpots({
    stage: 'evaluation-question',
    model: profile.model,
    scored_total: 12,
    correct: 10,
    miss_streak: 1,
    current: {item_id: 'calc-04', category: 'numeric', state: 'thinking'},
  }, profile);
  assert.equal(aggregate.visible, true);
  assert.equal(aggregate.state, 'misses');
  assert.equal(aggregate.summary, '2 missed of 12 graded');
  assert.equal(aggregate.missStreak, 1);
  assert.match(aggregate.note, /not sent by this feed/i);
  assert.equal(aggregate.savedLabel, 'Last saved round (not this run)');
  assert.equal(aggregate.savedSkills.length, 1);
  assert.equal(aggregate.savedSkills[0].label, 'Grade 7 · Multistep percentages');
  assert.equal(aggregate.savedSkills[0].missed, 2);
  // Must never infer individual misses from current item.
  assert.ok(!JSON.stringify(aggregate).includes('calc-04'));

  // Different saved profile model names that model explicitly.
  const differentModel = api.summarizeTroubleSpots({
    stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0',
    scored_total: 5,
    correct: 5,
    miss_streak: 0,
  }, profile);
  assert.equal(differentModel.state, 'clean');
  assert.equal(differentModel.summary, '0 missed of 5 graded');
  assert.equal(differentModel.savedLabel, `Last saved round · ${profile.model}`);

  // Streak reported without aggregate graded count shows streak only, never invents total misses.
  const streakOnly = api.summarizeTroubleSpots({
    stage: 'evaluation-question', scored_total: null, correct: null, miss_streak: 2,
  }, null);
  assert.equal(streakOnly.visible, true);
  assert.equal(streakOnly.summary, 'Miss streak: 2 reported');
  assert.equal(streakOnly.missedCount, null);

  // Missing counts and zero/null streak without saved skill misses stay hidden.
  assert.equal(api.summarizeTroubleSpots({stage: 'evaluation-question', scored_total: null, correct: null}, null).visible, false);
  assert.equal(api.summarizeTroubleSpots({stage: 'speed:short', scored_total: 5, correct: 3}, profile).visible, false);

  // Confirm speculative watch fields are completely gone from monitor.js.
  assert.ok(!source.includes('missed_items'));
  assert.ok(!source.includes('missed_categories'));
});

test('safe preserves full 256-char model tags without silent truncation at 160 chars', () => {
  const longTag = 'community/' + 'a'.repeat(180) + ':35b-a3b-q4_K_M';
  assert.equal(api.safe(longTag), longTag);
});
