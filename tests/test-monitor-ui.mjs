import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/monitor.js', import.meta.url), 'utf8');
const helpers = [
  source.slice(source.indexOf('const safe ='), source.indexOf('const byId =')),
  source.slice(source.indexOf('const clockScopes ='), source.indexOf('async function api(')),
].join('\n');
const api = runInNewContext(`${helpers}\n({ safe, safeId, createEtaTracker, resetEtaTracker, markEtaHidden, updateEtaTracker, formatScoreFields, sanitizeMissedItems, sanitizeCompareData, defaultComparePair, compareSettingsFlags, computePairComparison, groupRunsBySeries, sectionScoresForRun, computeCategoryDeltas, buildModelReportCard, buildFailureExplorer, buildComparisonConfidence, buildLegacyComparison, extractRunMissDetail, summarizeTroubleSpots })`);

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

test('summarizeTroubleSpots renders evidenced misses only, redacts heldout IDs, and falls back honestly', () => {
  const profile = {
    model: 'community/qwen4-long-variant-tag:35b-a3b-instruct-q4_K_M',
    skills: [
      {label: 'Grade 7 · Multistep percentages', correct: 3, answered: 5, total: 5, form: 'challenge', partial: false},
      {label: 'Apply a logical rule', correct: 8, answered: 8, total: 8, form: 'challenge', partial: false},
    ],
  };

  // Active campaign with real evidenced misses (including heldout item dropped client-side too).
  const evidenced = api.summarizeTroubleSpots({
    kind: 'campaign',
    stage: 'evaluation-question',
    model: profile.model,
    scored_total: 12,
    correct: 9,
    miss_streak: 1,
    missed_items_evidenced: true,
    missed_items_total: 2,
    heldout_missed_count: 1,
    missed_items: [
      {item_id: 'calc-03', category: 'numeric', outcome: 'wrong_answer', prompt: 'SECRET PROMPT', answer: 'SECRET ANSWER'},
      {item_id: 'logic-02', category: 'logic', outcome: 'format_error'},
      {item_id: 'secret-heldout-99', category: 'json', partition: 'heldout'},
      {item_id: 'this is definitely a raw prompt sentence with spaces', category: 'numeric'},
    ],
    current: {item_id: 'calc-04', category: 'numeric', state: 'thinking'},
  }, profile);
  assert.equal(evidenced.visible, true);
  assert.equal(evidenced.state, 'misses');
  assert.equal(evidenced.summary, '3 missed of 12 graded');
  assert.equal(evidenced.missedEvidenced, true);
  assert.deepEqual(
    [...evidenced.missedItems.map(r => `${r.item_id}:${r.category}:${r.outcome}`)],
    ['calc-03:numeric:wrong_answer', 'logic-02:logic:format_error'],
  );
  assert.equal(evidenced.heldoutMissedCount, 1);
  assert.match(evidenced.note, /1 heldout miss/i);
  assert.ok(!JSON.stringify(evidenced).includes('SECRET'));
  assert.ok(!JSON.stringify(evidenced).includes('secret-heldout-99'));
  assert.ok(!JSON.stringify(evidenced).includes('calc-04'));
  assert.equal(evidenced.savedLabel, 'Last saved round (not this run)');
  assert.equal(evidenced.savedSkills.length, 1);

  // Older backend without missed_items_evidenced reports honestly without inventing IDs.
  const older = api.summarizeTroubleSpots({
    kind: 'campaign',
    stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0',
    scored_total: 12,
    correct: 10,
    miss_streak: 0,
    missed_items: [{item_id: 'should-ignore'}],
  }, profile);
  assert.equal(older.missedItems.length, 0);
  assert.match(older.note, /not included by this backend snapshot/i);
  assert.equal(older.savedLabel, `Last saved round · ${profile.model}`);

  // Shakedown lap without per-item evidence explains plainly.
  const lap = api.summarizeTroubleSpots({
    kind: 'lap', stage: 'ability:quick', scored_total: 6, correct: 4, miss_streak: 1,
  }, null);
  assert.equal(lap.missedItems.length, 0);
  assert.match(lap.note, /not reported live for this workload/i);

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
});

