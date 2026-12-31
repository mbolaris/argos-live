(() => {
  const status = document.getElementById('suite-score-status');
  const groups = document.getElementById('suite-score-groups');
  if (!status || !groups) return;
  const token = new URLSearchParams(location.search).get('token') || '';
  const el = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const pct = row => row.attempts ? Math.round(100 * row.pass / row.attempts) : 0;
  function render(data) {
    groups.replaceChildren();
    if (!data.available) {
      status.textContent = 'The archive score ledger is not mounted yet.';
      return;
    }
    if (!data.rows.length) {
      status.textContent = 'No suite scores have been recorded yet.';
      return;
    }
    const count = document.getElementById('suite-score-count');
    if (count) count.textContent = data.rows.length === 1 ? '1 result' : `${data.rows.length} results`;
    status.textContent = `${data.rows.length} saved result${data.rows.length === 1 ? '' : 's'}${data.skipped ? ` · ${data.skipped} invalid row${data.skipped === 1 ? '' : 's'} skipped` : ''}.`;
    const buckets = new Map();
    for (const row of data.rows) {
      const key = [row.suite, row.suite_version, row.rubric_version, row.harness, row.review_kind].join('|');
      if (!buckets.has(key)) buckets.set(key, []);
      buckets.get(key).push(row);
    }
    for (const rows of buckets.values()) {
      const first = rows[0];
      const group = el('article', 'suite-score-group');
      group.append(el('h4', '', first.suite));
      const mode = `${first.harness} · ${first.review_kind} · suite ${first.suite_version} · rubric ${first.rubric_version}`;
      group.append(el('p', 'suite-score-meta', mode));
      for (const row of rows) {
        const comparable = row.suite_version !== 'not recorded' && row.rubric_version !== 'not recorded';
        const previous = comparable ? rows.filter(other => other.run_id !== row.run_id && other.recorded < row.recorded &&
          other.suite_version !== 'not recorded' && other.rubric_version !== 'not recorded').sort((a, b) =>
          pct(b) - pct(a) || b.pass - a.pass || a.recorded.localeCompare(b.recorded))[0] : null;
        const delta = previous ? pct(row) - pct(previous) : null;
        const line = el('div', 'suite-score-row');
        line.append(el('strong', '', row.model));
        const score = `${row.pass} of ${row.attempts} correct${row.partial ? ` · ${row.partial} partly` : ''}${row.fail ? ` · ${row.fail} wrong` : ''}`;
        line.append(el('span', '', score));
        const visualization = el('div', 'suite-score-bar');
        const fill = el('span'); fill.style.width = `${pct(row)}%`; fill.setAttribute('aria-hidden', 'true');
        visualization.append(fill);
        line.append(visualization);
        const detail = [
          row.critical ? `${row.critical} critical` : '',
          row.timeout_or_run_failure ? `${row.timeout_or_run_failure} timeout/run failure` : '',
          row.offline ? 'network physically disconnected' : 'network connected',
          previous ? `${delta >= 0 ? '+' : ''}${delta} points vs prior best (${previous.model})` :
            (comparable ? 'no comparable earlier run' : 'test version not recorded, so not compared'),
          `run ${row.run_id}`,
        ].filter(Boolean).join(' · ');
        line.append(el('span', 'suite-score-detail', detail));
        group.append(line);
      }
      groups.append(group);
    }
    status.textContent += ' Bars show the share of fully correct answers. Runs are compared only when the test and its marking rules are recorded and the same.';
  }
  fetch('/api/suite-scores', {headers: {'X-Argos-Token': token}, cache: 'no-store'})
    .then(response => { if (!response.ok) throw new Error('unavailable'); return response.json(); })
    .then(render)
    .catch(() => { status.textContent = 'Saved evaluation scores are temporarily unavailable. Refresh the dashboard to retry.'; });
})();
