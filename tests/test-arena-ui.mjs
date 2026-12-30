import { readFileSync } from 'node:fs';
import { strict as assert } from 'node:assert';
import { runInNewContext } from 'node:vm';
import test from 'node:test';

const source = readFileSync(new URL('../runtime/argoslive/web/static/arena.js', import.meta.url), 'utf8');
const helpersSlice = source.slice(
  source.indexOf('  // Pure comparison, settings, and failure-pattern helpers'),
  source.indexOf('  function applySpotlight()'),
);
const reviewLabelsSlice = source.slice(
  source.indexOf('  const REVIEW_LABELS = {'),
  source.indexOf('  const REVIEW_PILL = {'),
);
const api = runInNewContext(
  `${reviewLabelsSlice}\n${helpersSlice}\n({ isKnownNum, runDenominator, runPassInfo, finishedOnlyText, summarizeSuiteSettings, suiteMetaNote, formatDenomScope, formatPerModelSettings, summarizeFailurePatterns, summarizeRepeatModel, formatMatrixRowMeta, standings, standingsText, secondsText, suiteHowText, suiteHeadline, limitText })`,
);

test('summarizeSuiteSettings never promotes first model settings when mixed or partially unrecorded', () => {
  const rows = [
    {
      model: 'muse', model_name: 'Muse Glimmer 1.5', suite_kind: 'agent', total: 10, completed: 10,
      settings: {ctx_verified: 65536, max_tokens: 16384, timeout_s: 600, harness: 'OpenClaw'},
      review: {kind: 'human', total: 10, passed: 8, ungraded: false, order: 'Pass 1 order'},
    },
    {
      model: 'q4', model_name: 'Qwen4 35B-A3B', suite_kind: 'agent', total: 10, completed: 10,
      settings: {ctx: 32768, max_tokens: 8192, timeout_s: 300, harness: 'OpenClaw'},
      review: {kind: 'provisional-assistant', total: 8, passed: 6, ungraded: false, order: 'Reverse order'},
    },
    {
      model: 'q38', model_name: 'Qwen3.8 27B', suite_kind: 'agent', total: 10, completed: 10,
      settings: {},
      review: null,
    },
  ];
  const s = api.summarizeSuiteSettings(rows);
  assert.equal(s.mixed, true);
  assert.equal(s.ctx.state, 'mixed');
  assert.equal(s.ctx.label, 'mixed');
  assert.equal(s.ctxAnyUnverified, true);
  assert.equal(s.maxTokens.state, 'mixed');
  assert.equal(s.timeout.state, 'mixed');
  assert.equal(s.review.state, 'mixed');
  assert.equal(s.denom.state, 'mixed');
  assert.equal(s.order.state, 'mixed');
  assert.equal(s.hasReviewMismatch, true);
  assert.equal(s.hasDenomMismatch, true);
  assert.ok(api.formatPerModelSettings(rows[1]).includes('32,768 tokens of context (planned, not checked)'));
  assert.ok(api.formatPerModelSettings(rows[2]).includes('context not recorded'));

  const matrixMeta = api.formatMatrixRowMeta({total: 10, kind: 'agent', byModel: {muse: rows[0], q4: rows[1]}});
  assert.equal(matrixMeta.hasCaveat, true);
  assert.ok(matrixMeta.text.includes('graded in different ways'));
  assert.ok(matrixMeta.text.includes('different question counts'));
  assert.ok(matrixMeta.text.includes('settings differ'));
});

test('summarizeSuiteSettings marks partial settings without claiming uniform coverage', () => {
  const rows = [
    {
      model: 'muse', total: 10, completed: 10, suite_kind: 'direct',
      settings: {ctx_verified: 32768, max_tokens: 4096, timeout_s: 120},
      review: {kind: 'human', total: 10, passed: 9, ungraded: false},
    },
    {
      model: 'q4', total: 10, completed: 10, suite_kind: 'direct',
      settings: {},
      review: {kind: 'human', total: 10, passed: 8, ungraded: false},
    },
  ];
  const s = api.summarizeSuiteSettings(rows);
  assert.equal(s.mixed, false);
  assert.equal(s.partial, true);
  assert.equal(s.ctx.state, 'partial');
  assert.equal(s.ctx.missingCount, 1);
  assert.equal(s.maxTokens.state, 'partial');
  assert.equal(s.timeout.state, 'partial');
});