test('comparison helpers validate matching sets, flag settings diffs, show tied outcome diffs, and redact heldout IDs', () => {
  const parsed = api.sanitizeCompareData({
    groups: [
      {
        id: 'g1',
        suite: 'mission-budget',
        suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        item_ids: ['budget-01', 'budget-02', '', ''],
        item_categories: ['json', 'json', 'json', 'json'],
        item_partitions: ['practice', 'practice', 'heldout', 'heldout'],
        skills: [{label: 'Budget JSON', indices: [0, 1]}],
        runs: [
          {
            run_id: 'run-a', model: 'qwen3.8:27b', created: '2026-12-23T10:00:00Z',
            scores: '1010', outcomes: 'pwpf',
            settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}},
            instructions_tag: 'aaaa1111bbbb',
          },
          {
            run_id: 'run-b', model: 'qwen4:35b', created: '2026-12-23T11:00:00Z',
            scores: '0110', outcomes: 'fpwp',
            settings: {context_window: 16384, configured_generation: {model_params: {temperature: 0.6}}},
            instructions_tag: 'cccc2222dddd',
          },
        ],
      },
      // Malformed group (score length mismatch) must be dropped.
      {
        id: 'bad', suite_version: 'v1', item_ids: ['a', 'b'],
        runs: [{run_id: 'r1', model: 'm1', scores: '1'}, {run_id: 'r2', model: 'm2', scores: '10'}],
      },
    ],
  });
  assert.equal(parsed.groups.length, 1);
  const group = parsed.groups[0];
  const [defA, defB] = api.defaultComparePair(group);
  const pair = api.computePairComparison(group, defA, defB);
  assert.equal(pair.tied, true);
  assert.equal(pair.correctA, 2);
  assert.equal(pair.correctB, 2);
  assert.equal(pair.bothCorrect, 1);
  assert.equal(pair.sharedMissCount, 1);
  assert.equal(pair.heldoutSharedMissCount, 1);
  assert.equal(pair.sharedMisses.length, 0);
  assert.equal(pair.sharedMissOutcomeDiffCount, 1);
  assert.equal(pair.heldoutSharedMissOutcomeDiffCount, 1);
  assert.equal(pair.differingOutcomeCount, 4);
  assert.equal(pair.uniqueMissesA.length, 1);
  assert.equal(pair.uniqueMissesA[0].item_id, 'budget-02');
  assert.equal(pair.uniqueMissesB.length, 1);
  assert.equal(pair.uniqueMissesB[0].item_id, 'budget-01');
  assert.equal(pair.partitionSections.length, 2);
  assert.equal(pair.settingsFlag.level, 'diff');
  assert.match(pair.settingsFlag.text, /context window/i);
  assert.match(pair.settingsFlag.text, /temperature/i);
  assert.match(pair.settingsFlag.text, /instructions/i);
  assert.ok(!/winner|beats|strongest|weakest/i.test(JSON.stringify(pair.settingsFlag)));

  // Legacy desktop fallback reaches matching mission-budget pair, redacts heldout IDs, and keeps outcome diffs.
  const legacy = api.buildLegacyComparison([
    {
      schema: 'argos-proctor-match/1',
      round: {
        run_id: 'row5', suite: 'openclaw-mission-budget', suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        model: 'qwen3.8:27b', state: 'completed', complete: true, created: '2026-12-23T09:00:00Z',
        items: [
          {item_id: 'mb-p1', category: 'json', partition: 'practice', score: 0, outcome: 'wrong_answer', question: 'SECRET_Q', answer: 'SECRET_A'},
          {item_id: 'mb-p2', category: 'json', partition: 'practice', score: 1, outcome: 'pass'},
          {item_id: 'mb-h1-secret', category: 'json', partition: 'heldout', score: 0, outcome: 'format_error', question: 'SEALED_Q'},
        ],
      },
    },
    {
      schema: 'argos-proctor-match/1',
      round: {
        run_id: 'row6', suite: 'openclaw-mission-budget', suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        model: 'qwen4:35b', state: 'completed', complete: true, created: '2026-12-23T09:30:00Z',
        items: [
          {item_id: 'mb-p1', category: 'json', partition: 'practice', score: 0, outcome: 'format_error'},
          {item_id: 'mb-p2', category: 'json', partition: 'practice', score: 1, outcome: 'pass'},
          {item_id: 'mb-h1-secret', category: 'json', partition: 'heldout', score: 0, outcome: 'wrong_answer'},
        ],
      },
    },
    // Partial round must be ignored.
    {
      schema: 'argos-proctor-match/1',
      round: {
        run_id: 'partial', suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        model: 'other', state: 'cancelled', complete: false,
        items: [{item_id: 'mb-p1', score: 1}],
      },
    },
  ]);
  assert.equal(legacy.groups.length, 1);
  assert.ok(!JSON.stringify(legacy).includes('mb-h1-secret'));
  assert.ok(!JSON.stringify(legacy).includes('SECRET_'));
  assert.ok(!JSON.stringify(legacy).includes('SEALED_'));
  const legacyPair = api.computePairComparison(legacy.groups[0], 'row5', 'row6');
  assert.equal(legacyPair.tied, true);
  assert.equal(legacyPair.bothCorrect, 1);
  assert.equal(legacyPair.onlyACorrect, 0);
  assert.equal(legacyPair.onlyBCorrect, 0);
  assert.equal(legacyPair.bothMissed, 2);
  assert.equal(legacyPair.bothCorrect + legacyPair.onlyACorrect + legacyPair.onlyBCorrect + legacyPair.bothMissed, legacyPair.total);
  assert.equal(legacyPair.sharedMissOutcomeDiffCount, 2);
  assert.equal(legacyPair.heldoutSharedMissOutcomeDiffCount, 1);
  assert.equal(legacyPair.sharedMissOutcomeDiffs.length, 1);
  assert.equal(legacyPair.sharedMissOutcomeDiffs[0].item_id, 'mb-p1');
  assert.equal(legacyPair.settingsFlag.level, 'unknown');

  // Run detail extractor strips heldout IDs and prompts for both new and legacy endpoints.
  const detailNew = api.extractRunMissDetail({
    schema: 'argos-monitor-run/1', complete: true, scored_total: 3, missed_count: 2,
    heldout_missed_count: 1,
    missed_items: [{item_id: 'mb-p1', category: 'json', outcome: 'wrong_answer', prompt: 'SECRET_P'}],
  }, {legacy: false});
  assert.equal(detailNew.missedItems.length, 1);
  assert.equal(detailNew.heldoutMissedCount, 1);
  assert.ok(!JSON.stringify(detailNew).includes('SECRET_P'));

  const detailOld = api.extractRunMissDetail({
    schema: 'argos-proctor-match/1',
    round: {
      complete: true,
      items: [
        {item_id: 'mb-p1', category: 'json', partition: 'practice', score: 0, outcome: 'format_error', question: 'SECRET_Q'},
        {item_id: 'mb-h1-secret', category: 'json', partition: 'heldout', score: 0, outcome: 'wrong_answer'},
      ],
    },
  }, {legacy: true});
  assert.equal(detailOld.missedItems.length, 1);
  assert.equal(detailOld.heldoutMissedCount, 1);
  assert.ok(!JSON.stringify(detailOld).includes('mb-h1-secret'));
  assert.ok(!JSON.stringify(detailOld).includes('SECRET_Q'));
});

