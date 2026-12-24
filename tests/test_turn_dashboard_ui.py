"""Offline tests for harder-practice per-turn diagnostics in app.js."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import shutil
import subprocess
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent
APP_JS = REPO_ROOT / "runtime" / "argoslive" / "web" / "static" / "app.js"
STYLE_CSS = REPO_ROOT / "runtime" / "argoslive" / "web" / "static" / "style.css"


class TurnDashboardUITests(unittest.TestCase):
    def test_python_311_syntax_compatible(self) -> None:
        ast.parse(
            Path(__file__).read_text(encoding="utf-8"),
            filename=str(Path(__file__)),
            feature_version=(3, 11),
        )

    def test_app_js_syntax_and_safe_dom_only(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        proc = subprocess.run(
            [node, "--check", str(APP_JS)],
            capture_output=True, text=True, encoding="utf-8", check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

        src = APP_JS.read_text(encoding="utf-8")
        start = src.index("const TURN_DIAG_OUTCOMES =")
        end = src.index("function renderAutoClimb()")
        block = src[start:end]
        for forbidden in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "Function("):
            self.assertNotIn(forbidden, block)

        css = STYLE_CSS.read_text(encoding="utf-8")
        for selector in (
            ".hp-turn-diag",
            ".hp-turn-diag-summary",
            ".hp-turn-diag-metrics",
            ".hp-turn-diag-note",
            ".hp-turn-diag-scroll",
            ".hp-turn-diag-table",
            ".hp-diag-outcome.exact",
            ".hp-diag-outcome.empty",
            "overscroll-behavior-x: contain",
            "min-width: 0; max-width: 100%",
        ):
            self.assertIn(selector, css)

    def test_validators_and_formatters_do_not_infer_unknowns(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        src = APP_JS.read_text(encoding="utf-8")
        start = src.index("const TURN_DIAG_OUTCOMES =")
        end = src.index("function renderAutoClimb()")
        snippet = src[start:end]

        script = snippet + "\n" + r"""