test('summarizeFailurePatterns separates graded misses, safety flags, and technical issues and preserves unknown vs zero', () => {
  const unknownRow = {
    completed: 10, total: 10, timeouts: null, cutoffs: null, run_errors: null, run_issues: null, overlaps: null,
    review: {passed: 7, total: 10, ungraded: false, partial: null, fail: null, critical: null, safety_flags: null, citation_flags: null},
  };
  const unk = api.summarizeFailurePatterns(unknownRow);
  assert.equal(unk.graded.text, '3 missed');
  assert.equal(unk.safety.text, 'Not checked');
  assert.equal(unk.tech.text, 'Unknown');
  assert.equal(unk.safety.chips.length, 0);
  assert.equal(unk.tech.chips.length, 0);

  const evidencedRow = {
    completed: 10, total: 10, timeouts: 1, cutoffs: 1, run_errors: 0, run_issues: 2, overlaps: 1,
    review: {passed: 5, total: 10, ungraded: false, partial: 1, fail: 2, critical: 1, safety_flags: null, citation_flags: 0},
  };
  const ev = api.summarizeFailurePatterns(evidencedRow);
  assert.deepEqual([...ev.graded.chips.map(c => c.label)], ['1 partly right', '2 wrong', '2 other missed']);
  assert.deepEqual([...ev.safety.chips.map(c => c.label)], ['1 critical']);
  assert.ok(ev.safety.text.includes('rest not checked'));
  assert.deepEqual([...ev.tech.chips.map(c => c.label)], ['1 ran out of time', '1 cut off', '1 while another model ran']);

  const cleanRow = {
    completed: 10, total: 10, timeouts: 0, cutoffs: 0, run_errors: 0, run_issues: 0, overlaps: 0,
    review: {passed: 10, total: 10, ungraded: false, partial: 0, fail: 0, critical: 0, safety_flags: 0, citation_flags: 0},
  };
  const clean = api.summarizeFailurePatterns(cleanRow);
  assert.equal(clean.graded.text, 'None');
  assert.equal(clean.safety.text, 'None');
  assert.equal(clean.tech.text, 'None');
  assert.equal(clean.safety.chips.length, 0);
  assert.equal(clean.tech.chips.length, 0);
});

test('summarizeRepeatModel keeps comparability caveats explicit and avoids inventing missing medians', () => {
  const comparable = api.summarizeRepeatModel({
    before_pass: 7, before_total: 10, after_pass: 9, after_total: 10,
    comparable: true, delta: 2, before_median_s: 12.5, after_median_s: 14,
    before_critical: 0, after_critical: 0, before_safety_flags: 1, after_safety_flags: 0,
    before_review_kind: 'human', after_review_kind: 'human',
  });
  assert.equal(comparable.delta, 2);
  assert.equal(comparable.caveat, '');
  assert.equal(comparable.latencyText, 'Usual time 13 s → 14 s');
  assert.equal(comparable.critText, 'Critical failures 0 → 0');
  assert.equal(comparable.safeText, 'Safety flags 1 → 0');

  const incomparable = api.summarizeRepeatModel({
    before_pass: 9, before_total: 10, after_pass: 2, after_total: 2,
    comparable: false, delta: -7, before_median_s: 10, after_median_s: null,
    before_critical: null, after_critical: null, before_safety_flags: null, after_safety_flags: null,
    before_review_kind: 'human', after_review_kind: 'provisional-assistant',
    incomparable_reasons: ['context differs (65536 vs 32768)', 'denominators differ (10/10 vs 2/10)'],
  });
  assert.equal(incomparable.delta, null);
  assert.equal(incomparable.latencyText, 'Usual time 10 s → not recorded');
  assert.equal(incomparable.critText, 'Critical failures not checked');
  assert.equal(incomparable.safeText, '');
  assert.equal(incomparable.reviewText, 'Graded by a person → Graded by an AI assistant');
  assert.ok(incomparable.caveat.includes('context differs (65536 vs 32768)'));
  assert.ok(incomparable.caveat.includes('denominators differ (10/10 vs 2/10)'));
});

