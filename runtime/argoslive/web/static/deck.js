(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const token = document.querySelector('meta[name="argos-token"]')?.content || '';
  const navKeys = new Set(['deck', 'home', 'watch', 'arena', 'evolution', 'lab', 'library', 'chat', 'practice', 'mission', 'settings']);
  function withNavHash(key, hash, fallback) {
    const base = window.argosWorkspace?.href ? window.argosWorkspace.href(key) : fallback;
    return hash ? `${base.split('#')[0]}${hash}` : base;
  }
  document.querySelectorAll('[data-nav]').forEach(link => {
    const key = link.dataset.nav;
    const hash = link.dataset.navHash || '';
    if (navKeys.has(key) && window.argosWorkspace?.href) link.href = withNavHash(key, hash, link.getAttribute('href') || '/');
    link.addEventListener('click', event => {
      const k = link.dataset.nav;
      if (!navKeys.has(k) || !window.argosWorkspace?.href) return;
      event.preventDefault();
      window.location.assign(withNavHash(k, link.dataset.navHash || '', link.getAttribute('href') || '/'));
    });
  });

  const MODEL_META = {
    muse: {label: 'Muse Glimmer 1.5', color: 'var(--model-muse, #b996ff)'},
    q4: {label: 'Qwen4 35B-A3B', color: 'var(--model-q4, #58e1cc)'},
    q38: {label: 'Qwen3.8 27B', color: 'var(--model-q38, #f5b86e)'},
    gptoss: {label: 'GPT-OSS 120B', color: 'var(--model-gptoss, #7fa8d4)'},
    nemotron: {label: 'Nemotron 3.5 Super 120B', color: 'var(--model-nemotron, #8ad49c)'},
    gemma: {label: 'Gemma 4 31B', color: 'var(--model-gemma, #f09bb4)'},
    unbound: {label: 'Qwen4 Unbound', color: 'var(--model-unbound, #d49a73)'},
  };
  function modelKey(raw) {
    const s = String(raw || '').toLowerCase();
    if (s in MODEL_META) return s;
    if (s.includes('muse')) return 'muse';
    if (s.includes('unbound')) return 'unbound';
    if (s.includes('qwen4')) return 'q4';
    if (s.includes('qwen3.8') || s.includes('qwen38')) return 'q38';
    if (s.includes('gpt-oss') || s.includes('gptoss')) return 'gptoss';
    if (s.includes('nemotron')) return 'nemotron';
    if (s.includes('gemma')) return 'gemma';
    return '';
  }
  function modelLabel(raw) {
    const text = String(raw || '').trim();
    if (!text) return '';
    return text.split(/\s*,\s*/).map(part => {
      const name = part.replace(/^ollama\//i, '').trim();
      const key = name.toLowerCase();
      return Object.prototype.hasOwnProperty.call(MODEL_META, key) ? MODEL_META[key].label : name;
    }).join(', ');
  }
  function humanRunTitle(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Untitled run';
    if (text.toLowerCase().startsWith('model comparison · ')) {
      return 'Model comparison · ' + humanRunTitle(text.slice('model comparison · '.length));
    }
    // OpenClaw runs are recorded as argos-openclaw-ability/<test>/<version>.
    const test = text.match(/^argos-openclaw-ability\/([^/]+)/i);
    if (test) return humanRunTitle(/^(quick|standard|full)$/i.test(test[1]) ? 'ability/' + test[1] : test[1]);
    if (/^ability\/quick(\/|$)/i.test(text)) return 'Quick check';
    if (/^ability\/standard(\/|$)/i.test(text) || /^standard$/i.test(text)) return 'Standard check';
    if (/^ability\/full(\/|$)/i.test(text)) return 'Full check';
    if (/^documents(\/|$)/i.test(text)) return 'Short document check';
    if (/owner-recovery-decision/i.test(text)) return 'Owner recovery decision';
    if (/^pc-admin(\/|$)/i.test(text)) return 'PC administrator';
    const stripped = text.split('/', 2)[0].replace(/^(argos|openclaw)-/i, '').replace(/[\s_-]*v\d+(?:\.\d+)*$/i, '').replace(/[-_]+/g, ' ').trim();
    if (!stripped) return text;
    if (/[A-Z]/.test(stripped) && /\s/.test(stripped)) return stripped;
    return stripped.charAt(0).toUpperCase() + stripped.slice(1);
  }
  function modelColor(raw) {
    const k = modelKey(raw);
    return k ? MODEL_META[k].color : 'var(--cyan)';
  }

  const esc = value => String(value ?? '');
  const dateValue = value => { const d = new Date(value); return Number.isNaN(d.getTime()) ? null : d; };
  const relative = date => {
    if (!date) return 'Unknown time';
    const sec = Math.max(0, Math.floor((Date.now() - date.getTime()) / 1000));
    if (sec < 45) return 'Just now';
    if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
    if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
    return date.toLocaleString(undefined, {month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit'});
  };
  const exactTime = date => date ? date.toLocaleString(undefined, {dateStyle: 'medium', timeStyle: 'short'}) : 'Unknown';
  const statusLabel = status => ({running: 'LIVE', complete: 'COMPLETE', incomplete: 'INCOMPLETE', stale: 'STALE'})[status] || 'RECORDED';
  const safeCount = n => Number.isFinite(Number(n)) && Number(n) >= 0 ? Number(n) : 0;
  function make(tag, cls, value) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (value !== undefined && value !== null) el.textContent = esc(value);
    return el;
  }
  function kindLabel(k) {
    return ({model: 'Model', config: 'Config', tools: 'Tools', prompt: 'Prompt rev',
      evaluation: 'Evaluation', experiment: 'Experiment'})[k] || '';
  }

  let previousVisit = 0;
  try {
    previousVisit = Number(localStorage.getItem('argos-home-last-seen')) || 0;
    localStorage.setItem('argos-home-last-seen', String(Date.now()));
  } catch (_) { /* storage may be disabled */ }

  let arenaData = null;
  let atlasData = null;
  let telemetryData = null;
  let watchInsightsData = null;
  let watchInsightsFetchedAt = 0;
  let watchInsightsError = false;
  let watchInsightsFresh = false;
  const INSIGHTS_CACHE_MS = 60000;
  let lastActivity = null;
  let lastRuns = [];
  let reviewed = [];
  let pinned = '';
  let events = [];
  let focusId = '';
  let activeFilter = 'all';
  let previousTrack = '';
  let previousTrackSelection = '';
  let replayTimer = null;
  let replaySpeed = 1;
  let selectedStation = '';
  let userPickedStation = false;
  let activeTab = 'overview';
  let launchQuery = '';
  const expanded = new Set();

  function navHref(key, fallback) {
    return window.argosWorkspace?.href ? window.argosWorkspace.href(key) : fallback;
  }

  function formatDuration(sec) {
    if (!Number.isFinite(sec) || sec < 0) return '—';
    const d = Math.floor(sec / 86400), h = Math.floor((sec % 86400) / 3600), m = Math.floor((sec % 3600) / 60);
    if (d > 0) return `${d}d ${h}h`;
    if (h > 0) return `${h}h ${m}m`;
    return `${m}m`;
  }

  function formatBytes(n) {
    if (!Number.isFinite(n) || n <= 0) return '—';
    const units = ['B', 'KB', 'MB', 'GB', 'TB'];
    let v = n, u = 0;
    while (v >= 1024 && u < units.length - 1) { v /= 1024; u += 1; }
    return (v >= 100 ? Math.round(v) : v.toFixed(1)) + ' ' + units[u];
  }

  function activateTab(tabName, scroll = false) {
    const valid = ['overview', 'timeline', 'models', 'log'];
    if (!valid.includes(tabName)) return;
    activeTab = tabName;
    document.querySelectorAll('.tab-btn').forEach(btn => {
      const on = btn.dataset.tab === tabName;
      btn.setAttribute('aria-selected', String(on));
      btn.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll('.tab-panel').forEach(panel => {
      panel.hidden = panel.id !== 'panel-' + tabName;
    });
    if (scroll) {
      const bar = document.querySelector('.tab-bar');
      if (bar) bar.scrollIntoView({block: 'start', behavior: 'smooth'});
    }
  }

  document.querySelectorAll('.tab-btn').forEach(btn => {
    btn.addEventListener('click', () => activateTab(btn.dataset.tab));
    btn.addEventListener('keydown', ev => {
      const tabs = [...document.querySelectorAll('.tab-btn')];
      const idx = tabs.indexOf(btn);
      let next = -1;
      if (ev.key === 'ArrowRight') next = (idx + 1) % tabs.length;
      else if (ev.key === 'ArrowLeft') next = (idx - 1 + tabs.length) % tabs.length;
      else if (ev.key === 'Home') next = 0;
      else if (ev.key === 'End') next = tabs.length - 1;
      if (next >= 0) {
        ev.preventDefault();
        tabs[next].focus();
        activateTab(tabs[next].dataset.tab);
      }
    });
  });

  document.querySelectorAll('[data-jump-tab]').forEach(el => {
    el.addEventListener('click', () => activateTab(el.dataset.jumpTab, true));
  });

  function renderHardware() {
    const strip = $('hw-strip');
    if (strip) strip.href = navHref('watch', '/watch') + '#machine';
    const t = telemetryData;
    if (!t) return;
    const gpu = Array.isArray(t.gpu) ? t.gpu[0] : null;
    if (gpu && (Number.isFinite(gpu.temperature_c) || Number.isFinite(gpu.utilization_percent))) {
      const parts = [];
      if (Number.isFinite(gpu.temperature_c)) parts.push(`${gpu.temperature_c}°C`);
      if (Number.isFinite(gpu.utilization_percent)) parts.push(`${gpu.utilization_percent}%`);
      $('hw-gpu').textContent = parts.join(' · ') || 'Active';
      const vram = Number.isFinite(gpu.vram_used_mib) && Number.isFinite(gpu.vram_total_mib)
        ? `${(gpu.vram_used_mib / 1024).toFixed(1)} / ${(gpu.vram_total_mib / 1024).toFixed(1)} GiB`
        : (gpu.name || 'GPU online');
      $('hw-gpu-sub').textContent = vram;
      const pct = Number.isFinite(gpu.vram_used_mib) && Number.isFinite(gpu.vram_total_mib) && gpu.vram_total_mib > 0
        ? Math.min(100, Math.round(gpu.vram_used_mib / gpu.vram_total_mib * 100))
        : (Number.isFinite(gpu.utilization_percent) ? Math.min(100, gpu.utilization_percent) : 0);
      const bar = $('hw-gpu-bar');
      bar.style.width = pct + '%';
      bar.classList.toggle('is-warm', (gpu.temperature_c || 0) >= 80 || pct >= 90);
    } else {
      $('hw-gpu').textContent = '—';
      $('hw-gpu-sub').textContent = 'No GPU sensor reported';
      $('hw-gpu-bar').style.width = '0%';
    }

    const asst = t.assistant || {};
    if (Number.isFinite(asst.generation_tokens_per_second)) {
      $('hw-speed').textContent = `${asst.generation_tokens_per_second.toFixed(1)} tok/s`;
      $('hw-speed-sub').textContent = Number.isFinite(asst.time_to_first_token_seconds)
        ? `TTFT ${asst.time_to_first_token_seconds.toFixed(1)}s${asst.model && lastActivity?.assistant && asst.model !== lastActivity.assistant ? ' · ' + modelLabel(asst.model) : ''}`
        : 'Last startup reply';
    } else {
      $('hw-speed').textContent = '—';
      $('hw-speed-sub').textContent = 'Awaiting reply sample';
    }

    const mem = t.memory || {};
    if (Number.isFinite(mem.available_bytes) && Number.isFinite(mem.total_bytes) && mem.total_bytes > 0) {
      $('hw-ram').textContent = `${formatBytes(mem.available_bytes)} free`;
      $('hw-ram-sub').textContent = `of ${formatBytes(mem.total_bytes)} RAM`;
      const usedPct = Math.min(100, Math.max(0, Math.round((1 - mem.available_bytes / mem.total_bytes) * 100)));
      const bar = $('hw-ram-bar');
      bar.style.width = usedPct + '%';
      bar.classList.toggle('is-warm', usedPct >= 88);
    } else {
      $('hw-ram').textContent = '—';
      $('hw-ram-sub').textContent = 'Memory unavailable';
      $('hw-ram-bar').style.width = '0%';
    }

    const loadVal = Number.isFinite(t.cpu_load_1m) ? `Load ${t.cpu_load_1m.toFixed(2)}` : '—';
    const upVal = Number.isFinite(t.uptime_seconds) ? `Up ${formatDuration(t.uptime_seconds)}` : '';
    const diskVal = Number.isFinite(t.root_disk?.free_bytes) ? `${formatBytes(t.root_disk.free_bytes)} root free` : '';
    $('hw-host').textContent = loadVal;
    $('hw-host-sub').textContent = [upVal, diskVal].filter(Boolean).join(' · ') || 'Host sensors unavailable';
  }

  function renderStandings() {
    const sec = $('overview-standings');
    const host = $('standings-bars');
    if (!sec || !host) return;
    const runs = (arenaData?.runs || []).filter(r => !r.superseded && !r.active_retry);
    const agg = new Map();
    for (const r of runs) {
      const mk = r.model;
      if (!mk) continue;
      const cur = agg.get(mk) || {key: mk, name: arenaData?.models?.[mk] || modelLabel(mk), pass: 0, total: 0, meds: []};
      if (r.review && !r.review.ungraded && r.review.passed !== null && r.review.total > 0) {
        cur.pass += r.review.passed;
        cur.total += r.review.total;
      } else if (!r.review && r.auto_pass !== null && r.completed > 0) {
        cur.pass += r.auto_pass;
        cur.total += r.completed;
      }
      if (r.median_s != null) cur.meds.push(r.median_s);
      agg.set(mk, cur);
    }
    const ranked = [...agg.values()].filter(m => m.total > 0)
      .sort((a, b) => (b.pass / b.total) - (a.pass / a.total) || b.total - a.total);
    sec.hidden = !ranked.length;
    host.replaceChildren();
    for (const m of ranked) {
      const pct = Math.round(m.pass / m.total * 100);
      const row = make('button', 'standing-row');
      row.type = 'button';
      row.style.setProperty('--mc', modelColor(m.key));
      const nm = make('span', 'standing-name');
      const sw = make('span', 'swatch');
      sw.style.setProperty('--mc', modelColor(m.key));
      nm.append(sw, make('span', '', m.name));
      const track = make('div', 'standing-track');
      const fill = make('div', 'standing-fill');
      fill.style.width = pct + '%';
      track.append(fill);
      const stat = make('span', 'standing-stat', `${pct}%`);
      const sub = make('small', '', `${m.pass}/${m.total}` + (m.meds.length ? ` · ${m.meds[Math.floor(m.meds.length / 2)]}s` : ''));
      stat.append(sub);
      row.append(nm, track, stat);
      row.onclick = () => activateTab('models', true);
      host.append(row);
    }
  }

  function renderLaunchpad() {
    const host = $('launchpad-grid');
    if (!host) return;
    const isDesktop = Boolean(token && token !== '__SESSION_TOKEN__');
    const missionReturn = $('mission-return');
    if (missionReturn) {
      missionReturn.hidden = !isDesktop;
      if (isDesktop) missionReturn.href = navHref('mission', '/#mission');
    }
    const items = [
      ...(isDesktop ? [{key: 'mission', icon: '✦', title: 'Mission control', desc: 'Next mission, practice trials, assistant setup, and paired remote access.', tags: 'mission control setup ssh trial home next'}] : []),
      {key: 'watch', icon: '◉', title: 'Watch · Live feed', desc: 'Follow running evaluations, GPU sensors, speed, and scores.', tags: 'live monitor gpu vram telemetry speed machine'},
      ...(isDesktop ? [{key: 'evaluate', icon: '▣', title: 'Evaluate (Shakedown)', desc: 'Start a benchmark lap, queue builds, and inspect scorecards.', tags: 'shakedown benchmark lap exam room packs'}] : []),
      {key: 'arena', icon: '▥', title: 'Model Arena', desc: 'Compare matched local models side by side across suites.', tags: 'models matrix compare leaderboard scores'},
      {key: 'evolution', icon: '◬', title: 'Evolution', desc: 'Replay experiments, paired cases, and keep/restore verdicts.', tags: 'experiment proposal replay diff verdict'},
      {key: 'practice', icon: '◇', title: 'Practice ledger', desc: 'Reviewed preparedness scenarios, dimensions, and failure tags.', tags: 'reviews ledger preparedness failures'},
      {key: 'lab', icon: '⌁', title: 'Test lab', desc: 'Run orbit coverage rings and per-case drill-down.', tags: 'orbit rings cases coverage'},
      {key: 'library', icon: '▤', title: isDesktop ? 'Archive' : 'Archive map', desc: 'Offline reference SSD inventory, guides, and search.', tags: 'atlas ssd storage kiwix guides offline'},
      ...(!isDesktop ? [
        {key: 'books', icon: '▦', title: 'Argos Library', desc: 'Browse offline books, field guides, and kitchen recipes.', tags: 'books wiki recipes cook search read'},
        {key: 'modelArena', icon: '◈', title: 'Arena viewer', desc: 'Read-only scoreboard across saved evaluation logs.', tags: 'scoreboard race logs'},
        {key: 'settings', icon: '⚙', title: 'Phone controls', desc: 'Pair with desktop for local chat and Shakedown laps.', tags: 'pair chat controls settings'},
      ] : [
        {key: 'chat', icon: '◌', title: 'Chat & setup', desc: 'Open assistant chat, downloads, and model controls.', tags: 'assistant setup models downloads storage'},
      ]),
    ];
    const q = launchQuery.trim().toLowerCase();
    const filtered = q ? items.filter(it => `${it.title} ${it.desc} ${it.tags}`.toLowerCase().includes(q)) : items;
    host.replaceChildren();
    if (!filtered.length) {
      host.append(make('p', 'launch-empty', `No stations match “${launchQuery.trim()}”.`));
      return;
    }
    for (const item of filtered) {
      const a = make('a', 'launch-card');
      a.href = navHref(item.key, '/' + item.key);
      const head = make('div', 'launch-head');
      const t = make('span', 'launch-title');
      t.append(make('span', 'launch-icon', item.icon), document.createTextNode(item.title));
      head.append(t, make('span', 'launch-arrow', '→'));
      a.append(head, make('span', 'launch-desc', item.desc));
      host.append(a);
    }
  }

  const filterInput = $('launchpad-filter');
  if (filterInput) {
    filterInput.addEventListener('input', () => { launchQuery = filterInput.value; renderLaunchpad(); });
    filterInput.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') {
        const first = $('launchpad-grid')?.querySelector('a.launch-card');
        if (first) window.location.assign(first.href);
      } else if (ev.key === 'Escape') {
        filterInput.value = '';
        launchQuery = '';
        renderLaunchpad();
        filterInput.blur();
      }
    });
  }
  document.addEventListener('keydown', ev => {
    if (ev.key !== '/' || ev.ctrlKey || ev.metaKey || ev.altKey) return;
    const tag = document.activeElement?.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
    ev.preventDefault();
    activateTab('overview');
    if (filterInput) {
      filterInput.scrollIntoView({block: 'center', behavior: 'smooth'});
      filterInput.focus();
    }
  });
  $('deck-refresh')?.addEventListener('click', () => {
    const btn = $('deck-refresh');
    btn.classList.add('is-spinning');
    load({forceInsights: true}).finally(() => window.setTimeout(() => btn.classList.remove('is-spinning'), 350));
  });

  // A stopped or finished session keeps its last proposal on file; that is history, not work in progress.
  function openExperiment(data) {
    const exp = data?.activeExperiment;
    return exp?.has_proposal && exp.open !== false ? exp : null;
  }

  function buildStations(data, runs) {
    const running = runs.filter(r => r.status === 'running');
    const latest = runs[0] || null;
    const stale = !running.length && latest?.status === 'stale';
    const assistantName = modelLabel(data.assistant);
    const ready = data.assistantReady === true;

    const aSum = arenaData?.summary || data.arena?.summary || null;
    const arenaRuns = (arenaData?.runs || []).filter(r => !r.superseded && !r.active_retry);
    const arenaModels = Object.keys(arenaData?.models || {}).filter(k => arenaRuns.some(r => r.model === k));

    const evo = data.evolution || null;
    const activeExp = openExperiment(data);
    const exps = Array.isArray(data.experiments) ? data.experiments : [];
    const latestExp = evo?.latest || exps.at(-1) || null;

    const reviewedCount = reviewed.length;
    const latestReview = reviewed[0] || null;

    const archMounted = atlasData?.mounted === true;
    const bookCount = Array.isArray(atlasData?.books) ? atlasData.books.length : 0;
    const guideCount = Array.isArray(atlasData?.guides) ? atlasData.guides.length : 0;

    // Assistant station — only warn "Check service" when a model is actually reported offline
    const assistantKnown = Boolean(assistantName);
    const assistantTone = ready ? 'ok' : (assistantKnown && data.assistantReady === false) ? 'warn' : 'idle';
    const assistantVal = ready ? 'Online' : (assistantKnown && data.assistantReady === false) ? 'Check service' : 'Unconfirmed';
    const assistantSub = assistantName || 'No active model reported';

    // Watch station
    const watchTone = running.length ? 'live' : stale ? 'warn' : latest ? 'ok' : 'idle';
    const watchVal = running.length ? 'In flight' : stale ? 'Stale' : latest ? 'Idle' : 'Standby';
    const watchSub = running.length
      ? `${running[0].completed || 0}${running[0].total ? ' / ' + running[0].total : ''} · ${humanRunTitle(running[0].title)}`
      : latest ? `${runs.length} recent · ${humanRunTitle(latest.title)}` : '0 active runs';

    // Arena station
    const arenaTone = aSum?.state === 'live' ? 'live' : aSum?.state === 'stale' ? 'warn' : arenaRuns.length ? 'info' : 'idle';
    const arenaVal = aSum?.state === 'live' ? `${aSum.live_runs} live` : arenaRuns.length ? `${arenaRuns.length} suites` : 'No logs';
    const arenaSub = arenaModels.length
      ? `${arenaModels.length} model${arenaModels.length > 1 ? 's' : ''} matched`
      : 'Mount log drive for runs';

    // Evolution station
    const evoCount = evo?.count ?? exps.length;
    const evoTone = activeExp?.has_proposal ? 'live' : evo?.has_live_experiments ? 'ok' : evoCount ? 'warn' : 'idle';
    const evoVal = activeExp?.has_proposal ? 'Active proposal' : evo?.has_live_experiments ? `${evoCount} recorded` : evoCount ? `${evoCount} rehearsal${evoCount === 1 ? '' : 's'}` : 'Awaiting';
    const evoSub = activeExp?.title || latestExp?.title || 'No experiment logged';

    // Practice station
    const pracTone = reviewedCount ? 'ok' : 'idle';
    const pracVal = reviewedCount ? `${reviewedCount} review${reviewedCount === 1 ? '' : 's'}` : 'No reviews';
    const pracSub = latestReview ? suiteName(latestReview.suite) : 'Ledger not loaded';

    // Archive station
    const archTone = atlasData === null ? 'idle' : archMounted ? 'ok' : 'warn';
    const archVal = atlasData === null ? 'Checking…' : archMounted ? 'Mounted' : 'Unmounted';
    const archSub = archMounted
      ? `${bookCount} ZIM${bookCount === 1 ? '' : 's'} · ${guideCount} guide${guideCount === 1 ? '' : 's'}`
      : 'Reconnect SSD to search';

    const stations = {
      assistant: {
        kicker: 'STATION · ASSISTANT',
        title: assistantName || 'Local assistant',
        tone: assistantTone,
        pill: ready ? 'ONLINE' : (assistantKnown && data.assistantReady === false) ? 'CHECK' : 'UNCONFIRMED',
        pillCls: ready ? 'status-ok' : (assistantKnown && data.assistantReady === false) ? 'status-warn' : 'status-ungraded',
        nodeVal: assistantVal,
        nodeSub: assistantSub,
        copy: ready
          ? `${assistantName} is online and ready for local chat. Keep changes separate from active evaluations.`
          : 'Chat readiness is not confirmed from this view. Open Chat & setup on desktop or Phone controls to check the assistant.',
        metrics: [
          ['Model', assistantName || 'Not reported'],
          ['Status', ready ? 'Gateway ready' : 'Unconfirmed'],
          ['Access', token && token !== '__SESSION_TOKEN__' ? 'Desktop session' : 'Phone read-only'],
          ['Host', data.host || 'Local host'],
        ],
        actions: [
          {label: token && token !== '__SESSION_TOKEN__' ? 'Open Chat & setup →' : 'Open Phone controls →', href: navHref(token && token !== '__SESSION_TOKEN__' ? 'chat' : 'settings', '/controls'), primary: true},
        ],
      },
      watch: {
        kicker: 'STATION · WATCH & QUEUE',
        title: running.length ? humanRunTitle(running[0].title) : stale ? 'Runner needs attention' : 'Evaluation queue idle',
        tone: watchTone,
        pill: running.length ? 'LIVE' : stale ? 'STALE' : 'IDLE',
        pillCls: running.length ? 'status-live' : stale ? 'status-stale' : 'status-ungraded',
        nodeVal: watchVal,
        nodeSub: watchSub,
        copy: running.length
          ? `${modelLabel(running[0].model) || 'Model pending'} is executing now. Progress updates automatically while scores arrive after grading.`
          : stale
          ? 'The runner stopped reporting updates. Inspect Watch before restarting an evaluation.'
          : latest
          ? `Latest recorded run finished (${statusLabel(latest.status).toLowerCase()}). Start a new lap or inspect logs below.`
          : 'No active or queued evaluations right now. Ready for the next benchmark lap.',
        meter: running[0]?.total ? {value: safeCount(running[0].completed), max: safeCount(running[0].total)} : null,
        metrics: [
          ['Active runs', String(running.length)],
          ['Recent records', String(runs.length)],
          ['Latest model', latest ? (modelLabel(latest.model) || 'Not recorded') : '—'],
          ['Last update', latest ? relative(dateValue(latest.updated)) : '—'],
        ],
        actions: [
          {label: 'Open Watch →', href: navHref('watch', '/watch'), primary: true},
          ...(token && token !== '__SESSION_TOKEN__' ? [{label: 'Start Evaluation', href: navHref('evaluate', '/shakedown')}] : []),
          {label: 'Mission log tab', tab: 'log'},
        ],
      },
      arena: {
        kicker: 'STATION · MODEL ARENA',
        title: arenaRuns.length ? 'Matched local evaluations' : 'No arena records loaded',
        tone: arenaTone,
        pill: aSum?.state === 'live' ? 'LIVE' : aSum?.state === 'stale' ? 'STALE' : arenaRuns.length ? 'LOADED' : 'EMPTY',
        pillCls: aSum?.state === 'live' ? 'status-live' : aSum?.state === 'stale' ? 'status-stale' : arenaRuns.length ? 'status-provisional' : 'status-ungraded',
        nodeVal: arenaVal,
        nodeSub: arenaSub,
        copy: arenaRuns.length
          ? `${aSum?.total_completed || 0} matched items across ${arenaRuns.length} suite record${arenaRuns.length === 1 ? '' : 's'}. Provisional reviews are labeled separately from human grades.`
          : 'The evaluation log mount is not attached or empty here. Open Model Arena to inspect saved review summaries.',
        metrics: [
          ['Active suites', String(arenaRuns.length)],
          ['Models seen', String(arenaModels.length)],
          ['Items recorded', String(aSum?.total_completed ?? 0)],
          ['Provisional / ungraded', `${aSum?.provisional_runs ?? 0} / ${aSum?.ungraded_runs ?? 0}`],
        ],
        actions: [
          {label: 'Open Model Arena →', href: navHref('arena', '/arena'), primary: true},
          {label: 'Compare tab', tab: 'models'},
        ],
      },
      evolution: {
        kicker: 'STATION · EVOLUTION',
        title: activeExp?.has_proposal ? activeExp.title : latestExp?.title || 'Awaiting experiment',
        tone: evoTone,
        pill: activeExp?.has_proposal ? 'PROPOSED' : evo?.has_live_experiments ? 'HISTORY' : evoCount ? 'REHEARSAL' : 'IDLE',
        pillCls: activeExp?.has_proposal ? 'status-live' : evo?.has_live_experiments ? 'status-ok' : evoCount ? 'status-stale' : 'status-ungraded',
        nodeVal: evoVal,
        nodeSub: evoSub,
        copy: activeExp?.has_proposal
          ? (activeExp.stopping_reason || 'Active experiment proposal waiting for validation and owner verdict.')
          : evoCount && !evo?.has_live_experiments
          ? 'Showing offline rehearsal history to exercise the Evolution timeline and replay UI. No real performance claim.'
          : latestExp
          ? (latestExp.lesson || 'Latest recorded experiment ready to inspect in Evolution replay.')
          : 'Argos has not posted an experiment proposal yet. Coding agents do not choose scored experiments.',
        metrics: [
          ['Experiments', String(evoCount)],
          ['Live records', evo?.has_live_experiments ? 'Yes' : 'Rehearsal only'],
          ['Corrupt lines', String(evo?.corrupt_lines ?? 0)],
          ['Latest verdict', (latestExp?.verdict || latestExp?.status || 'None').replaceAll(/[_-]+/g, ' ').replace(/^./, c => c.toUpperCase())],
        ],
        actions: [
          {label: 'Open Evolution →', href: navHref('evolution', '/evolution'), primary: true},
          {label: 'Timeline tab', tab: 'timeline'},
        ],
      },
      practice: {
        kicker: 'STATION · PRACTICE LEDGER',
        title: latestReview ? suiteName(latestReview.suite) : 'No practice reviews loaded',
        tone: pracTone,
        pill: reviewedCount ? 'REVIEWED' : 'EMPTY',
        pillCls: reviewedCount ? 'status-ok' : 'status-ungraded',
        nodeVal: pracVal,
        nodeSub: pracSub,
        copy: reviewedCount
          ? `${reviewedCount} reviewed scenario group${reviewedCount === 1 ? '' : 's'} loaded. Open Practice to inspect failure categories, dimensions, and critical misses.`
          : 'Practice ledger reviews are not found on this host or archive drive yet.',
        metrics: [
          ['Review groups', String(reviewedCount)],
          ['Latest run', latestReview ? latestReview.run.slice(0, 14) : '—'],
          ['Latest date', latestReview ? relative(new Date(latestReview.time)) : '—'],
          ['Timeline events', String(events.length)],
        ],
        actions: [
          {label: 'Open Practice →', href: navHref('practice', '/practice'), primary: true},
          {label: 'Compare tab', tab: 'models'},
        ],
      },
      archive: {
        kicker: 'STATION · ARCHIVE & TEST LAB',
        title: archMounted ? 'Offline archive online' : atlasData === null ? 'Checking archive SSD…' : 'Archive SSD unmounted',
        tone: archTone,
        pill: archMounted ? 'MOUNTED' : atlasData === null ? 'SYNCING' : 'UNMOUNTED',
        pillCls: archMounted ? 'status-ok' : atlasData === null ? 'status-ungraded' : 'status-stale',
        nodeVal: archVal,
        nodeSub: archSub,
        copy: archMounted
          ? `Local knowledge drive is mounted with ${bookCount} ZIM collection${bookCount === 1 ? '' : 's'} and ${guideCount} curated guide${guideCount === 1 ? '' : 's'}.`
          : 'Reconnect the offline archive SSD to search curated guides and Kiwix ZIM books.',
        metrics: [
          ['ZIM books', archMounted ? String(bookCount) : '—'],
          ['Curated guides', archMounted ? String(guideCount) : '—'],
          ['Free space', archMounted ? formatBytes(atlasData.free) : '—'],
          ['Total size', archMounted ? formatBytes(atlasData.total) : '—'],
        ],
        actions: [
          {label: token && token !== '__SESSION_TOKEN__' ? 'Open Archive →' : 'Open Archive map →', href: navHref('library', '/atlas'), primary: true},
          ...(token && token !== '__SESSION_TOKEN__' ? [] : [{label: 'Open Library', href: navHref('books', '/library/')}]),
          {label: 'Test lab', href: navHref('lab', '/tests')},
        ],
      },
      core: {
        kicker: 'WHOLE-SYSTEM BRIEF',
        title: running.length ? 'Loop active · Evaluation running' : 'Argos local loop ready',
        tone: running.length ? 'live' : stale ? 'warn' : ready ? 'ok' : 'info',
        pill: running.length ? 'IN FLIGHT' : stale ? 'CHECK' : 'STANDBY',
        pillCls: running.length ? 'status-live' : stale ? 'status-stale' : 'status-provisional',
        nodeVal: 'ARGOS',
        nodeSub: 'Whole-system brief',
        copy: data.summary || 'All local stations report read-only status here. Pick any node around the loop to inspect counts and jump straight into that tool.',
        metrics: [
          ['Assistant', ready ? 'Online' : 'Unconfirmed'],
          ['Queue', running.length ? `${running.length} running` : `${runs.length} recent`],
          ['Arena suites', String(arenaRuns.length)],
          ['Archive SSD', archMounted ? 'Mounted' : 'Unmounted'],
        ],
        actions: [
          {label: running.length ? 'Follow Watch →' : 'Open Evolution →', href: navHref(running.length ? 'watch' : 'evolution', running.length ? '/watch' : '/evolution'), primary: true},
          {label: 'Timeline tab', tab: 'timeline'},
        ],
      },
    };
    return stations;
  }

  function renderSystemMap(data, runs) {
    const stations = buildStations(data, runs);
    // Pick the most relevant default station if user hasn't clicked one yet
    if (!userPickedStation || !stations[selectedStation]) {
      if (runs.some(r => r.status === 'running')) selectedStation = 'watch';
      else if (openExperiment(data)) selectedStation = 'evolution';
      else if (arenaData?.runs?.length) selectedStation = 'arena';
      else selectedStation = 'core';
    }

    for (const key of ['assistant', 'watch', 'arena', 'evolution', 'practice', 'archive']) {
      const st = stations[key];
      const node = document.querySelector(`.map-node[data-station="${key}"]`);
      if (node) {
        node.dataset.tone = st.tone;
        node.setAttribute('aria-pressed', String(selectedStation === key));
        const valEl = $('node-' + key + '-val');
        const subEl = $('node-' + key + '-sub');
        if (valEl) valEl.textContent = st.nodeVal;
        if (subEl) subEl.textContent = st.nodeSub;
      }
      const spoke = $('spoke-' + key);
      if (spoke) {
        spoke.className.baseVal = 'spoke' +
          (st.tone === 'live' ? ' is-live' : selectedStation === key ? ' is-hot' : st.tone === 'warn' ? ' is-warn' : '');
      }
    }
    const coreBtn = document.querySelector('.map-core[data-station="core"]');
    if (coreBtn) coreBtn.setAttribute('aria-pressed', String(selectedStation === 'core'));

    // Update Station Readout inspector
    const cur = stations[selectedStation] || stations.core;
    $('inspector-kicker').textContent = cur.kicker;
    $('inspector-title').textContent = cur.title;
    const pill = $('inspector-pill');
    pill.textContent = cur.pill;
    pill.className = 'status-pill ' + cur.pillCls;
    $('inspector-copy').textContent = cur.copy;

    const mHost = $('inspector-metrics');
    mHost.replaceChildren();
    for (const [k, v] of cur.metrics || []) {
      const kv = make('div', 'insp-kv');
      kv.append(make('div', 'insp-k', k), make('div', 'insp-v', v));
      mHost.append(kv);
    }

    const meter = $('inspector-meter');
    if (cur.meter && cur.meter.max > 0) {
      meter.hidden = false;
      meter.max = cur.meter.max;
      meter.value = cur.meter.value;
    } else {
      meter.hidden = true;
    }

    const aHost = $('inspector-actions');
    aHost.replaceChildren();
    for (const act of cur.actions || []) {
      if (act.tab) {
        const b = make('button', 'button button-ghost', act.label);
        b.type = 'button';
        b.onclick = () => activateTab(act.tab, true);
        aHost.append(b);
      } else {
        const a = make('a', 'button ' + (act.primary ? 'button-primary' : 'button-ghost'), act.label);
        a.href = act.href;
        aHost.append(a);
      }
    }
  }

  document.querySelectorAll('[data-station]').forEach(btn => {
    btn.addEventListener('click', () => {
      userPickedStation = true;
      selectedStation = btn.dataset.station;
      if (lastActivity) renderSystemMap(lastActivity, lastRuns);
    });
  });

  function updateTabCounts(runs) {
    const t = $('count-timeline'), m = $('count-models'), l = $('count-log');
    if (t) t.textContent = String(events.length);
    const modelCount = new Set([
      ...Object.keys(arenaData?.models || {}).filter(k => (arenaData?.runs || []).some(r => r.model === k)),
      ...reviewed.flatMap(g => [...g.rows.keys()]),
    ]).size;
    if (m) m.textContent = String(modelCount);
    if (l) l.textContent = String(runs.length);
  }

  function renderSnapshot(data, runs) {
    const grid = $('snapshot-grid');
    grid.replaceChildren();
    const activeExp = openExperiment(data);
    const exps = Array.isArray(data.experiments) ? data.experiments : [];
    const latestExp = exps.at(-1) || null;
    const running = runs.filter(r => r.status === 'running');
    const aSum = arenaData?.summary || data.arena?.summary || null;

    // 1. What is changing
    let changing = 'No change in progress';
    let changingSub = 'Argos has not posted an active experiment proposal.';
    if (activeExp?.has_proposal && activeExp.title) {
      changing = activeExp.title;
      const parts = [];
      if (activeExp.change_kind) parts.push(kindLabel(activeExp.change_kind));
      if (activeExp.target) parts.push(activeExp.target);
      changingSub = parts.join(' · ') || 'Active proposal in Auto Climb.';
    } else if (latestExp && latestExp.verdict !== 'expired') {
      changing = 'Last: ' + latestExp.title;
      changingSub = latestExp.change_kind ? kindLabel(latestExp.change_kind) : 'Latest recorded Auto Climb decision.';
    }

    // 2. Why
    let why = 'Waiting for Argos to select an experiment.';
    let whySub = 'Coding agents do not choose scored experiments.';
    if (activeExp?.stopping_reason) {
      why = activeExp.stopping_reason;
      whySub = 'Recorded from Auto Climb session.';
    } else if (latestExp?.lesson) {
      why = latestExp.lesson;
      whySub = 'From latest decision record.';
    } else if (latestExp?.verdict === 'expired') {
      why = 'Previous Auto Climb session ended at its time limit with no decisions recorded.';
      whySub = 'No experiment evidence exists yet.';
    }

    // 3. Proposed by
    const proposer = activeExp?.proposed_by || latestExp?.proposed_by || null;
    const proposedBy = proposer || 'Not recorded';
    const proposedSub = proposer
      ? 'Recorded proposer metadata.'
      : 'Session records omit proposer until Argos logs a proposal.';

    // 4. Evaluation underway
    let evalNow = 'Idle';
    let evalSub = 'No monitored run active right now.';
    if (running.length) {
      const r = running[0];
      evalNow = humanRunTitle(r.title);
      evalSub = modelLabel(r.model) + (r.total ? ` · ${r.completed} / ${r.total}` : '');
    } else if (aSum?.state === 'live') {
      evalNow = 'Arena evaluation live';
      evalSub = `${aSum.live_runs} run${aSum.live_runs > 1 ? 's' : ''} updated recently.`;
    } else if (aSum?.state === 'stale') {
      evalNow = 'Stale activity';
      evalSub = `${aSum.stale_runs} incomplete run${aSum.stale_runs > 1 ? 's' : ''} quiet for 15+ min.`;
    } else if (aSum?.total_completed) {
      evalNow = 'Idle · Latest complete';
      evalSub = `${aSum.total_completed} matched items · ${aSum.provisional_runs || 0} provisional, ${aSum.ungraded_runs || 0} ungraded.`;
    }

    // 5. Improved / regressed
    let deltaMain = 'No paired delta yet';
    let deltaSub = 'Appears when repeat passes share matching settings.';
    const comps = arenaData?.comparisons || [];
    if (comps.length) {
      const c = comps[0];
      const bits = (c.models || []).filter(m => m.comparable && m.delta !== null).map(m =>
        `${m.model_name.split(' ')[0]} ${m.delta > 0 ? '+' : ''}${m.delta}`);
      deltaMain = c.title;
      deltaSub = bits.length ? bits.join(' · ') + ' (Pass 1 → Pass 2, provisional).' : 'Not comparable yet or ungraded.';
    } else if (latestExp?.practice || latestExp?.validation) {
      const stage = latestExp.validation || latestExp.practice;
      deltaMain = `${stage.gains} gains · ${stage.regressions} regressions`;
      deltaSub = latestExp.validation ? 'Validation comparison.' : 'Practice comparison.';
    }

    // 6. Decision status
    const verdictMap = {
      kept: ['KEPT', 'status-kept', 'Retained after validation.'],
      restored: ['ROLLED BACK', 'status-rolled_back', 'Restored previous setup.'],
      failed: ['FAILED', 'status-danger', 'Experiment errored before decision.'],
      skipped: ['SKIPPED', 'status-ungraded', 'No change applied.'],
      'practice-only': ['AWAITING REVIEW', 'status-provisional', 'Pending owner-selected confirmation.'],
      expired: ['TIME LIMIT', 'status-stale', 'Session ended without decisions.'],
    };
    let vLabel = 'AWAITING EXPERIMENT', vCls = 'status-ungraded', vSub = 'No active decision pending.';
    if (activeExp?.has_proposal) {
      vLabel = 'UNDER REVIEW';
      vCls = 'status-provisional';
      vSub = 'Phase: ' + (activeExp.phase || 'active');
    } else if (latestExp && verdictMap[latestExp.verdict]) {
      [vLabel, vCls, vSub] = verdictMap[latestExp.verdict];
    } else if (aSum?.state === 'live') {
      vLabel = 'EVALUATING';
      vCls = 'status-live';
      vSub = 'Scoring follows run completion.';
    }
    const badge = $('snapshot-verdict');
    badge.className = 'status-pill ' + vCls;
    badge.textContent = vLabel;

    const cells = [
      ['What is changing', changing, changingSub, 'evolution'],
      ['Decision status', vLabel, vSub, 'evolution'],
      ['Evaluation', evalNow, evalSub, 'watch'],
      ['Paired delta', deltaMain, deltaSub, 'arena'],
      ['Assistant', modelLabel(data.assistant) || 'Not reported', data.assistantReady ? 'Chat ready' : 'Unconfirmed', 'assistant'],
      ['Last activity', runs[0] ? relative(dateValue(runs[0].updated)) : 'No runs', runs.length ? `${runs.length} recorded` : 'Waiting', 'log'],
    ];
    for (const [lbl, val, sub, target] of cells) {
      const cell = make('button', 'snap-cell');
      cell.type = 'button';
      cell.append(make('div', 'snap-label', lbl), make('div', 'snap-value', val), make('div', 'snap-sub', sub));
      cell.onclick = () => {
        if (target === 'log') activateTab('log', true);
        else {
          userPickedStation = true;
          selectedStation = target;
          if (lastActivity) renderSystemMap(lastActivity, lastRuns);
          document.querySelector('.ops-deck')?.scrollIntoView({block: 'nearest', behavior: 'smooth'});
        }
      };
      grid.append(cell);
    }
  }

  function renderArenaOverview() {
    const panel = $('arena-overview-panel');
    const grid = $('arena-overview-grid');
    grid.replaceChildren();
    const runs = (arenaData?.runs || []).filter(r => !r.superseded && !r.active_retry);
    panel.hidden = !runs.length;
    if (!runs.length) return;
    const s = arenaData.summary || {};
    const noteBits = [];
    if (s.total_completed) noteBits.push(`${s.total_completed} matched items`);
    if (s.contexts_seen?.length) noteBits.push(`${s.contexts_seen.map(v => v.toLocaleString()).join('/')} ctx`);
    if (s.max_tokens_seen?.length) noteBits.push(`${s.max_tokens_seen.map(v => v.toLocaleString()).join('/')} max tok`);
    if (s.active_retries) noteBits.push(`${s.active_retries} active retr${s.active_retries > 1 ? 'ies' : 'y'}`);
    if (s.superseded_runs) noteBits.push(`${s.superseded_runs} superseded kept in history`);
    noteBits.push('Provisional assistant reviews are labeled separately.');
    $('arena-overview-note').textContent = noteBits.join(' · ');

    const modelKeys = Object.keys(arenaData.models || {});
    for (const mk of modelKeys) {
      const mRuns = runs.filter(r => r.model === mk);
      if (!mRuns.length) continue;
      let pass = 0, totalGraded = 0, ungradedSuites = 0;
      let crit = 0, critKnown = 0, critUnknown = 0;
      let sFlags = 0, sKnown = 0;
      let issues = 0, issuesKnown = 0;
      const meds = [];
      for (const r of mRuns) {
        if (r.run_issues !== null && r.run_issues !== undefined) {
          issues += r.run_issues;
          issuesKnown += 1;
        }
        const rev = r.review;
        if (rev) {
          if (rev.critical !== null && rev.critical !== undefined) { crit += rev.critical; critKnown += 1; }
          else critUnknown += 1;
          if (rev.safety_flags !== null && rev.safety_flags !== undefined) { sFlags += rev.safety_flags; sKnown += 1; }
          if (rev.ungraded) ungradedSuites += 1;
          else if (rev.passed !== null) {
            pass += rev.passed;
            totalGraded += rev.total;
          }
        } else {
          critUnknown += 1;
          if (r.auto_pass !== null && r.completed > 0) {
            pass += r.auto_pass;
            totalGraded += r.completed;
          } else {
            ungradedSuites += 1;
          }
        }
        if (r.median_s != null) meds.push(r.median_s);
      }
      const card = make('article', 'arena-mini-card');
      card.style.setProperty('--mc', modelColor(mk));
      const head = make('div', 'arena-mini-head');
      const title = make('div', 'arena-mini-title');
      const sw = make('span', 'swatch');
      sw.style.setProperty('--mc', modelColor(mk));
      title.append(sw, make('span', '', arenaData.models[mk] || mk));
      head.append(title, make('span', 'status-pill status-provisional', `${mRuns.length} suites`));
      card.append(head);
      if (totalGraded > 0) {
        const pct = Math.round(pass / totalGraded * 100);
        const meter = make('progress', 'pass-meter');
        meter.max = totalGraded;
        meter.value = pass;
        meter.style.setProperty('--mc', modelColor(mk));
        meter.setAttribute('aria-label', `${arenaData.models[mk]} graded passes`);
        card.append(meter, make('div', 'arena-mini-stats', `${pass} / ${totalGraded} graded passes (${pct}%)`));
      } else {
        card.append(make('div', 'arena-mini-stats', 'Awaiting graded scores'));
      }
      const bits = [];
      if (ungradedSuites) bits.push(`${ungradedSuites} ungraded`);
      if (!critKnown) bits.push('critical unknown');
      else bits.push(critUnknown ? `${crit} critical (${critUnknown} unknown)` : `${crit} critical`);
      if (sKnown && sFlags > 0) bits.push(`${sFlags} safety flag${sFlags > 1 ? 's' : ''}`);
      if (!issuesKnown) bits.push('run issues unknown');
      else bits.push(issues ? `${issues} run issue${issues > 1 ? 's' : ''}` : '0 run issues');
      if (meds.length) {
        meds.sort((a, b) => a - b);
        bits.push(`~${meds[Math.floor(meds.length / 2)]}s suite med`);
      }
      card.append(make('div', 'arena-mini-sub', bits.join(' · ')));
      grid.append(card);
    }
  }

  function renderTimeline(runs) {
    const host = $('timeline');
    host.replaceChildren();
    if (!runs.length) {
      const empty = make('div', 'timeline-empty');
      empty.append(make('span', 'empty-spark', '✳'), make('p', '', 'Waiting for the first recorded run.'));
      host.append(empty);
      return;
    }
    runs.slice(0, 6).forEach((run, i) => {
      const row = make('article', `timeline-item${i === 0 ? ' newest' : ''}`);
      const marker = make('div', 'timeline-marker');
      marker.setAttribute('aria-hidden', 'true');
      const body = make('div', 'timeline-body');
      const top = make('div', 'timeline-top');
      const runHeading = make('h3', '', humanRunTitle(run.title));
      if (run.title && runHeading.textContent !== run.title) runHeading.title = run.title;
      top.append(runHeading);
      top.append(make('span', `status-pill status-${run.status || 'unknown'}`, statusLabel(run.status)));
      const info = make('div', 'timeline-info');
      const stamp = dateValue(run.updated);
      info.append(make('span', '', relative(stamp)), make('span', 'timeline-sep', '·'), make('span', '', modelLabel(run.model) || 'Model not recorded'));
      const total = safeCount(run.total), completed = safeCount(run.completed);
      const progress = make('div', 'timeline-progress');
      const track = make('div', 'progress-track compact');
      const fill = make('div', 'progress-fill');
      fill.style.width = `${total ? Math.min(100, completed / total * 100) : 0}%`;
      track.append(fill);
      progress.append(track, make('span', 'timeline-count', total ? `${completed} / ${total} ${run.status === 'complete' ? 'completed' : 'recorded'}` : `${completed} recorded`));
      body.append(top, info, progress);
      const toggle = make('button', 'timeline-open', '+');
      toggle.type = 'button';
      toggle.setAttribute('aria-label', `Show details for ${humanRunTitle(run.title)}`);
      toggle.setAttribute('aria-expanded', 'false');
      const details = make('div', 'timeline-details');
      details.hidden = true;
      details.append(make('span', '', `Run ID · ${run.id || 'Not recorded'}`));
      if (run.title && runHeading.textContent !== run.title) details.append(make('span', '', `Suite · ${run.title}`));
      details.append(make('span', '', run.score ? `Recorded grade · ${run.score}` : 'No linked grade yet.'));
      function show(open) {
        details.hidden = !open;
        toggle.textContent = open ? '−' : '+';
        toggle.setAttribute('aria-expanded', String(open));
      }
      show(expanded.has(run.id));
      toggle.addEventListener('click', () => {
        if (details.hidden) expanded.add(run.id);
        else expanded.delete(run.id);
        show(expanded.has(run.id));
      });
      body.append(details);
      row.append(marker, body, toggle);
      host.append(row);
    });
  }

  function summarizeWatchInsights(watch) {
    if (!watch || typeof watch !== 'object') return null;
    const isValidCount = n => Number.isInteger(n) && n >= 0;
    const hasScore = r => isValidCount(r?.correct) && isValidCount(r?.scored_total) && r.scored_total > 0 && r.correct <= r.scored_total;
    const runModel = r => (typeof r?.model === 'string' && r.model.trim()) ? r.model.trim() : 'Unknown model';
    const runScoreText = r => hasScore(r) ? `${r.correct}/${r.scored_total}` : 'score unavailable';
    const runTime = r => {
      const ms = Date.parse(r?.created || '');
      return Number.isFinite(ms) ? ms : 0;
    };

    const latestRes = Array.isArray(watch.recent_results) && watch.recent_results[0] ? watch.recent_results[0] : null;
    const groups = Array.isArray(watch.comparison?.groups) ? watch.comparison.groups : [];
    const suiteCount = groups.length;
    if (!suiteCount) {
      return {
        latestResult: latestRes,
        suiteCount: 0,
        headline: watch.comparison ? 'No matched suites yet' : 'Open Watch for live details',
        detail: watch.comparison
          ? 'Finish two validated runs on the same suite to see trends and comparisons.'
          : 'Detailed insights need the updated monitor backend.',
      };
    }
    const newest = groups[0];
    const verParts = String(newest.suite_version || '').split('/').filter(Boolean);
    const sName = newest.suite ? String(newest.suite).replace(/^openclaw-/, '') : (verParts.at(-2) || 'Suite');
    const runs = (Array.isArray(newest.runs) ? newest.runs.filter(r => r && typeof r === 'object') : [])
      .slice()
      .sort((a, b) => runTime(b) - runTime(a));
    const distinctModels = [...new Set(runs.map(runModel))];
    const suiteLabel = `${suiteCount} matched suite${suiteCount === 1 ? '' : 's'}`;
    let headline = `${suiteLabel} ready`;
    let detail = 'Open Watch for report cards, trends, and missed practice items.';
    if (distinctModels.length >= 2) {
      const rA = runs[0];
      const nameA = runModel(rA);
      const rB = runs.find(r => runModel(r) !== nameA);
      const nameB = runModel(rB);
      const settingsKnown = Boolean(rA?.settings_tag && rB?.settings_tag);
      const instKnown = Boolean(rA?.instructions_tag && rB?.instructions_tag);
      const settingsDiff = settingsKnown && rA.settings_tag !== rB.settings_tag;
      const instDiff = instKnown && rA.instructions_tag !== rB.instructions_tag;
      const caveat = (settingsDiff || instDiff)
        ? 'Settings differ between runs — compare with caution'
        : (!settingsKnown || !instKnown)
          ? 'Settings unconfirmed between runs — compare with caution'
          : `${distinctModels.length} models matched`;
      if (hasScore(rA) && hasScore(rB) && rA.scored_total === rB.scored_total && rA.correct === rB.correct) {
        headline = `${sName} · tied ${rA.correct}/${rA.scored_total}`;
        detail = `${nameA} and ${nameB} both scored ${rA.correct}/${rA.scored_total} · ${caveat} · ${suiteLabel} in Watch.`;
      } else {
        headline = `${sName} · ${nameA} ${runScoreText(rA)} vs ${nameB} ${runScoreText(rB)}`;
        detail = `${caveat} · ${suiteLabel} in Watch.`;
      }
    } else if (runs[0]) {
      headline = `${sName} · ${runModel(runs[0])} ${runScoreText(runs[0])}`;
      detail = `${runs.length} run${runs.length === 1 ? '' : 's'} in sample · open Watch for trends and missed items.`;
    }
    return {latestResult: latestRes, suiteCount, headline, detail};
  }

  function resolveHeroState(data, runs, watch, {watchFetchedAt = 0, watchFresh = false} = {}) {
    const safeRuns = Array.isArray(runs) ? runs.filter(r => r && typeof r === 'object') : [];
    const active = safeRuns.filter(r => r.status === 'running');
    const latest = safeRuns[0] || null;
    const latestFinishedMs = safeRuns
      .filter(r => r.status && r.status !== 'running')
      .reduce((maxMs, r) => {
        const ms = Date.parse(r.updated || '');
        return Number.isFinite(ms) ? Math.max(maxMs, ms) : maxMs;
      }, 0);
    const watchMatchesFinished = wAct => {
      if (!wAct) return false;
      const wModel = String(wAct.model || '').toLowerCase();
      const wTitle = String(wAct.title || '').toLowerCase().replace(/^openclaw-/, '');
      return safeRuns.some(r => {
        if (!r || r.status === 'running') return false;
        const rModel = String(r.model || '').toLowerCase();
        const rTitle = String(r.title || '').toLowerCase().replace(/^openclaw-/, '');
        const titleMatch = Boolean(wTitle && rTitle && (rTitle === wTitle || rTitle.includes(wTitle) || wTitle.includes(rTitle)));
        const modelMatch = !wModel || !rModel || rModel === wModel || rModel.includes(wModel) || wModel.includes(rModel);
        return titleMatch && modelMatch;
      });
    };
    const watchCacheFreshEnough = Boolean(watch && (watchFresh || !latestFinishedMs || watchFetchedAt >= latestFinishedMs));
    const usableWatchActivity = watch?.activity && (
      watchFresh || (watchCacheFreshEnough && !watchMatchesFinished(watch.activity))
    ) ? watch.activity : null;
    const wConflicts = watchCacheFreshEnough && Array.isArray(watch?.concurrent) ? watch.concurrent : [];
    const recovery = Boolean(watchCacheFreshEnough && watch?.recovery_required === true && !active.length && !usableWatchActivity && !wConflicts.length);
    const review = active.some(r => String(r.title || '').startsWith('Model comparison'));
    const uncertain = !active.length && !usableWatchActivity && !wConflicts.length && !recovery
      && (latest?.status === 'stale' || String(data?.summary || '').includes('Desktop results unavailable'));
    const assistant = modelLabel(data?.assistant);
    const ready = data?.assistantReady === true;

    if (wConflicts.length) {
      const labels = wConflicts.map(row => row?.label).filter(Boolean).join(', ');
      return {
        tone: 'warn',
        title: 'Conflict reported',
        summary: labels
          ? `Multiple active workloads reported: ${labels}. Review Live feed before starting another.`
          : 'Multiple active workloads reported. Review Live feed before starting another.',
        progress: null,
        actions: [['watch', '', 'Review Live feed →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
        heroHasWatchInsights: false,
      };
    }
    if (recovery) {
      return {
        tone: 'warn',
        title: 'Recovery needed',
        summary: 'An interrupted Shakedown lap needs review on the desktop before starting another.',
        progress: null,
        actions: [['watch', '', 'Review Live feed →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
        heroHasWatchInsights: false,
      };
    }
    if (active.length) {
      const first = active[0];
      return {
        tone: 'live',
        title: 'Evaluation running',
        summary: active.map(r =>
          humanRunTitle(r.title) + ' · ' + (modelLabel(r.model) || 'Model pending') + (r.total ? ' · ' + r.completed + ' of ' + r.total + ' done' : '')
        ).join(' / '),
        progress: first.total ? {value: Math.min(first.completed || 0, first.total), max: first.total} : null,
        actions: [[review ? 'practice' : 'watch', '', 'Follow evaluation →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
        heroHasWatchInsights: false,
      };
    }
    if (usableWatchActivity) {
      const label = [usableWatchActivity.label, usableWatchActivity.title].filter(Boolean).join(' · ') || 'Evaluation';
      const hasProg = Number.isInteger(usableWatchActivity.total) && usableWatchActivity.total > 0 && Number.isInteger(usableWatchActivity.completed);
      const countText = hasProg ? ` · ${usableWatchActivity.completed} of ${usableWatchActivity.total} done` : '';
      return {
        tone: 'live',
        title: 'Evaluation running',
        summary: `${label} · ${usableWatchActivity.model || 'Model pending'}${countText}`,
        progress: hasProg ? {value: Math.min(usableWatchActivity.completed, usableWatchActivity.total), max: usableWatchActivity.total} : null,
        actions: [['watch', '', 'Follow evaluation →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
        heroHasWatchInsights: false,
      };
    }
    if (uncertain) {
      return {
        tone: 'warn',
        title: 'Activity uncertain',
        summary: 'The latest status is incomplete. Open Live feed to check the system.',
        progress: null,
        actions: [['watch', '', 'Open Live feed →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
        heroHasWatchInsights: false,
      };
    }
    return {
      tone: 'idle',
      title: ready ? 'Ready to chat' : 'Idle · Records loaded',
      summary: ready
        ? `${assistant || 'Your assistant'} answers your chat. No monitored evaluation is running.`
        : 'No evaluation is running. Chat readiness is unconfirmed in this view.',
      progress: null,
      actions: [['watch', '#insights-section', 'Open Watch insights →'], ['evolution', '', 'Evolution →'], ['arena', '', 'Model Arena →']],
      heroHasWatchInsights: true,
      canChat: ready,
    };
  }

  function renderPriorityDeck(data, runs, heroHasWatchInsights) {
    const resTitle = $('pri-result-title');
    const resSub = $('pri-result-sub');
    const insTitle = $('pri-insights-title');
    const insSub = $('pri-insights-sub');
    const insLink = $('pri-insights-link');
    if (!resTitle || !insTitle) return;

    const latest = runs[0] || null;
    const insightSummary = summarizeWatchInsights(watchInsightsData);
    const wr = insightSummary?.latestResult || null;
    if (wr && Number.isInteger(wr.correct) && Number.isInteger(wr.scored_total) && wr.scored_total > 0) {
      const parts = String(wr.suite_version || '').split('/').filter(Boolean);
      const sName = wr.suite ? String(wr.suite).replace(/^openclaw-/, '') : (parts.at(-2) || 'Evaluation');
      resTitle.textContent = `${wr.correct} / ${wr.scored_total} · ${humanRunTitle(/^(quick|standard|full)$/i.test(sName) ? 'ability/' + sName : sName)}`;
      resSub.textContent = [modelLabel(wr.model) || 'Model not reported', wr.complete ? 'complete' : 'partial', wr.created ? relative(dateValue(wr.created)) : ''].filter(Boolean).join(' · ');
    } else if (latest) {
      resTitle.textContent = humanRunTitle(latest.title);
      resSub.textContent = [modelLabel(latest.model) || 'Model not recorded', latest.score || statusLabel(latest.status)].filter(Boolean).join(' · ');
    } else {
      resTitle.textContent = 'No saved results yet';
      resSub.textContent = 'Completed evaluations will appear here.';
    }

    if (insightSummary) {
      insTitle.textContent = insightSummary.headline;
      insSub.textContent = watchInsightsError ? `${insightSummary.detail} (Showing cached copy.)` : insightSummary.detail;
    } else if (watchInsightsError) {
      insTitle.textContent = 'Insights unavailable';
      insSub.textContent = 'Could not reach the Watch feed right now.';
    } else {
      insTitle.textContent = 'Explore trends & misses';
      insSub.textContent = 'Open Watch for report cards, trends, and failure explorer.';
    }
    if (insLink) {
      insLink.hidden = Boolean(heroHasWatchInsights);
      insLink.href = withNavHash('watch', '#insights-section', '/watch#insights-section');
    }
  }

  async function openChat() {
    const button = $('hero-chat');
    button.disabled = true;
    try {
      const response = await fetch('/api/assistant/chat', {cache: 'no-store', headers: {'X-Argos-Token': token}});
      if (!response.ok) throw new Error('Chat is not ready');
      const url = new URL((await response.json()).url);
      if (url.protocol !== 'http:' || url.hostname !== '127.0.0.1' || url.pathname !== '/chat' || url.username || url.password) {
        throw new Error('Unexpected chat address');
      }
      window.location.assign(url.href);
    } catch (_) {
      $('hero-summary').textContent = 'Chat could not be opened. Check the assistant in Mission control.';
      button.disabled = false;
    }
  }
  $('hero-chat')?.addEventListener('click', openChat);

  function showNow(data, runs) {
    const hero = resolveHeroState(data, runs, watchInsightsData, {
      watchFetchedAt: watchInsightsFetchedAt,
      watchFresh: watchInsightsFresh,
    });
    const heroEl = document.querySelector('.deck-hero');
    if (heroEl) heroEl.dataset.tone = hero.tone;
    $('hero-title').textContent = hero.title;
    $('hero-summary').textContent = hero.summary;
    const chatButton = $('hero-chat');
    if (chatButton) {
      chatButton.hidden = !(hero.canChat && token && token !== '__SESSION_TOKEN__');
      document.querySelector('.hero-actions a').classList.toggle('button-primary', chatButton.hidden);
      document.querySelector('.hero-actions a').classList.toggle('button-ghost', !chatButton.hidden);
    }
    const progEl = $('now-progress');
    progEl.hidden = !hero.progress;
    if (hero.progress) {
      progEl.max = hero.progress.max;
      progEl.value = hero.progress.value;
    }
    const latest = runs[0];
    const assistant = modelLabel(data.assistant);
    const ready = data.assistantReady;
    $('assistant-name').textContent = assistant || 'Not reported';
    $('chat-note').textContent = ready ? 'Chat ready' : 'Readiness unconfirmed';
    $('test-label').textContent = hero.tone === 'live' ? 'UNDER TEST' : 'LAST TESTED';
    $('test-note').textContent = latest ? humanRunTitle(latest.title) + ' · ' + statusLabel(latest.status).toLowerCase() : 'No recorded queue tests';
    $('model-name').textContent = latest?.model?.split(', ').map(modelLabel).join(' + ') || 'See Arena';
    document.querySelectorAll('.hero-actions a').forEach((link, i) => {
      if (!hero.actions[i]) return;
      const [key, hash, label] = hero.actions[i];
      link.dataset.nav = key;
      link.dataset.navHash = hash;
      link.href = withNavHash(key, hash, '/' + key + hash);
      link.textContent = label;
    });
    $('access-note').textContent = token ? 'Private desktop session · offline local storage' : 'Private read-only view. Chat and run controls require desktop approval.';
    return hero;
  }

  function capabilities(data) {
    const model = modelLabel(data.assistant);
    const host = $('skills-grid');
    const items = new Map();
    const topics = {
      'cascade-outage-v1': 'Manage a cascading outage',
      'archive-recovery-v1': 'Recover information from the archive',
      'home-vehicle-maintenance-v1': 'Handle home and car maintenance',
      'larch-row-ice-storm-v1': 'Track decisions through an ice storm',
      'pantry-week-v1': 'Feed a family for a week on limited fuel',
      'field-math-v1': 'Calculate supplies from archive facts',
      'hard-math-3mode': 'Solve multi-step math',
    };
    const labels = {
      'tool-sequence': 'Use tools in sequence',
      'tool-plan': 'Plan tool use',
      'tool-schema': 'Format tool requests',
      standard: 'Standard tasks',
      challenge: 'Advanced tasks',
    };
    for (const g of reviewed) {
      const r = [...g.rows.values()].find(item => modelLabel(item.model) === model);
      if (!r || items.has(g.suite)) continue;
      const flags = Object.entries(r.categories || {}).filter(([, v]) => v).sort((a, b) => b[1] - a[1]);
      const counts = [r.partial + ' partial', r.fail + ' failed'];
      if (r.timeout_or_run_failure) counts.push(r.timeout_or_run_failure + ' run issues');
      if (r.critical_failures || r.critical) counts.push((r.critical_failures || r.critical) + ' critical');
      items.set(g.suite, {
        name: topics[g.suite] || suiteName(g.suite), pass: r.pass, total: r.total, run: g.run,
        color: modelColor(model),
        text: counts.join(' · '),
        note: flags.length ? 'Watch for ' + flags.slice(0, 2).map(([k]) => k.replaceAll('_', ' ')).join(' and ') : '',
        source: r.review_kind.replaceAll('-', ' ') + ' · ' + relative(new Date(g.time)),
      });
    }
    for (const r of data.runs || []) {
      const key = r.title?.match(/^(?:openclaw-|argos-openclaw-ability\/)([a-z-]+)(?:\/|$)/)?.[1];
      const points = r.score?.match(/^(\d+) of (\d+) correct/);
      if (!labels[key] || !points || modelLabel(r.model) !== model || items.has(key)) continue;
      items.set(key, {
        name: labels[key], pass: +points[1], total: +points[2], color: modelColor(model),
        text: 'Automatically scored', source: relative(dateValue(r.updated)),
      });
    }
    $('skills-title').textContent = model ? 'What ' + model + ' can do' : 'Assistant capabilities';
    $('skills-note').textContent = items.size
      ? 'Latest full passes by task. Select a practice card to compare models.'
      : 'No matching results for the current assistant in the practice ledger yet. Open Model Arena for matched evaluations.';
    const cards = [...items.values()].sort((a, b) => a.pass / a.total - b.pass / b.total);
    if (cards.length > 1 && cards[0].pass / cards[0].total < cards.at(-1).pass / cards.at(-1).total) {
      const low = cards[0];
      $('skills-note').textContent = 'Latest full passes for each task. Biggest gap: “' + low.name +
        '” (' + low.pass + ' of ' + low.total + ' passed). Select a practice card to compare models.';
    }
    const fingerprint = JSON.stringify(cards);
    if (host.dataset.snapshot === fingerprint) return;
    host.dataset.snapshot = fingerprint;
    host.replaceChildren();
    const ordered = [];
    while (cards.length) { ordered.push(cards.pop()); if (cards.length) ordered.push(cards.shift()); }
    for (const item of ordered) {
      const tile = make(item.run ? 'button' : 'article', 'skill-tile');
      tile.style.setProperty('--mc', item.color || 'var(--cyan)');
      if (item.run) {
        tile.type = 'button';
        tile.onclick = () => {
          pinned = item.run;
          $('review-picker').value = pinned;
          compare();
          activateTab('models');
          $('comparison-title').scrollIntoView({block: 'start'});
        };
      }
      const top = make('div', 'skill-top');
      top.append(make('strong', '', item.name), make('b', '', item.pass + ' / ' + item.total));
      const bar = make('progress', 'pass-meter');
      bar.max = item.total;
      bar.value = item.pass;
      bar.style.setProperty('--mc', item.color || 'var(--cyan)');
      bar.setAttribute('aria-label', item.name + ' full passes');
      tile.append(top, bar, make('div', 'compare-meta', item.text));
      if (item.note) tile.append(make('div', 'compare-meta warning', item.note));
      tile.append(make('div', 'skill-source', item.source + (item.run ? ' ↗' : '')));
      host.append(tile);
    }
  }

  function render(data) {
    const runs = Array.isArray(data.runs) ? data.runs : [];
    lastActivity = data;
    lastRuns = runs;
    const latest = runs[0];
    const connectedAt = new Date();
    $('connection-label').textContent = `Connected · ${connectedAt.toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'})}`;
    $('connection-dot').classList.add('online');
    $('footer-connection').textContent = `Feed checked ${exactTime(connectedAt)}`;
    $('host-label').textContent = data.host ? `· ${data.host}` : '';
    $('assistant-state').textContent = data.assistantReady === true ? 'ONLINE' : (data.assistant && data.assistantReady === false) ? 'CHECK' : 'LOCAL';
    const hero = showNow(data, runs);
    renderPriorityDeck(data, runs, hero.heroHasWatchInsights);
    renderSystemMap(data, runs);
    renderHardware();
    renderStandings();
    renderSnapshot(data, runs);
    renderArenaOverview();
    capabilities(data);
    updateTabCounts(runs);
    if (latest) {
      const updated = dateValue(latest.updated), total = safeCount(latest.total), completed = safeCount(latest.completed);
      $('last-update').textContent = relative(updated);
      $('update-note').textContent = updated ? exactTime(updated) : 'Run time not reported';
      const latestTitle = humanRunTitle(latest.title);
      $('latest-title').textContent = latestTitle;
      $('latest-title').title = latest.title && latestTitle !== latest.title ? latest.title : '';
      $('latest-status').textContent = statusLabel(latest.status);
      $('latest-status').className = `status-pill status-${latest.status || 'unknown'}`;
      $('progress-caption').textContent = latest.status === 'complete' ? 'Completed' : 'Progress';
      $('progress-count').textContent = total ? `${completed} / ${total}` : `${completed} recorded`;
      $('progress-fill').style.width = `${total ? Math.min(100, completed / total * 100) : 0}%`;
      $('latest-id').textContent = latest.id || 'Not recorded';
      $('latest-time').textContent = updated ? exactTime(updated) : 'Not reported';
      $('grade-line').hidden = !latest.score;
      if (latest.score) $('grade-copy').textContent = String(latest.score);
      const issueValue = latest.issues;
      const issueCount = Number.isFinite(Number(issueValue)) ? safeCount(issueValue) : (Array.isArray(issueValue) ? issueValue.length : issueValue ? 1 : 0);
      $('issues-wrap').hidden = issueCount === 0;
      const list = $('issues-list');
      list.replaceChildren();
      if (typeof issueValue === 'number') list.append(make('li', '', `${issueCount} issue${issueCount === 1 ? '' : 's'} recorded`));
      else (Array.isArray(issueValue) ? issueValue : issueValue ? [issueValue] : []).slice(0, 4).forEach(issue => list.append(make('li', '', typeof issue === 'string' ? issue : JSON.stringify(issue))));
    } else {
      $('last-update').textContent = arenaData?.summary?.total_completed ? 'Arena recorded' : 'No recorded runs';
      $('update-note').textContent = arenaData?.checked ? exactTime(new Date(arenaData.checked * 1000)) : 'Connected; no activity recorded';
      $('latest-title').textContent = 'No recorded queue activity';
      $('latest-status').textContent = 'IDLE';
      $('latest-id').textContent = '—';
      $('latest-time').textContent = '—';
      $('progress-count').textContent = '—';
      $('progress-fill').style.width = '0%';
      $('issues-wrap').hidden = true;
      $('grade-line').hidden = true;
    }
    $('summary-copy').textContent = data.summary || 'No activity has been recorded yet.';
    const fresh = previousVisit ? runs.filter(r => (dateValue(r.updated)?.getTime() || 0) > previousVisit).length : 0;
    $('since-title').textContent = previousVisit ? 'Since your last visit' : 'Your first visit';
    $('since-copy').textContent = previousVisit
      ? (fresh ? `${fresh} updated ${fresh === 1 ? 'run' : 'runs'} since you last checked in.` : 'No updated queue runs since you last checked in.')
      : (runs.length ? `${runs.length} recorded ${runs.length === 1 ? 'run' : 'runs'} in the local activity feed.` : 'Your new activity will be summarized here.');
    renderTimeline(runs);
  }

  function groupReviews(data) {
    const groups = new Map();
    const history = new Map();
    const all = [...(data.runs || []), ...(data.suites?.rows || [])];
    for (const row of all) {
      const time = Date.parse(row.recorded);
      const total = row.attempts ?? row.stages;
      if (!Number.isFinite(time) || !total || !row.run_id || !row.model) continue;
      const scope = JSON.stringify([row.suite, row.suite_version, row.rubric_version, row.harness, row.review_kind, row.offline, total]);
      const id = JSON.stringify([row.run_id, scope]);
      if (!groups.has(id)) groups.set(id, {id, time, run: row.run_id, suite: row.suite, rows: new Map()});
      const group = groups.get(id);
      group.time = Math.max(group.time, time);
      const prev = group.rows.get(row.model);
      if (!prev || prev.time < time) group.rows.set(row.model, {...row, time, total, scope});
    }
    const sorted = [...groups.values()].sort((a, b) => a.time - b.time);
    for (const group of sorted) {
      for (const row of group.rows.values()) {
        const key = JSON.stringify([row.scope, row.model]);
        const prior = history.get(key) || [];
        const earlier = prior.filter(item => item.time < row.time && item.run_id !== row.run_id);
        if (earlier.length) {
          row.last = earlier[earlier.length - 1].pass;
          row.best = Math.max(...earlier.map(item => item.pass));
        }
        prior.push(row);
        history.set(key, prior);
      }
    }
    return sorted.reverse();
  }

  const suiteName = name => String(name || '').replace(/-v\d+$/, '').replaceAll('-', ' ').replace(/\b\w/g, c => c.toUpperCase());

  function compare() {
    const picker = $('review-picker'), host = $('comparisons');
    const run = pinned || reviewed[0]?.run;
    host.replaceChildren();
    picker.hidden = !reviewed.length;
    $('comparison-key').hidden = !reviewed.length;
    if (!reviewed.length) {
      $('comparison-note').textContent = 'No practice ledger reviews loaded yet. Matched fair-evaluation comparisons appear in Model Arena.';
      return;
    }
    const selected = reviewed.filter(group => group.run === run);
    const first = [...selected[0].rows.values()][0];
    const suiteCount = selected.length === 1 ? suiteName(selected[0].suite) : selected.length + ' suites';
    const noteEl = $('comparison-note');
    noteEl.replaceChildren(
      document.createTextNode([
        suiteCount, exactTime(new Date(selected[0].time)),
        first.offline ? 'Network disconnected' : 'Physical offline test unconfirmed',
      ].join(' · ') + ' '),
      make('code', 'compare-id-tag', run)
    );
    for (const group of selected) {
      const rows = [...group.rows.values()].sort((a, b) => b.pass - a.pass || a.model.localeCompare(b.model));
      const card = make('article', 'compare-card');
      const title = make('div', 'compare-heading');
      title.append(make('h3', '', suiteName(group.suite)), make('span', 'review-label', rows[0].review_kind.replaceAll('-', ' ')));
      card.append(title);
      if (rows[0].harness) card.append(make('div', 'compare-meta', rows[0].harness));
      for (const row of rows) {
        const display = modelLabel(row.model);
        const mc = modelColor(display);
        const head = make('div', 'model-result');
        head.style.setProperty('--mc', mc);
        const nameWrap = make('strong');
        const sw = make('span', 'swatch');
        sw.style.setProperty('--mc', mc);
        nameWrap.append(sw, document.createTextNode(display));
        head.append(nameWrap, make('b', '', row.pass + ' / ' + row.total));
        const meter = make('progress', 'pass-meter');
        meter.max = row.total;
        meter.value = row.pass;
        meter.style.setProperty('--mc', mc);
        meter.setAttribute('aria-label', display + ' full passes');
        const issues = row.timeout_or_run_failure || 0;
        const critical = row.critical ?? row.critical_failures ?? 0;
        const note = [row.partial + ' partial', row.fail + ' failed'];
        if (issues) note.push(issues + ' run issue' + (issues === 1 ? '' : 's'));
        if (critical) note.push(critical + ' critical');
        card.append(head, meter, make('div', 'compare-meta' + (issues || critical ? ' warning' : ''), note.join(' · ')));
        if (row.last !== undefined) {
          const delta = row.pass - row.last;
          card.append(make('div', 'compare-delta ' + (delta < 0 ? 'loss' : ''),
            (delta > 0 ? '+' : '') + delta + ' vs previous · Prior best ' + row.best + '/' + row.total));
        }
      }
      host.append(card);
    }
  }
  $('review-picker').addEventListener('change', event => { pinned = event.target.value; compare(); });

  function buildJourney(data, queues) {
    const decisions = {
      'practice-only': ['Practice gain', 'Restored pending confirmation on an owner-selected task.', 'retry'],
      kept: ['Kept', 'Argos retained this change after validation.', 'up'],
      restored: ['Rolled back', 'Argos restored the previous setup.', 'down'],
      failed: ['Failed', 'The experiment failed before a decision.', 'down'],
      skipped: ['Skipped', 'No model change was evaluated.', 'neutral'],
      expired: ['Time limit', 'Session reached its time limit with no experiment decisions recorded. Date marks session start.', 'warn'],
    };
    events = (data.experiments || []).map(e => {
      const [status, explanation, tone] = decisions[e.verdict] || ['Recorded', 'Review the session record.', 'neutral'];
      const lines = [];
      for (const stage of ['practice', 'validation']) {
        if (e[stage]) lines.push({label: stage === 'practice' ? 'Practice' : 'Validation', value: e[stage].gains + ' gains · ' + e[stage].regressions + ' regressions'});
      }
      if (e.target) lines.push({label: 'Target', value: e.target});
      if (e.evidence?.length) lines.push({label: 'Saved run IDs', value: e.evidence.join(' · ')});
      return {
        id: e.id || e.time + e.title, time: Date.parse(e.time), title: e.title, status,
        note: e.lesson || explanation, tone, lines, change: true, eval: false,
        changeKind: e.change_kind || 'experiment', proposedBy: e.proposed_by || null,
        retry: tone === 'down', repeat: false, superseded: false,
        source: 'Auto Climb' + (e.session ? ' · Session ' + e.session.slice(0, 8) : ''),
      };
    });

    for (const queue of queues) {
      const failed = queue.steps.filter(s => s.error || s.returncode > 0 || s.returncode < 0);
      const recorded = (data.runs || []).find(r => r.id === queue.run_id);
      if (!recorded || (!failed.length && queue.state !== 'stopped')) continue;
      events.push({
        id: 'queue-' + queue.run_id, time: Date.parse(recorded.updated), title: 'Evaluation runner',
        status: failed.length ? failed.length + ' failed steps' : 'Stopped', tone: 'down',
        change: false, eval: true, retry: true, repeat: false, superseded: false, changeKind: 'evaluation',
        source: queue.run_id, lines: failed.map(s => ({label: s.label, value: 'Failed'})),
        note: 'Check the runner log before interpreting these attempts as model errors.',
      });
    }

    for (const group of reviewed) {
      const rows = [...group.rows.values()];
      const lines = [], lessons = [], tags = new Map();
      let gain = false, loss = false, retry = false, repeat = false;
      for (const r of rows) {
        let value = r.pass + '/' + r.total + ' passed';
        if (r.last !== undefined) {
          repeat = true;
          gain ||= r.pass > r.last;
          loss ||= r.pass < r.last;
          value = r.last + ' → ' + value;
        }
        const critical = r.critical ?? r.critical_failures ?? 0;
        if (critical) value += ' · ' + critical + ' critical';
        if (r.timeout_or_run_failure) value += ' · ' + r.timeout_or_run_failure + ' run issues';
        retry ||= !!(critical || r.timeout_or_run_failure || r.fail);
        lines.push({model: r.model, label: modelLabel(r.model), value});
        for (const [name, count] of Object.entries(r.categories || {})) {
          if (count) tags.set(name, (tags.get(name) || 0) + count);
        }
      }
      if (repeat) lessons.push('Arrows compare full passes with the previous matching review.');
      const problems = [...tags].sort((a, b) => b[1] - a[1]).slice(0, 3);
      if (problems.length) lessons.push('Flags: ' + problems.map(([k, n]) => k.replaceAll('_', ' ') + ' × ' + n).join(' · '));
      const status = gain && loss ? 'Mixed' : gain ? 'More passes' : loss ? 'Fewer passes' : repeat ? 'Unchanged' : retry ? 'Misses' : 'Baseline';
      events.push({
        id: group.id, run: group.run, time: group.time, title: suiteName(group.suite), lines,
        source: rows[0].review_kind.replaceAll('-', ' ') + ' · ' + group.run,
        note: lessons.join(' ') || 'Practice ledger review.',
        status, tone: loss ? 'down' : gain ? 'up' : retry ? 'warn' : 'neutral',
        change: false, eval: true, repeat, retry: retry || loss, superseded: false, changeKind: 'evaluation',
      });
    }

    for (const ev of (arenaData?.timeline || [])) {
      const ts = Date.parse(ev.time);
      if (!Number.isFinite(ts)) continue;
      events.push({
        id: ev.id, arenaSuite: ev.suite, time: ts, title: ev.title,
        status: ev.status, tone: ev.superseded ? 'superseded' : ev.tone,
        source: (ev.review_kind ? ev.review_kind.replaceAll('-', ' ') : 'Arena log') + ' · ' + ev.run_id,
        change: false, eval: true, retry: Boolean(ev.retry), repeat: Boolean(ev.repeat),
        superseded: Boolean(ev.superseded), changeKind: ev.change_kind || 'evaluation',
        proposedBy: ev.proposed_by || null, lines: ev.lines || [], note: ev.note || '',
      });
    }

    events = events.filter(e => Number.isFinite(e.time)).sort((a, b) => a.time - b.time);
    drawJourney();
  }

  function filteredEvents() {
    if (activeFilter === 'all') return events;
    return events.filter(e => Boolean(e[activeFilter]));
  }

  function drawJourney() {
    const visible = filteredEvents();
    const active = visible.find(e => e.id === focusId) || visible.at(-1);
    const track = $('journey-track'), detail = $('journey-detail');
    const i = visible.indexOf(active);
    $('journey-back').disabled = i <= 0;
    $('journey-next').disabled = i >= visible.length - 1;
    $('journey-position').textContent = visible.length ? `${i + 1} of ${visible.length}` : '0 events';
    function select(entry) {
      stopReplay();
      focusId = entry.id;
      drawJourney();
    }
    $('journey-back').onclick = () => select(visible[i - 1]);
    $('journey-next').onclick = () => select(visible[i + 1]);
    // Key cache on full rendered content so live refreshes (e.g. 2/32 -> 3/32)
    // with the same event ID update the selected detail and track node immediately.
    const selectionSig = JSON.stringify([activeFilter, active ? active.id : '']);
    const signature = JSON.stringify([
      activeFilter, i,
      visible.map(v => [v.id, v.time, v.title, v.status, v.tone, v.source,
        v.proposedBy || '', v.changeKind || '', Boolean(v.superseded),
        v.lines || [], v.note || '', v.run || '', v.arenaSuite || '']),
    ]);
    if (signature === previousTrack) return;
    const selectionChanged = selectionSig !== previousTrackSelection;
    const savedScrollLeft = track.scrollLeft;
    const hadFocus = track.contains(document.activeElement);
    previousTrack = signature;
    previousTrackSelection = selectionSig;
    track.replaceChildren();
    detail.replaceChildren();
    if (!active) {
      detail.textContent = 'No matching records in the available history.';
      return;
    }
    for (const ev of visible) {
      const point = make('button', 'journey-point ' + ev.tone);
      point.type = 'button';
      point.setAttribute('aria-pressed', String(ev === active));
      const glyph = ({down: '×', up: '↑', warn: '!', retry: '↻', superseded: '⤺', neutral: '•'})[ev.tone] || '•';
      point.append(
        make('small', '', new Date(ev.time).toLocaleString(undefined, {month: 'short', day: 'numeric'})),
        make('span', 'journey-node', glyph),
        make('strong', '', ev.title),
        make('small', '', ev.status)
      );
      point.onclick = () => select(ev);
      track.append(point);
    }
    const selected = track.children[i];
    if (selected) {
      if (selectionChanged) {
        track.scrollLeft = selected.offsetLeft - (track.clientWidth - selected.offsetWidth) / 2;
      } else {
        track.scrollLeft = savedScrollLeft;
      }
      if (hadFocus) selected.focus({preventScroll: true});
    }
    const head = make('div', 'compare-heading');
    head.append(make('h3', '', active.title));
    const pills = make('div', 'detail-pills');
    if (active.changeKind) pills.append(make('span', 'review-label', kindLabel(active.changeKind)));
    const stCls = active.superseded ? 'status-superseded' : active.tone === 'down' ? 'status-danger'
      : active.tone === 'up' ? 'status-kept' : active.tone === 'retry' ? 'status-retry'
      : active.tone === 'warn' ? 'status-stale' : 'status-ungraded';
    pills.append(make('span', 'status-pill ' + stCls, active.status));
    head.append(pills);
    detail.append(head);
    const meta = [exactTime(new Date(active.time)), active.source];
    if (active.proposedBy) meta.push('Proposed by ' + active.proposedBy);
    detail.append(make('div', 'compare-meta', meta.join(' · ')));

    for (const line of active.lines || []) {
      const row = make('div', 'journey-line');
      const left = make('span', 'journey-line-label');
      if (line.model) {
        const sw = make('span', 'swatch');
        sw.style.setProperty('--mc', modelColor(line.model));
        left.append(sw);
      }
      left.append(document.createTextNode(line.label));
      row.append(left, make('b', '', line.value));
      detail.append(row);
    }
    if (active.note) detail.append(make('p', 'journey-note', active.note));
    const actions = make('div', 'detail-actions');
    if (active.run) {
      const cmp = make('button', 'action-btn', 'Compare this run ↓');
      cmp.type = 'button';
      cmp.onclick = () => {
        pinned = active.run;
        $('review-picker').value = pinned;
        compare();
        activateTab('models');
        $('comparison-title').scrollIntoView({block: 'start'});
      };
      actions.append(cmp);
    }
    if (active.arenaSuite) {
      const a = make('a', 'text-link', 'Open in Model Arena →');
      a.href = window.argosWorkspace?.href ? window.argosWorkspace.href('arena') : '/arena';
      actions.append(a);
    }
    if (actions.childNodes.length) detail.append(actions);
  }

  function stopReplay() {
    if (replayTimer) {
      window.clearInterval(replayTimer);
      replayTimer = null;
    }
    const btn = $('journey-play');
    if (btn) {
      btn.setAttribute('aria-pressed', 'false');
      btn.textContent = 'Play replay';
    }
  }

  function toggleReplay() {
    const visible = filteredEvents();
    if (visible.length < 2) return;
    if (replayTimer) {
      stopReplay();
      return;
    }
    let idx = visible.findIndex(e => e.id === focusId);
    if (idx < 0 || idx >= visible.length - 1) idx = 0;
    focusId = visible[idx].id;
    drawJourney();
    const btn = $('journey-play');
    btn.setAttribute('aria-pressed', 'true');
    btn.textContent = 'Pause replay';
    const ms = replaySpeed === 2 ? 1200 : 2400;
    replayTimer = window.setInterval(() => {
      const list = filteredEvents();
      let cur = list.findIndex(e => e.id === focusId);
      if (cur < 0 || cur >= list.length - 1) {
        stopReplay();
        return;
      }
      focusId = list[cur + 1].id;
      drawJourney();
    }, ms);
  }

  document.querySelectorAll('#journey-chips .chip').forEach(btn => {
    btn.addEventListener('click', () => {
      stopReplay();
      activeFilter = btn.dataset.filter || 'all';
      focusId = '';
      previousTrack = '';
      document.querySelectorAll('#journey-chips .chip').forEach(b =>
        b.setAttribute('aria-pressed', String(b === btn)));
      drawJourney();
    });
  });
  $('journey-play').addEventListener('click', toggleReplay);
  $('journey-speed').addEventListener('click', () => {
    replaySpeed = replaySpeed === 1 ? 2 : 1;
    $('journey-speed').textContent = replaySpeed + '×';
    if (replayTimer) { stopReplay(); toggleReplay(); }
  });

  async function reviews(data, headers) {
    const response = await fetch('/api/practice', {headers, cache: 'no-store', signal: AbortSignal.timeout(10000)});
    if (!response.ok) throw Error();
    reviewed = groupReviews(await response.json());
    const queues = await fetch('/api/practice/live', {headers, cache: 'no-store', signal: AbortSignal.timeout(10000)})
      .then(r => r.ok ? r.json() : null).catch(() => null);
    const picker = $('review-picker');
    const names = new Map();
    for (const group of reviewed) {
      if (!names.has(group.run)) names.set(group.run, new Set());
      names.get(group.run).add(suiteName(group.suite));
    }
    if (!names.has(pinned)) pinned = '';
    picker.replaceChildren(new Option('Latest review', ''));
    for (const [run, suites] of names) {
      const group = reviewed.find(item => item.run === run);
      const label = suites.size === 1 ? [...suites][0] : suites.size + ' suites';
      picker.add(new Option(label + ' · ' + exactTime(new Date(group.time)), run));
    }
    picker.value = pinned;
    compare();
    for (const row of data.runs || []) {
      const matches = reviewed.filter(group => group.run === row.id);
      if (!matches.length) continue;
      row.score = matches.map(g => suiteName(g.suite) + ' (' + [...g.rows.values()][0].review_kind + ') · ' +
        [...g.rows.values()].map(r => r.model + ' ' + r.pass + '/' + r.total).join(', ')).join(' / ');
    }
    return queues?.runs || [];
  }

  let loading = false;
  async function load({forceInsights = false} = {}) {
    if (loading) return;
    loading = true;
    try {
      const headers = token && token !== '__SESSION_TOKEN__' ? {'X-Argos-Token': token} : {};
      const shouldFetchWatch = !document.hidden && (forceInsights || !watchInsightsFetchedAt || (Date.now() - watchInsightsFetchedAt >= INSIGHTS_CACHE_MS));
      const [actResp, arenaResp, atlasResp, telResp, watchResp] = await Promise.all([
        fetch('/api/activity', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}),
        fetch('/api/arena', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}).catch(() => null),
        fetch('/api/atlas', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}).catch(() => null),
        fetch('/api/telemetry', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}).catch(() => null),
        shouldFetchWatch
          ? fetch('/api/monitor/watch', {headers, cache: 'no-store', credentials: 'same-origin', signal: AbortSignal.timeout(10000)}).catch(() => null)
          : Promise.resolve(null),
      ]);
      if (!actResp.ok) throw new Error(actResp.status === 403 ? 'Session expired · reload from Argos' : `Activity unavailable · ${actResp.status}`);
      const data = await actResp.json();
      if (arenaResp && arenaResp.ok) {
        try {
          const parsed = await arenaResp.json();
          if (Array.isArray(parsed.runs)) arenaData = parsed;
        } catch (_) { /* ignore malformed arena payload */ }
      }
      if (atlasResp && atlasResp.ok) {
        try {
          const parsedAtlas = await atlasResp.json();
          if (typeof parsedAtlas.mounted === 'boolean') atlasData = parsedAtlas;
        } catch (_) { /* ignore malformed atlas payload */ }
      }
      if (telResp && telResp.ok) {
        try {
          const parsedTel = await telResp.json();
          if (parsedTel && typeof parsedTel === 'object') telemetryData = parsedTel;
        } catch (_) { /* ignore malformed telemetry payload */ }
      }
      if (shouldFetchWatch) {
        if (watchResp && watchResp.ok) {
          try {
            const parsedWatch = await watchResp.json();
            if (parsedWatch && typeof parsedWatch === 'object') {
              watchInsightsData = parsedWatch;
              watchInsightsFetchedAt = Date.now();
              watchInsightsError = false;
              watchInsightsFresh = true;
            } else {
              watchInsightsError = true;
              watchInsightsFresh = false;
            }
          } catch (_) {
            watchInsightsError = true;
            watchInsightsFresh = false;
          }
        } else {
          watchInsightsError = true;
          watchInsightsFresh = false;
        }
      } else {
        watchInsightsFresh = false;
      }
      let queues = [];
      try {
        queues = await reviews(data, headers);
      } catch {
        reviewed = [];
        $('comparison-note').textContent = 'Practice review feed unavailable. Activity is still updating.';
        $('comparisons').replaceChildren();
        $('review-picker').hidden = true;
        $('comparison-key').hidden = true;
      }
      buildJourney(data, queues);
      render(data);
    } catch (error) {
      $('connection-label').textContent = error.message || 'Activity feed unavailable';
      $('connection-dot').classList.remove('online');
      $('hero-title').textContent = 'Live status unavailable';
      $('hero-summary').textContent = 'Showing the last known results. Reconnecting…';
      $('now-progress').hidden = true;
      $('assistant-state').textContent = 'UNKNOWN';
      $('chat-note').textContent = 'Readiness unknown';
      $('test-label').textContent = 'LAST REPORTED';
      $('footer-connection').textContent = 'Unable to load local activity';
      $('summary-copy').textContent = 'Mission activity could not be loaded. Check that the local Argos service is running, then reload this page.';
    } finally {
      loading = false;
    }
  }

  renderLaunchpad();
  load();
  window.setInterval(load, 15000);
})();