const sample = {
  turn_diagnostics: [
    // Exact, single call, reported elapsed, retries=0, not exhausted reported (null)
    { task_id: 'ex-ar-01', outcome: 'exact', calls: 1, last_tokens: 180, total_tokens: 180,
      retries: 0, reason: null, recovery_ms: null, elapsed_seconds: 4.25, exhausted: null,
      raw_reply: 'CANARY_RAW_REPLY', prompt: 'CANARY_PROMPT' },
    // Empty, 2 calls, retries=null (MUST NOT infer 1), reason=null, exhausted=true
    { task_id: 'ex-rp-03', outcome: 'empty', calls: 2, last_tokens: 4096, total_tokens: 8184,
      retries: null, reason: null, recovery_ms: null, elapsed_seconds: 45.2, exhausted: true },
    // Malformed, confirmed retry=1 reasoning_only, failed recovery_ms=1250, exhausted=false (must become null!)
    { task_id: 'ex-ar-06', outcome: 'malformed', calls: 2, last_tokens: 4096, total_tokens: 6000,
      retries: 1, reason: 'reasoning_only', recovery_ms: 1250, elapsed_seconds: null, exhausted: false },
    // Incorrect, partial/inconsistent tokens (total < last -> both null), invalid reason -> null, exhausted='true' -> null
    { task_id: 'ex-ar-07', outcome: 'incorrect', calls: 3, last_tokens: 500, total_tokens: 200,
      retries: 2, reason: 'bogus_reason', recovery_ms: -5, elapsed_seconds: Infinity, exhausted: 'true' },
    // Empty row with recovery_ms=2500 -> counted in failed_recovery_sum_ms (unlike malformed row above!)
    { task_id: 'ex-rp-08', outcome: 'empty', calls: 2, last_tokens: 4096, total_tokens: 8000,
      retries: 1, reason: 'empty_response', recovery_ms: 2500, elapsed_seconds: 12.0, exhausted: true },
    // Malformed task_id (XSS) -> dropped
    { task_id: '<img src=x onerror=alert(1)>', outcome: 'empty', calls: 1, last_tokens: 10, total_tokens: 10,
      retries: 0, reason: null, recovery_ms: null, elapsed_seconds: 1, exhausted: true },
    // Invalid outcome -> dropped
    { task_id: 'ex-md-01', outcome: 'unknown_outcome', calls: 1, last_tokens: 10, total_tokens: 10,
      retries: 0, reason: null, recovery_ms: null, elapsed_seconds: 1, exhausted: null },
    // Non-object -> dropped
    null,
    'bad',
    // Valid row with all nullable fields unknown, plus reason without retries -> reason rejected to null!
    { task_id: 'ex-md-02', outcome: 'empty', calls: null, last_tokens: null, total_tokens: null,
      retries: null, reason: 'mixed', recovery_ms: null, elapsed_seconds: null, exhausted: null },
    // String retries / boolean calls -> null; reason without confirmed retries rejected to null!
    { task_id: 'ex-md-03', outcome: 'incorrect', calls: true, last_tokens: '100', total_tokens: 100,
      retries: '1', reason: 'empty_response', recovery_ms: 2.5, elapsed_seconds: 0, exhausted: 1 },
    // Inconsistent calls <= retries (2 <= 2) -> retries/reason/recovery_ms rejected to null!
    { task_id: 'ex-md-04', outcome: 'exact', calls: 2, last_tokens: 200, total_tokens: 300,
      retries: 2, reason: 'reasoning_only', recovery_ms: 500, elapsed_seconds: 5.0, exhausted: null },
    // Impossible duration (recovery_ms 6000 > elapsed 5.0 s) and recovery_ms on retries=0 -> recovery_ms rejected!
    { task_id: 'ex-md-05', outcome: 'exact', calls: 2, last_tokens: 150, total_tokens: 250,
      retries: 1, reason: 'reasoning_only', recovery_ms: 6000, elapsed_seconds: 5.0, exhausted: null },
    { task_id: 'ex-md-06', outcome: 'exact', calls: 1, last_tokens: 120, total_tokens: 120,
      retries: 0, reason: null, recovery_ms: 100, elapsed_seconds: 5.0, exhausted: null },
    // recovery_ms > 0 when elapsed_seconds === 0 -> rejected!
    { task_id: 'ex-md-07', outcome: 'empty', calls: 2, last_tokens: 120, total_tokens: 120,
      retries: 1, reason: 'empty_response', recovery_ms: 3, elapsed_seconds: 0, exhausted: null },
    // Reason with retries=0 -> reason rejected!
    { task_id: 'ex-md-08', outcome: 'incorrect', calls: 1, last_tokens: 120, total_tokens: 120,
      retries: 0, reason: 'mixed', recovery_ms: null, elapsed_seconds: 2.0, exhausted: null },
  ],
};

const rows = normalizeTurnDiagnostics(sample);
const stats = summarizeTurnDiagnostics(rows);
const allUnknownRows = normalizeTurnDiagnostics({
  turn_diagnostics: [
    { task_id: 'ex-ar-01', outcome: 'empty', calls: null, last_tokens: 4096, total_tokens: null,
      retries: null, reason: null, recovery_ms: null, elapsed_seconds: null, exhausted: null },
  ],
});
const allUnknownStats = summarizeTurnDiagnostics(allUnknownRows);

