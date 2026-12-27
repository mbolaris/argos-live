(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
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

  function paint(data) {
    for (const [id, tag] of [['chat', data && data.assistant], ['test', data && data.testModel]]) {
      $(id + '-model').textContent = !data ? 'Can’t tell right now' : argos.friendlyModel(tag) || 'None chosen';
      $(id + '-tag').textContent = tag || '';
    }
    const health = data && data.health;
    const items = health ? health.items : [];
    $('health-says').textContent = !data ? 'Argos is not answering, so nothing could be checked.'
      : !health ? 'This check is not available here yet.'
      : items.length ? (health.count === 1 ? 'One thing needs a look.' : health.count + ' things need a look.') +
        (health.unchecked.length ? ' Some checks could not run.' : '')
      : health.state === 'unknown' ? 'Nothing has failed that I can see, but some checks could not run: ' + health.unchecked.join(' ')
      : 'Yes. The assistant, recent tests and Argos’s experiments have no failures waiting for you.';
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
  if (argos.activity !== undefined) paint(argos.activity);
  addEventListener('argos-activity', (event) => paint(event.detail));
  const follow = () => { if (location.hash === '#health') $('health').focus(); };
  addEventListener('hashchange', follow);
  follow();
})();
