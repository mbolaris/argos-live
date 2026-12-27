(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const DIALS = {
    thinking: { title: 'Thinking', about: 'Work the problem out before answering. Slower, and usually better on hard questions.',
      say: (value) => value ? 'On' : 'Off' },
    room: { title: 'Room to answer', about: 'The most it can write, thinking included. Too little cuts answers off.',
      say: (value) => value.toLocaleString() + ' tokens' },
    variety: { title: 'Variety', about: 'How freely it picks its words. Low is steady, high is more surprising. This is its temperature.',
      say: (value) => value === null ? 'Model’s own' : String(value) }
  };
  let data = null, chosen = null, shown = '', timer = 0;
  const initParams = new URLSearchParams(location.search);
  const linkModel = (initParams.get('model') || '').trim();
  const linkDial = (initParams.get('dial') || '').trim();
  const norm = (raw) => argos.normModel ? argos.normModel(raw) : String(raw || '').replace(/^ollama\//i, '').trim();
  let appliedLink = false;

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function button(className, text, press) {
    const node = make('button', className, text);
    node.type = 'button';
    node.addEventListener('click', press);
    return node;
  }
  const label = (tag) => argos.friendlyModel(tag) + (tag.includes(':') ? ' (' + tag.split(':').pop() + ')' : '');
  const change = (row) => DIALS[row.dial].title.toLowerCase() + ' ' + DIALS[row.dial].say(row.was).toLowerCase() + ' → ' + DIALS[row.dial].say(row.now).toLowerCase();
  const minutes = (seconds) => { const m = Math.max(1, Math.round(seconds / 60)); return m + (m === 1 ? ' minute' : ' minutes'); };
  function trouble(text) { $('trouble').textContent = text || ''; $('trouble').hidden = !text; }

  async function call(action, body) {
    const response = await fetch('/api/tuneup' + (action ? '/' + action : ''), { cache: 'no-store',
      method: action ? 'POST' : 'GET', headers: { 'X-Argos-Token': argos.token, ...(action ? { 'Content-Type': 'application/json' } : {}) },
      body: action ? JSON.stringify(body) : undefined });
    const value = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(value.error || 'Argos is not answering. Try again in a moment.');
    return value;
  }
  async function act(action, body, after) {
    const buttons = document.querySelectorAll('main button');
    buttons.forEach((node) => { node.disabled = true; });
    try { data = await call(action, body); trouble(''); (after || paint)(); }
    catch (error) { trouble(error.message); }
    buttons.forEach((node) => { node.disabled = false; });
    paintChoice();
  }

  function paintChoice() {
    const model = data && data.models.find((row) => row.tag === $('model').value);
    if (!model) return;
    for (const node of $('dials').querySelectorAll('button')) {
      const { dial, value } = node.choice, now = model.now[dial] === value;
      const picked = Boolean(chosen && chosen.dial === dial && chosen.value === value);
      node.disabled = now;
      node.classList.toggle('is-now', now);
      node.classList.toggle('on', picked);
      node.setAttribute('aria-pressed', String(picked));
      node.textContent = DIALS[dial].say(value) + (now ? ' (now)' : '');
    }
    $('setup').querySelector('.go').disabled = !chosen;
    $('cost').textContent = (chosen ? 'One change picked: ' + change({ dial: chosen.dial, was: model.now[chosen.dial], now: chosen.value }) + '. ' : 'Pick one change. ') +
      (model.seconds ? 'The last run of these ' + data.questions + ' questions took this model about ' + minutes(model.seconds) + '.'
        : 'The first test of a model asks ' + data.questions + ' questions twice, so give it 10 to 30 minutes.') +
      (model.full ? ' It already gets ' + model.right + ' of ' + data.questions + ' right, so this test can show worse, faster or slower, but not better.' : '') +
      ' Chat will be slower while it runs.';
  }
  function paintDials() {
    chosen = null;
    const model = data.models.find((row) => row.tag === $('model').value);
    $('dials').replaceChildren(...Object.keys(DIALS).map((dial) => {
      const box = make('fieldset');
      box.dataset.dial = dial;
      box.append(make('legend', '', DIALS[dial].title), make('p', '', DIALS[dial].about));
      if (!(dial in model.now)) { box.append(make('p', 'pending', 'This model decides that for itself.')); return box; }
      const row = make('div', 'chips');
      if (!data.dials[dial].includes(model.now[dial])) row.append(make('span', 'pending is-now-note', 'Now: ' + DIALS[dial].say(model.now[dial])));
      // Room beyond the model's context could never be used, except when it is already set that way.
      for (const value of data.dials[dial].filter((one) => dial !== 'room' || one <= model.context || one === model.now.room)) {
        const node = button('', '', () => {
          chosen = { dial, value };
          for (const fs of $('dials').querySelectorAll('.is-linked')) { fs.classList.remove('is-linked'); delete fs.dataset.linked; }
          paintChoice();
        });
        node.choice = { dial, value };
        row.append(node);
      }
      box.append(row);
      return box;
    }));
    paintChoice();
  }
  function paintSetup() {
    $('job').hidden = true;
    shown = '';
    if (data.offline) { trouble('The model server is not answering. Start the assistant in Settings, then reload this page.'); return; }
    if (!data.models.length) { trouble('No models are installed yet.'); return; }
    const linkedMatch = !appliedLink && linkModel
      ? data.models.find((model) => model.tag === linkModel || norm(model.tag) === norm(linkModel))
      : null;
    const before = (linkedMatch && linkedMatch.tag) || $('model').value || data.chat;
    $('model').replaceChildren(...data.models.map((model) => {
      const option = make('option', '', label(model.tag) + (model.size > 24e9 ? ', bigger than the graphics card, so slow' : ''));
      option.value = model.tag;
      return option;
    }));
    $('model').value = data.models.some((model) => model.tag === before) ? before : data.models[0].tag;
    $('setup').hidden = false;
    paintDials();
    if (!appliedLink) {
      appliedLink = true;
      if (linkDial && Object.prototype.hasOwnProperty.call(DIALS, linkDial)) {
        const target = $('dials').querySelector('fieldset[data-dial="' + linkDial + '"]');
        if (target) {
          target.classList.add('is-linked');
          target.dataset.linked = 'true';
          target.scrollIntoView({ block: 'nearest' });
        }
      }
    }
  }

  function sideRow(name, marks, total, asking) {
    const row = make('div', 'side');
    const right = marks.filter(Boolean).length;
    row.append(make('h3', '', name), make('p', 'count', marks.length ? right + ' right of ' + marks.length : asking ? 'Starting…' : 'Waiting'));
    const dots = make('div', 'marks');
    dots.setAttribute('aria-hidden', 'true');
    for (let i = 0; i < total; i++) {
      const mark = marks[i];
      dots.append(make('i', mark === undefined ? (asking && i === marks.length ? 'asking' : '') : mark ? 'hit' : 'miss', mark === undefined ? '' : mark ? '✓' : '✗'));
    }
    row.append(dots);
    return row;
  }
  function reasons(job) {
    const v = job.verdict, parts = [];
    parts.push('It got ' + v.after + ' of ' + v.total + ' right with your change and ' + v.before + ' without it.');
    if (v.gained || v.lost) parts.push('Your change fixed ' + v.gained + ' and broke ' + v.lost + '.');
    else parts.push('Every question came out the same.');
    if (v.call === 'close') parts.push(v.full ? 'It misses so few of these questions that this test can’t prove an improvement, only that it got worse or changed speed.' : 'A gap that small can be luck.');
    if (v.speed && v.speed >= 1.25) parts.push('It was ' + v.speed.toFixed(1) + ' times as fast.');
    else if (v.speed && v.speed <= 0.8) parts.push('It took ' + (1 / v.speed).toFixed(1) + ' times as long.');
    return parts.join(' ');
  }
  function paintJob(job) {
    $('setup').hidden = true;
    $('job').hidden = false;
    $('what').textContent = label(job.model) + ': ' + change(job);
    const testing = job.phase === 'testing';
    $('sides').replaceChildren(sideRow('As it is' + (job.reused ? ' (from an earlier test)' : ''), job.before, job.total, testing && job.side === 'before'),
      sideRow('With your change', job.after, job.total, testing && job.side === 'after'));
    const key = [job.id, job.phase, job.kept].join();
    if (key === shown) return;
    shown = key;
    const again = (text, className) => button(className, text, () => load(true));
    $('why').textContent = '';
    $('job').dataset.call = job.verdict ? job.verdict.call : '';
    if (testing) {
      $('says').textContent = 'Testing. You can leave this page and come back.';
      $('act').replaceChildren(button('quiet', 'Stop', () => act('stop', {})));
      return;
    }
    if (job.phase === 'failed') {
      $('says').textContent = job.problem;
      $('act').replaceChildren(again('Try another change', 'go'));
      return;
    }
    $('says').textContent = { better: 'Better.', worse: 'Worse.', close: 'Too close to call.' }[job.verdict.call];
    $('why').textContent = reasons(job);
    if (job.kept) {
      $('why').textContent += ' You kept this change.';
      $('act').replaceChildren(again('Try another change', 'go'));
      return;
    }
    if (job.model === data.tested) $('why').textContent += ' If you keep it, Argos’s own tests use it too, so new scores won’t match old ones.';
    const good = job.verdict.call === 'better';
    $('act').replaceChildren(...[button(good ? 'go' : 'quiet', 'Keep this change', () => act('keep', { job: job.id })),
      again('Leave it as it was', good ? 'quiet' : 'go')]);
  }

  function paint() {
    $('kept').hidden = !data.kept;
    if (data.kept) $('kept').firstElementChild.textContent = 'You kept a change to ' + label(data.kept.model) + ': ' + change(data.kept) + '.';
    if (data.job) paintJob(data.job); else paintSetup();
  }
  async function load(choosing = false) {
    clearTimeout(timer);
    try {
      data = await call('');
      trouble('');
      const job = data.job;
      if (choosing || (!shown && job && (job.phase === 'failed' || job.kept))) { data.job = null; paint(); return; }
      paint();
      if (job && job.phase === 'testing') timer = setTimeout(load, 1500);
    } catch (error) {
      trouble(error.message);
      timer = setTimeout(load, 4000);
    }
  }

  $('model').addEventListener('change', paintDials);
  $('kept').querySelector('button').addEventListener('click', () => act('undo', {}, () => load(true)));
  $('setup').addEventListener('submit', (event) => {
    event.preventDefault();
    if (chosen) act('start', { model: $('model').value, dial: chosen.dial, choice: chosen.value }, () => { load(); $('what').focus(); });
  });
  load();
})();