test('isKnownNum rejects blank strings, arrays, booleans, and non-finite values', () => {
  for (const bad of ['', '   ', [], [1], {}, true, false, null, undefined, NaN, Infinity]) {
    assert.equal(api.isKnownNum(bad), false, `expected false for ${JSON.stringify(bad)}`);
  }
  for (const good of [0, '0', 12.5, ' 42 ']) {
    assert.equal(api.isKnownNum(good), true, `expected true for ${JSON.stringify(good)}`);
  }
});

test('runDenominator matches actual score denominator and marks partial automatic runs provisional', () => {
  const partialAuto = {completed: 5, total: 10, auto_pass: 4, review: null};
  const info = api.runPassInfo(partialAuto);
  assert.equal(api.runDenominator(partialAuto), 5);
  assert.equal(info.denom, 5);
  assert.equal(info.expected, 10);
  assert.equal(info.isPartialAuto, true);
  assert.equal(info.isPartialScore, true);

  const fullAuto = {completed: 10, total: 10, auto_pass: 9, review: null};
  const s = api.summarizeSuiteSettings([partialAuto, fullAuto]);
  assert.equal(s.hasDenomMismatch, true);
  assert.equal(s.denom.state, 'mixed');
  assert.equal(s.expected.state, 'shared');
});

test('partial technical reporting never renders None', () => {
  const onlyTimeoutZero = {
    completed: 10, total: 10, timeouts: 0, cutoffs: null, run_errors: null, run_issues: null, overlaps: null,
    review: {passed: 8, total: 10, ungraded: false, partial: 0, fail: 2, critical: 0, safety_flags: 0, citation_flags: 0},
  };
  const res = api.summarizeFailurePatterns(onlyTimeoutZero);
  assert.equal(res.tech.text, '0 ran out of time · rest not recorded');
  assert.notEqual(res.tech.text, 'None');
  assert.equal(res.tech.tone, '');

  const noOverlapKnown = {
    completed: 10, total: 10, timeouts: 0, cutoffs: 0, run_errors: 0, run_issues: 0, overlaps: null,
    review: {passed: 10, total: 10, ungraded: false},
  };
  const res2 = api.summarizeFailurePatterns(noOverlapKnown);
  assert.equal(res2.tech.text, 'None recorded');
  assert.notEqual(res2.tech.text, 'None');

  const partialTimeoutIssue = {
    completed: 10, total: 10, timeouts: 1, cutoffs: null, run_errors: null, run_issues: null, overlaps: null,
    review: {passed: 8, total: 10, ungraded: false},
  };
  assert.ok(api.summarizeFailurePatterns(partialTimeoutIssue).tech.text.includes('rest not recorded'));
});

test('finishedOnlyText omits misleading percentage when passed > finished', () => {
  assert.equal(
    api.finishedOnlyText({passed: 12, finished: 10, denom: 12}),
    '2 unfinished',
  );
  assert.equal(
    api.finishedOnlyText({passed: 8, finished: 10, denom: 12}),
    'Counting finished answers only: 8 of 10 (80%). 2 did not finish.',
  );
  assert.equal(api.finishedOnlyText({passed: 10, finished: 10, denom: 10}), '');
});

