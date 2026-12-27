(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const norm = (raw) => argos.normModel ? argos.normModel(raw) : String(raw || '').replace(/^ollama\//i, '').trim();
  const fmtInt = (n) => Number(n).toLocaleString();
  const authHeaders = () => (argos.desktop && argos.token ? { 'X-Argos-Token': argos.token } : {});

  const settings = $('to-settings');
  settings.href = argos.href('settings');
  settings.textContent = argos.desktop ? 'Change models and settings' : 'Phone chat and controls';

  if (argos.route('tuneup')) {
    $('to-tuneup').firstChild.href = argos.href('tuneup');
    $('to-tuneup').hidden = false;
  }
  if (argos.route('lab')) {
    $('to-score-history').firstChild.href = argos.href('lab');
    $('to-score-history').hidden = false;
  }

  const tools = [
    ['evaluate', 'Pick a test and start it.'],
    ['watch', 'Follow a test question by question, with heat and memory.'],
    ['arena', 'See which model did better on each test.'],
    ['evolution', 'What Argos tried to improve, and whether it helped.'],
    ['lab', 'Every saved score, question by question.'],
    ['practice', 'Long practice sets and their reviews.'],
    ['mission', 'Step-by-step training for a new setup.'],
    ['selfImprove', 'Let Argos test one change to itself.'],
    ['library', argos.desktop ? 'Search the core reference files.' : 'What is on the archive drives.'],
    ['modelArena', 'A read-only view of the model comparison.'],
    ['deck', 'The old home page: hardware and all recent runs.']
  ];
  for (const [key, about] of tools) {
    const route = argos.route(key);
    if (!route || (key === 'selfImprove' && !argos.desktop)) continue;
    const link = document.createElement('a');
    link.href = argos.href(key);
    link.append(Object.assign(document.createElement('b'), { textContent: route.label }),
      Object.assign(document.createElement('span'), { textContent: about }));
    $('tools').append(link);
  }

  let activity = argos.activity;
  let tuneupState = argos.desktop ? 'loading' : 'unavailable'; // 'loading' | 'ready' | 'offline' | 'error' | 'unavailable'
  let tuneupData = null;
  let historyState = 'loading'; // 'loading' | 'ready' | 'error'
  let historyData = null;

  function formatDateShort(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString(undefined, { dateStyle: 'medium' });
  }
  function formatTokens(val) {
    return typeof val === 'number' && Number.isFinite(val) && val > 0 ? fmtInt(val) + ' tokens' : 'Not recorded';
  }
  function formatThinking(val, own) {
    if (own) return 'Model’s own';
    if (val === true) return 'On';
    if (val === false) return 'Off';
    return 'Not recorded';
  }
  function formatVariety(val) {
    if (val === null || val === undefined) return 'Model’s own';
    if (typeof val === 'number' && Number.isFinite(val)) return String(val);
    return 'Not recorded';
  }
  function timeValue(iso) {
    if (!iso) return 0;
    const ms = Date.parse(iso);
    return Number.isFinite(ms) ? ms : 0;
  }
  function newestAssistantRun(chatTag) {
    if (!chatTag || !historyData || !Array.isArray(historyData.lines)) return null;
    const want = norm(chatTag);
    let best = null;
    for (const line of historyData.lines) {
      if (line.path !== 'assistant' || norm(line.model) !== want) continue;
      for (const pt of line.points || []) {
        if (!pt || !pt.setup) continue;
        if (!best || timeValue(pt.created) > timeValue(best.created)) best = pt;
      }
    }
    return best;
  }
  function setSettingsRows(rows) {
    const dl = $('chat-settings');
    dl.replaceChildren(...rows.map(([term, val]) => {
      const wrap = document.createElement('div');
      wrap.append(Object.assign(document.createElement('dt'), { textContent: term }),
        Object.assign(document.createElement('dd'), { textContent: val }));
      return wrap;
    }));
    dl.hidden = !rows.length;
  }
  function paintSettings(chatTag) {
    const note = $('chat-settings-note');
    if (!chatTag) {
      note.textContent = activity === false ? 'Argos is not answering, so settings could not be checked.' : 'Choose a chat model to see its settings.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    if (argos.desktop) {
      if (tuneupState === 'loading') {
        note.textContent = 'Checking present settings…';
        note.hidden = false;
        setSettingsRows([]);
        return;
      }
      if (tuneupState === 'ready' && tuneupData && !tuneupData.offline) {
        const model = (tuneupData.models || []).find((m) => norm(m.tag) === norm(chatTag));
        if (model && model.now) {
          const ownThink = !('thinking' in model.now);
          note.textContent = 'Present settings';
          note.hidden = false;
          setSettingsRows([
            ['Thinking', formatThinking(model.now.thinking, ownThink)],
            ['Room to answer', formatTokens(model.now.room)],
            ['Context', formatTokens(model.context)],
            ['Variety', formatVariety(model.now.variety)]
          ]);
          return;
        }
      }
      const lastRun = newestAssistantRun(chatTag);
      const reason = tuneupState === 'ready' && tuneupData && tuneupData.offline
        ? 'The model server is not answering.'
        : 'Present settings are unavailable right now.';
      if (lastRun) {
        const s = lastRun.setup || {};
        const when = formatDateShort(lastRun.created);
        note.textContent = reason + (when ? ' As of its last test, ' + when + '.' : ' From its last saved test.');
        note.hidden = false;
        setSettingsRows([
          ['Thinking', formatThinking(s.thinking, false)],
          ['Room to answer', formatTokens(s.answer_limit)],
          ['Context', formatTokens(s.context)],
          ['Variety', typeof s.temperature === 'number' ? String(s.temperature) : 'Not recorded']
        ]);
      } else {
        note.textContent = reason;
        note.hidden = false;
        setSettingsRows([]);
      }
      return;
    }
    // Phone: Tune-up settings feed does not exist here, so only report settings from the newest saved assistant run.
    if (historyState === 'loading') {
      note.textContent = 'Checking settings from saved tests…';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    if (historyState === 'error') {
      note.textContent = 'Saved tests could not be loaded right now, so settings from its last test are unavailable.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    const lastRun = newestAssistantRun(chatTag);
    if (!lastRun) {
      note.textContent = 'No saved assistant tests yet for this model.';
      note.hidden = false;
      setSettingsRows([]);
      return;
    }
    const s = lastRun.setup || {};
    const when = formatDateShort(lastRun.created);
    note.textContent = when ? 'As of its last test, ' + when + '.' : 'As of its last saved test.';
    note.hidden = false;
    setSettingsRows([
      ['Thinking', formatThinking(s.thinking, false)],
      ['Room to answer', formatTokens(s.answer_limit)],
      ['Context', formatTokens(s.context)],
      ['Variety', typeof s.temperature === 'number' ? String(s.temperature) : 'Not recorded']
    ]);
  }

  function paint() {
    const data = activity;
    const chatTag = data && data.assistant ? String(data.assistant) : '';
    const testTag = data && data.testModel ? String(data.testModel) : '';
    const sameModel = Boolean(chatTag && testTag && norm(chatTag) === norm(testTag));
    $('chat-model').textContent = !data ? 'Can’t tell right now' : argos.friendlyModel(chatTag) || 'None chosen';
    $('chat-tag').textContent = chatTag;
    $('test-same').hidden = !sameModel;
    $('test-slot').hidden = sameModel;
    document.querySelector('.m-hero-grid').classList.toggle('is-single', sameModel);
    if (!sameModel) {
      $('test-model').textContent = !data ? 'Can’t tell right now' : argos.friendlyModel(testTag) || 'None chosen';
      $('test-tag').textContent = testTag;
    }
    paintSettings(chatTag);

    const health = data && data.health;
    const items = health ? health.items : [];
    const ok = Boolean(data && health && !items.length && health.state !== 'unknown');
    $('health').dataset.state = ok ? 'ok' : items.length ? 'attention' : !data ? 'offline' : 'unknown';
    $('health-says').textContent = !data ? 'Argos is not answering, so nothing could be checked.'
      : !health ? 'This check is not available here yet.'
      : items.length ? (health.count === 1 ? 'One thing needs a look.' : health.count + ' things need a look.') +
        (health.unchecked.length ? ' Some checks could not run.' : '')
      : health.state === 'unknown' ? 'Nothing has failed that I can see, but some checks could not run: ' + health.unchecked.join(' ')
      : 'Yes. No failures waiting in the assistant, recent tests, or experiments.';
    $('health-items').hidden = !items.length;
    $('health-items').replaceChildren(...items.map((item) => {
      const row = document.createElement('li');
      const when = item.when ? new Date(item.when) : null;
      const line = document.createElement('p');
      line.textContent = [item.name, when && !isNaN(when) ? when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) : '', item.detail]
        .filter(Boolean).map((part) => part.replace(/\.$/, '')).join('. ') + '.';
      const link = document.createElement('a');
      const route = argos.route(item.view) ? item.view : 'watch';
      link.href = argos.href(route);
      link.textContent = 'Open ' + argos.route(route).label;
      row.append(Object.assign(document.createElement('strong'), { textContent: item.title }), line, link);
      return row;
    }));
  }

  async function loadTuneup() {
    if (!argos.desktop) return;
    try {
      const res = await fetch('/api/tuneup', { cache: 'no-store', headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body) throw Error('Unavailable');
      tuneupData = body;
      tuneupState = 'ready';
    } catch {
      tuneupData = null;
      tuneupState = 'error';
    }
    paint();
  }
  async function loadHistory() {
    historyState = 'loading';
    try {
      const res = await fetch('/api/score-history', { cache: 'no-store', headers: authHeaders() });
      const body = await res.json().catch(() => null);
      if (!res.ok || !body || !Array.isArray(body.lines)) throw Error('Unavailable');
      historyData = body;
      historyState = 'ready';
    } catch {
      historyData = null;
      historyState = 'error';
    }
    paint();
  }

  if (argos.activity !== undefined) paint();
  addEventListener('argos-activity', (event) => { activity = event.detail; paint(); });
  const follow = () => { if (location.hash === '#health') $('health').focus(); };
  addEventListener('hashchange', follow);
  follow();
  loadTuneup();
  loadHistory();
})();
