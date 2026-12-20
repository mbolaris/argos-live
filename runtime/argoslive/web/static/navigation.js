(() => {
  'use strict';
  const token = new URLSearchParams(location.search).get('token') || '';
  const watchOnly = document.body.hasAttribute('data-watch-only');
  const shell = document.createElement('div');
  shell.id = 'argos-nav';
  const nav = document.createElement('nav');
  nav.setAttribute('aria-label', 'Argos workspace');
  const watch = watchOnly ? '/' : '/monitor';
  // Library and Model Arena are mounted beside Argos on the phone's address by Tailscale Serve.
  const pages = watchOnly ? [['Live feed', '/'], ['Test lab', '/tests'], ['Archive', '/atlas'], ['Library', '/library/'], ['Model Arena', '/model-arena/'], ['Controls', '/controls']] :
    [['Home', '/'], ['Evaluate', '/shakedown'], ['Live feed', watch], ['Test lab', '/tests'],
      ['Chat', '/#assistant-status'], ['Archive', '/archive'], ['Models', '/#models-title']];
  const url = path => {
    const link = new URL(path, location.origin);
    if (!watchOnly) link.searchParams.set('token', token);
    return link.href;
  };
  for (const [name, path] of pages) {
    const a = document.createElement('a');
    a.href = url(path);
    a.textContent = name;
    nav.append(a);
  }
  const state = document.createElement('a');
  state.href = url(watch);
  state.textContent = 'Checking evaluations…';
  shell.append(nav, state);
  document.body.prepend(shell);
  function locate() {
    const section = location.pathname.replace('.html','') + location.hash;
    let index = pages.findIndex(([,path]) => path === section);
    if (!watchOnly && location.pathname === '/atlas') index = pages.findIndex(([,path]) => path === '/archive');
    if (index < 0) index = pages.findIndex(([,path]) => path === location.pathname.replace('.html',''));
    Array.from(nav.children).forEach((a,i) => {
      if (i === index) a.setAttribute('aria-current','page');
      else a.removeAttribute('aria-current');
    });
    if (location.pathname === '/' && !watchOnly && ['#models-title','#assistant-status'].includes(location.hash)) {
      document.getElementById('workbench').open = true;
      document.querySelector(location.hash).scrollIntoView();
    }
  }
  locate();
  window.addEventListener('hashchange', locate);
  async function activity() {
    if(document.hidden) { setTimeout(activity,10000); return; }
    try {
      const res = await fetch('/api/monitor/watch', {
        cache:'no-store', headers:watchOnly ? {} : {'X-Argos-Token':token}
      });
      if (!res.ok) throw Error();
      const {activity:run, concurrent, recovery_required} = await res.json();
      document.body.dataset.lapBlocked=String(!!recovery_required);
      window.dispatchEvent(new Event('argos-lap-state'));
      const progress = run?.total ? ' · '+(run.completed ?? 0)+' / '+run.total : '';
      state.textContent = run ? (run.model || (run.last_step_model ? 'Last step: '+run.last_step_model : 'Model pending'))+' · '+run.label+progress+(run.prior_best?' · '+run.correct+' vs '+run.prior_best.matched+' correct':'') :
        concurrent?.length ? concurrent.map(r=>r.label).join(' + ') : recovery_required ? 'Lap needs recovery on desktop' : 'No active monitored evaluations';
    } catch {
      state.textContent = 'Evaluation status unavailable';
    }
    setTimeout(activity,10000);
  }
  activity();
})();