test('30-item mission-budget tie reproduces exact aggregate and partition counts with zero heldout IDs', () => {
  // Practice (18): both correct 5, only Qwen3.8 3, only Qwen4 1, both missed 9
  // Heldout (12):  both correct 0, only Qwen3.8 2, only Qwen4 4, both missed 6
  // Total (30):    both correct 5, unique 5 each, both missed 15 (both 10/30)
  const itemIds = [
    ...Array.from({length: 18}, (_, i) => `mb-p-${String(i + 1).padStart(2, '0')}`),
    ...Array(12).fill(''),
  ];
  const itemParts = [...Array(18).fill('practice'), ...Array(12).fill('heldout')];
  const itemCats = Array(30).fill('json');
  const q38Scores = '11111' + '111' + '0' + '000000000' + '11' + '0000' + '000000';
  const q4Scores  = '11111' + '000' + '1' + '000000000' + '00' + '1111' + '000000';
  const q38Out    = 'ppppp' + 'ppp' + 'w' + 'wwwwfffff' + 'pp' + 'wwww' + 'wwwfff';
  const q4Out     = 'ppppp' + 'www' + 'p' + 'ffffwwwww' + 'ww' + 'pppp' + 'fffwww';
  const parsed = api.sanitizeCompareData({
    groups: [{
      id: 'mb-101', suite: 'openclaw-mission-budget',
      suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
      item_ids: itemIds, item_categories: itemCats, item_partitions: itemParts, skills: [],
      runs: [
        {run_id: 'q38', model: 'qwen3.8:27b', created: '2026-12-23T09:00:00Z', scores: q38Scores, outcomes: q38Out, settings: null},
        {run_id: 'q4', model: 'qwen4:35b', created: '2026-12-23T09:30:00Z', scores: q4Scores, outcomes: q4Out, settings: null},
      ],
    }],
  });
  const pair = api.computePairComparison(parsed.groups[0], 'q38', 'q4');
  assert.equal(pair.total, 30);
  assert.equal(pair.correctA, 10);
  assert.equal(pair.correctB, 10);
  assert.equal(pair.tied, true);
  assert.equal(pair.bothCorrect, 5);
  assert.equal(pair.onlyACorrect, 5); // only Qwen3.8 correct (3 practice + 2 heldout)
  assert.equal(pair.onlyBCorrect, 5); // only Qwen4 correct (1 practice + 4 heldout)
  assert.equal(pair.bothMissed, 15);
  assert.equal(pair.bothCorrect + pair.onlyACorrect + pair.onlyBCorrect + pair.bothMissed, 30);
  assert.equal(pair.hasHeldout, true);
  assert.equal(pair.uniqueMissCountA, 5); // only Qwen4 correct
  assert.equal(pair.uniqueMissCountB, 5); // only Qwen3.8 correct
  assert.equal(pair.sharedMissCount, 15);
  assert.equal(pair.heldoutSharedMissCount, 6);
  assert.equal(pair.sharedMisses.length, 9);
  assert.equal(pair.uniqueMissesA.length, 1); // practice only Qwen4
  assert.equal(pair.uniqueMissesB.length, 3); // practice only Qwen3.8
  assert.equal(pair.heldoutUniqueMissCountA, 4);
  assert.equal(pair.heldoutUniqueMissCountB, 2);
  const practice = pair.partitionSections.find(s => s.label === 'Practice');
  const heldout = pair.partitionSections.find(s => s.label === 'Held out');
  assert.deepEqual({t: practice.total, a: practice.correctA, b: practice.correctB, sm: practice.sharedMiss}, {t: 18, a: 8, b: 6, sm: 9});
  assert.deepEqual({t: heldout.total, a: heldout.correctA, b: heldout.correctB, sm: heldout.sharedMiss}, {t: 12, a: 2, b: 4, sm: 6});
  assert.equal(pair.sharedMissOutcomeDiffCount, 15);
  assert.equal(pair.heldoutSharedMissOutcomeDiffCount, 6);
  assert.equal(pair.sharedMissOutcomeDiffs.length, 9);
});

test('sanitizeCompareData keeps up to 12 matched suites sorted with distinct-model newest first', () => {
  const names = [
    ['cutoff-13th', '2026-12-20T08:00:00Z', 2],
    ['older-3model', '2026-12-21T08:00:00Z', 3],
    ['same-model-newest', '2026-12-23T14:00:00Z', 1],
    ['coding', '2026-12-23T06:00:00Z', 2],
    ['documents-long', '2026-12-23T07:00:00Z', 2],
    ['mission-budget', '2026-12-23T08:00:00Z', 2],
    ['mission-ops', '2026-12-23T09:00:00Z', 2],
    ['challenge', '2026-12-23T10:00:00Z', 2],
    ['standard', '2026-12-23T11:00:00Z', 2],
    ['quick', '2026-12-23T12:00:00Z', 2],
    ['tool-schema', '2026-12-22T12:00:00Z', 2],
    ['tool-plan', '2026-12-22T11:00:00Z', 2],
    ['tool-sequence', '2026-12-22T10:00:00Z', 2],
    ['documents-short', '2026-12-22T09:00:00Z', 2],
  ];
  const groups = names.map(([name, stamp, modelCount]) => ({
    id: name,
    suite: `openclaw-${name}`,
    suite_version: `argos-openclaw-ability/${name}/1.0.0`,
    item_ids: [`${name}-01`, `${name}-02`],
    runs: modelCount === 1
      ? [
          {run_id: `${name}-1`, model: 'qwen4:35b', created: stamp, scores: '10'},
          {run_id: `${name}-2`, model: 'qwen4:35b', created: stamp, scores: '11'},
        ]
      : Array.from({length: modelCount}, (_, i) => ({
          run_id: `${name}-${i + 1}`, model: `model-${i + 1}`, created: stamp, scores: i % 2 ? '10' : '01',
        })),
  }));
  const parsed = api.sanitizeCompareData({groups});
  const ids = [...parsed.groups.map(g => g.id)];
  assert.equal(ids.length, 12);
  assert.deepEqual(ids.slice(0, 7), ['quick', 'standard', 'challenge', 'mission-ops', 'mission-budget', 'documents-long', 'coding']);
  assert.equal(ids[11], 'older-3model');
  assert.ok(!ids.includes('cutoff-13th'));
  assert.ok(!ids.includes('same-model-newest'));
});

