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
    settings: { desktop: '/#models-title', phone: '/controls', label: desktopMode ? 'Settings' : 'Controls', icon: '⚙' },
    mission: { desktop: '/#mission', phone: '/controls#size', label: 'Mission', icon: '✦' }
  };
  const primaryKeys = ['home', 'watch', 'evaluate', 'arena', 'library', 'books', 'chat'];
  const secondaryKeys = ['evolution', 'lab', 'practice', 'modelArena', 'settings'];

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
    return Boolean(route && (desktopMode ? route.desktop : route.phone));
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
    if (hash === '#message') return 'chat';
    if (hash === '#models-title' || path === '/controls') return 'settings';
    if (hash === '#chat' || hash === '#assistant-status') return 'chat';
    if (hash === '#watch') return 'watch';
    if (hash === '#mission') return 'home';
    if (path === '/' || path === '/home' || path === '') return 'home';
    return '';
  }

  function makeLink(key, active) {
    const item = routes[key];
    const link = document.createElement('a');
    link.className = 'argos-workspace-link' + (active === key ? ' is-active' : '') + (secondaryKeys.includes(key) ? ' is-secondary' : '');
    link.href = href(key);
    link.dataset.workspaceKey = key;
    if (active === key) link.setAttribute('aria-current', 'page');
    link.innerHTML = '<span class="argos-workspace-icon" aria-hidden="true">' + item.icon + '</span><span class="argos-workspace-label"></span>';
    link.querySelector('.argos-workspace-label').textContent = item.label;
    return link;
  }

  function renderNav() {
    if (!document.body) return;
    const existing = document.getElementById('argos-workspace-nav');
    if (existing) existing.remove();
    const active = activeKey();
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
    primaryKeys.filter(shown).forEach((key) => list.appendChild(makeLink(key, active)));
    const secondary = document.createElement('details');
    const secondaryActive = secondaryKeys.filter(shown).includes(active);
    secondary.className = 'argos-workspace-secondary' + (secondaryActive ? ' has-active' : '');
    secondary.open = window.matchMedia('(min-width: 701px)').matches;
    const summary = document.createElement('summary');
    summary.textContent = 'More';
    secondary.appendChild(summary);
    const labLabel = document.createElement('div');
    labLabel.className = 'argos-workspace-section';
    labLabel.textContent = 'Lab & history';
    secondary.appendChild(labLabel);
    const secondaryLinks = document.createElement('div');
    secondaryLinks.className = 'argos-workspace-secondary-links';
    secondaryKeys.filter(shown).forEach((key) => secondaryLinks.appendChild(makeLink(key, active)));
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
    const targetId = { '#watch': 'arena', '#mission': 'cc-title' }[window.location.hash];
    if (targetId) {
      let target = document.getElementById(targetId);
      if (target?.hidden) target = document.getElementById('cc-title');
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
    const banner = document.createElement('a');
    banner.className = 'workspace-activity';
    banner.href = href('practice');
    if (main) main.prepend(banner);
    async function refreshActivity() {
      try {
        const response = await fetch('/api/activity', {cache: 'no-store', headers: token ? {'X-Argos-Token': token} : {}});
        if (!response.ok) throw Error();
        const row = (await response.json()).runs[0];
        banner.textContent = row
          ? [row.status.toUpperCase(), row.title, row.model, row.total ? row.completed + ' / ' + row.total : '', 'Practice details ↗'].filter(Boolean).join(' · ')
          : 'No recorded runs · View practice history ↗';
      } catch {
        banner.textContent = 'Activity unavailable · View practice history ↗';
      }
    }
    refreshActivity();
    window.setInterval(refreshActivity, 30000);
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
