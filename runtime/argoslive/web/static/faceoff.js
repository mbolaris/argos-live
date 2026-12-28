(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const argos = window.argosWorkspace;
  const NAMES = ['A', 'B'];
  const IDEAS = [
    ['Short explanation', 'Explain in plain words why an echo happens in a canyon but not in a small bedroom.'],
    ['Plan with a limit', 'Plan a 3-day weekend trip by train for two people with a $300 budget for activities and food.'],
    ['Rewrite', 'Rewrite this email to be polite and shorter: Hey, you never sent me the report. I needed it yesterday. Send it now.'],
    ['Small piece of code', 'Write a short Python function that turns a number of seconds into hours, minutes and seconds.']
  ];
  let shown = null, timer = 0, tickTimer = 0, startedAt = 0, starting = false;
  let cardRefs = [], roundCardsId = '', lastData = null, prefillQuestion = null, focusSelect = false;
  // The two models chosen last, so another round starts from them and not from the suggestion.
  let chosen = null;
  let startRefusal = '';
  let voteSeq = 0, pageGone = false;
  window.addEventListener('pagehide', () => { pageGone = true; clearTimeout(timer); stopTick(); });
  // Going back can return this same page instead of loading it again.
  window.addEventListener('pageshow', (event) => { if (event.persisted) { pageGone = false; if (shown) load(); } });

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

  function svgEl(tag, attrs) {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, String(v));
    return el;
  }
  function formatDate(iso) {
    if (!iso) return '';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '';
    const sameYear = d.getFullYear() === new Date().getFullYear();
    return d.toLocaleDateString(undefined, sameYear ? { month: 'short', day: 'numeric' } : { month: 'short', day: 'numeric', year: 'numeric' });
  }
  function pairKey(a, b) {
    return [a, b].sort().join('\0');
  }
  function currentPair() {
    if (shown && (shown.phase === 'answering' || shown.phase === 'ready')) return null;
    if (shown && shown.phase === 'voted' && shown.answers.every((r) => Boolean(r.model))) {
      return [shown.answers[0].model, shown.answers[1].model];
    }
    const a = $('first').value, b = $('second').value;
    if (a && b && a !== b) return [a, b];
    return null;
  }
  function h2hBar(wA, tied, wB) {
    const total = wA + tied + wB;
    const svg = svgEl('svg', { class: 'fo-h2h-svg', viewBox: '0 0 240 12', width: 240, height: 12, preserveAspectRatio: 'none', 'aria-hidden': 'true' });
    svg.append(svgEl('rect', { x: 0, y: 0, width: 240, height: 12, fill: '#182a3b' }));
    if (total <= 0) return svg;
    const aW = Math.round((wA / total) * 240);
    const tW = Math.round((tied / total) * 240);
    const bW = Math.max(0, 240 - aW - tW);
    let x = 0;
    if (aW > 0) { svg.append(svgEl('rect', { x, y: 0, width: aW, height: 12, fill: '#f2b45a' })); x += aW; }
    if (tW > 0) { svg.append(svgEl('rect', { x, y: 0, width: tW, height: 12, fill: '#56708a' })); x += tW; }
    if (bW > 0) { svg.append(svgEl('rect', { x, y: 0, width: bW, height: 12, fill: '#65d3c5' })); }
    return svg;
  }
  function winWord(n) { return n + (n === 1 ? ' win' : ' wins'); }
  function tieWord(n) { return n + (n === 1 ? ' tie' : ' ties'); }
  function roundWord(n) { return n + (n === 1 ? ' round' : ' rounds'); }

  function paintRecord(data) {
    const source = data || lastData || {};
    // Seeing who usually wins would colour a blind choice.
    $('standings').hidden = Boolean(shown && ['answering', 'ready'].includes(shown.phase));
    const rows = Array.isArray(source.scores) ? source.scores : [];
    const matches = Array.isArray(source.matches) ? source.matches : [];
    const recent = Array.isArray(source.recent) ? source.recent : [];
    const hasVotes = matches.length > 0 || recent.length > 0 || rows.length > 0;
    $('record-empty').hidden = hasVotes;
    $('totals-fold').hidden = !rows.length;
    $('scores').replaceChildren(...rows.map((row) => {
      const line = make('tr');
      const name = make('th', '', label(row.model));
      name.scope = 'row';
      line.append(name, make('td', '', row.won), make('td', '', row.lost), make('td', '', row.tied));
      return line;
    }));
    const h2hEl = $('h2h');
    const pair = currentPair();
    if (!hasVotes || !pair) {
      h2hEl.hidden = true;
    } else {
      const [mA, mB] = pair;
      const key = pairKey(mA, mB);
      const match = matches.find((m) => pairKey(m.models[0], m.models[1]) === key);
      const wA = match ? match.won[match.models.indexOf(mA)] : 0;
      const wB = match ? match.won[match.models.indexOf(mB)] : 0;
      const tied = match ? match.tied : 0;
      const total = wA + tied + wB;
      const lastDate = match ? formatDate(match.last) : '';
      h2hEl.hidden = false;
      h2hEl.replaceChildren();
      const head = make('div', 'fo-h2h-head');
      head.append(make('h3', '', 'Head to head'),
        make('span', 'adv-small', roundWord(total) + (lastDate ? ' · last vote ' + lastDate : '')));
      const names = make('div', 'fo-h2h-names');
      names.append(make('span', 'fo-h2h-a', label(mA) + ': ' + winWord(wA)),
        make('span', 'fo-h2h-t', tieWord(tied)),
        make('span', 'fo-h2h-b', label(mB) + ': ' + winWord(wB)));
      const note = make('p', 'fo-h2h-note',
        total === 0 ? 'No votes for these two yet. Finish a round to start their record.'
          : total < 10 ? 'Only ' + roundWord(total) + ' so far. That is too few to say much.'
            : 'Based on your picks over ' + roundWord(total) + '.');
      h2hEl.append(head, names, h2hBar(wA, tied, wB), note);
    }
    const chosenKey = pair ? pairKey(pair[0], pair[1]) : '';
    const others = matches.filter((m) => !chosenKey || pairKey(m.models[0], m.models[1]) !== chosenKey);
    const otherWrap = $('other-pairs-wrap');
    otherWrap.hidden = !others.length;
    otherWrap.querySelector('h3').textContent = h2hEl.hidden ? 'Pairs' : 'Other pairs';
    $('other-pairs').replaceChildren(...others.map((m) => {
      const li = make('li', 'fo-pair-row');
      const total = m.won[0] + m.won[1] + m.tied;
      const lastDate = formatDate(m.last);
      li.append(
        make('span', 'fo-pair-name', label(m.models[0]) + ' vs ' + label(m.models[1])),
        make('span', 'fo-pair-score', label(m.models[0]) + ' won ' + m.won[0] + ' · ' + label(m.models[1]) + ' won ' + m.won[1] + ' · ' + tieWord(m.tied) + ' in ' + roundWord(total) + (lastDate ? ' · ' + lastDate : ''))
      );
      return li;
    }));
    $('recent-wrap').hidden = !recent.length;
    $('recent-votes').replaceChildren(...recent.map((r) => {
      const li = make('li', 'fo-recent-row');
      const outcome = r.winner ? 'Picked ' + label(r.winner) : 'Tie';
      const when = formatDate(r.when);
      li.append(
        make('span', 'fo-recent-pair', label(r.models[0]) + ' vs ' + label(r.models[1])),
        make('span', 'fo-recent-outcome', outcome + (when ? ' · ' + when : ''))
      );
      return li;
    }));
  }

  function syncSetupGuards() {
    const models = (lastData && Array.isArray(lastData.models)) ? lastData.models : [];
    const a = $('first').value, b = $('second').value;
    const same = Boolean(a && b && a === b);
    const slowModels = models.filter((m) => (m.tag === a || m.tag === b) && m.size > 24e9);
    const slowEl = $('slow-note');
    if (slowEl) {
      slowEl.hidden = !slowModels.length;
      if (slowModels.length === 1) slowEl.textContent = label(slowModels[0].tag) + ' is bigger than the graphics card, so this round will be slow.';
      else if (slowModels.length > 1) slowEl.textContent = 'Both models are bigger than the graphics card, so this round will be slow.';
      else slowEl.textContent = '';
    }
    const go = $('setup').querySelector('.go');
    const noteEl = $('start-note');
    go.disabled = same || starting;
    if (same) {
      noteEl.textContent = 'Pick two different models to start a face-off.';
      noteEl.className = 'fo-start-note is-warn';
      noteEl.hidden = false;
    } else if (startRefusal) {
      noteEl.textContent = startRefusal;
      noteEl.className = 'fo-start-note is-err';
      noteEl.hidden = false;
    } else {
      noteEl.textContent = '';
      noteEl.hidden = true;
    }
  }

  function paintSetup(data) {
    if (!data.models) { $('setup').hidden = true; trouble(data.offline ? 'The model server is not answering. Start the assistant in Settings, then reload this page.' : ''); return; }
    if (data.models.length < 2) { $('setup').hidden = true; trouble('Face-off needs two installed models, and Argos found ' + data.models.length + '.'); return; }
    for (const [i, id] of ['first', 'second'].entries()) {
      $(id).replaceChildren(...data.models.map((model) => {
        const slow = model.size > 24e9 ? ', bigger than the graphics card, so slow' : '';
        const option = make('option', '', label(model.tag) + slow);
        option.value = model.tag;
        return option;
      }));
      const known = chosen && chosen.every((tag) => data.models.some((model) => model.tag === tag));
      $(id).value = (known ? chosen : data.suggested)[i];
    }
    $('setup').hidden = false;
    syncSetupGuards();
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
    el.hidden = false;
    el.textContent = 'Time so far ' + fmtClock((Date.now() - startedAt) / 1000);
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
    if (typeof round.elapsed === 'number') startedAt = Date.now() - round.elapsed * 1000;
    else if (fresh) startedAt = Date.now();
    paintElapsed(round.phase);
    if (round.phase === 'answering') {
      const msg = liveStatusFor(round);
      if (turned || msg !== prevSays) $('says').textContent = msg;
    }
    if (!turned) return;
    $('answers').classList.toggle('is-revealed', round.phase === 'voted' && !fresh);
    const returnWith = (questionText, pickModelFocus = false) => {
      prefillQuestion = questionText;
      focusSelect = pickModelFocus;
      load(true);
    };
    if (round.answers.every((r) => Boolean(r.model)) && !(chosen && pairKey(...chosen) === pairKey(...round.answers.map((r) => r.model)))) chosen = round.answers.map((r) => r.model);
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
        paintRecord(data);
        $('asked').focus();
      } catch (error) {
        if (pageGone || mySeq !== voteSeq || !shown || shown.id !== myRound) return;
        // The vote may have been counted although its reply was lost, here or in another tab.
        const now = await call('').catch(() => null);
        if (pageGone || mySeq !== voteSeq || !shown || shown.id !== myRound) return;
        if (now?.round && (now.round.id !== myRound || now.round.phase !== 'ready')) { trouble(''); load(); return; }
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
        button('go', 'Ask these two again', () => returnWith('')),
        button('quiet', 'Ask this question again', () => returnWith(round.question)),
        button('quiet', 'Change models', () => returnWith('', null, true))
      );
    } else {
      $('says').textContent = round.problem;
      $('act').replaceChildren(
        button('go', 'Ask this question again', () => returnWith(round.question)),
        button('quiet', 'Ask another question', () => returnWith('')),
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
      // A round started in another tab is shown, not talked over.
      if (data.round && !(asking && ['voted', 'failed'].includes(data.round.phase))) {
        paintRound(data.round);
        paintRecord(data);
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
        startRefusal = '';
        $('question').value = prefillQuestion !== null ? prefillQuestion : '';
        const pickFirst = focusSelect;
        prefillQuestion = null;
        focusSelect = false;
        syncSetupGuards();
        (pickFirst ? $('first') : $('question')).focus();
      }
      paintRecord(data);
    } catch (error) {
      if (pageGone) return;
      trouble(error.message);
      timer = setTimeout(() => load(asking), 4000);
    }
  }

  IDEAS.forEach(([kind, idea]) => {
    const btn = button('fo-idea', undefined, () => {
      startRefusal = '';
      $('question').value = idea;
      syncSetupGuards();
      $('question').focus();
    });
    btn.append(make('strong', '', kind), make('span', '', idea));
    $('ideas').append(btn);
  });
  $('question').addEventListener('input', () => {
    if (startRefusal) { startRefusal = ''; syncSetupGuards(); }
  });
  const onPairChange = () => { chosen = [$('first').value, $('second').value]; startRefusal = ''; syncSetupGuards(); paintRecord(lastData); };
  $('first').addEventListener('change', onPairChange);
  $('second').addEventListener('change', onPairChange);
  $('setup').addEventListener('submit', async (event) => {
    event.preventDefault();
    if ($('first').value === $('second').value) { syncSetupGuards(); return; }
    if (starting) return;
    starting = true;
    chosen = [$('first').value, $('second').value];
    startRefusal = '';
    syncSetupGuards();
    try {
      const data = await call('start', { question: $('question').value, models: [$('first').value, $('second').value] });
      trouble('');
      lastData = data;
      paintRound(data.round);
      paintRecord(data);
      $('asked').focus();
      timer = setTimeout(load, 700);
    } catch (error) {
      startRefusal = error.message;
    }
    starting = false;
    syncSetupGuards();
  });
  load();
})();
