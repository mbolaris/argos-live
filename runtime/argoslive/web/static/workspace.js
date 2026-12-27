(function () {
  'use strict';

  const suppliedMeta = document.querySelector('meta[name="argos-token"]');
  const queryToken = new URLSearchParams(window.location.search).get('token') || '';
  const metaToken = suppliedMeta && suppliedMeta.content !== '__SESSION_TOKEN__'
    ? suppliedMeta.content : '';
  const token = (metaToken || queryToken || '').trim();
  const desktopMode = Boolean(token);
  const routes = {
    home: { desktop: '/home', phone: '/', label: 'Home', icon: '⌂' },
    play: { desktop: '/play', phone: '/play', label: 'Play', icon: '◇' },
    faceoff: { desktop: '/faceoff', phone: null, label: 'Face-off' },
    tuneup: { desktop: '/tuneup', phone: null, label: 'Tune-up' },
    models: { desktop: '/models', phone: '/models', label: 'Models', icon: '◈' },
    // Argos Library is a separate program. The desktop server sends this on to it when it is running;
    // the phone reaches it at /library/ on the same address.
    books: { desktop: '/library', phone: '/library/', label: 'Library', icon: '▦' },
    // Everything below is reached from Models, under Advanced.
    settings: { desktop: '/settings', phone: '/controls', label: desktopMode ? 'Settings' : 'Phone controls' },
    chat: { desktop: '/home#ask', phone: '/controls#message', label: 'Chat' },
    watch: { desktop: '/monitor', phone: '/watch', label: 'Live tests' },
    evaluate: { desktop: '/shakedown', phone: null, label: 'Run a test' },
    arena: { desktop: '/arena', phone: '/arena', label: 'Compare models' },
    evolution: { desktop: '/evolution', phone: '/evolution', label: 'Argos experiments' },
    lab: { desktop: '/tests', phone: '/tests', label: 'Test results' },
    practice: { desktop: '/practice', phone: '/practice', label: 'Practice runs' },
    mission: { desktop: '/#mission', phone: null, label: 'Guided missions' },
    selfImprove: { desktop: '/#improve-title', phone: '/watch', label: 'Self-improvement' },
    library: { desktop: '/archive', phone: '/atlas', label: desktopMode ? 'Archive search' : 'Archive map' },
    // Read-only viewer mounted at /model-arena/ beside Argos on the phone's address.
    modelArena: { desktop: null, phone: '/model-arena/', label: 'Model Arena' },
    deck: { desktop: '/deck', phone: '/deck', label: 'Flight deck' }
  };
  const tabs = ['home', 'play', 'models', 'books'];

  function parseCount(value) {
    if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
    const num = Number(value);
    return Number.isFinite(num) && num >= 0 ? num : null;
  }
  function formatModelItem(raw) {
    const clean = String(raw || '').replace(/^ollama\//i, '').trim();
    if (!clean || clean.toLowerCase() === 'unknown') return 'Model pending';
    return clean;
  }
  function formatModelLabel(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Model pending';
    return text.split(/\s*,\s*/).map(formatModelItem).filter(Boolean).join(', ');
  }
  // "muse-glimmer-unbound:30b-q4_k_m" reads as "Muse Glimmer Unbound". The exact tag stays on the Models page.
  function friendlyModel(raw) {
    const base = formatModelItem(raw).split('/').pop().split(':')[0].replace(/-GGUF$/i, '');
    if (!base || base === 'Model pending') return '';
    return base.split(/[-_]+/).map((word) => word.charAt(0).toUpperCase() + word.slice(1)).join(' ');
  }
  function formatSuiteTitle(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Recorded run';
    const low = text.toLowerCase();
    if (low.startsWith('model comparison · ')) {
      const rest = text.slice('model comparison · '.length);
      return 'Model comparison · ' + formatSuiteTitle(rest);
    }
    const lapMatch = text.match(/^(lap\s+\d+\s+of\s+\d+)\s*·\s*(.+)$/i);
    if (lapMatch) return lapMatch[1] + ' · ' + formatSuiteTitle(lapMatch[2]);
    if (/^speed(\s*[·:]\s*[a-z0-9-]+)?$/i.test(text)) return 'Speed test';
    const abilityPrefix = text.match(/^ability\s*[·:]\s*(.+)$/i);
    if (abilityPrefix) return formatSuiteTitle(abilityPrefix[1]);
    if (low === 'shakedown lap') return 'Test run';
    if (low === 'shakedown queue') return 'Test queue';
    if (low === 'preparing queue') return 'Preparing test queue';
    // OpenClaw runs are recorded as argos-openclaw-ability/<test>/<version>.
    const test = text.match(/^argos-openclaw-ability\/([^/]+)/i);
    if (test) return formatSuiteTitle(/^(quick|standard|full)$/i.test(test[1]) ? 'ability/' + test[1] : test[1]);
    if (/^ability\/quick(\/|$)/i.test(text)) return 'Quick check';
    if (/^ability\/standard(\/|$)/i.test(text) || low === 'standard') return 'Standard check';
    if (/^ability\/full(\/|$)/i.test(text)) return 'Full check';
    if (/^documents(\/|$)/i.test(text)) return 'Short document check';
    if (/owner-recovery-decision/i.test(text)) return 'Owner recovery decision';
    if (/^pc-admin(\/|$)/i.test(text)) return 'PC administrator';
    if (/^desktop evaluation$/i.test(text)) return 'Desktop evaluation';
    const stripped = text
      .split('/', 2)[0]
      .replace(/^(argos|openclaw)-/i, '')
      .replace(/[\s_-]*v\d+(?:\.\d+)*$/i, '')
      .replace(/[-_]+/g, ' ')
      .trim();
    if (!stripped) return text;
    if (/^(quick|full)$/i.test(stripped)) return formatSuiteTitle('ability/' + stripped);
    if (/[A-Z]/.test(stripped) && /\s/.test(stripped)) return stripped;
    return stripped.charAt(0).toUpperCase() + stripped.slice(1);
  }
  function formatExperimentTitle(item, peers) {
    if (!item) return 'Experiment';
    if (item.synthetic_rehearsal) return String(item.title || 'Rehearsal example');
    const baseOf = (entry) => {
      const raw = String(entry?.title || '').trim();
      const suite = entry?.suite ? formatSuiteTitle(entry.suite) : '';
      if (/^instruction change\b/i.test(raw)) return suite ? 'New instructions for ' + suite : 'New instructions';
      if (!raw) return suite ? 'Change for ' + suite : 'Experiment';
      const short = raw.length > 44 ? raw.slice(0, 44).replace(/\s+\S*$/, '').trim() + '…' : raw;
      return suite && !short.toLowerCase().includes(suite.toLowerCase()) ? short + ' · ' + suite : short;
    };
    const dateOf = (entry) => {
      const d = entry?.last_event_at ? new Date(entry.last_event_at) : null;
      return d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' }) : '';
    };
    const base = baseOf(item);
    const dateText = dateOf(item);
    const full = dateText ? base + ' · ' + dateText : base;
    if (Array.isArray(peers) && item.experiment_id) {
      const matches = peers.filter((other) => other && !other.synthetic_rehearsal && baseOf(other) === base && dateOf(other) === dateText);
      if (matches.length > 1) {
        const timeOf = (entry) => new Date(entry.last_event_at).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' });
        const times = dateText ? matches.map(timeOf) : [];
        if (times.length && new Set(times).size === times.length) return full + ', ' + timeOf(item);
        const myId = String(item.experiment_id);
        const others = matches.map((m) => String(m.experiment_id || '')).filter((id) => id !== myId);
        // Pick the first differing slice so two ids sharing a prefix and suffix stay distinct.
        let pos = 0;
        const maxLen = Math.max(myId.length, ...others.map((o) => o.length));
        while (pos < maxLen && others.some((o) => o.slice(pos, pos + 6) === myId.slice(pos, pos + 6))) pos += 1;
        const tag = pos < myId.length && others.every((o) => o.slice(pos, pos + 6) !== myId.slice(pos, pos + 6))
          ? myId.slice(pos, pos + 6)
          : String(matches.findIndex((m) => m.experiment_id === item.experiment_id) + 1);
        return full + ' (' + tag + ')';
      }
    }
    return full;
  }
  function formatRunStatus(status) {
    const key = String(status || '').toLowerCase();
    return { running: 'Live', complete: 'Complete', incomplete: 'Incomplete', stale: 'Stale' }[key] || 'Recorded';
  }
  function formatRunScore(score) {
    const text = String(score || '').trim();
    if (!text) return '';
    return text.split(' / ').map((part) => {
      const match = part.match(/^(.+?)(\s+\([^)]+\)\s+·\s+.*)$/);
      return match ? formatModelLabel(match[1]) + match[2] : part;
    }).join(' / ');
  }
  function formatRunProgress(row) {
    if (!row) return '';
    const score = formatRunScore(row.score);
    if (score) return score;
    const total = parseCount(row.total);
    const completed = parseCount(row.completed);
    if (total !== null && total > 0 && completed !== null) {
      const verb = row.status === 'running' ? 'done' : row.status === 'complete' ? 'completed' : 'recorded';
      return completed + '/' + total + ' ' + verb;
    }
    if (completed !== null && completed > 0) return completed + ' recorded';
    return '';
  }
  function formatRunTime(value) {
    if (!value) return 'Not reported';
    const parsed = new Date(value);
    if (Number.isNaN(parsed.getTime())) return String(value);
    return parsed.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  }

  function withToken(path) {
    if (!desktopMode) return path;
    const hashIndex = path.indexOf('#');
    const pathname = hashIndex < 0 ? path : path.slice(0, hashIndex);
    const hash = hashIndex < 0 ? '' : path.slice(hashIndex);
    const separator = pathname.includes('?') ? '&' : '?';
    return pathname + separator + 'token=' + encodeURIComponent(token) + hash;
  }

  function href(key) {
    const route = routes[key];
    return route ? withToken(desktopMode ? route.desktop : route.phone) : withToken('/');
  }

  function activeKey() {
    const path = window.location.pathname;
    const hash = window.location.hash;
    const pages = { '/play': 'play', '/faceoff': 'faceoff', '/tuneup': 'tuneup', '/models': 'models', '/settings': 'settings', '/deck': 'deck', '/shakedown': 'evaluate',
      '/arena': 'arena', '/evolution': 'evolution', '/tests': 'lab', '/archive': 'library', '/archive.html': 'library',
      '/atlas': 'library', '/practice': 'practice', '/watch': 'watch', '/monitor': 'watch', '/home': 'home', '/home.html': 'home' };
    if (pages[path]) return pages[path];
    if (path === '/controls') return hash === '#message' ? 'chat' : 'settings';
    if (path === '/' || path === '' || path === '/index.html') {
      if (!desktopMode) return 'home';
      if (hash === '#improve-title') return 'selfImprove';
      return hash === '#models-title' || hash === '#assistant-status' || hash === '#chat' ? 'settings' : 'mission';
    }
    return '';
  }

  // Every page belongs to one of the four places. Face-off belongs to Play, advanced pages to Models.
  function tabFor(key) {
    if (key === 'chat') return 'home';
    if (key === 'faceoff') return 'play';
    return ['home', 'play', 'books'].includes(key) ? key : key ? 'models' : '';
  }

  function makeLink(key, active) {
    const link = document.createElement('a');
    const here = tabFor(active) === key;
    link.className = 'argos-workspace-link' + (here ? ' is-active' : '');
    link.href = href(key);
    link.dataset.workspaceKey = key;
    if (here) link.setAttribute('aria-current', active === key ? 'page' : 'true');
    link.innerHTML = '<span class="argos-workspace-icon" aria-hidden="true">' + routes[key].icon + '</span><span class="argos-workspace-label"></span>';
    link.querySelector('.argos-workspace-label').textContent = routes[key].label;
    return link;
  }

  let latest = null;
  function paintHealth() {
    const link = document.getElementById('argos-health');
    if (!link) return;
    const health = latest && latest.health;
    const state = latest === false ? 'offline' : !health ? 'checking' : health.state;
    link.dataset.state = state;
    const count = health ? health.count : 0;
    const text = { checking: 'Checking', offline: 'No answer', ok: 'All good', unknown: 'Not sure',
      attention: count === 1 ? '1 problem' : count + ' problems' }[state] || 'Not sure';
    link.querySelector('.argos-workspace-label').textContent = text;
    link.setAttribute('aria-label', 'Status: ' + text);
  }

  async function refreshHealth() {
    try {
      const response = await fetch('/api/activity', { cache: 'no-store', headers: token ? { 'X-Argos-Token': token } : {} });
      if (!response.ok) throw Error();
      latest = await response.json();
    } catch {
      latest = false;
      if (!document.hidden) window.setTimeout(refreshHealth, 4000);
    }
    window.argosWorkspace.activity = latest;
    paintHealth();
    window.dispatchEvent(new CustomEvent('argos-activity', { detail: latest }));
  }

  function setupSettingsView() {
    if (document.body?.dataset?.view !== 'settings') return;
    for (const id of ['settings-curated-details', 'settings-storage-details', 'settings-capabilities-details', 'settings-hardware-details']) {
      const node = document.getElementById(id);
      if (node && !node.dataset.settingsInit) {
        node.open = false;
        node.dataset.settingsInit = 'true';
      }
    }
    const openForHash = () => {
      const id = window.location.hash.slice(1);
      if (!id) return;
      const target = document.getElementById(id);
      if (target) {
        for (let p = target; p; p = p.parentElement) {
          if (p.tagName === 'DETAILS') p.open = true;
        }
      }
      const mapped = {
        'storage-title': 'settings-storage-details',
        'capabilities-title': 'settings-capabilities-details',
        'hardware-title': 'settings-hardware-details'
      }[id];
      if (mapped) {
        const fold = document.getElementById(mapped);
        if (fold) fold.open = true;
      }
    };
    if (!document.body.dataset.settingsHashListener) {
      document.body.dataset.settingsHashListener = 'true';
      window.addEventListener('hashchange', openForHash);
    }
    openForHash();
    const updateCounts = () => {
      const curatedCount = document.querySelectorAll('#model-curated .card').length;
      const capCount = document.querySelectorAll('#capabilities .card').length;
      const hwCount = document.querySelectorAll('#hardware .card').length;
      const curSum = document.getElementById('settings-curated-summary');
      const capSum = document.getElementById('settings-capabilities-summary');
      const hwSum = document.getElementById('settings-hardware-summary');
      if (curSum) curSum.textContent = curatedCount ? `Curated upgrade candidates (${curatedCount})` : 'Curated upgrade candidates';
      if (capSum) capSum.textContent = capCount ? `Show extra capabilities (${capCount})` : 'Show extra capabilities';
      if (hwSum) hwSum.textContent = hwCount ? `Show computer details (${hwCount})` : 'Show computer details';
    };
    const paintAnswer = (data) => {
      const el = document.getElementById('settings-answer');
      if (!el) return;
      const chatState = (document.getElementById('assistant-chat-state')?.textContent || '').trim();
      const chatKnown = chatState && !/checking/i.test(chatState);
      if (data === false) {
        el.textContent = 'Argos is not answering right now, so chat readiness could not be checked.';
      } else if (!data) {
        el.textContent = 'Checking which model answers chat…';
      } else if (!data.assistant) {
        el.textContent = 'No chat model is selected yet. Choose one under Models below.';
      } else {
        const name = friendlyModel(data.assistant) || data.assistant;
        const label = name !== data.assistant ? `${name} (${data.assistant})` : name;
        if (chatKnown) {
          el.textContent = /^chat ready$/i.test(chatState)
            ? `${label} answers chat and is ready.`
            : /^chat setup needed$/i.test(chatState)
              ? `${label} is configured for chat, but chat setup is not finished yet.`
              : `${label} answers chat. Status: ${chatState}.`;
        } else {
          el.textContent = `${label} is configured to answer chat. Checking chat readiness…`;
        }
      }
    };
    updateCounts();
    if (!document.body.dataset.settingsObserved) {
      document.body.dataset.settingsObserved = 'true';
      const observer = new MutationObserver(() => { updateCounts(); paintAnswer(latest); });
      for (const id of ['model-curated', 'capabilities', 'hardware', 'assistant-chat-state']) {
        const host = document.getElementById(id);
        if (host) observer.observe(host, { childList: true, characterData: true, subtree: true });
      }
    }
    paintAnswer(latest);
    if (!document.body.dataset.settingsListener) {
      document.body.dataset.settingsListener = 'true';
      window.addEventListener('argos-activity', (event) => paintAnswer(event.detail));
    }
  }

  function renderNav() {
    if (!document.body) return;
    const existing = document.getElementById('argos-workspace-nav');
    if (existing) existing.remove();
    const active = activeKey();
    const nav = document.createElement('nav');
    nav.id = 'argos-workspace-nav';
    nav.className = 'argos-workspace-nav';
    nav.setAttribute('aria-label', 'Argos');
    nav.innerHTML = '<div class="argos-workspace-brand">Argos</div><div class="argos-workspace-links"></div>' +
      '<a class="argos-workspace-link argos-health" id="argos-health"><span class="argos-workspace-icon" aria-hidden="true"></span><span class="argos-workspace-label"></span></a>';
    const list = nav.querySelector('.argos-workspace-links');
    tabs.forEach((key) => list.appendChild(makeLink(key, active)));
    nav.querySelector('#argos-health').href = href('models') + '#health';
    document.body.insertBefore(nav, document.body.firstChild);
    paintHealth();
    nameAdvancedPage(active);
    setupSettingsView();
  }

  // Advanced pages say where they are, using the same name as the link that opened them.
  function nameAdvancedPage(active) {
    if (tabs.includes(active) || !routes[active]) return;
    const main = document.querySelector('main');
    if (!main) return;
    let trail = document.getElementById('argos-trail');
    if (!trail) {
      trail = document.createElement('p');
      trail.id = 'argos-trail';
      trail.className = 'argos-trail';
      const back = document.createElement('a');
      const place = tabFor(active);
      back.textContent = routes[place].label;
      back.href = href(place) + (place === 'models' && active !== 'tuneup' ? '#advanced' : '');
      trail.append(back, document.createElement('span'));
      main.prepend(trail);
    }
    const pageLabel = window.location.pathname === '/atlas' ? 'Archive map'
      : window.location.pathname === '/' ? 'Guided missions'
        : routes[active].label;
    trail.lastElementChild.textContent = pageLabel;
    // The image's start-up check recognizes the main page by its title.
    if (window.location.pathname !== '/') document.title = pageLabel + ' · Argos Live';
  }

  function followSectionHash() {
    if (window.location.hash === '#mission') {
      const heading = document.querySelector('main > header') || document.getElementById('command-center');
      if (heading) heading.scrollIntoView({ block: 'start' });
      return;
    }
    const targetId = { '#watch': 'arena' }[window.location.hash];
    if (targetId) {
      let target = document.getElementById(targetId);
      if (target?.hidden) target = document.getElementById('command-center') || document.getElementById('cc-title');
      if (target) target.scrollIntoView({ block: 'start' });
    } else if (window.location.hash === '#chat' || window.location.hash === '#assistant-status' || window.location.hash === '#models-title' || window.location.hash === '#improve-title') {
      const workbench = document.getElementById('workbench');
      if (workbench) workbench.open = true;
      const target = document.getElementById(window.location.hash.slice(1)) ||
        (window.location.hash === '#chat' ? document.getElementById('assistant-status') : null);
      if (target) {
        target.closest('details')?.setAttribute('open', '');
        target.scrollIntoView({ block: 'center' });
      }
    }
  }

  function formatDuration(seconds) {
    const val = Number(seconds);
    if (seconds === null || seconds === undefined || typeof seconds === 'boolean' || !Number.isFinite(val) || val <= 0) return '';
    if (val < 90) {
      const secs = Math.max(1, Math.round(val));
      return secs === 60 ? 'about 1 minute' : 'about ' + secs + ' seconds';
    }
    const mins = Math.round(val / 60);
    if (mins < 90) return mins === 1 ? 'about 1 minute' : 'about ' + mins + ' minutes';
    const hours = Math.floor(mins / 60);
    const rem = mins % 60;
    const hWord = hours === 1 ? '1 hour' : hours + ' hours';
    if (!rem) return 'about ' + hWord;
    return 'about ' + hWord + ' ' + rem + (rem === 1 ? ' minute' : ' minutes');
  }
  function normModel(raw) {
    return String(raw || '').replace(/^ollama\//i, '').trim();
  }
  function suiteKey(raw) {
    const text = String(raw || '').trim();
    if (!text) return '';
    if (/^speed(\s*[·:]\s*[a-z0-9-]+)?$/i.test(text)) return '';
    const lapMatch = text.match(/^lap\s+\d+\s+of\s+\d+\s*·\s*(.+)$/i);
    if (lapMatch) return suiteKey(lapMatch[1]);
    const abilityPrefix = text.match(/^ability\s*[·:]\s*(.+)$/i);
    if (abilityPrefix) return suiteKey(abilityPrefix[1]);
    const openclaw = text.match(/^argos-openclaw-ability\/([^/]+)/i);
    if (openclaw) return openclaw[1].toLowerCase();
    const ability = text.match(/^ability\/([^/]+)/i);
    if (ability) return ability[1].toLowerCase();
    const docs = text.match(/^documents\/([^/]+)/i);
    if (docs) return 'documents-' + docs[1].toLowerCase();
    return /^[a-z0-9][a-z0-9-]*$/i.test(text) ? text.toLowerCase() : '';
  }
  const WHOLE_TESTS = [
    { id: 'long-jobs', title: 'Long jobs', questions: 24, summary: 'Dossiers, planning, recovery and repair jobs.' },
    { id: 'pc-admin', title: 'PC administrator', questions: 25, summary: 'Storage, access, network, backup and incident checks.' },
    { id: 'documents-long', title: 'Documents long', questions: 40, summary: 'Ten long passages: answers, quotes, not-stated and two-sentence summaries.' }
  ];
  function lapHeaders(extra) {
    const headers = Object.assign({}, extra || {});
    if (token) headers['X-Argos-Token'] = token;
    return headers;
  }
  async function lapJson(path, options) {
    const response = await fetch(path, Object.assign({ cache: 'no-store' }, options || {}));
    let value = null;
    try { value = await response.json(); } catch (_) {}
    if (!response.ok) {
      const err = new Error(value?.error || 'Could not reach the test runner.');
      err.status = response.status;
      throw err;
    }
    return value;
  }
  const lapApi = {
    WHOLE_TESTS,
    get: () => lapJson('/api/shakedown/lap', { headers: lapHeaders() }),
    start: (size, suites) => {
      const body = { size };
      if (Array.isArray(suites) && suites.length) body.suites = suites;
      return lapJson('/api/shakedown/lap/start', {
        method: 'POST',
        headers: lapHeaders({ 'Content-Type': 'application/json' }),
        body: JSON.stringify(body)
      });
    },
    cancel: () => lapJson('/api/shakedown/lap/cancel', {
      method: 'POST',
      headers: lapHeaders()
    }),
    suitesOf: (record) => {
      // The runner names its tests; a record saved before it did only shows the ones it has reached.
      if (Array.isArray(record?.suites) && record.suites.length) return record.suites.slice();
      const found = new Set();
      for (const step of record?.steps || []) {
        if (step && step.kind === 'ability' && step.suite) found.add(step.suite);
      }
      if (typeof record?.stage === 'string' && record.stage.startsWith('ability:')) {
        found.add(record.stage.slice('ability:'.length));
      }
      return [...found];
    },
    describeProgress: (record) => {
      if (!record || record.state !== 'running') return '';
      if (record.stage === 'cancelling') return 'Stopping the test…';
      const progress = record.progress;
      if (typeof record.stage === 'string' && record.stage.startsWith('speed')) {
        return 'Running the short speed test first…';
      }
      if (progress && Number.isFinite(progress.total) && progress.total > 0) {
        const done = Math.max(0, Number(progress.completed) || 0);
        const q = done < progress.total ? done + 1 : progress.total;
        const right = Number.isFinite(progress.correct) ? ', ' + progress.correct + ' right so far' : '';
        return done >= progress.total
          ? progress.total + ' of ' + progress.total + ' done' + right
          : 'Question ' + q + ' of ' + progress.total + right;
      }
      if (typeof record.stage === 'string' && record.stage.startsWith('ability:')) {
        return 'Running ' + formatSuiteTitle(record.stage.slice('ability:'.length)) + '…';
      }
      return 'Starting the test…';
    }
  };

  window.argosWorkspace = window.argosWorkspace || {};
  window.argosWorkspace.href = href;
  window.argosWorkspace.refresh = renderNav;
  window.argosWorkspace.desktop = desktopMode;
  window.argosWorkspace.token = token;
  window.argosWorkspace.route = (key) => routes[key] && (desktopMode ? routes[key].desktop : routes[key].phone) ? routes[key] : null;
  window.argosWorkspace.friendlyModel = friendlyModel;
  window.argosWorkspace.formatSuiteTitle = formatSuiteTitle;
  window.argosWorkspace.formatExperimentTitle = formatExperimentTitle;
  window.argosWorkspace.formatRunProgress = formatRunProgress;
  window.argosWorkspace.formatDuration = formatDuration;
  window.argosWorkspace.normModel = normModel;
  window.argosWorkspace.suiteKey = suiteKey;
  window.argosWorkspace.lap = lapApi;
  refreshHealth();
  window.setInterval(() => { if (!document.hidden && latest !== false) refreshHealth(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshHealth(); });
  // Mission Control shows the compact latest-run strip.
  if (desktopMode && location.pathname === '/') {
    const main = document.querySelector('main');
    if (main && !main.querySelector('.workspace-activity')) {
      const banner = document.createElement('section');
      banner.className = 'workspace-activity';
      banner.setAttribute('aria-label', 'Latest run summary');
      banner.dataset.state = 'loading';

      const rowEl = document.createElement('div');
      rowEl.className = 'workspace-activity-row';

      const mainInfo = document.createElement('div');
      mainInfo.className = 'workspace-activity-info';

      const statusPill = document.createElement('span');
      statusPill.className = 'workspace-activity-status';
      const statusDot = document.createElement('span');
      statusDot.className = 'workspace-activity-dot';
      statusDot.setAttribute('aria-hidden', 'true');
      const statusText = document.createElement('span');
      statusText.textContent = 'Checking';
      statusPill.append(statusDot, statusText);

      const titleEl = document.createElement('strong');
      titleEl.className = 'workspace-activity-title';
      titleEl.textContent = 'Loading latest run…';

      const metaEl = document.createElement('span');
      metaEl.className = 'workspace-activity-meta';
      metaEl.hidden = true;

      const resultEl = document.createElement('span');
      resultEl.className = 'workspace-activity-result';
      resultEl.hidden = true;

      const issuesEl = document.createElement('span');
      issuesEl.className = 'workspace-activity-issues';
      issuesEl.hidden = true;

      mainInfo.append(statusPill, titleEl, metaEl, resultEl, issuesEl);

      const actionsEl = document.createElement('div');
      actionsEl.className = 'workspace-activity-actions';

      const detailsBtn = document.createElement('button');
      detailsBtn.type = 'button';
      detailsBtn.className = 'workspace-activity-toggle';
      detailsBtn.setAttribute('aria-expanded', 'false');
      detailsBtn.setAttribute('aria-controls', 'workspace-activity-details');
      detailsBtn.textContent = 'Details';
      detailsBtn.hidden = true;

      const practiceLink = document.createElement('a');
      practiceLink.className = 'workspace-activity-link';
      practiceLink.href = href('practice');
      const linkText = document.createTextNode('Practice ');
      const linkArrow = document.createElement('span');
      linkArrow.setAttribute('aria-hidden', 'true');
      linkArrow.textContent = '↗';
      practiceLink.append(linkText, linkArrow);

      actionsEl.append(detailsBtn, practiceLink);
      rowEl.append(mainInfo, actionsEl);

      const detailsPanel = document.createElement('div');
      detailsPanel.id = 'workspace-activity-details';
      detailsPanel.className = 'workspace-activity-details';
      detailsPanel.hidden = true;
      const detailsList = document.createElement('dl');
      detailsList.className = 'workspace-activity-dl';
      const detailFields = {};
      for (const [key, label] of [['id', 'Run ID'], ['suite', 'Suite'], ['model', 'Model'], ['progress', 'Count'], ['updated', 'Updated'], ['issues', 'Issues']]) {
        const group = document.createElement('div');
        const dt = document.createElement('dt');
        dt.textContent = label;
        const dd = document.createElement('dd');
        const node = document.createElement(key === 'id' || key === 'suite' || key === 'model' ? 'code' : 'span');
        dd.append(node);
        group.append(dt, dd);
        detailsList.append(group);
        detailFields[key] = { group, node };
      }
      detailsPanel.append(detailsList);

      let detailsOpen = false;
      detailsBtn.addEventListener('click', () => {
        detailsOpen = !detailsOpen;
        detailsBtn.setAttribute('aria-expanded', String(detailsOpen));
        detailsBtn.textContent = detailsOpen ? 'Hide details' : 'Details';
        detailsPanel.hidden = !detailsOpen;
      });

      banner.append(rowEl, detailsPanel);
      main.prepend(banner);

      async function refreshActivity() {
        try {
          const response = await fetch('/api/activity', { cache: 'no-store', headers: token ? { 'X-Argos-Token': token } : {} });
          if (!response.ok) throw Error();
          const payload = await response.json();
          const row = Array.isArray(payload.runs) ? payload.runs[0] : null;
          if (!row) {
            banner.dataset.state = 'empty';
            banner.dataset.hasIssues = 'false';
            statusText.textContent = 'Idle';
            titleEl.textContent = 'No recorded runs yet';
            metaEl.hidden = true;
            resultEl.hidden = true;
            issuesEl.hidden = true;
            detailsBtn.hidden = true;
            detailsPanel.hidden = true;
            return;
          }
          const stateKey = ['running', 'complete', 'incomplete', 'stale'].includes(row.status) ? row.status : 'recorded';
          const issueCount = parseCount(row.issues) || 0;
          banner.dataset.state = stateKey;
          banner.dataset.hasIssues = String(issueCount > 0);
          statusText.textContent = formatRunStatus(row.status);
          titleEl.textContent = formatSuiteTitle(row.title);

          const modelLabel = formatModelLabel(row.model);
          metaEl.textContent = modelLabel;
          metaEl.hidden = !modelLabel;

          const progressLabel = formatRunProgress(row);
          resultEl.textContent = progressLabel;
          resultEl.hidden = !progressLabel;

          issuesEl.textContent = issueCount ? issueCount + ' issue' + (issueCount === 1 ? '' : 's') : '';
          issuesEl.hidden = !issueCount;

          detailsBtn.hidden = false;
          detailsBtn.setAttribute('aria-expanded', String(detailsOpen));
          detailsBtn.textContent = detailsOpen ? 'Hide details' : 'Details';
          detailsPanel.hidden = !detailsOpen;

          detailFields.id.node.textContent = row.id || 'Not recorded';
          detailFields.suite.node.textContent = row.title || 'Not recorded';
          detailFields.model.node.textContent = row.model || 'Not recorded';
          const totalCount = parseCount(row.total);
          const completedCount = parseCount(row.completed);
          detailFields.progress.node.textContent = totalCount !== null && totalCount > 0 && completedCount !== null
            ? completedCount + ' / ' + totalCount
            : totalCount !== null && totalCount > 0
              ? 'Pending / ' + totalCount
              : completedCount !== null
                ? completedCount + ' recorded'
                : 'Not reported';
          detailFields.updated.node.textContent = formatRunTime(row.updated);
          detailFields.issues.node.textContent = issueCount ? String(issueCount) : 'None reported';
        } catch {
          banner.dataset.state = 'unavailable';
          banner.dataset.hasIssues = 'false';
          statusText.textContent = 'Unavailable';
          titleEl.textContent = 'Run activity unavailable';
          metaEl.hidden = true;
          resultEl.hidden = true;
          issuesEl.hidden = true;
          detailsBtn.hidden = true;
          detailsPanel.hidden = true;
        }
      }
      refreshActivity();
      window.setInterval(refreshActivity, 30000);
    }
  }
  if (!document.querySelector('link[href^="/workspace.css"]')) {
    const style = document.createElement('link');
    style.rel = 'stylesheet';
    style.dataset.argosWorkspaceStyle = 'true';
    style.href = withToken('/workspace.css');
    document.head.appendChild(style);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { renderNav(); followSectionHash(); }, { once: true });
  } else {
    renderNav();
    followSectionHash();
  }
  window.matchMedia('(min-width: 701px)').addEventListener('change', renderNav);
  window.addEventListener('hashchange', function () { renderNav(); followSectionHash(); });
})();