test('suiteMetaNote avoids verified claim when missing, unverified, single-model, or partial', () => {
  const missingRows = [
    {completed: 32, total: 32, settings: {}, review: {total: 32, passed: 20, ungraded: false, kind: 'human'}},
    {completed: 32, total: 32, settings: {}, review: {total: 32, passed: 18, ungraded: false, kind: 'human'}},
  ];
  const missingSummary = api.summarizeSuiteSettings(missingRows);
  assert.equal(api.suiteMetaNote(missingSummary, 2), 'The settings were not recorded, so they may have differed.');
  assert.deepEqual({...api.formatDenomScope(missingSummary)}, {label: '32 questions', warn: false});

  const subsetRows = [
    {completed: 24, total: 32, settings: {ctx_verified: 65536, max_tokens: 16384, timeout_s: 600}, review: {total: 24, passed: 18, ungraded: false, kind: 'human'}},
    {completed: 24, total: 32, settings: {ctx_verified: 65536, max_tokens: 16384, timeout_s: 600}, review: {total: 24, passed: 19, ungraded: false, kind: 'human'}},
  ];
  assert.deepEqual({...api.formatDenomScope(api.summarizeSuiteSettings(subsetRows))}, {label: 'Only 24 of 32 questions graded', warn: true});

  const unverifiedRows = [
    {completed: 10, total: 10, settings: {ctx: 65536, max_tokens: 4096, timeout_s: 120}, review: null, auto_pass: 9},
    {completed: 10, total: 10, settings: {ctx: 65536, max_tokens: 4096, timeout_s: 120}, review: null, auto_pass: 8},
  ];
  const unvNote = api.suiteMetaNote(api.summarizeSuiteSettings(unverifiedRows), 2);
  assert.ok(!/\bverified\b/i.test(unvNote));
  assert.ok(unvNote.includes('not recorded or not checked'));

  const singleRow = [
    {completed: 12, total: 12, settings: {ctx_verified: 65536, max_tokens: 4096, timeout_s: 120}, review: {total: 12, ungraded: true, kind: 'human'}},
  ];
  const singleNote = api.suiteMetaNote(api.summarizeSuiteSettings(singleRow), 1);
  assert.equal(singleNote, 'Only one model has taken this test.');

  const matchedRows = [
    {completed: 10, total: 10, settings: {ctx_verified: 65536, max_tokens: 4096, timeout_s: 120}, review: {total: 10, passed: 9, ungraded: false, kind: 'human'}},
    {completed: 10, total: 10, settings: {ctx_verified: 65536, max_tokens: 4096, timeout_s: 120}, review: {total: 10, passed: 8, ungraded: false, kind: 'human'}},
  ];
  assert.equal(api.suiteMetaNote(api.summarizeSuiteSettings(matchedRows), 2), '');
});

test('standings count only tests every model finished and had graded on the same questions', () => {
  const run = (passed, total, median_s, more = {}) => ({completed: total, finished: total, total, median_s, review: {passed, total, kind: 'provisional-assistant'}, ...more});
  const tests = [
    {suite: 'math', byModel: {a: run(8, 10, 5), b: run(9, 10, 40)}},
    {suite: 'tied', byModel: {a: run(6, 6, 3), b: run(6, 6, 20)}},
    {suite: 'missing', byModel: {a: run(9, 10, 5)}},
    {suite: 'ungraded', byModel: {a: run(9, 10, 5), b: {...run(1, 10, 5), review: {ungraded: true, total: 10}}}},
    {suite: 'subset', byModel: {a: run(9, 10, 5), b: {...run(5, 5, 5), total: 10, completed: 10}}},
    {suite: 'other-count', byModel: {a: run(9, 10, 5), b: run(19, 20, 5)}},
  ];
  const found = JSON.parse(JSON.stringify(api.standings(tests, ['a', 'b'])));
  assert.deepEqual(found, {graded: 2, timed: 2, top: {a: 1, b: 2}, fastest: {a: 2}, topOf: {math: ['b'], tied: []}});
  const names = {a: 'Alpha', b: 'Beta'};
  assert.equal(api.standingsText(found, key => names[key]), 'Beta had the top score on 2 of 2 graded tests, counting ties. Alpha was fastest on all 2.');
  assert.equal(api.standingsText(api.standings(tests.slice(2), ['a', 'b']), key => names[key]), '');
  const even = api.standings([tests[1]], ['a', 'b']);
  assert.ok(api.standingsText(even, key => names[key]).startsWith('Alpha and Beta each had the top score on 1 of 1 graded test, counting ties.'));
});

