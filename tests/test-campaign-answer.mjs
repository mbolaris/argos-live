import {readFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {runInNewContext} from 'node:vm';
import test from 'node:test';

const read = name => readFileSync(new URL('../runtime/argoslive/web/static/' + name, import.meta.url), 'utf8');
const shared = read('workspace.js');
const {measureTry} = runInNewContext(shared.slice(shared.indexOf('  function parseCount('), shared.indexOf('  function withToken(')) + '\n({measureTry})');
const app = read('app.js');
const answer = runInNewContext(app.slice(app.indexOf('const UPDATE_CHECK'), app.indexOf('function renderImproveHistory(')) + '\ncampaignAnswer', {
  suiteName: raw => raw.includes('long-jobs') ? 'Long jobs' : 'Quick check', window: {argosWorkspace: {measureTry}}});
const runs = practice => practice.map(n => ({practice: n, practice_total: 16}));
const tried = (patch = {}, verdict = 'restored') => ({verdict, suite: 'argos-openclaw-ability/long-jobs/1.3.0',
  keep_check: {compare: 'totals', before: runs([10, 9, 11]), after: runs([10, 9, 13]), practice_needed: 38, practice_met: false, heldout_met: true, ...patch}});
const update = {available: true, active: false, phase: 'completed', result: {owner_task: 'Runtime update health check only. One run.', measurement_suite: 'quick',
  campaign: {outcome: 'no_room_for_a_gain', audit_status: 'verified', change_room: {best: 20, needed: 22, total: 20}}}};

test('an update check never stands in for the last change Argos tried', () => {
  assert.equal(answer(update, tried()), 'The last change Argos tried, on Long jobs, scored 32 of 48. It needed 38, so the old instructions went back. ' +
    'An update has run its own short check since, which passed.');
  assert.match(answer(update, tried({practice_met: true}, 'kept')), /32 of 48, which was enough to keep it\./);
  assert.match(answer(update, tried({practice_met: true, heldout_met: false})), /did worse on the held-out questions, so the old instructions went back/);
  assert.match(answer({...update, phase: 'failed'}, tried()), /which stopped early\. Its details below say where\.$/);
});

test('an empty history and one that did not load are told apart', () => {
  assert.match(answer(update, {}), /^Argos has not measured a change of its own yet\./);
  assert.equal(answer(update, null), 'The last run was an update’s own short check, which passed.');
});

test('a real campaign still speaks for itself', () => {
  const real = {...update, result: {...update.result, owner_task: 'Get better at long jobs.', measurement_suite: 'long-jobs',
    campaign: {outcome: 'restored', audit_status: 'verified', change_room: {best: 30, needed: 38, total: 48}}}};
  assert.equal(answer(real, tried()), 'Last time, Argos tried a change on Long jobs, then put its old instructions back. It scored 30 of 48 before the change, and needed 38 to keep it.');
  assert.match(answer({...real, active: true}, null), /^A campaign is running now\./);
});
