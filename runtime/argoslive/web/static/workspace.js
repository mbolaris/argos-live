(function () {
  'use strict';

  const suppliedMeta = document.querySelector('meta[name="argos-token"]');
  const queryToken = new URLSearchParams(window.location.search).get('token') || '';
  const metaToken = suppliedMeta && suppliedMeta.content !== '__SESSION_TOKEN__'
    ? suppliedMeta.content : '';
  const token = (metaToken || queryToken || '').trim();
  const desktopMode = Boolean(token);
  const desktopWide = () => window.matchMedia('(min-width: 701px)').matches;
  const routes = {
    home: { desktop: '/home', phone: '/', label: desktopMode ? 'Flight Deck' : 'Home', shortLabel: desktopMode ? 'Deck' : 'Home', icon: '⌂' },
    mission: { desktop: '/#mission', phone: '/controls#size', label: desktopMode ? 'Mission control' : 'Mission', shortLabel: 'Mission', icon: '✦' },
    watch: { desktop: '/monitor', phone: '/watch', label: 'Watch', icon: '◉' },
    evaluate: { desktop: '/shakedown', phone: null, label: 'Evaluate', icon: '▣' },
    arena: { desktop: '/arena', phone: '/arena', label: 'Arena', icon: '▥' },
    evolution: { desktop: '/evolution', phone: '/evolution', label: 'Evolution', icon: '⟐' },
    lab: { desktop: '/tests', phone: '/tests', label: 'Test lab', icon: '⌁' },
    library: { desktop: '/archive', phone: '/atlas', label: 'Archive', icon: '▤' },
    // Argos Library, mounted at /library/ beside Argos on the phone's address. The desktop
    // dashboard does not serve it, so the desktop menu leaves it out.
    books: { desktop: null, phone: '/library/', label: 'Library', icon: '▦' },
    // Read-only Model Arena viewer, mounted at /model-arena/ beside Argos on the phone's address.
    modelArena: { desktop: null, phone: '/model-arena/', label: 'Model Arena', icon: '◈' },
    chat: { desktop: '/#chat', phone: '/controls#message', label: 'Chat', icon: '◌' },
    practice: { desktop: '/practice', phone: '/practice', label: 'Practice', icon: '◇' },
    settings: { desktop: '/#models-title', phone: '/controls', label: desktopMode ? 'Settings' : 'Controls', icon: '⚙' }
  };
  const primaryKeys = ['home', 'mission', 'watch', 'evaluate', 'arena', 'library', 'books', 'chat'];
  const secondaryKeys = ['evolution', 'lab', 'practice', 'modelArena', 'settings'];

  const MODEL_LABELS = {
    muse: 'Muse Glimmer 1.5',
    q4: 'Qwen4 35B-A3B',
    q38: 'Qwen3.8 27B',
    gptoss: 'GPT-OSS 120B',
    nemotron: 'Nemotron 3.5 Super 120B',
    gemma: 'Gemma 4 31B',
    unbound: 'Qwen4 Unbound'
  };
  function formatModelItem(raw) {
    const clean = String(raw || '').replace(/^ollama\//i, '').trim();
    if (!clean) return 'Model pending';
    const low = clean.toLowerCase();
    if (low === 'unknown') return 'Model pending';
    if (low.startsWith('fixture:')) return 'Fixture model';
    if (low in MODEL_LABELS) return MODEL_LABELS[low];
    if (low.includes('muse')) return MODEL_LABELS.muse;
    if (low.includes('unbound')) return MODEL_LABELS.unbound;
    if (low.includes('qwen4')) return MODEL_LABELS.q4;
    if (low.includes('qwen3.8') || low.includes('qwen38')) return MODEL_LABELS.q38;
    if (low.includes('gpt-oss') || low.includes('gptoss')) return MODEL_LABELS.gptoss;
    if (low.includes('nemotron')) return MODEL_LABELS.nemotron;
    if (low.includes('gemma')) return MODEL_LABELS.gemma;
    return clean;
  }
  function formatModelLabel(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Model pending';
    return text.split(/\s*,\s*/).map(formatModelItem).filter(Boolean).join(', ');
  }
  function formatSuiteTitle(raw) {
    const text = String(raw || '').trim();
    if (!text) return 'Recorded run';
    const low = text.toLowerCase();
    if (low.startsWith('model comparison · ')) {
      const rest = text.slice('model comparison · '.length);
      return 'Model comparison · ' + formatSuiteTitle(rest);
    }
    if (/^ability\/quick(\/|$)/i.test(text)) return 'Quick check';
    if (/^ability\/standard(\/|$)/i.test(text) || low === 'standard') return 'Standard check';
    if (/^ability\/full(\/|$)/i.test(text)) return 'Full check';
    if (/^documents(\/|$)/i.test(text)) return 'Short document check';
    if (/owner-recovery-decision/i.test(text)) return 'Owner recovery decision';
    if (/^desktop evaluation$/i.test(text)) return 'Desktop evaluation';
    const stripped = text
      .split('/', 2)[0]
      .replace(/^(argos|openclaw)-/i, '')
      .replace(/[\s_-]*v\d+(?:\.\d+)*$/i, '')
      .replace(/[-_]+/g, ' ')
      .trim();
    if (!stripped) return text;
    if (/[A-Z]/.test(stripped) && /\s/.test(stripped)) return stripped;
    return stripped.charAt(0).toUpperCase() + stripped.slice(1);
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
    const total = Number(row.total);
    const completed = Number(row.completed);
    const hasCompleted = Number.isFinite(completed) && completed >= 0;
    if (Number.isFinite(total) && total > 0 && hasCompleted) {
      const verb = row.status === 'running' ? 'done' : row.status === 'complete' ? 'completed' : 'recorded';
      return completed + '/' + total + ' ' + verb;
    }
    if (hasCompleted && completed > 0) return completed + ' recorded';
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

  function shown(key) {
    const route = routes[key];
    if (!route) return false;
    if (key === 'mission' && !desktopMode) return false;
    return Boolean(desktopMode ? route.desktop : route.phone);
  }

  function activeKey() {
    const path = window.location.pathname;
    const hash = window.location.hash;
    if (path === '/shakedown') return 'evaluate';
    if (path === '/arena') return 'arena';
    if (path === '/evolution') return 'evolution';
    if (path === '/tests') return 'lab';
    if (path === '/archive' || path === '/archive.html' || path === '/atlas') return 'library';
    if (path === '/practice') return 'practice';
    if (path === '/watch' || path === '/monitor') return 'watch';
    if (path === '/home' || path === '/home.html') return 'home';
    if (desktopMode) {
      if (hash === '#models-title') return 'settings';
      if (hash === '#chat' || hash === '#assistant-status') return 'chat';
      if (hash === '#watch') return 'watch';
      if (hash === '#mission') return 'mission';
      if (path === '/' || path === '' || path === '/index.html') return 'mission';
      return '';
    }
    if (hash === '#message') return 'chat';
    if (path === '/controls') return 'settings';
    if (path === '/' || path === '') return 'home';
    return '';
  }

  function makeLink(key, active, compact) {
    const item = routes[key];
    const link = document.createElement('a');
    link.className = 'argos-workspace-link' + (active === key ? ' is-active' : '') + (secondaryKeys.includes(key) ? ' is-secondary' : '');
    link.href = href(key);
    link.dataset.workspaceKey = key;
    if (active === key) link.setAttribute('aria-current', 'page');
    const displayLabel = compact && item.shortLabel ? item.shortLabel : item.label;
    if (compact && item.shortLabel && item.shortLabel !== item.label) {
      link.setAttribute('aria-label', item.label);
    }
    link.innerHTML = '<span class="argos-workspace-icon" aria-hidden="true">' + item.icon + '</span><span class="argos-workspace-label"></span>';
    link.querySelector('.argos-workspace-label').textContent = displayLabel;
    return link;
  }

  function renderNav() {
    if (!document.body) return;
    const existing = document.getElementById('argos-workspace-nav');
    if (existing) existing.remove();
    const active = activeKey();
    const wide = desktopWide();
    const compactDesktop = desktopMode && !wide;
    const visiblePrimary = primaryKeys.filter(shown);
    const visibleSecondary = secondaryKeys.filter(shown);
    const mobileOverflowKeys = compactDesktop ? visiblePrimary.filter((k) => k === 'arena' || k === 'library') : [];
    const renderedPrimary = compactDesktop ? visiblePrimary.filter((k) => !mobileOverflowKeys.includes(k)) : visiblePrimary;
    const renderedSecondary = compactDesktop ? [...mobileOverflowKeys, ...visibleSecondary] : visibleSecondary;
    const nav = document.createElement('nav');
    nav.id = 'argos-workspace-nav';
    nav.className = 'argos-workspace-nav';
    nav.setAttribute('aria-label', 'Workspace navigation');
    nav.innerHTML = '<div class="argos-workspace-brand"><span aria-hidden="true">◈</span><span>ARGOS</span></div>';
    const list = document.createElement('div');
    list.className = 'argos-workspace-links';
    const opsLabel = document.createElement('div');
    opsLabel.className = 'argos-workspace-section';
    opsLabel.textContent = 'Operations';
    renderedPrimary.forEach((key) => list.appendChild(makeLink(key, active, !wide)));
    const secondary = document.createElement('details');
    const secondaryActive = renderedSecondary.includes(active);
    secondary.className = 'argos-workspace-secondary' + (secondaryActive ? ' has-active' : '');
    secondary.open = wide;
    const summary = document.createElement('summary');
    summary.textContent = 'More';
    secondary.appendChild(summary);
    const labLabel = document.createElement('div');
    labLabel.className = 'argos-workspace-section';
    labLabel.textContent = 'Lab & history';
    secondary.appendChild(labLabel);
    const secondaryLinks = document.createElement('div');
    secondaryLinks.className = 'argos-workspace-secondary-links';
    renderedSecondary.forEach((key) => secondaryLinks.appendChild(makeLink(key, active, false)));
    secondary.appendChild(secondaryLinks);
    nav.append(opsLabel, list, secondary);
    const mode = document.createElement('div');
    mode.className = 'argos-workspace-mode';
    mode.innerHTML = '<span class="argos-workspace-indicator" aria-hidden="true"></span><span></span>';
    mode.lastElementChild.textContent = desktopMode ? 'Private session' : 'Phone access';
    nav.appendChild(mode);
    document.body.insertBefore(nav, document.body.firstChild);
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
    } else if (window.location.hash === '#chat' || window.location.hash === '#assistant-status' || window.location.hash === '#models-title') {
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

  window.argosWorkspace = window.argosWorkspace || {};
  window.argosWorkspace.href = href;
  window.argosWorkspace.refresh = renderNav;
  // The older monitor and orbit report cover only their own suites.
  if (['/watch', '/tests'].includes(location.pathname) || (desktopMode && location.pathname === '/')) {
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
          const issueCount = Number.isFinite(Number(row.issues)) && Number(row.issues) > 0 ? Number(row.issues) : 0;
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
          const hasTotal = Number.isFinite(Number(row.total)) && Number(row.total) > 0;
          detailFields.progress.node.textContent = hasTotal
            ? (Number(row.completed) || 0) + ' / ' + Number(row.total)
            : Number.isFinite(Number(row.completed)) ? String(Number(row.completed)) + ' recorded' : 'Not reported';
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
  document.addEventListener('click', function (ev) {
    if (window.matchMedia('(min-width: 701px)').matches) return;
    const sec = document.querySelector('.argos-workspace-secondary[open]');
    if (sec && !sec.contains(ev.target)) sec.open = false;
  });
  document.addEventListener('keydown', function (ev) {
    if (ev.key !== 'Escape' || window.matchMedia('(min-width: 701px)').matches) return;
    const sec = document.querySelector('.argos-workspace-secondary[open]');
    if (sec) {
      sec.open = false;
      sec.querySelector('summary')?.focus();
    }
  });
})();