console.log(JSON.stringify({
  rows,
  stats,
  allUnknownStats,
  legacy_missing: normalizeTurnDiagnostics({}),
  legacy_null: normalizeTurnDiagnostics({ turn_diagnostics: null }),
  legacy_empty: normalizeTurnDiagnostics({ turn_diagnostics: [] }),
  legacy_bad_type: normalizeTurnDiagnostics({ turn_diagnostics: 'oops' }),
  legacy_all_bad: normalizeTurnDiagnostics({ turn_diagnostics: [{ task_id: 'bad id', outcome: 'exact' }, null] }),
  retry_cells: rows.map(formatDiagRetriesCell),
  token_cells: rows.map(formatDiagTokensCell),
  sec_cells: rows.map(r => formatDiagSeconds(r.elapsed_seconds)),
  approx_cells: rows.map(r => formatDiagApproxSeconds(r.recovery_ms)),
}));
"""
        proc = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)

        rows = out["rows"]
        self.assertEqual(
            [r["task_id"] for r in rows],
            ["ex-ar-01", "ex-rp-03", "ex-ar-06", "ex-ar-07", "ex-rp-08",
             "ex-md-02", "ex-md-03", "ex-md-04", "ex-md-05", "ex-md-06", "ex-md-07", "ex-md-08"],
        )
        self.assertNotIn("CANARY_RAW_REPLY", proc.stdout)
        self.assertNotIn("CANARY_PROMPT", proc.stdout)
        self.assertNotIn("onerror", proc.stdout)

        # Row 1: calls=2, retries=null must NOT be inferred; exhausted=true preserved.
        self.assertEqual(rows[1]["calls"], 2)
        self.assertIsNone(rows[1]["retries"])
        self.assertIsNone(rows[1]["reason"])
        self.assertIs(rows[1]["exhausted"], True)

        # Row 2: exhausted=false -> null; recovery_ms preserved separately from elapsed_seconds.
        self.assertIsNone(rows[2]["exhausted"])
        self.assertEqual(rows[2]["recovery_ms"], 1250)
        self.assertIsNone(rows[2]["elapsed_seconds"])

        # Row 3: inconsistent total < last cleared both; bogus reason/negative recovery/Infinity elapsed/string exhausted -> null.
        self.assertIsNone(rows[3]["last_tokens"])
        self.assertIsNone(rows[3]["total_tokens"])
        self.assertIsNone(rows[3]["reason"])
        self.assertIsNone(rows[3]["recovery_ms"])
        self.assertIsNone(rows[3]["elapsed_seconds"])
        self.assertIsNone(rows[3]["exhausted"])

        # Rows 5 & 6: reason without confirmed positive retries rejected; boolean/string/float fields -> null.
        self.assertIsNone(rows[5]["reason"])
        self.assertIsNone(rows[6]["calls"])
        self.assertIsNone(rows[6]["last_tokens"])
        self.assertEqual(rows[6]["total_tokens"], 100)
        self.assertIsNone(rows[6]["retries"])
        self.assertIsNone(rows[6]["reason"])
        self.assertIsNone(rows[6]["recovery_ms"])
        self.assertEqual(rows[6]["elapsed_seconds"], 0)
        self.assertIsNone(rows[6]["exhausted"])

        # Row 7: calls <= retries (2 <= 2) rejects retries, reason, and recovery_ms.
        self.assertEqual(rows[7]["calls"], 2)
        self.assertIsNone(rows[7]["retries"])
        self.assertIsNone(rows[7]["reason"])
        self.assertIsNone(rows[7]["recovery_ms"])

        # Rows 8, 9, 10: impossible duration (> elapsed), recovery_ms on retries=0, recovery_ms > 0 on 0 s -> null.
        self.assertEqual(rows[8]["retries"], 1)
        self.assertIsNone(rows[8]["recovery_ms"])
        self.assertEqual(rows[9]["retries"], 0)
        self.assertIsNone(rows[9]["recovery_ms"])
        self.assertEqual(rows[10]["retries"], 1)
        self.assertIsNone(rows[10]["recovery_ms"])

        # Row 11: reason with retries=0 rejected.
        self.assertEqual(rows[11]["retries"], 0)
        self.assertIsNone(rows[11]["reason"])

        stats = out["stats"]
        self.assertEqual(stats["total"], 12)
        self.assertEqual(stats["outcomes"], {"exact": 4, "incorrect": 3, "malformed": 1, "empty": 4})
        self.assertEqual((stats["calls_reported"], stats["calls_sum"]), (10, 18))
        self.assertEqual((stats["last_reported"], stats["last_max"]), (9, 4096))
        self.assertEqual((stats["total_reported"], stats["total_sum"]), (10, 23374))
        # Events: 0 + 1 + 2 + 1 + 1 + 0 + 1 + 0 = 6 across 5 retried tasks (1 exact, 1 incorrect, 1 malformed, 2 empty); 4 unrecorded!
        self.assertEqual((stats["retries_reported"], stats["retries_sum"], stats["retried_tasks"]), (8, 6, 5))
        self.assertEqual(stats["retries_zero_tasks"], 3)
        self.assertEqual(stats["retries_unrecorded_tasks"], 4)
        self.assertEqual(stats["retried_outcomes"], {"exact": 1, "incorrect": 1, "malformed": 1, "empty": 2})
        self.assertEqual(stats["unknown_reason_retried"], 1)
        self.assertEqual(stats["reasons"], {"reasoning_only": 2, "empty_response": 2, "mixed": 0})
        self.assertEqual((stats["recovery_reported"], stats["recovery_sum_ms"]), (2, 3750))
        self.assertEqual((stats["failed_recovery_reported"], stats["failed_recovery_sum_ms"]), (1, 2500))
        self.assertEqual((stats["other_recovery_reported"], stats["other_recovery_sum_ms"]), (1, 1250))
        self.assertEqual((stats["elapsed_reported"], stats["elapsed_sum_seconds"]), (9, 78.45))
        self.assertEqual(stats["exhausted_count"], 2)

        au = out["allUnknownStats"]
        self.assertIsNone(au["calls_sum"])
        self.assertIsNone(au["total_sum"])
        self.assertIsNone(au["retries_sum"])
        self.assertIsNone(au["retried_tasks"])
        self.assertIsNone(au["retried_outcomes"])
        self.assertEqual(au["retries_unrecorded_tasks"], 1)
        self.assertIsNone(au["recovery_sum_ms"])
        self.assertIsNone(au["failed_recovery_sum_ms"])
        self.assertIsNone(au["other_recovery_sum_ms"])
        self.assertIsNone(au["elapsed_sum_seconds"])
        self.assertEqual(au["exhausted_count"], 0)

        for key in ("legacy_missing", "legacy_null", "legacy_empty", "legacy_bad_type", "legacy_all_bad"):
            self.assertIsNone(out[key])

        self.assertEqual(out["retry_cells"], [
            "0",
            "Unknown",
            "1 · reasoning only",
            "2 · reason unknown",
            "1 · empty response",
            "Unknown",
            "Unknown",
            "Unknown",
            "1 · reasoning only",
            "0",
            "1 · empty response",
            "0",
        ])
        self.assertEqual(out["token_cells"], [
            "180 / 180",
            "4096 / 8184",
            "4096 / 6000",
            "Unknown",
            "4096 / 8000",
            "Unknown",
            "unknown / 100",
            "200 / 300",
            "150 / 250",
            "120 / 120",
            "120 / 120",
            "120 / 120",
        ])
        self.assertEqual(out["sec_cells"], ["4.25 s", "45.2 s", "Unknown", "Unknown", "12 s", "Unknown", "0 s", "5 s", "5 s", "5 s", "0 s", "2 s"])
        self.assertEqual(out["approx_cells"], ["Unknown", "Unknown", "~1.25 s", "Unknown", "~2.5 s", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown", "Unknown"])

    def test_render_auto_climb_proposal_and_completed_diagnostics_dom(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node is unavailable")
        src = APP_JS.read_text(encoding="utf-8")
        start = src.index("let autoClimb = null;")
        end = src.index("document.getElementById('auto-climb-start-btn')")
        snippet = src[start:end]

        script = r"""
