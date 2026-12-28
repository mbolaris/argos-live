(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const NAMES = ['A', 'B'];
  const IDEAS = ['Why is the sky blue but sunsets red?', 'My flashlight is dead and the power is out. What can I use for light?',
    'Write a four-line poem about a lighthouse in the fog.', 'I have eggs, rice and an onion. What should I cook?'];
  let shown = null, timer = 0, tickTimer = 0, startedAt = 0, startedHere = false;
  let cardRefs = [], roundCardsId = '', lastData = null, prefillQuestion = null, prefillModels = null, focusSelect = false;
  let voteSeq = 0, pageGone = false;
  window.addEventListener('pagehide', () => { pageGone = true; clearTimeout(timer); stopTick(); });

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

  function fmtClock(sec) {
    const s = Math.max(0, Math.floor(sec));
    const m = Math.floor(s / 60), r = s % 60;
    return m + ':' + String(r).padStart(2, '0');
  }
  function stopTick() {
    if (tickTimer) { clearInterval(tickTimer); tickTimer = 0; }
  }
  function paintElapsed(phase) {
    const el = $('elapsed');
    if (!el) return;
    if (phase !== 'answering') { el.hidden = true; stopTick(); return; }
    if (!startedAt) { startedAt = Date.now(); startedHere = false; }
    el.hidden = false;
    el.textContent = (startedHere ? 'Elapsed ' : 'On this page ') + fmtClock((Date.now() - startedAt) / 1000);
    if (!tickTimer) {
      tickTimer = setInterval(() => {
        if (shown && shown.phase === 'answering' && !pageGone) paintElapsed('answering');
        else stopTick();
      }, 1000);
    }
  }
  function ensureCardRefs(round) {
    if (roundCardsId === round.id && cardRefs.length === round.answers.length) return;
    roundCardsId = round.id;
    cardRefs = round.answers.map((_, i) => {
      const card = make('article', 'answer');
      const headRow = make('div', 'fo-card-head');
      const head = make('h3', '', 'Answer ' + NAMES[i]);
      const badge = make('span', 'adv-badge fo-card-badge');
      badge.hidden = true;
      headRow.append(head, badge);
      const facts = make('p', 'facts');
      facts.hidden = true;
      const text = make('p', 'text pending');
      const cutNote = make('p', 'pending fo-cut-note', 'It ran out of room here.');
      cutNote.hidden = true;
      card.append(headRow, facts, text, cutNote);
      return { card, head, badge, facts, text, cutNote, key: '' };
    });
    $('answers').replaceChildren(...cardRefs.map((ref) => ref.card));
  }
  function updateCardInPlace(ref, row, i, round) {
    const nextKey = JSON.stringify([row.model || '', row.state, row.text, row.seconds, row.rate, round.pick || '']);
    if (ref.key === nextKey) return;
    ref.key = nextKey;
    ref.head.textContent = row.model ? label(row.model) : 'Answer ' + NAMES[i];
    if (row.model) {
      const secRounded = row.seconds !== null ? Math.round(row.seconds) : null;
      const secText = secRounded !== null
        ? secRounded + (secRounded === 1 ? ' second' : ' seconds') + ' with loading'
        : null;
      const facts = ['Answer ' + NAMES[i], secText,
        row.rate !== null && Math.round(row.rate) + ' tokens a second'].filter(Boolean);
      ref.facts.textContent = facts.join(' · ');
      ref.facts.hidden = false;
      const picked = round.pick === 'ab'[i];
      ref.card.classList.toggle('winner', picked);
      if (picked) {
        ref.badge.textContent = 'Picked';
        ref.badge.dataset.tone = 'warn';
        ref.badge.hidden = false;
      } else if (round.pick === 'tie') {
        ref.badge.textContent = 'Tie';
        ref.badge.dataset.tone = 'info';
        ref.badge.hidden = false;
      } else {
        ref.badge.hidden = true;
      }
    } else {
      ref.facts.textContent = '';
      ref.facts.hidden = true;
      ref.badge.hidden = true;
      ref.card.classList.remove('winner');
    }
    const waiting = { waiting: 'Waiting for its turn.', thinking: 'Loading and thinking…', writing: 'Writing its answer…',
      empty: 'This model used all its room thinking and never answered.' }[row.state];
    ref.text.className = waiting ? 'text pending' : 'text';
    ref.text.textContent = waiting || row.text;
    ref.cutNote.hidden = row.state !== 'cut';
  }
  function liveStatusFor(round) {
    const a = round.answers[0]?.state, b = round.answers[1]?.state;
    const isWorking = (s) => s === 'thinking' || s === 'writing';
    if (isWorking(a)) return 'Working on Answer A. Both models answer one at a time.';
    if (isWorking(b)) return 'Answer A is in. Working on Answer B.';
    return 'The models answer one at a time.';
  }

  function paintRound(round) {
    const fresh = !shown || shown.id !== round.id;
    const turned = fresh || shown.phase !== round.phase;
    const prevSays = shown ? liveStatusFor(shown) : '';
    shown = round;
    $('setup').hidden = true;
    $('round').hidden = false;
    if ($('asked').textContent !== round.question) $('asked').textContent = round.question;
    ensureCardRefs(round);
    round.answers.forEach((row, i) => updateCardInPlace(cardRefs[i], row, i, round));
    paintElapsed(round.phase);
    if (round.phase === 'answering') {
      const msg = liveStatusFor(round);
      if (turned || msg !== prevSays) $('says').textContent = msg;
    }
    if (!turned) return;
    $('answers').classList.toggle('is-revealed', round.phase === 'voted' && !fresh);
    const returnWith = (questionText, models, pickModelFocus = false) => {
      prefillQuestion = questionText;
      prefillModels = models || null;
      focusSelect = pickModelFocus;
      load(true);
    };
    const pairTags = round.answers.every((r) => Boolean(r.model)) ? round.answers.map((r) => r.model) : null;
    const vote = (pick) => async () => {
      const mySeq = ++voteSeq;
      const myRound = round.id;
      $('act').querySelectorAll('button').forEach((node) => { node.disabled = true; });
      try {
        const data = await call('vote', { round: myRound, pick });
        if (pageGone || mySeq !== voteSeq || !shown || shown.id !== myRound) return;
        trouble('');
        lastData = data;
        paintRound(data.round);
        paintScores(data.scores);
        $('asked').focus();
      } catch (error) {
        if (pageGone || mySeq !== voteSeq || !shown || shown.id !== myRound) return;
        trouble(error.message);
        $('act').querySelectorAll('button').forEach((node) => { node.disabled = false; });
      }
    };
    if (round.phase === 'answering') {
      $('act').replaceChildren(button('quiet', 'Stop this round', async (event) => { event.target.disabled = true; await call('stop', {}).catch((error) => { trouble(error.message); event.target.disabled = false; }); }));
    } else if (round.phase === 'ready') {
      $('says').textContent = 'Both answers are in. Which is better?';
      $('act').replaceChildren(button('go', 'A is better', vote('a')), button('go', 'B is better', vote('b')), button('quiet', 'Too close to call', vote('tie')));
    } else if (round.phase === 'voted') {
      const winner = round.answers['ab'.indexOf(round.pick)];
      $('says').textContent = winner ? 'You picked ' + label(winner.model) + '.' : 'You called it a tie.';
      $('act').replaceChildren(
        button('go', 'Ask these two again', () => returnWith('', pairTags, false)),
        button('quiet', 'Ask this question again', () => returnWith(round.question, pairTags, false)),
        button('quiet', 'Change models', () => returnWith('', null, true))
      );
    } else {
      $('says').textContent = round.problem;
      $('act').replaceChildren(
        button('go', 'Ask this question again', () => returnWith(round.question, null, false)),
        button('quiet', 'Ask another question', () => returnWith('', null, false)),
        button('quiet', 'Change models', () => returnWith('', null, true))
      );
    }
  }

  async function load(asking = false) {
    clearTimeout(timer);
    try {
      const data = await call('');
      if (pageGone) return;
      lastData = data;
      paintScores(data.scores);
      if (data.round && !asking) {
        paintRound(data.round);
        trouble('');
        if (data.round.phase === 'answering') timer = setTimeout(load, 700);
        return;
      }
      shown = null;
      roundCardsId = '';
      cardRefs = [];
      stopTick();
      $('round').hidden = true;
      trouble('');
      paintSetup(data);
      if (asking) {
        if (prefillModels && data.models) {
          const tags = new Set(data.models.map((m) => m.tag));
          if (tags.has(prefillModels[0]) && tags.has(prefillModels[1])) {
            $('first').value = prefillModels[0];
            $('second').value = prefillModels[1];
          }
        }
        $('question').value = prefillQuestion !== null ? prefillQuestion : '';
        const pickFirst = focusSelect;
        prefillQuestion = null;
        prefillModels = null;
        focusSelect = false;
        (pickFirst ? $('first') : $('question')).focus();
      }
    } catch (error) {
      if (pageGone) return;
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
      startedAt = Date.now();
      startedHere = true;
      lastData = data;
      paintRound(data.round);
      $('asked').focus();
      timer = setTimeout(load, 700);
    } catch (error) { trouble(error.message); }
    go.disabled = false;
  });
  load();
})();
