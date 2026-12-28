(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const NAMES = ['A', 'B'];
  const IDEAS = ['Why is the sky blue but sunsets red?', 'My flashlight is dead and the power is out. What can I use for light?',
    'Write a four-line poem about a lighthouse in the fog.', 'I have eggs, rice and an onion. What should I cook?'];
  let shown = null, timer = 0;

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
  // Several versions of one model can be installed, so the version stays in the name.
  const label = (tag) => argos.friendlyModel(tag) + (tag.includes(':') ? ' (' + tag.split(':').pop() + ')' : '');

  async function call(action, body) {
    const response = await fetch('/api/faceoff' + (action ? '/' + action : ''), { cache: 'no-store',
      method: action ? 'POST' : 'GET', headers: { 'X-Argos-Token': argos.token, ...(action ? { 'Content-Type': 'application/json' } : {}) },
      body: action ? JSON.stringify(body) : undefined });
    const value = await response.json().catch(() => ({}));
    if (!response.ok) throw Error(value.error || 'Argos is not answering. Try again in a moment.');
    return value;
  }
  function trouble(text) { $('trouble').textContent = text || ''; $('trouble').hidden = !text; }

  function paintScores(rows) {
    $('standings').hidden = !rows.length;
    $('scores').replaceChildren(...rows.map((row) => {
      const line = make('tr');
      const name = make('th', '', label(row.model));
      name.scope = 'row';
      line.append(name, make('td', '', row.won), make('td', '', row.lost), make('td', '', row.tied));
      return line;
    }));
  }

  function paintSetup(data) {
    if (!data.models) { trouble(data.offline ? 'The model server is not answering. Start the assistant in Settings, then reload this page.' : ''); return; }
    if (data.models.length < 2) { trouble('Face-off needs two installed models, and Argos found ' + data.models.length + '.'); return; }
    for (const [i, id] of ['first', 'second'].entries()) {
      $(id).replaceChildren(...data.models.map((model) => {
        const slow = model.size > 24e9 ? ', bigger than the graphics card, so slow' : '';
        const option = make('option', '', label(model.tag) + slow);
        option.value = model.tag;
        return option;
      }));
      $(id).value = data.suggested[i];
    }
    $('setup').hidden = false;
  }

  function cardFor(row, i, round) {
    const card = make('article', 'answer');
    card.append(make('h3', '', row.model ? label(row.model) : 'Answer ' + NAMES[i]));
    if (row.model) {
      const facts = ['Answer ' + NAMES[i], row.seconds !== null && Math.round(row.seconds) + ' seconds with loading',
        row.rate !== null && Math.round(row.rate) + ' tokens a second'].filter(Boolean);
      card.append(make('p', 'facts', facts.join(' · ')));
      if (round.pick === 'ab'[i]) card.classList.add('winner');
    }
    const waiting = { waiting: 'Waiting for its turn.', thinking: 'Loading and thinking…', writing: 'Writing its answer…',
      empty: 'This model used all its room thinking and never answered.' }[row.state];
    card.append(make('p', waiting ? 'text pending' : 'text', waiting || row.text));
    if (row.state === 'cut') card.append(make('p', 'pending', 'It ran out of room here.'));
    return card;
  }

  function paintRound(round) {
    const fresh = !shown || shown.id !== round.id, turned = fresh || shown.phase !== round.phase;
    shown = round;
    $('setup').hidden = true;
    $('round').hidden = false;
    $('asked').textContent = round.question;
    $('answers').replaceChildren(...round.answers.map((row, i) => cardFor(row, i, round)));
    if (!turned) return;
    const again = button('go', 'Ask another question', () => { load(true); });
    const vote = (pick) => async () => {
      $('act').querySelectorAll('button').forEach((node) => { node.disabled = true; });
      try { const data = await call('vote', { round: round.id, pick }); trouble(''); paintRound(data.round); paintScores(data.scores); $('asked').focus(); }
      catch (error) { trouble(error.message); $('act').querySelectorAll('button').forEach((node) => { node.disabled = false; }); }
    };
    if (round.phase === 'answering') {
      $('says').textContent = 'The models answer one at a time. This can take a couple of minutes.';
      $('act').replaceChildren(button('quiet', 'Stop this round', async (event) => { event.target.disabled = true; await call('stop', {}).catch((error) => trouble(error.message)); }));
    } else if (round.phase === 'ready') {
      $('says').textContent = 'Both answers are in. Which is better?';
      $('act').replaceChildren(button('go', 'A is better', vote('a')), button('go', 'B is better', vote('b')), button('quiet', 'Too close to call', vote('tie')));
    } else if (round.phase === 'voted') {
      const winner = round.answers['ab'.indexOf(round.pick)];
      $('says').textContent = winner ? 'You picked ' + label(winner.model) + '.' : 'You called it a tie.';
      $('act').replaceChildren(again);
    } else {
      $('says').textContent = round.problem;
      $('act').replaceChildren(again);
    }
  }

  async function load(asking = false) {
    clearTimeout(timer);
    try {
      const data = await call('');
      paintScores(data.scores);
      if (data.round && !asking && !(shown === null && ['voted', 'failed'].includes(data.round.phase))) {
        paintRound(data.round);
        trouble('');
        if (data.round.phase === 'answering') timer = setTimeout(load, 700);
        return;
      }
      $('round').hidden = true;
      trouble('');
      paintSetup(data);
      if (asking) { $('question').value = ''; $('question').focus(); }
    } catch (error) {
      trouble(error.message);
      timer = setTimeout(load, 4000);
    }
  }

  IDEAS.forEach((idea) => $('ideas').append(button('', idea, () => { $('question').value = idea; $('question').focus(); })));
  $('setup').addEventListener('submit', async (event) => {
    event.preventDefault();
    const go = $('setup').querySelector('.go');
    go.disabled = true;
    try {
      const data = await call('start', { question: $('question').value, models: [$('first').value, $('second').value] });
      trouble('');
      paintRound(data.round);
      $('asked').focus();
      timer = setTimeout(load, 700);
    } catch (error) { trouble(error.message); }
    go.disabled = false;
  });
  load();
})();