class FakeElement {
  constructor(tag) {
    this.tagName = tag.toUpperCase();
    this.id = '';
    this.className = '';
    this.textContent = '';
    this.hidden = false;
    this.open = false;
    this.tabIndex = -1;
    this.title = '';
    this.scope = '';
    this.dataset = {};
    this.attributes = {};
    this.children = [];
    this.parentNode = null;
    this._listeners = {};
  }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k]; }
  addEventListener(ev, fn) { (this._listeners[ev] ||= []).push(fn); }
  dispatchEvent(ev) { for (const fn of (this._listeners[ev.type] || [])) fn(ev); }
  append(...nodes) {
    for (const n of nodes) {
      if (n.parentNode) n.parentNode.children = n.parentNode.children.filter(c => c !== n);
      n.parentNode = this;
      this.children.push(n);
    }
  }
  insertBefore(node, ref) {
    if (node.parentNode) node.parentNode.children = node.parentNode.children.filter(c => c !== node);
    const idx = this.children.indexOf(ref);
    node.parentNode = this;
    if (idx === -1) this.children.push(node);
    else this.children.splice(idx, 0, node);
  }
  replaceChildren(...nodes) {
    for (const c of this.children) c.parentNode = null;
    this.children = [];
    this.append(...nodes);
  }
  querySelector(sel) {
    const cls = sel.startsWith('.') ? sel.slice(1) : null;
    const tag = sel.startsWith('.') ? null : sel.toUpperCase();
    const walk = node => {
      for (const c of node.children) {
        if ((cls && (c.className || '').split(/\s+/).includes(cls)) || (tag && c.tagName === tag)) return c;
        const found = walk(c);
        if (found) return found;
      }
      return null;
    };
    return walk(this);
  }
  querySelectorAll(sel) {
    const out = [];
    const cls = sel.startsWith('.') ? sel.slice(1) : null;
    const tag = sel.startsWith('.') ? null : sel.toUpperCase();
    const walk = node => {
      for (const c of node.children) {
        if ((cls && (c.className || '').split(/\s+/).includes(cls)) || (tag && c.tagName === tag)) out.push(c);
        walk(c);
      }
    };
    walk(this);
    return out;
  }
}