test('Pass 8 report card, chronological trend series separation, failure explorer, and confidence', () => {
  // Real Toronado-shaped documents-long evidence (synthetic IDs):
  // 4 categories (10 items each = 40), 0 skills, practice + heldout.
  // Qwen3.8 newest-first: [27, 24, 26, 25, 27] -> chronological [27, 25, 26, 24, 27] (delta +3, range 24-27).
  // Qwen4 newest-first: [21, 23] -> chronological [23, 21] (delta -2, range 21-23).
  const docIds = [
    ...Array.from({length: 30}, (_, i) => `doc-p-${String(i + 1).padStart(2, '0')}`),
    ...Array(10).fill(''),
  ];
  const docCats = [
    ...Array(10).fill('lookup'),
    ...Array(10).fill('synthesis'),
    ...Array(10).fill('timeline'),
    ...Array(10).fill('citation'),
  ];
  const docParts = [...Array(30).fill('practice'), ...Array(10).fill('heldout')];
  const mkScores = n => '1'.repeat(n) + '0'.repeat(40 - n);
  const s27a = '1'.repeat(27) + '0'.repeat(13);
  const s25 = '1'.repeat(25) + '0'.repeat(15);
  const s26 = '1'.repeat(26) + '0'.repeat(14);
  const s24 = '1'.repeat(24) + '0'.repeat(16);
  const s27b = '1'.repeat(27) + '0'.repeat(13);
  // Make doc-p-28 pass on run 1 and miss on runs 2..5 (changed item), doc-p-30 miss all 5 (recurring).
  const oWrongFmt = n => 'p'.repeat(n) + 'w'.repeat(Math.min(6, 40 - n)) + 'f'.repeat(Math.max(0, 40 - n - 6));

  const parsed = api.sanitizeCompareData({
    groups: [
      {
        id: 'dl-100',
        suite: 'openclaw-documents-long',
        suite_version: 'argos-openclaw-ability/documents-long/1.0.0',
        item_ids: docIds,
        item_categories: docCats,
        item_partitions: docParts,
        skills: [],
        runs: [
          {run_id: 'q38-5', model: 'qwen3.8:27b', created: '2026-12-23T12:00:00Z', scores: s27b, outcomes: oWrongFmt(27), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'q38-4', model: 'qwen3.8:27b', created: '2026-12-22T12:00:00Z', scores: s24, outcomes: oWrongFmt(24), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'q38-3', model: 'qwen3.8:27b', created: '2026-12-21T12:00:00Z', scores: s26, outcomes: oWrongFmt(26), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'q38-2', model: 'qwen3.8:27b', created: '2026-12-20T12:00:00Z', scores: s25, outcomes: oWrongFmt(25), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'q38-1', model: 'qwen3.8:27b', created: '2026-12-19T12:00:00Z', scores: s27a, outcomes: oWrongFmt(27), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          // Changed-settings run for qwen3.8 must NOT blend into set-a trend.
          {run_id: 'q38-var', model: 'qwen3.8:27b', created: '2026-12-18T12:00:00Z', scores: mkScores(19), outcomes: oWrongFmt(19), settings_tag: 'set-diff', instructions_tag: 'inst-a', settings: {context_window: 16384, configured_generation: {model_params: {temperature: 0.6}}}},
          // Unknown-settings run must stay isolated.
          {run_id: 'q38-unk', model: 'qwen3.8:27b', created: '2026-12-17T12:00:00Z', scores: mkScores(15), outcomes: '-'.repeat(40), settings_tag: '', instructions_tag: '', settings: null},
          {run_id: 'q4-2', model: 'qwen4:35b', created: '2026-12-23T11:00:00Z', scores: mkScores(21), outcomes: oWrongFmt(21), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'q4-1', model: 'qwen4:35b', created: '2026-12-22T11:00:00Z', scores: mkScores(23), outcomes: oWrongFmt(23), settings_tag: 'set-a', instructions_tag: 'inst-a', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
        ],
      },
      {
        id: 'mb-101',
        suite: 'openclaw-mission-budget',
        suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
        item_ids: ['mb-p1', ''],
        item_categories: ['json', 'json'],
        item_partitions: ['practice', 'heldout'],
        skills: [],
        runs: [
          {run_id: 'mb-q38', model: 'qwen3.8:27b', created: '2026-12-23T10:00:00Z', scores: '10', outcomes: 'pw', settings_tag: 's1', instructions_tag: 'i1', settings: {context_window: 32768, configured_generation: {model_params: {temperature: 0}}}},
          {run_id: 'mb-q4', model: 'qwen4:35b', created: '2026-12-23T09:00:00Z', scores: '01', outcomes: 'fp', settings_tag: 's2', instructions_tag: 'i2', settings: {context_window: 16384, configured_generation: {model_params: {temperature: 0.6}}}},
        ],
      },
    ],
  });

  // 1. Report card across matched suites (qwen3.8).
  const card = api.buildModelReportCard(parsed, 'qwen3.8:27b');
  assert.equal(card.suites.length, 2);
  const dlCard = card.suites.find(s => s.id === 'dl-100');
  assert.equal(dlCard.latestRun.correct, 27);
  assert.equal(dlCard.sections.length, 4);
  assert.equal(dlCard.seriesCount, 3); // set-a (5 runs), set-diff (1 run), unknown (1 run)
  assert.deepEqual([...dlCard.primarySeries.runs.map(r => r.correct)], [27, 25, 26, 24, 27]);
  assert.equal(dlCard.primarySeries.delta, 3);
  assert.equal(dlCard.primarySeries.min, 24);
  assert.equal(dlCard.primarySeries.max, 27);
  // Cross-model settings caveat is separate from the model-specific next action.
  assert.match(card.comparisonCaveat, /settings differ/i);
  assert.doesNotMatch(card.recommendation, /re-run.*matched settings/i);
  assert.match(card.recommendation, /citation|review/i);
  const mbCard = card.suites.find(s => s.id === 'mb-101');
  assert.equal(mbCard.singleSection, true);
  assert.doesNotMatch(mbCard.sectionNote, /highest/i);
  assert.match(mbCard.sectionNote, /single category: json/i);
  assert.match(mbCard.comparisonCaveat, /settings or instructions differ/i);
  assert.ok(!/winner|beats|strongest|weakest|significant/i.test(JSON.stringify(card.recommendation)));

  // 2. Unknown & changed settings stay separated in groupRunsBySeries.
  const dlGroup = parsed.groups.find(g => g.id === 'dl-100');
  const q38Series = api.groupRunsBySeries(dlGroup.runs.filter(r => r.model === 'qwen3.8:27b'));
  assert.equal(q38Series.length, 3);
  assert.equal(q38Series[0].status, 'matched');
  assert.equal(q38Series[0].runs.length, 5);
  assert.equal(q38Series[1].status, 'matched');
  assert.equal(q38Series[1].runs.length, 1);
  assert.equal(q38Series[2].status, 'unknown');
  assert.equal(q38Series[2].delta, null);

  // 3. Failure explorer: recurring vs changed, category + outcome filters, ZERO heldout IDs.
  const expAll = api.buildFailureExplorer(dlGroup, 'qwen3.8:27b', {category: 'all', outcome: 'all'});
  assert.equal(expAll.mode, 'series');
  assert.equal(expAll.runCount, 5);
  assert.equal(expAll.recurring.length, 3); // doc-p-28, doc-p-29, doc-p-30
  assert.ok(expAll.recurring.every(i => i.direction === ''));
  assert.equal(expAll.changed.length, 3);   // doc-p-25, doc-p-26, doc-p-27
  assert.ok(expAll.changed.every(i => i.direction === 'varied'));
  assert.equal(expAll.heldout.recurring, 10);
  const expTimelineWrong = api.buildFailureExplorer(dlGroup, 'qwen3.8:27b', {category: 'timeline', outcome: 'wrong_answer'});
  assert.ok(expTimelineWrong.recurring.every(i => i.category === 'timeline' && i.outcomeKey === 'wrong_answer'));
  assert.ok(expTimelineWrong.changed.every(i => i.category === 'timeline' && i.outcomeKey === 'wrong_answer'));
  const expFmt = api.buildFailureExplorer(dlGroup, 'qwen3.8:27b', {category: 'all', outcome: 'format_error'});
  assert.equal(expFmt.recurring.length, 0);
  assert.equal(expFmt.heldout.recurring, 7); // 7 heldout misses observed as format_error (IDs hidden)

  // 4. Comparison confidence: separated ranges on documents-long (24-27 vs 21-23), limited repeats + settings diff on mission-budget.
  const dlPair = api.computePairComparison(dlGroup, 'q38-5', 'q4-2');
  const dlConf = api.buildComparisonConfidence(dlPair, dlGroup);
  assert.equal(dlConf.badge, 'Ranges separated');
  assert.match(dlConf.text, /24–27\/40/);
  assert.match(dlConf.text, /21–23\/40/);
  assert.match(dlConf.text, /Not a significance test/i);
  assert.match(dlConf.text, /up to 8 recent runs per suite/i);
  assert.ok(!/bounded/i.test(dlConf.text));

  const mbGroup = parsed.groups.find(g => g.id === 'mb-101');
  const mbPair = api.computePairComparison(mbGroup, 'mb-q38', 'mb-q4');
  const mbConf = api.buildComparisonConfidence(mbPair, mbGroup);
  assert.equal(mbConf.badge, 'Limited repeats');
  assert.match(mbConf.text, /differ/i);
});

test('Pass 8 review: 12 suites, category deltas (24→27), single/tied categories, and separate caveats', () => {
  // Real Toronado-shaped documents-long categories: not_stated 4->6 (+2), quote 0->1 (+1), answer & summary unchanged.
  const cats = [
    ...Array(10).fill('answer'),
    ...Array(10).fill('summary'),
    ...Array(10).fill('not_stated'),
    ...Array(10).fill('quote'),
  ];
  const ids = [...Array.from({length: 30}, (_, i) => `dl-p-${String(i + 1).padStart(2, '0')}`), ...Array(10).fill('')];
  const parts = [...Array(30).fill('practice'), ...Array(10).fill('heldout')];
  const mkDocScores = (ans, sum, ns, q) =>
    '1'.repeat(ans) + '0'.repeat(10 - ans)
    + '1'.repeat(sum) + '0'.repeat(10 - sum)
    + '1'.repeat(ns) + '0'.repeat(10 - ns)
    + '1'.repeat(q) + '0'.repeat(10 - q);
  const s24 = mkDocScores(10, 10, 4, 0); // 24/40
  const s27 = mkDocScores(10, 10, 6, 1); // 27/40

  const groups = [
    {
      id: 'documents-long-100',
      suite: 'openclaw-documents-long',
      suite_version: 'argos-openclaw-ability/documents-long/1.0.0',
      item_ids: ids,
      item_categories: cats,
      item_partitions: parts,
      skills: [],
      runs: [
        {run_id: 'dl-q38-2', model: 'qwen3.8:27b', created: '2026-12-23T12:00:00Z', scores: s27, outcomes: s27.replaceAll('1', 'p').replaceAll('0', 'w'), settings_tag: 'q38-s', instructions_tag: 'i1'},
        {run_id: 'dl-q38-1', model: 'qwen3.8:27b', created: '2026-12-22T12:00:00Z', scores: s24, outcomes: s24.replaceAll('1', 'p').replaceAll('0', 'w'), settings_tag: 'q38-s', instructions_tag: 'i1'},
        {run_id: 'dl-q4-1', model: 'qwen4:35b', created: '2026-12-21T12:00:00Z', scores: mkDocScores(10, 10, 3, 0), outcomes: 'p'.repeat(23) + 'w'.repeat(17), settings_tag: 'q4-s', instructions_tag: 'i1'},
      ],
    },
    // Single-category mission-budget tie.
    {
      id: 'mission-budget-101',
      suite: 'openclaw-mission-budget',
      suite_version: 'argos-openclaw-ability/mission-budget/1.0.1',
      item_ids: ['mb-1', 'mb-2'],
      item_categories: ['json', 'json'],
      item_partitions: ['practice', 'practice'],
      skills: [],
      runs: [
        {run_id: 'mb-a', model: 'qwen3.8:27b', created: '2026-12-23T11:00:00Z', scores: '10', outcomes: 'pw', settings_tag: 'q38-s', instructions_tag: 'i1'},
        {run_id: 'mb-b', model: 'qwen4:35b', created: '2026-12-23T10:00:00Z', scores: '01', outcomes: 'fp', settings_tag: 'q4-s', instructions_tag: 'i1'},
      ],
    },
    // All-tied multi-category suite (should not arbitrarily pick one as "Highest").
    {
      id: 'tied-cats-100',
      suite: 'openclaw-tied-cats',
      suite_version: 'argos-openclaw-ability/tied-cats/1.0.0',
      item_ids: ['tc-1', 'tc-2', 'tc-3', 'tc-4'],
      item_categories: ['alpha', 'alpha', 'beta', 'beta'],
      item_partitions: ['practice', 'practice', 'practice', 'practice'],
      skills: [],
      runs: [
        {run_id: 'tc-a', model: 'qwen3.8:27b', created: '2026-12-23T09:00:00Z', scores: '1010', outcomes: 'pwpw', settings_tag: 'q38-s', instructions_tag: 'i1'},
        {run_id: 'tc-b', model: 'qwen4:35b', created: '2026-12-23T08:00:00Z', scores: '1111', outcomes: 'pppp', settings_tag: 'q4-s', instructions_tag: 'i1'},
      ],
    },
    ...Array.from({length: 9}, (_, idx) => ({
      id: `extra-${idx + 1}`,
      suite: `openclaw-extra-${idx + 1}`,
      suite_version: `argos-openclaw-ability/extra-${idx + 1}/1.0.0`,
      item_ids: [`e${idx}-1`, `e${idx}-2`],
      item_categories: ['core', 'edge'],
      item_partitions: ['practice', 'practice'],
      skills: [],
      runs: [
        {run_id: `ea-${idx}`, model: 'qwen3.8:27b', created: `2026-12-22T0${idx}:00:00Z`, scores: '10', outcomes: 'pw', settings_tag: 'q38-s', instructions_tag: 'i1'},
        {run_id: `eb-${idx}`, model: 'qwen4:35b', created: `2026-12-21T0${idx}:00:00Z`, scores: '11', outcomes: 'pp', settings_tag: 'q4-s', instructions_tag: 'i1'},
      ],
    })),
  ];
  const parsed = api.sanitizeCompareData({groups});
  const q38 = api.buildModelReportCard(parsed, 'qwen3.8:27b');
  const q4 = api.buildModelReportCard(parsed, 'qwen4:35b');
  assert.equal(q38.suites.length, 12);
  assert.equal(q38.settingsDiffCount, 12);
  assert.match(q38.comparisonCaveat, /12 of 12 suites/i);
  assert.ok(q38.suites.every(s => !/^Re-run .* with matched settings/i.test(s.recommendation)));

  const dl = q38.suites.find(s => s.id === 'documents-long-100');
  assert.equal(dl.runCount, 2);
  assert.equal(q4.suites.find(s => s.id === 'documents-long-100').runCount, 1);
  assert.equal(dl.categoryDeltas.totalFrom, 24);
  assert.equal(dl.categoryDeltas.totalTo, 27);
  assert.deepEqual(
    [...dl.categoryDeltas.changed.map(c => `${c.label}:${c.from}->${c.to}`)],
    ['not_stated:4->6', 'quote:0->1'],
  );
  assert.deepEqual([...dl.categoryDeltas.unchanged.map(u => u.label)], ['answer', 'summary']);
  assert.match(dl.categoryDeltas.text, /24→27\/40 \(\+3\)/);
  assert.match(dl.categoryDeltas.text, /not_stated 4→6 \(\+2\)/);
  assert.match(dl.categoryDeltas.text, /quote 0→1 \(\+1\)/);
  assert.match(dl.categoryDeltas.text, /answer, summary unchanged/);
  assert.ok(!/caused|because|due to/i.test(dl.categoryDeltas.text));

  const mb = q38.suites.find(s => s.id === 'mission-budget-101');
  assert.equal(mb.singleSection, true);
  assert.doesNotMatch(mb.sectionNote, /highest/i);
  assert.match(mb.sectionNote, /Single category: json \(1\/2/);

  const tc = q38.suites.find(s => s.id === 'tied-cats-100');
  assert.equal(tc.allSectionsTied, true);
  assert.doesNotMatch(tc.sectionNote, /highest/i);
  assert.match(tc.sectionNote, /All 2 categories tied at 1\/2/);
});

test('formatTrendPointLabels adds time only for same-day runs', () => {
  const fnSlice = source.slice(source.indexOf('function formatTrendPointLabels('), source.indexOf('function renderTrendChart('));
  const formatTrendPointLabels = runInNewContext(`${fnSlice}\nformatTrendPointLabels`);
  const labels = [...formatTrendPointLabels([
    {created: '2026-12-22T14:00:00Z'},
    {created: '2026-12-23T14:00:00Z'},
    {created: '2026-12-23T16:30:00Z'},
  ])];
  assert.equal(labels.length, 3);
  assert.ok(!/:/.test(labels[0]), `single-run day should omit time: ${labels[0]}`);
  assert.ok(/:/.test(labels[1]) && /:/.test(labels[2]), `same-day runs must include time: ${labels.join(' | ')}`);
  assert.notEqual(labels[1], labels[2]);
});

test('buildModelReportCard distinguishes category vs suite-wide recurring practice misses', () => {
  // Mixed categories: 6 recurring practice misses span quote (2), answer (2), not_stated (2); quote is 8/10 missed latest.
  const ids = [
    ...Array.from({length: 10}, (_, i) => `q-${i + 1}`),
    ...Array.from({length: 10}, (_, i) => `a-${i + 1}`),
    ...Array.from({length: 10}, (_, i) => `n-${i + 1}`),
  ];
  const cats = [...Array(10).fill('quote'), ...Array(10).fill('answer'), ...Array(10).fill('not_stated')];
  const parts = Array(30).fill('practice');
  const mixedScoresLatest = '1100000000' + '1111111100' + '1111111100'; // quote 2/10 (8 missed), ans 8/10, ns 8/10
  const mixedScoresPrev   = '1111111100' + '1111111100' + '1111111100'; // recurring: q-9,10 + a-9,10 + n-9,10 = 6
  const allQuoteScores    = '1100000000' + '1111111111' + '1111111111'; // recurring: 8 in quote only
  const zeroInQuotePrev   = '1111111111' + '1111111100' + '1111111100'; // recurring: 4 in answer/not_stated, 0 in quote

  const makeGroup = (id, latest, prev, skills = []) => ({
    id,
    suite: 'openclaw-documents-long',
    suite_version: 'argos-openclaw-ability/documents-long/1.0.0',
    item_ids: ids,
    item_categories: cats,
    item_partitions: parts,
    skills,
    runs: [
      {run_id: `${id}-2`, model: 'qwen4:35b', created: '2026-12-23T12:00:00Z', scores: latest, outcomes: latest.replaceAll('1', 'p').replaceAll('0', 'w'), settings_tag: 's1', instructions_tag: 'i1'},
      {run_id: `${id}-1`, model: 'qwen4:35b', created: '2026-12-22T12:00:00Z', scores: prev, outcomes: prev.replaceAll('1', 'p').replaceAll('0', 'w'), settings_tag: 's1', instructions_tag: 'i1'},
    ],
  });

  const mixedCard = api.buildModelReportCard(api.sanitizeCompareData({groups: [makeGroup('mixed', mixedScoresLatest, mixedScoresPrev)]}), 'qwen4:35b');
  assert.equal(
    mixedCard.suites[0].recommendation,
    'Review quote misses in documents-long (8/10 missed in latest run; 2 recurring practice misses in quote, 6 suite-wide).',
  );

  const allInQuoteCard = api.buildModelReportCard(api.sanitizeCompareData({groups: [makeGroup('allq', allQuoteScores, allQuoteScores)]}), 'qwen4:35b');
  assert.equal(
    allInQuoteCard.suites[0].recommendation,
    'Review quote misses in documents-long (8/10 missed in latest run; 8 recurring practice misses in quote).',
  );

  const zeroInQuoteCard = api.buildModelReportCard(api.sanitizeCompareData({groups: [makeGroup('zeroq', mixedScoresLatest, zeroInQuotePrev)]}), 'qwen4:35b');
  assert.equal(
    zeroInQuoteCard.suites[0].recommendation,
    'Review quote misses in documents-long (8/10 missed in latest run; 4 recurring practice misses suite-wide).',
  );

  const skillCard = api.buildModelReportCard(api.sanitizeCompareData({
    groups: [makeGroup('sk', mixedScoresLatest, mixedScoresPrev, [
      {label: 'Direct citation', indices: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]},
      {label: 'Summary', indices: [10, 11, 12, 13, 14, 15, 16, 17, 18, 19]},
    ])],
  }), 'qwen4:35b');
  assert.equal(
    skillCard.suites[0].recommendation,
    'Review Direct citation misses in documents-long (8/10 missed in latest run; 6 recurring practice misses suite-wide).',
  );
});

test('buildFailureExplorer and recommendations never list or count unknown partitions as practice', () => {
  // 1. Live quick/challenge/standard/owner-recovery-decision shape: empty item_partitions.
  const emptyPartGroup = api.sanitizeCompareData({
    groups: [{
      id: 'quick-empty-part',
      suite: 'openclaw-quick',
      suite_version: 'argos-openclaw-ability/quick/1.0.0',
      item_ids: ['qk-unk-01', 'qk-unk-02', 'qk-unk-03', 'qk-unk-04'],
      item_categories: ['logic', 'logic', 'json', 'json'],
      item_partitions: ['', '', '', ''],
      skills: [],
      runs: [
        {run_id: 'qk-2', model: 'qwen3.8:27b', created: '2026-12-23T12:00:00Z', scores: '0010', outcomes: 'wwpw', settings_tag: 's1', instructions_tag: 'i1'},
        {run_id: 'qk-1', model: 'qwen3.8:27b', created: '2026-12-22T12:00:00Z', scores: '0110', outcomes: 'wppw', settings_tag: 's1', instructions_tag: 'i1'},
      ],
    }],
  });
  const expEmpty = api.buildFailureExplorer(emptyPartGroup.groups[0], 'qwen3.8:27b');
  assert.equal(expEmpty.mode, 'series');
  assert.equal(expEmpty.recurring.length, 0);
  assert.equal(expEmpty.changed.length, 0);
  assert.deepEqual({...expEmpty.heldout}, {recurring: 0, changed: 0, latest: 0});
  assert.deepEqual({...expEmpty.unknown}, {recurring: 2, changed: 1, latest: 0}); // qk-unk-01,04 recurring; qk-unk-02 changed
  const serializedEmpty = JSON.stringify(expEmpty);
  for (const hiddenId of ['qk-unk-01', 'qk-unk-02', 'qk-unk-03', 'qk-unk-04']) {
    assert.ok(!serializedEmpty.includes(hiddenId), `unknown-partition ID leaked: ${hiddenId}`);
  }
  const cardEmpty = api.buildModelReportCard(emptyPartGroup, 'qwen3.8:27b');
  assert.equal(cardEmpty.suites[0].recurringPracticeCount, 0);
  assert.doesNotMatch(cardEmpty.suites[0].recommendation, /recurring practice/i);

  // 2. Mixed practice + heldout + empty + other partition through sanitizeCompareData.
  const mixedPartGroup = api.sanitizeCompareData({
    groups: [{
      id: 'mixed-part',
      suite: 'openclaw-challenge',
      suite_version: 'argos-openclaw-ability/challenge/1.0.0',
      item_ids: ['pr-ok-1', 'pr-ok-2', '', 'unk-empty-1', 'unk-other-1'],
      item_categories: ['logic', 'logic', 'logic', 'logic', 'logic'],
      item_partitions: ['practice', 'practice', 'heldout', '', 'staging'],
      skills: [],
      runs: [
        {run_id: 'mp-2', model: 'qwen4:35b', created: '2026-12-23T12:00:00Z', scores: '00000', outcomes: 'wwwww', settings_tag: 's1', instructions_tag: 'i1'},
        {run_id: 'mp-1', model: 'qwen4:35b', created: '2026-12-22T12:00:00Z', scores: '01000', outcomes: 'wpwww', settings_tag: 's1', instructions_tag: 'i1'},
      ],
    }],
  });
  const expMixed = api.buildFailureExplorer(mixedPartGroup.groups[0], 'qwen4:35b');
  assert.deepEqual([...expMixed.recurring.map(i => i.item_id)], ['pr-ok-1']);
  assert.deepEqual([...expMixed.changed.map(i => i.item_id)], ['pr-ok-2']);
  assert.deepEqual({...expMixed.heldout}, {recurring: 1, changed: 0, latest: 0});
  assert.deepEqual({...expMixed.unknown}, {recurring: 2, changed: 0, latest: 0}); // empty, staging
  const serializedMixed = JSON.stringify(expMixed);
  for (const leaked of ['unk-empty-1', 'unk-other-1']) {
    assert.ok(!serializedMixed.includes(leaked), `unverified ID leaked: ${leaked}`);
  }
  const cardMixed = api.buildModelReportCard(mixedPartGroup, 'qwen4:35b');
  assert.equal(cardMixed.suites[0].recurringPracticeCount, 1);
  assert.match(cardMixed.suites[0].recommendation, /1 recurring practice miss in logic/);

  // 3. Defense-in-depth directly on buildFailureExplorer: practice with empty or unsafe ID stays aggregate-only.
  const directExp = api.buildFailureExplorer({
    id: 'direct-unsafe',
    item_ids: ['', 'bad id!', 'pr-safe'],
    item_categories: ['logic', 'logic', 'logic'],
    item_partitions: ['practice', 'practice', 'practice'],
    runs: [
      {run_id: 'd-1', model: 'qwen4:35b', created: '2026-12-23T12:00:00Z', scores: '000', outcomes: 'www', settings_tag: 's1', instructions_tag: 'i1'},
    ],
  }, 'qwen4:35b');
  assert.deepEqual([...directExp.latestMisses.map(i => i.item_id)], ['pr-safe']);
  assert.deepEqual({...directExp.unknown}, {recurring: 0, changed: 0, latest: 2});
  assert.ok(!JSON.stringify(directExp).includes('bad id!'));
});

test('safe preserves full 256-char model tags without silent truncation at 160 chars', () => {
  const longTag = 'community/' + 'a'.repeat(180) + ':35b-a3b-q4_K_M';
  assert.equal(api.safe(longTag), longTag);
});

test('campaign strip, answered shares and earlier runs say only what the counts support', () => {
  const slice = source.slice(source.indexOf('// Where a campaign is, from counts'), source.indexOf('function renderCampaign('))
    + source.slice(source.indexOf('// Shares of the answered questions'), source.indexOf('function announceWatch('))
    + source.slice(source.indexOf('function formatApproxLeft('), source.indexOf('function activityTestKey('));
  const live = runInNewContext(`const isCount = value => Number.isInteger(value) && value >= 0;\n${slice}\n({campaignProgress, answeredShares, earlierRunsText})`);
  const plain = value => JSON.parse(JSON.stringify(value));
  assert.deepEqual(plain(live.campaignProgress({run: 2, runs: 3, completed: 6, total: 24, changed: true, seconds_left: 3600})), {
    line: 'Run 2 of up to 3: testing a change Argos made to its own instructions', fills: [1, .25, 0],
    left: 'About 60 minutes left for the whole campaign. It can end sooner.'});
  const early = live.campaignProgress({run: 1, runs: 6, completed: null, total: null, changed: false, seconds_left: null});
  assert.equal(early.left, '');
  assert.match(early.line, /measuring before Argos changes anything/);
  for (const odd of [null, {}, {run: 0, runs: 6}, {run: 7, runs: 6}, {run: 2, runs: null}]) assert.equal(live.campaignProgress(odd), null);

  assert.deepEqual(plain(live.answeredShares({done: 10, graded: 8, correct: 6})), {right: 60, graded: 80});
  for (const unknown of [{done: 0, graded: 0, correct: 0}, {done: 5, graded: null, correct: 3}, {done: 5, graded: 3, correct: 4}, {done: 3, graded: 5, correct: 4}]) {
    assert.deepEqual(plain(live.answeredShares(unknown)), {right: 100, graded: 100});
  }

  const line = {total: 24, points: [{correct: 14}, {correct: null}, {correct: 18}]};
  assert.equal(live.earlierRunsText({total: 24}, line), 'The 2 runs before this one finished with 14 to 18 of 24.');
  assert.equal(live.earlierRunsText({total: 24}, {total: 24, points: [{correct: 18}]}), 'The run before this one finished with 18 of 24.');
  assert.equal(live.earlierRunsText({total: 10}, line), '', 'a different question count is not comparable');
  assert.equal(live.earlierRunsText({total: 24}, null), '');
});
