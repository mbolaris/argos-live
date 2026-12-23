import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/monitor.js', import.meta.url), 'utf8');
const helpers = [
  source.slice(source.indexOf('const safe ='), source.indexOf('const byId =')),
  source.slice(source.indexOf('const clockScopes ='), source.indexOf('async function api(')),
].join('\n');
const api = runInNewContext(`${helpers}\n({ safe, safeId, createEtaTracker, updateEtaTracker, formatScoreFields, summarizeTroubleSpots })`);

test('updateEtaTracker estimates conservatively only for consistent same-scope progress and suppresses bad inputs', () => {
  const tracker = api.createEtaTracker();
  const base = {
    kind: 'campaign', title: 'challenge', stage: 'evaluation-question',
    model: 'qwen4:9b-q8_0', state: 'running', completed: 4, total: 20, elapsed_seconds: 900,
  };

  // First sample gathers baseline — ignores inflated full-campaign elapsed_seconds.
  assert.equal(api.updateEtaTracker(tracker, base, 1000).text, '—');
  assert.equal(api.updateEtaTracker(tracker, {...base, completed: 6}, 11000).text, '—');
  // Third sample -> 2 advances over 20s, consistent 5 s/item, 12 remaining (~60s).
  const est = api.updateEtaTracker(tracker, {...base, completed: 8}, 21000);
  assert.match(est.text, /\(est\.\)/);
  assert.ok(!est.text.includes('2700'));

  // Scope change (model changed) resets samples and suppresses ETA.
  assert.equal(api.updateEtaTracker(tracker, {...base, model: 'qwen4:35b-a3b-q4_K_M', completed: 9}, 26000).text, '—');

  // Speed stage, conflict, paused, cancelling, and missing total all suppress ETA.
  assert.equal(api.updateEtaTracker(tracker, {...base, stage: 'speed:short', completed: 2, total: 6}, 31000).text, '—');
  assert.equal(api.updateEtaTracker(tracker, base, 36000, {hasConflict: true}).text, '—');
  assert.equal(api.updateEtaTracker(tracker, {...base, state: 'paused'}, 41000).text, '—');
  assert.equal(api.updateEtaTracker(tracker, {...base, state: 'cancelling'}, 46000).text, '—');
  assert.equal(api.updateEtaTracker(tracker, {...base, total: null}, 51000).text, '—');

  // Inconsistent pace (1s/item then 10s/item) suppresses ETA.
  const noisy = api.createEtaTracker();
  api.updateEtaTracker(noisy, {...base, completed: 0}, 0);
  api.updateEtaTracker(noisy, {...base, completed: 10}, 10000);
  const varied = api.updateEtaTracker(noisy, {...base, completed: 11}, 20000);
  assert.equal(varied.text, '—');
  assert.ok(varied.note.toLowerCase().includes('varied'));
});

test('formatScoreFields separates completed, graded, and correct and distinguishes missing from zero', () => {
  const split = api.formatScoreFields({
    stage: 'evaluation-question', completed: 12, total: 20, scored_total: 10, correct: 8,
  });
  assert.equal(split.completedText, '12 / 20 items');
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

test('summarizeTroubleSpots shows only evidenced safe IDs/categories/aggregates and drops prompts or answers', () => {
  const aggregateOnly = api.summarizeTroubleSpots({
    stage: 'ability:quick', scored_total: 10, correct: 8,
  });
  assert.equal(aggregateOnly.visible, true);
  assert.equal(aggregateOnly.state, 'misses');
  assert.equal(aggregateOnly.summary, '2 missed of 10 graded');
  assert.ok(aggregateOnly.note.includes('not included in this watch snapshot'));

  const withItems = api.summarizeTroubleSpots({
    stage: 'ability:quick', scored_total: 10, correct: 8,
    missed_items: [
      {item_id: 'challenge-04', category: 'numeric', prompt: 'SECRET PROMPT', answer: 'SECRET ANSWER'},
      {item_id: 'this is definitely a raw prompt sentence with spaces', category: 'numeric'},
      {item_id: 'challenge-07', category: 'logic'},
    ],
  });
  assert.equal(withItems.items.length, 2);
  assert.deepEqual([...withItems.items], ['challenge-04 · numeric', 'challenge-07 · logic']);
  assert.ok(!JSON.stringify(withItems).includes('SECRET'));
  assert.equal(withItems.categories[0].category, 'numeric');
  assert.equal(withItems.categories[0].count, 2);

  const clean = api.summarizeTroubleSpots({stage: 'ability:quick', scored_total: 5, correct: 5});
  assert.equal(clean.visible, true);
  assert.equal(clean.state, 'clean');
  assert.equal(clean.summary, '0 missed of 5 graded');

  const missing = api.summarizeTroubleSpots({stage: 'ability:quick', scored_total: null, correct: null});
  assert.equal(missing.visible, false);

  const singleCatOnly = api.summarizeTroubleSpots({stage: 'ability:quick', missed_categories: {numeric: 1}});
  assert.equal(singleCatOnly.summary, '1 missed item reported');
});

test('safe preserves full 256-char model tags without silent truncation at 160 chars', () => {
  const longTag = 'community/' + 'a'.repeat(180) + ':35b-a3b-q4_K_M';
  assert.equal(api.safe(longTag), longTag);
});