const byId = new Map();
function makeEl(tag, id = '', cls = '') {
  const el = new FakeElement(tag);
  el.id = id;
  el.className = cls;
  if (id) byId.set(id, el);
  return el;
}

const card = makeEl('section', 'auto-climb', 'auto-climb-card');
const propCard = makeEl('div', '', 'auto-climb-proposal-card');
const propStorage = makeEl('div', 'auto-climb-prop-storage-needed');
propCard.append(makeEl('dl', '', 'prop-details-list'), propStorage);
card.append(propCard, makeEl('div', '', 'auto-climb-watch-card'));
for (const id of [
  'auto-climb-badge', 'auto-climb-message', 'auto-climb-start-view', 'auto-climb-countdown-view',
  'auto-climb-watch-view', 'auto-climb-summary-view', 'auto-climb-countdown-secs',
  'auto-climb-prop-title', 'auto-climb-prop-change', 'auto-climb-prop-why', 'auto-climb-prop-cost',
  'auto-climb-prop-check', 'auto-climb-active-model', 'auto-climb-verdict-title',
  'auto-climb-verdict-reason', 'auto-climb-starting-level', 'auto-climb-current-level',
  'auto-climb-resume-btn', 'auto-climb-restart-btn', 'auto-climb-history-list', 'auto-climb-history-count',
]) makeEl('div', id);

global.document = {
  createElement: tag => new FakeElement(tag),
  getElementById: id => {
    if (byId.has(id)) return byId.get(id);
    const find = node => {
      for (const c of node.children) {
        if (c.id === id) return c;
        const found = find(c);
        if (found) return found;
      }
      return null;
    };
    return find(card);
  },
};
global.window = { dispatchEvent: () => {} };
global.CustomEvent = function(type, init) { return { type, detail: init?.detail }; };
global.setInterval = () => 1;
global.clearInterval = () => {};
""" + "\n" + snippet + "\n" + r"""
const textOf = node => {
  if (!node) return '';
  return (node.textContent || '') + node.children.map(textOf).join(' ');
};

