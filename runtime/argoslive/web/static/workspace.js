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
    modelLab: { desktop: '/?view=lab', phone: null, label: 'Model Lab' },
    selfImprove: { desktop: '/improve', phone: '/watch', label: 'Self-improvement' },
    library: { desktop: '/archive', phone: '/atlas', label: desktopMode ? 'Archive search' : 'Archive map' },
    // Read-only viewer mounted at /model-arena/ beside Argos on the phone's address.
    modelArena: { desktop: null, phone: '/model-arena/', label: 'Model Arena' }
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
  // One finished try against its keep rule. Newer rules add the runs up. Older ones need every run
  // with the change to beat the best run before it, so those compare that best run with the lowest one after.
  function measureTry(item) {
    const kc = item && item.keep_check;
    if (!kc || !kc.before?.length || !kc.after?.length) return null;
    const summed = kc.compare === 'totals';
    const sum = (runs, key) => runs.reduce((total, run) => total + run[key], 0);
    const pick = (runs, key, best) => summed ? sum(runs, key) : Math[best ? 'max' : 'min'](...runs.map((run) => run[key]));
    return { summed, runs: kc.after.length, needed: kc.practice_needed, met: kc.practice_met, guardMet: kc.heldout_met,
      before: pick(kc.before, 'practice', true), after: pick(kc.after, 'practice', false),
      total: summed ? sum(kc.after, 'practice_total') : kc.after[0].practice_total };
  }
  function shortIdea(text, limit) {
    const clean = String(text || '').replace(/\s+/g, ' ').trim();
    return clean.length > limit ? clean.slice(0, limit).replace(/\s+\S*$/, '').replace(/[\s,;:.…]+$/, '') + '…' : clean;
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
    const pages = { '/play': 'play', '/faceoff': 'faceoff', '/tuneup': 'tuneup', '/models': 'models', '/settings': 'settings', '/improve': 'selfImprove', '/deck': 'home', '/shakedown': 'evaluate',
      '/arena': 'arena', '/evolution': 'evolution', '/tests': 'lab', '/archive': 'library', '/archive.html': 'library',
      '/atlas': 'library', '/practice': 'practice', '/watch': 'watch', '/monitor': 'watch', '/home': 'home', '/home.html': 'home' };
    if (pages[path]) return pages[path];
    if (path === '/controls') return hash === '#message' ? 'chat' : 'settings';
    if (path === '/' || path === '' || path === '/index.html') {
      return desktopMode && /[?&]view=(lab|missions)\b/.test(window.location.search || '') ? 'modelLab' : 'home';
    }
    return '';
  }

  // The main address used to hold every page at once. Old links to a part of it open that part's own page.
  function movedSection(hash) {
    if (hash === '#improve-title' || /^#replay=/.test(hash)) return '/improve' + hash;
    if (hash === '#benchmarks-title') return '/?view=lab' + hash;
    if (hash === '#chat') return '/settings#assistant-status';
    return ['#assistant-status', '#models-title', '#storage-title', '#capabilities-title', '#hardware-title'].includes(hash) ? '/settings' + hash : '';
  }

  // Every page belongs to one of the four places. Face-off belongs to Play, archive pages to Library, advanced pages to Models.
  function tabFor(key) {
    if (key === 'chat') return 'home';
    if (key === 'faceoff') return 'play';
    if (key === 'library') return 'books';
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
    const actionsBar = document.querySelector('#settings-assistant-card .assistant-status-actions');
    if (actionsBar && !actionsBar.dataset.settingsMoved) {
      actionsBar.dataset.settingsMoved = 'true';
      const startBtn = document.getElementById('start-assistant');
      const stopBtn = document.getElementById('stop-assistant');
      const modelLink = actionsBar.querySelector('.assistant-route-link');
      if (startBtn) actionsBar.insertBefore(startBtn, modelLink || null);
      if (stopBtn) actionsBar.insertBefore(stopBtn, modelLink || null);
    }
    const assistantBody = document.getElementById('settings-assistant-section-body');
    if (assistantBody && !assistantBody.dataset.settingsMoved) {
      assistantBody.dataset.settingsMoved = 'true';
      for (const id of ['startup-status', 'startup-metrics']) {
        const node = document.getElementById(id);
        if (node) assistantBody.appendChild(node);
      }
      const grid = document.querySelector('#settings-assistant-card .assistant-evidence-grid');
      if (grid) assistantBody.appendChild(grid);
    }
    // Outer five section folds start closed; inner folds stay open inside them (except model catalogs).
    for (const id of [
      'settings-assistant-section', 'settings-models-section', 'settings-storage-section',
      'settings-capabilities-section', 'settings-remote-section', 'settings-hardware-section',
      'settings-curated-details', 'catalog-panel'
    ]) {
      const node = document.getElementById(id);
      if (node && !node.dataset.settingsInit) {
        node.open = false;
        node.dataset.settingsInit = 'true';
      }
    }
    for (const id of ['settings-storage-details', 'settings-capabilities-details', 'settings-hardware-details']) {
      const node = document.getElementById(id);
      if (node && !node.dataset.settingsInit) {
        node.open = true;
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
        'models-title': ['settings-models-section'],
        'storage-title': ['settings-storage-section', 'settings-storage-details'],
        'reboot-check': ['settings-storage-section', 'settings-storage-details'],
        'capabilities-title': ['settings-capabilities-section', 'settings-capabilities-details'],
        'ssh-recovery': ['settings-remote-section'],
        'hardware-title': ['settings-hardware-section', 'settings-hardware-details'],
        'settings-curated-details': ['settings-models-section', 'settings-curated-details'],
        'catalog-panel': ['settings-models-section', 'catalog-panel'],
      }[id];
      if (mapped) {
        for (const foldId of mapped) {
          const fold = document.getElementById(foldId);
          if (fold) fold.open = true;
        }
      }
    };
    if (!document.body.dataset.settingsHashListener) {
      document.body.dataset.settingsHashListener = 'true';
      window.addEventListener('hashchange', openForHash);
    }
    openForHash();
    const formatSizeGB = (bytes) => {
      if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) return 'unknown';
      if (bytes >= 1e9) {
        const gb = bytes / 1e9;
        return (gb >= 100 ? String(Math.round(gb)) : gb.toFixed(1).replace(/\.0$/, '')) + ' GB';
      }
      if (bytes >= 1e6) return Math.round(bytes / 1e6) + ' MB';
      if (bytes >= 1e3) return Math.round(bytes / 1e3) + ' KB';
      return bytes + ' bytes';
    };
    // Memory is sold and named in binary units: a 24 GB card has 24 GiB.
    const formatMemoryGB = (bytes) => Math.round(bytes / 2 ** 30) + ' GB';
    const sameStarter = (model, bundled) => {
      if (bundled?.state !== 'available' || model.files_present !== true || !Array.isArray(bundled.models)) return false;
      return bundled.models.some((s) => s.tag === model.tag && typeof model.manifest_digest === 'string' && model.manifest_digest === s.manifest_digest);
    };
    const setSummary = (id, text, tone) => {
      const el = document.getElementById(id);
      if (!el) return;
      el.textContent = text;
      if (tone) el.dataset.tone = tone;
      else el.removeAttribute('data-tone');
    };
    const updateCounts = () => {
      const st = window.argosSettingsState || {};
      const curatedCount = document.querySelectorAll('#model-curated .card').length;
      const curSum = document.getElementById('settings-curated-summary');
      if (curSum) curSum.textContent = curatedCount ? `Reviewed downloads (${curatedCount})` : 'Reviewed downloads';

      // 1. Assistant summary
      if (st.assistant) {
        const a = st.assistant;
        const tone = a.tone === 'fail' ? 'fail' : a.tone === 'warn' ? 'warn' : '';
        const text = a.stateWord === 'Ready'
          ? 'Startup check and full model names'
          : `${a.stateWord} · startup check and full model names`;
        setSummary('settings-assistant-summary', text, tone);
      }

      // 2. Models summary
      const mIssues = [];
      let mTone = '';
      const bump = (level) => {
        if (level === 'fail') mTone = 'fail';
        else if (level === 'warn' && mTone !== 'fail') mTone = 'warn';
      };
      const selPhase = !st.selectionError ? st.selection?.phase : null;
      if (st.selectionActive || st.selectionPending) { mIssues.push('switching model now'); bump('warn'); }
      else if (selPhase === 'rolled-back') { mIssues.push('switch restored previous model'); bump('warn'); }
      else if (selPhase === 'recovery-blocked') { mIssues.push('switch blocked — recovery needed'); bump('fail'); }
      else if (selPhase === 'failed') { mIssues.push('switch failed'); bump('fail'); }
      else if (st.selectionError) { mIssues.push('switch status unknown'); bump('warn'); }

      if (st.modelsError) {
        setSummary('settings-models-summary', ['Could not check models', ...mIssues].join(' · '), mTone || 'warn');
      } else if (!st.models) {
        setSummary('settings-models-summary', ['Checking models…', ...mIssues].join(' · '), mTone);
      } else {
        const m = st.models;
        const catMap = new Map((Array.isArray(m.catalog) ? m.catalog : []).map((c) => [c.tag, c]));
        const bundledOk = m.bundled?.state === 'available' && Array.isArray(m.bundled.models) && m.bundled.models.length > 0;
        const distinct = (Array.isArray(m.installed) ? m.installed : []).filter((row) => !sameStarter(row, m.bundled));
        const local = [];
        if (bundledOk) local.push(m.bundled.models[0]);
        for (const row of distinct) local.push(row);

        let knownBytes = 0;
        let unknownSize = 0;
        let incomplete = 0;
        for (const row of local) {
          if (row.files_present === false) incomplete += 1;
          const cat = row.catalog_manifest_match !== false ? catMap.get(row.tag) : null;
          const size = Number.isFinite(row.size_bytes) ? row.size_bytes : cat?.total_download_bytes;
          if (Number.isFinite(size)) knownBytes += size;
          else unknownSize += 1;
        }
        let base = '';
        if (m.storage_state === 'needs-attention') {
          bump('fail');
          base = bundledOk ? '1 starter model · downloaded models unknown' : 'Downloaded models unknown';
          mIssues.unshift('storage needs attention');
        } else if (m.installed === null && !bundledOk) {
          base = m.storage_state === 'not-configured' ? 'No models installed yet · storage not chosen' : 'Installed models unknown';
        } else if (local.length === 0) {
          base = m.storage_state === 'not-configured' ? 'No models installed · storage not chosen' : 'No models installed';
        } else {
          const count = local.length === 1 ? '1 model' : `${local.length} models`;
          if (unknownSize === 0) base = `${count}, ${formatSizeGB(knownBytes)}`;
          else if (unknownSize === local.length) base = `${count}, size unknown`;
          else base = `${count}, ${formatSizeGB(knownBytes)} (${unknownSize} size${unknownSize === 1 ? '' : 's'} unknown)`;
        }
        if (m.truncated) base += ', more omitted';
        if (incomplete > 0) { mIssues.push(`${incomplete} incomplete`); bump('warn'); }
        if (m.invalid_manifests > 0) { mIssues.push(`${m.invalid_manifests} unreadable model${m.invalid_manifests === 1 ? '' : 's'}`); bump('warn'); }
        if (m.bundled?.state === 'needs-attention') { mIssues.push('starter model needs attention'); bump('warn'); }

        // A download that failed before the model arrived another way needs nothing from the owner.
        const here = new Set(local.filter((row) => row.files_present).map((row) => row.tag));
        const jobs = (Array.isArray(m.jobs) ? m.jobs : []).filter((j) => !(here.has(j.tag) && ['failed', 'interrupted', 'paused'].includes(j.state)));
        const failedJobs = jobs.filter((j) => j.state === 'failed').length;
        const interruptedJobs = jobs.filter((j) => j.state === 'interrupted').length;
        const pausedJobs = jobs.filter((j) => j.state === 'paused').length;
        const activeJobs = jobs.filter((j) => ['queued', 'downloading', 'verifying', 'loading', 'testing', 'publishing', 'pausing', 'cancelling'].includes(j.state)).length;
        const dlPhase = !st.downloadError ? st.download?.phase : null;
        if (activeJobs > 0 || st.downloadActive) { mIssues.push('download running'); bump('warn'); }
        else if (failedJobs > 0 || dlPhase === 'failed') {
          mIssues.push(failedJobs > 1 ? `${failedJobs} failed downloads` : '1 failed download');
          bump('fail');
        } else if (interruptedJobs > 0 || dlPhase === 'interrupted') {
          mIssues.push(interruptedJobs > 1 ? `${interruptedJobs} interrupted downloads` : '1 interrupted download');
          bump('warn');
        } else if (pausedJobs > 0 || dlPhase === 'paused') {
          mIssues.push(pausedJobs > 1 ? `${pausedJobs} paused downloads` : '1 paused download');
          bump('warn');
        }
        setSummary('settings-models-summary', [base, ...mIssues].join(' · '), mTone);
      }

      // 3. Storage summary
      if (st.storageError) {
        setSummary('settings-storage-summary', 'Could not check storage', 'warn');
      } else if (!st.storage) {
        setSummary('settings-storage-summary', 'Checking storage…', '');
      } else if (st.storage.available === false) {
        setSummary('settings-storage-summary', 'Managed desktop workspace only', '');
      } else if (st.storage.state === 'not-configured') {
        setSummary('settings-storage-summary', 'No models drive chosen yet', 'warn');
      } else if (st.storage.state === 'needs-attention') {
        setSummary('settings-storage-summary', 'Models drive missing or needs attention', 'fail');
      } else {
        const s = st.storage;
        const locs = Array.isArray(s.locations) ? s.locations : [];
        const modelsRow = locs.find((r) => r.key === 'models')
          || (s.configured?.path ? locs.find((r) => r.path === s.configured.path) : null);
        const free = modelsRow && typeof modelsRow.free_bytes === 'number' && Number.isFinite(modelsRow.free_bytes) ? modelsRow.free_bytes : null;
        const total = modelsRow && typeof modelsRow.total_bytes === 'number' && Number.isFinite(modelsRow.total_bytes) ? modelsRow.total_bytes : null;
        const enc = modelsRow?.backing?.encrypted === true ? 'encrypted'
          : modelsRow?.backing?.encrypted === false ? 'not encrypted' : 'encryption unknown';
        const kindLabel = modelsRow?.backing?.kind === 'ram' || s.configured?.temporary === true ? 'Temporary memory'
          : modelsRow?.backing?.live_persistence ? 'Boot drive' : 'Models drive';
        const freePart = free !== null ? `${formatSizeGB(free)} free` : 'free space unknown';
        let tone = '';
        const notes = [];
        if (s.configured?.temporary === true) { notes.push('lost at reboot'); tone = 'warn'; }
        if (s.confirmed !== true) { notes.push('not confirmed yet'); if (!tone) tone = 'warn'; }
        if (free !== null && (free < 20e9 || (total !== null && total > 0 && free / total < 0.05))) {
          notes.push('nearly full'); tone = 'warn';
        }
        if (modelsRow?.reboot?.state === 'not-retained' || modelsRow?.reboot?.state === 'needs-attention') {
          notes.push('reboot check needs attention'); tone = 'warn';
        }
        const line = `${kindLabel}: ${freePart}, ${enc}` + (notes.length ? ' · ' + notes.join(' · ') : '');
        setSummary('settings-storage-summary', line, tone);
      }

      // 4. Extra capabilities summary
      if (st.capabilitiesError) {
        setSummary('settings-capabilities-summary', 'Could not check extra capabilities', 'warn');
      } else if (!st.capabilities) {
        setSummary('settings-capabilities-summary', 'Checking extra capabilities…', '');
      } else {
        const caps = Array.isArray(st.capabilities.capabilities) ? st.capabilities.capabilities : [];
        const ready = caps.filter((c) => c.ready === true).length;
        const missing = caps.filter((c) => c.state === 'dependency-missing').length;
        if (!caps.length) setSummary('settings-capabilities-summary', 'None listed', '');
        else if (ready === caps.length) setSummary('settings-capabilities-summary', `${ready} ready`, '');
        else if (ready === 0) {
          setSummary('settings-capabilities-summary', missing ? `${caps.length} optional · ${missing} need extra software` : `${caps.length} listed, none set up yet`, '');
        } else setSummary('settings-capabilities-summary', `${ready} ready · ${caps.length - ready} not set up yet`, '');
      }

      // 5. Your computer summary
      if (st.liveError) {
        setSummary('settings-hardware-summary', 'Could not check computer details', 'warn');
      } else if (!st.live) {
        setSummary('settings-hardware-summary', 'Checking computer details…', '');
      } else {
        const hw = st.live.hardware || {};
        const ram = Number.isFinite(hw.ram?.total_bytes) ? `${formatMemoryGB(hw.ram.total_bytes)} RAM` : 'RAM unknown';
        let gpu = 'GPU unknown';
        if (Array.isArray(hw.gpus)) {
          gpu = hw.gpus.length === 0 ? 'no GPU detected'
            : hw.gpus.map((g) => (g.name || 'GPU') + (Number.isFinite(g.vram_total_bytes) ? ` (${formatMemoryGB(g.vram_total_bytes)})` : ' (VRAM unknown)')).join(', ');
        }
        const svcDown = st.live.ollama?.reachable === false;
        const text = `${ram} · ${gpu}` + (svcDown ? ' · model service not answering' : '');
        setSummary('settings-hardware-summary', text, svcDown ? 'warn' : '');
      }
    };
    const paintAnswer = (data) => {
      const el = document.getElementById('settings-answer');
      if (!el) return;
      const sv = window.argosSettingsState?.assistant;
      if (sv?.modelsLine) {
        el.textContent = '';
        el.hidden = true;
        return;
      }
      el.hidden = false;
      if (data === false) {
        el.textContent = 'Argos is not answering right now.';
      } else {
        el.textContent = 'Manage your assistant, models, storage, and computer details.';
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
      window.addEventListener('argos-settings-state', () => { updateCounts(); paintAnswer(latest); });
    }
  }

  function renderNav() {
    if (!document.body) return;
    const moved = desktopMode && window.location.pathname === '/' && activeKey() === 'home' && movedSection(window.location.hash);
    if (moved) window.location.replace(withToken(moved));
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
      : routes[active].label;
    trail.lastElementChild.textContent = pageLabel;
    // The image's start-up check recognizes the main page by its title.
    if (window.location.pathname !== '/') document.title = pageLabel + ' · Argos Live';
  }

  function followSectionHash() {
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
    { id: 'long-jobs', title: 'Long jobs', questions: 24, summary: 'Following a busy workshop, a failing runbook and a long list of small changes, step by step.' },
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
  window.argosWorkspace.measureTry = measureTry;
  window.argosWorkspace.shortIdea = shortIdea;
  window.argosWorkspace.formatDuration = formatDuration;
  window.argosWorkspace.normModel = normModel;
  window.argosWorkspace.suiteKey = suiteKey;
  window.argosWorkspace.lap = lapApi;
  refreshHealth();
  window.setInterval(() => { if (!document.hidden && latest !== false) refreshHealth(); }, 30000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) refreshHealth(); });
  // Model Lab shows the compact latest-run strip.
  if (activeKey() === 'modelLab') {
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