test('standings without times leave speed out', () => {
  const run = passed => ({completed: 10, finished: 10, total: 10, review: {passed, total: 10}});
  assert.equal(api.standingsText(api.standings([{suite: 'x', byModel: {a: run(1), b: run(2)}}], ['a', 'b']), key => key),
    'b had the top score on 1 of 1 graded test, counting ties.');
  assert.equal(api.secondsText(2.85), '2.9 s');
  assert.equal(api.secondsText(77.67), '78 s');
});

test('one test in detail states only shared settings, and names a winner only when scores can be compared', () => {
  const run = (model, passed, median_s, more = {}) => ({model, suite_kind: 'agent', completed: 10, finished: 10, total: 10, median_s,
    settings: {ctx_verified: 65536, max_tokens: 16384, timeout_s: 600}, review: {kind: 'provisional-assistant', total: 10, passed, critical: 0}, ...more});
  const name = key => ({a: 'Alpha', b: 'Beta', c: 'Gamma'})[key];
  const how = rows => api.suiteHowText(api.summarizeSuiteSettings(rows), 'Graded by an AI assistant');

  const clear = [run('a', 9, 5), run('b', 7, 20, {review: {kind: 'provisional-assistant', total: 10, passed: 7, critical: 2}})];
  assert.equal(api.suiteHeadline(clear, name), 'Alpha got the most right: 9 of 10. It was also fastest, usually 5.0 s an answer. Beta had 2 critical failures.');
  assert.equal(how(clear), '10 questions, through the assistant. Each answer could take up to 16,384 tokens and 10 minutes, with 65,536 tokens of context. Graded by an AI assistant.');
  assert.equal(api.suiteHeadline([run('a', 8, 5), run('b', 8, 4), run('c', 8, 9)], name), 'All three got 8 of 10. Beta was fastest, usually 4.0 s an answer.');
  assert.equal(api.suiteHeadline([run('a', 9, 5), run('b', 9, 4), run('c', 8, 9)], name), 'Alpha and Beta tied for the most right: 9 of 10. Beta was fastest, usually 4.0 s an answer.');

  // A run on half the questions has no place in a ranking, and one model cannot win alone.
  assert.equal(api.suiteHeadline([run('a', 9, 5), run('b', 5, 4, {review: {kind: 'human', total: 5, passed: 5}})], name), '');
  assert.equal(api.suiteHeadline([run('a', 9, 5)], name), '');
  assert.equal(api.suiteHeadline(['a', 'b'].map(key => run(key, null, 5, {review: {ungraded: true, total: 10}})), name), 'These answers have not been scored.');

  assert.equal(api.suiteHeadline([run('a', 9, 5), run('b', 4, 4, {review: {kind: 'human', total: 5, passed: 4, critical: 1}})], name), 'Beta had 1 critical failure.');

  const differ = [run('a', 9, 5), run('b', 7, 20, {settings: {ctx: 32768, max_tokens: 8192, timeout_s: 600}})];
  assert.equal(how(differ), '10 questions, through the assistant. Each answer could take up to 10 minutes. Graded by an AI assistant.');
  assert.ok(api.suiteMetaNote(api.summarizeSuiteSettings(differ), 2).includes('compare with care'));
  assert.equal(how([run('a', 9, 5, {settings: {}}), run('b', 7, 20, {settings: {}})]), '10 questions, through the assistant. Graded by an AI assistant.');
  assert.equal(api.limitText(90), '90 seconds');
  assert.equal(api.limitText(630), '10.5 minutes');
});