const baseRows = [
  { task_id: 'ex-ar-01', outcome: 'exact', calls: 1, last_tokens: 180, total_tokens: 180,
    retries: 0, reason: null, recovery_ms: null, elapsed_seconds: 3.5, exhausted: null },
  { task_id: 'ex-rp-03', outcome: 'empty', calls: 2, last_tokens: 4096, total_tokens: 8184,
    retries: null, reason: null, recovery_ms: null, elapsed_seconds: 40.0, exhausted: true,
    raw_secret: 'CANARY_SECRET' },
];
const retestRows = [
  { task_id: 'ex-ar-01', outcome: 'exact', calls: 1, last_tokens: 140, total_tokens: 140,
    retries: 0, reason: null, recovery_ms: null, elapsed_seconds: 2.1, exhausted: null },
  { task_id: 'ex-rp-03', outcome: 'malformed', calls: 2, last_tokens: 4096, total_tokens: 5500,
    retries: 1, reason: 'reasoning_only', recovery_ms: 900, elapsed_seconds: 31.4, exhausted: null },
];

// 1. Awaiting proposal (countdown) renders baseline diagnostics collapsed by default.
autoClimb = {
  available: true,
  mode: 'harder-practice',
  phase: 'countdown',
  countdown: {
    seconds_remaining: 25,
    proposal: { chosen_by: 'argos', title: 'Brief reasoning', rationale: '1 empty', prediction: 'Test brief' },
  },
  harder_practice: {
    baseline_run_id: 'run-base-1',
    baseline_summary: {
      overall: {
        total_tasks: 2, verified_empty_replies: 1, malformed_replies: 0, wrong_replies: 0,
        turn_diagnostics: baseRows,
      },
    },
  },
};
renderAutoClimb();
const propHost = document.getElementById('auto-climb-prop-turn-diagnostics');
const propDetails1 = propHost.querySelector('.hp-turn-diag');
const propInitialOpen = propDetails1.open;
const propText = textOf(propDetails1);
const propRegion = propDetails1.querySelector('.hp-turn-diag-scroll');
const propRowIds = propDetails1.querySelector('tbody').children.map(tr => tr.children[0].textContent);
const propThScopes = propDetails1.querySelector('thead').children[0].children.map(th => th.scope);
const propRowScopes = propDetails1.querySelector('tbody').children.map(tr => tr.children[0].scope);

// Simulate user opening proposal diagnostics and a 2-second poll with identical data.
propDetails1.open = true;
propDetails1.dispatchEvent({ type: 'toggle' });
renderAutoClimb();
const propSameNode = propHost.querySelector('.hp-turn-diag') === propDetails1;
const propStayedOpen = propHost.querySelector('.hp-turn-diag').open;

// Data update keeps open state via turnDiagOpenKeys.
autoClimb = JSON.parse(JSON.stringify(autoClimb));
autoClimb.harder_practice.baseline_summary.overall.turn_diagnostics[0].elapsed_seconds = 3.8;
renderAutoClimb();
const propOpenAfterUpdate = propHost.querySelector('.hp-turn-diag').open;

// 2. Legacy countdown without turn_diagnostics hides host cleanly.
autoClimb = {
  available: true, mode: 'harder-practice', phase: 'countdown',
  countdown: { seconds_remaining: 15, proposal: { title: 'Legacy' } },
  harder_practice: { baseline_summary: { overall: { total_tasks: 2 } } },
};
renderAutoClimb();
const propHiddenLegacy = propHost.hidden;

// 3. Completed summary view renders Baseline and Retest expandable panels, skips legacy/standard items.
autoClimb = {
  available: true, mode: 'harder-practice', phase: 'options-exhausted',
  history: [
    {
      mode: 'harder-practice',
      verdict: 'practice-only',
      candidate: { title: 'Brief reasoning', chosen_by: 'argos' },
      evidence_run_ids: { harder_practice_baseline: 'run-base-1', harder_practice_retest: 'run-ret-1' },
      comparison: {
        baseline: { overall: { total_tasks: 2, turn_diagnostics: baseRows } },
        retest: { overall: { total_tasks: 2, turn_diagnostics: retestRows } },
      },
    },
    {
      mode: 'harder-practice',
      verdict: 'practice-only',
      candidate: { title: 'Legacy harder item' },
      evidence_run_ids: { harder_practice_baseline: 'run-old-b', harder_practice_retest: 'run-old-r' },
      comparison: {
        baseline: { overall: { total_tasks: 2 } },
        retest: { overall: { total_tasks: 2 } },
      },
    },
    {
      mode: 'standard',
      verdict: 'kept',
      candidate: { title: 'Standard climb item' },
      comparison: {
        baseline: { overall: { turn_diagnostics: baseRows } },
        retest: { overall: { turn_diagnostics: retestRows } },
      },
    },
  ],
};
renderAutoClimb();
const histList = document.getElementById('auto-climb-history-list');
const histDiags = histList.querySelectorAll('.hp-turn-diag');
const baseHistText = textOf(histDiags[0]);
const retHistText = textOf(histDiags[1]);

// Open only Baseline, verify polling preserves same nodes and open states.
histDiags[0].open = true;
histDiags[0].dispatchEvent({ type: 'toggle' });
renderAutoClimb();
const histDiagsAfterPoll = histList.querySelectorAll('.hp-turn-diag');
const histSameBaseNode = histDiagsAfterPoll[0] === histDiags[0];
const histBaseOpen = histDiagsAfterPoll[0].open;
const histRetClosed = histDiagsAfterPoll[1].open;

// Updated retest data rebuilds but keeps Baseline open and Retest closed.
autoClimb = JSON.parse(JSON.stringify(autoClimb));
autoClimb.history[0].comparison.retest.overall.turn_diagnostics[1].recovery_ms = 950;
renderAutoClimb();
const histDiagsAfterUpdate = histList.querySelectorAll('.hp-turn-diag');

// 4. Leaving countdown hides proposal host.
const propHiddenAfterLeave = document.getElementById('auto-climb-prop-turn-diagnostics').hidden;

// 5. Multi-event retried denominator (3 events across 2 tasks, 1 unrecorded) and all-unrecorded branch.
const multiRetryEl = buildTurnDiagnosticsDetails('Baseline', {
  turn_diagnostics: [
    { task_id: 'ex-a', outcome: 'exact', calls: 3, last_tokens: 100, total_tokens: 300,
      retries: 2, reason: 'reasoning_only', recovery_ms: 400, elapsed_seconds: 5.0, exhausted: null },
    { task_id: 'ex-b', outcome: 'empty', calls: 2, last_tokens: 4096, total_tokens: 8000,
      retries: 1, reason: 'empty_response', recovery_ms: 500, elapsed_seconds: 8.0, exhausted: true },
    { task_id: 'ex-c', outcome: 'incorrect', calls: 2, last_tokens: 100, total_tokens: 200,
      retries: null, reason: null, recovery_ms: null, elapsed_seconds: 3.0, exhausted: null },
  ],
}, 'multi-test');
const allUnrecEl = buildTurnDiagnosticsDetails('Baseline', {
  turn_diagnostics: [
    { task_id: 'ex-u', outcome: 'empty', calls: null, last_tokens: null, total_tokens: null,
      retries: null, reason: null, recovery_ms: null, elapsed_seconds: null, exhausted: null },
  ],
}, 'unrec-test');

console.log(JSON.stringify({
  propInitialOpen, propText, propRowIds, propThScopes, propRowScopes,
  propRegionRole: propRegion.getAttribute('role'),
  propRegionLabel: propRegion.getAttribute('aria-label'),
  propRegionTabIndex: propRegion.tabIndex,
  propSameNode, propStayedOpen, propOpenAfterUpdate, propHiddenLegacy,
  histDiagCount: histDiags.length,
  baseHistText, retHistText,
  histSameBaseNode, histBaseOpen, histRetClosed,
  histBaseOpenAfterUpdate: histDiagsAfterUpdate[0].open,
  histRetClosedAfterUpdate: histDiagsAfterUpdate[1].open,
  histRetUpdatedText: textOf(histDiagsAfterUpdate[1]),
  propHiddenAfterLeave,
  multiRetryText: textOf(multiRetryEl),
  allUnrecText: textOf(allUnrecEl),
}));
"""
        proc = subprocess.run([node, "-"], input=script, capture_output=True, text=True, encoding="utf-8", check=False)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        res = json.loads(proc.stdout)

        self.assertFalse(res["propInitialOpen"])
        self.assertEqual(res["propRowIds"], ["ex-ar-01", "ex-rp-03"])
        self.assertEqual(res["propThScopes"], ["col"] * 8)
        self.assertEqual(res["propRowScopes"], ["row", "row"])
        self.assertEqual(res["propRegionRole"], "region")
        self.assertEqual(res["propRegionLabel"], "Baseline per-task turn diagnostics")
        self.assertEqual(res["propRegionTabIndex"], 0)
        self.assertTrue(res["propSameNode"])
        self.assertTrue(res["propStayedOpen"])
        self.assertTrue(res["propOpenAfterUpdate"])
        self.assertTrue(res["propHiddenLegacy"])
        self.assertTrue(res["propHiddenAfterLeave"])

        # Proposal text preserves exact unknowns and never leaks raw fields or claims "not exhausted".
        pt = res["propText"]
        self.assertIn("Baseline turn diagnostics", pt)
        self.assertIn("2 tasks", pt)
        self.assertIn("1 exact", pt)
        self.assertIn("1 empty", pt)
        self.assertIn("1 exhausted", pt)
        self.assertIn("4096 / 8184", pt)
        self.assertIn("43.5 s", pt)
        self.assertIn("Failed recovery (empty only, approx.): not reported", pt)
        self.assertIn("Retried task outcomes", pt)
        self.assertIn("No confirmed positive-retry tasks (1 task unrecorded)", pt)
        self.assertIn("not causal proof", pt)
        self.assertIn("terminal reasoning-only length stop", pt)
        self.assertIn("first observed retry warning until process exit", pt)
        self.assertIn("Recovery (~s)", pt)
        self.assertIn("Unknown", pt)
        self.assertNotIn("CANARY_SECRET", pt)
        self.assertNotIn("not exhausted", pt.lower())
        self.assertNotIn("confirmed retry", pt.lower())
        self.assertNotIn("%", pt)

        # Completed summary renders exactly Baseline + Retest for harder item only (not legacy or standard).
        self.assertEqual(res["histDiagCount"], 2)
        self.assertIn("Baseline turn diagnostics", res["baseHistText"])
        self.assertIn("Retest turn diagnostics", res["retHistText"])
        self.assertIn("1 confirmed retry (1 task)", res["retHistText"])
        self.assertIn("0 exact · 0 incorrect · 1 malformed · 0 empty (of 1 retried task, not events)", res["retHistText"])
        self.assertIn("reasoning only", res["retHistText"])
        self.assertIn("no empty rows", res["retHistText"])
        self.assertIn("Non-empty recovery (approx.): ~0.9 s (1 non-empty)", res["retHistText"])
        self.assertIn("~0.9 s", res["retHistText"])
        self.assertIn("~0.95 s", res["histRetUpdatedText"])
        self.assertTrue(res["histSameBaseNode"])
        self.assertTrue(res["histBaseOpen"])
        self.assertFalse(res["histRetClosed"])
        self.assertTrue(res["histBaseOpenAfterUpdate"])
        self.assertFalse(res["histRetClosedAfterUpdate"])
        self.assertIn("3 confirmed retries (2 tasks)", res["multiRetryText"])
        self.assertIn("1 exact · 0 incorrect · 0 malformed · 1 empty (of 2 retried tasks, not events) · 1 task unrecorded", res["multiRetryText"])
        self.assertNotIn("%", res["multiRetryText"])
        self.assertIn("Unavailable (retry count unrecorded for all 1 task)", res["allUnrecText"])
        self.assertNotIn("%", res["allUnrecText"])


if __name__ == "__main__":
    unittest.main()
