'use strict';
const token = new URLSearchParams(location.search).get('token') || '';
const history = [];
const safe = value => typeof value === 'string' ? value.replace(/[<>]/g, '').slice(0, 160) : '';
const fmtBytes = value => Number.isFinite(value) && value >= 0 ? `${(value / 1073741824).toFixed(1)} GiB` : '—';
const fmtTime = seconds => Number.isFinite(seconds) && seconds >= 0 ? `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m` : '—';
const fmtElapsed = seconds => {
  if (!Number.isFinite(seconds) || seconds < 0) return '—';
  const hours = Math.floor(seconds / 3600), minutes = Math.floor(seconds % 3600 / 60);
  return hours ? `${hours}:${String(minutes).padStart(2, '0')}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`
    : `${minutes}:${String(Math.floor(seconds % 60)).padStart(2, '0')}`;
};
async function api(path) {
  const auth = token ? `${path.includes('?') ? '&' : '?'}token=${encodeURIComponent(token)}` : '';
  const response = await fetch(`${path}${auth}`, {cache: 'no-store', signal: AbortSignal.timeout(12000)});
  if (!response.ok) throw new Error(`${response.status}`);
  return response.json();
}
function put(id, value) {
  document.getElementById(id).textContent = value === null || value === undefined || value === '' ? '—' : String(value);
}
function updateChart() {
  const points = history.slice(-60);
  const path = (key, max, y0, height) => points.map((point, index) => {
    const value = point[key];
    if (!Number.isFinite(value)) return null;
    const x = 12 + index * (576 / Math.max(1, points.length - 1));
    const y = y0 + height * (1 - Math.min(max, value) / max);
    return `${index ? 'L' : 'M'}${x.toFixed(1)} ${y.toFixed(1)}`;
  }).filter(Boolean).join(' ');
  document.getElementById('temp-line').setAttribute('d', path('temp', 100, 30, 30));
  document.getElementById('util-line').setAttribute('d', path('util', 100, 78, 24));
}
const byId = id => document.getElementById(id);
function formName(row) {
  const parts = safe(row.suite_version).split('/');
  const name = parts.length >= 3 ? parts.at(-2) : safe(row.suite).replace(/^openclaw-/, '') || parts[0];
  return name.replaceAll('-', ' ').replace(/^./, letter => letter.toUpperCase());
}
function overview(row, live, profile) {
  const ring = byId('coverage-ring');
  const summary = byId('round-summary');
  const saved = !live && profile && profile.model === row.model && profile.form === row.suite_version;
  const total = live ? row.total : saved ? profile.total : row.complete ? row.scored_total : null;
  const done = live ? row.completed : saved ? profile.completed : row.scored_total;
  const valid = Number.isInteger(total) && total > 0 && Number.isInteger(done) && done >= 0 && done <= total;
  ring.toggleAttribute('hidden', !valid);
  if (valid) {
    const ratio = done / total * 100;
    byId('coverage-arc').setAttribute('stroke-dasharray', ratio+' 100');
    ring.classList.toggle('partial', !live && !row.complete);
    ring.setAttribute('aria-label', done+' of '+total+' items completed');
    put('ring-value', String(done+'/'+total).length > 7 ? Math.floor(ratio)+'%' : done+'/'+total);
    put('ring-label', live ? 'DONE' : 'ATTEMPTED');
  }
  put('form-label', live ? row.title || row.label : formName(row) || 'Saved evaluation');
  summary.replaceChildren();
  summary.hidden = live || !Number.isInteger(row.scored_total) || !row.scored_total || !Number.isInteger(row.correct);
  if (summary.hidden) return;
  const values = [['Correct',row.correct],['Missed',row.scored_total-row.correct]];
  if (valid && !row.complete) values.push(['Unattempted',total-done]);
  else if (Number.isFinite(row.median_latency_seconds)) values.push(['Median time',row.median_latency_seconds.toFixed(1)+' s']);
  for (const [label,value] of values) {
    const cell=document.createElement('div');
    const number=document.createElement('strong');
    number.textContent=value;
    cell.append(number,label);
    summary.append(cell);
  }
}
byId('machine-link').addEventListener('click',()=>{byId('machine').open=true;});
if(location.hash==='#machine') byId('machine').open=true;
function showDuel(row, live, profile) {
  const panel = document.getElementById('duel');
  panel.hidden = !row;
  if (!row) return;
  overview(row, live, profile);
  put('model-role', live ? (row.model ? 'MODEL UNDER TEST' : 'CURRENT MODEL UNCONFIRMED') : 'LAST SAVED ROUND');
  put('tested-model', safe(row.model) || (row.last_step_model ? 'Last lap step · '+safe(row.last_step_model) : 'Model not reported'));
  const best = row.prior_best;
  document.getElementById('benchmark').hidden = !best;
  document.getElementById('unmatched').hidden = !!best;
  put('unmatched', live ? 'Waiting for comparable scored questions.' :
      row.complete ? 'No earlier complete run with the same questions.' : 'Partial run · comparison withheld');
  if (!best) return;
  const delta = row.correct - best.matched;
  put('benchmark-name', 'Previous best · '+safe(best.model)+' · '+best.correct+'/'+best.total+' overall');
  for (const [id, name, value] of [['own','This run',row.correct],['best','Prior best',best.matched]]) {
    const bar = document.getElementById(id+'-bar');
    bar.max = best.count;
    bar.value = value;
    bar.setAttribute('aria-label',name);
    put(id+'-count',name+' '+value+'/'+best.count);
  }
  const gap = delta ? Math.abs(delta)+' '+(delta>0?'ahead':'behind') : 'Tied';
  put('margin',gap+' on the first '+best.count+' matching questions · '+best.runs+' earlier '+(best.runs===1?'run':'runs'));
}
function showWatch(data) {
  const activity = data?.activity || null;
  const conflicts = Array.isArray(data?.concurrent) ? data.concurrent : [];
  const alert = document.getElementById('concurrent-alert');
  const state = document.getElementById('watch-state');
  const recovery = data?.recovery_required === true && !activity && !conflicts.length;
  state.textContent = recovery ? 'Recovery' : conflicts.length ? 'Conflict' : activity ? 'Running' : 'Idle';
  state.className = recovery || conflicts.length ? 'pill warning' : activity ? 'pill active' : 'pill';
  alert.hidden = !conflicts.length;
  alert.textContent = conflicts.length
    ? `More than one controller reports active: ${conflicts.map(row => safe(row.label)).join(', ')}. Progress is withheld until the host state is clear.` : '';
  showDuel(conflicts.length ? null : activity || data?.recent_results?.[0], !!activity, data?.profile);
  byId('running-details').hidden = !activity;
  byId('activity-title').classList.toggle('blocked', recovery);
  put('watch-note','Private feed · Updates every 5 seconds. Prompts and answers stay on the host.');
  if (!activity && !conflicts.length) {
    put('activity-title', recovery ? 'Shakedown lap needs recovery' : 'No activity running');
    put('activity-stage', recovery ? 'Review the interrupted lap on the desktop before starting another.' : 'The watch is ready for the next campaign, lap or experiment.');
    put('run-count', '—');
    put('live-item', '—'); put('live-score', '—'); put('live-clock', '—'); put('live-phase', recovery ? 'Blocked' : 'Idle');
    put('pass-streak', '0'); put('miss-streak', '0');
    const bar = document.getElementById('run-progress'); bar.max = 1; bar.value = 0;
  } else if (activity) {
    put('activity-title', `${safe(activity.label)} · ${safe(activity.title)}`);
    put('activity-stage', safe(activity.stage).replaceAll('-', ' ') || safe(activity.state));
    put('live-phase', safe(activity.state).replaceAll('-', ' '));
    put('live-clock', fmtElapsed(activity.elapsed_seconds));
    const current = activity.current || {};
    put('live-item', [current.item_id, current.category, current.state].filter(Boolean).map(safe).join(' · ') || 'Between items');
    const scored = Number.isInteger(activity.scored_total) ? activity.scored_total : 0;
    const correct = Number.isInteger(activity.correct) ? activity.correct : 0;
    if (scored > 0) put('live-score', `${correct} / ${scored} scored${Number.isInteger(activity.total) ? ` · ${activity.total} total` : ''}`);
    else if (activity.stage === 'speed' || activity.stage?.startsWith('speed:')) put('live-score', 'Speed measurement · no accuracy score');
    else put('live-score', 'No scored items yet');
    put('pass-streak', Number.isInteger(activity.pass_streak) ? activity.pass_streak : '—');
    put('miss-streak', Number.isInteger(activity.miss_streak) ? activity.miss_streak : '—');
    const done = Number.isInteger(activity.completed) ? activity.completed : 0;
    const total = Number.isInteger(activity.total) && activity.total > 0 ? activity.total : null;
    put('run-count', total ? `${done} / ${total}` : '—');
    const bar = document.getElementById('run-progress'); bar.max = total || 1; bar.value = total ? Math.min(done, total) : 0;
  } else {
    put('activity-title', 'Multiple active workloads reported');
    put('activity-stage', 'The host reported concurrent activity.');
    put('run-count', '—');
    put('live-item', 'Withheld'); put('live-score', 'Withheld'); put('live-clock', '—'); put('live-phase', 'Needs review');
    put('pass-streak', '—'); put('miss-streak', '—');
    const bar = document.getElementById('run-progress'); bar.max = 1; bar.value = 0;
  }
  showSkills(data?.profile, data?.exams);
  showRecent(data?.recent_results);
  showBests(data?.personal_bests);
}
function showPriorRounds(profile) {
  const panel=document.getElementById('prior-rounds');
  panel.replaceChildren();
  const scores=profile?.prior_scores || [];
  panel.hidden=!scores.length;
  if(panel.hidden) return;
  const total=profile.total;
  const heading=document.createElement('strong');
  heading.textContent='Previous complete run · '+scores.at(-1)+' / '+total;
  const bars=document.createElement('div');
  bars.className='score-history';
  scores.forEach((value,index)=>{
    const column=document.createElement('div');
    const bar=document.createElement('progress');
    bar.max=total;
    bar.value=value;
    bar.setAttribute('aria-label','Prior run '+(index+1)+' of '+scores.length+', '+value+' of '+total+' correct');
    column.append(String(value),bar);
    bars.append(column);
  });
  const note=document.createElement('small');
  note.textContent='Same model build and form version · '+(profile.complete?'matching question order':'matching attempted questions in order')+
    (scores.length>1?' · '+scores.length+' prior runs, oldest to newest':'');
  panel.append(heading,bars,note);
}
function showSkills(profile, exams) {
  showPriorRounds(profile);
  put('skill-model',safe(profile?.model) || 'No model record available');
  const rows=document.getElementById('skill-rows');
  rows.replaceChildren();
  const name=safe(profile?.form).split('/')[1] || 'Round';
  const form=name[0].toUpperCase()+name.slice(1);
  put('coverage-note',profile ? form+' · '+(profile.complete?'complete':'incomplete')+
    (profile.total?' · '+profile.completed+'/'+profile.total+' attempted':'')+
    (profile.failure?' · '+safe(profile.failure).replaceAll('-',' '):'') : 'Waiting for a saved evaluation.');
  for(const skill of profile?.skills || []) {
    const line=document.createElement('div');
    const label=document.createElement('span');
    label.textContent=skill.label;
    const score=document.createElement('strong');
    score.textContent=skill.correct+' / '+skill.answered;
    const note=document.createElement('small');
    note.textContent=skill.form+(skill.partial?' · interrupted form':'')+
      (skill.answered<skill.total?' · '+(skill.total-skill.answered)+' unscored':'');
    line.append(label,score,note);
    rows.append(line);
  }
  if(!rows.children.length) rows.textContent='No mapped skill examples in this run.';
  const target=document.getElementById('exam-counts');
  target.replaceChildren();
  for(const exam of exams || []) {
    const heading=document.createElement('strong');
    heading.textContent=exam.form+' · '+exam.partition;
    target.append(heading);
    for(const section of exam.sections) {
      const line=document.createElement('p');
      line.textContent=section.name+' · '+section.correct+' / '+section.total;
      target.append(line);
    }
    const info=document.createElement('small');
    info.textContent=exam.disclaimer;
    target.append(info);
  }
  if(!target.children.length) target.textContent='No completed exam sections available on this host.';
}
const sheet = byId('run-sheet');
let recentSnapshot = '';
let openRuns = [];
let selectedRun = 0;
function comparisonBar(label, model, correct, total, style) {
  const group = document.createElement('div');
  group.className = 'comparison-row '+style;
  const name = document.createElement('strong');
  name.textContent = label;
  const count = document.createElement('span');
  count.textContent = correct+' / '+total;
  const caption = document.createElement('small');
  caption.textContent = safe(model);
  const bar = document.createElement('progress');
  bar.max = total;
  bar.value = correct;
  bar.setAttribute('aria-label',label+' '+safe(model)+', '+correct+' of '+total+' correct');
  group.append(name,count,bar,caption);
  byId('sheet-chart').append(group);
}
function review(index) {
  selectedRun = index;
  const row = openRuns[index];
  const total = row.scored_total;
  const best = row.complete && row.prior_best?.total === total ? row.prior_best : null;
  const scored = Number.isInteger(total) && total > 0 && Number.isInteger(row.correct);
  put('sheet-position','SAVED RUN '+(index+1)+' OF '+openRuns.length);
  put('sheet-title',formName(row) || 'Ability run');
  put('sheet-model',safe(row.model) || 'Model unavailable');
  put('sheet-meta',[row.complete?'Complete':'Partial',safe(row.suite_version).split('/').at(-1),
    row.created && new Date(row.created).toLocaleString()].filter(Boolean).join(' · '));
  byId('sheet-chart').replaceChildren();
  if (scored) comparisonBar(row.complete?'This run':'Scored so far', '', row.correct,total,'own');
  let takeaway = row.complete ? 'No earlier matching run available.' :
    'Incomplete run. Only scored answers are shown. This run is excluded from comparisons.';
  if (best && scored) {
    comparisonBar('Previous best',best.model,best.correct,total,'prior');
    const rival = best.other || (best.model !== row.model ? best : null);
    if (best.other) comparisonBar('Best other model',best.other.model,best.other.correct,total,'rival');
    const gap = row.correct - best.correct;
    takeaway = gap === 0 ? 'Tied the previous best' : Math.abs(gap)+(gap>0?' ahead of':' behind')+' the previous best';
    takeaway += ' across '+best.runs+' earlier '+(best.runs===1?'run':'runs')+'.';
    if (rival && rival !== best) {
      const delta = row.correct-rival.correct;
      takeaway += delta===0 ? ' Also tied the best other model.' :
        ' '+Math.abs(delta)+(delta>0?' more':' fewer')+' correct than '+safe(rival.model)+'.';
    }
  }
  for (const [key,label] of [['practice','Practice'],['heldout','Held out']]) {
    const part = row.partitions?.[key];
    if (part?.total > 0) comparisonBar(label,'',part.correct,part.total,'partition');
  }
  put('sheet-takeaway',scored ? takeaway : 'No scored answers were recorded.');
  put('sheet-context',[Number.isFinite(row.median_latency_seconds) &&
    'Median response time '+row.median_latency_seconds.toFixed(1)+' s.',
    best && 'Same form version and question order. Settings may differ.'].filter(Boolean).join(' '));
  byId('sheet-newer').disabled = index===0;
  byId('sheet-older').disabled = index===openRuns.length-1;
  sheet.scrollTop = 0;
}
byId('sheet-newer').onclick=()=>review(selectedRun-1);
byId('sheet-older').onclick=()=>review(selectedRun+1);
sheet.addEventListener('close',()=>{openRuns=[];});
function showRecent(rows) {
  const runs = Array.isArray(rows) ? rows.slice(0,5) : [];
  const snapshot = JSON.stringify(runs);
  if (sheet.open || snapshot===recentSnapshot) return;
  recentSnapshot = snapshot;
  const list = byId('recent-results');
  list.replaceChildren();
  if (!runs.length) {
    const item = document.createElement('li'); item.textContent = 'No saved ability results yet.'; list.append(item); return;
  }
  for (const [index,row] of runs.entries()) {
    const item = document.createElement('li');
    const button = document.createElement('button');
    button.setAttribute('aria-haspopup','dialog');
    const title = document.createElement('strong');
    title.textContent = formName(row) || 'Ability run';
    const score = document.createElement('span');
    score.textContent = Number.isInteger(row.correct) && row.scored_total > 0
      ? (row.complete?'':'Partial ')+row.correct+' / '+row.scored_total : safe(row.state || 'incomplete');
    if (!row.complete) score.className='interrupted';
    const detail = document.createElement('small');
    detail.textContent = [safe(row.model) || 'Model unavailable',row.created && new Date(row.created).toLocaleString(),
      row.personal_best && 'Personal best'].filter(Boolean).join(' · ');
    button.append(title,score,detail);
    if (row.complete && row.prior_best) {
      const line=document.createElement('small');
      const delta=row.correct-row.prior_best.correct;
      line.className='delta';
      line.textContent=(delta===0?'Tied':(delta>0?'+':'')+delta)+' vs previous best';
      button.append(line);
    }
    button.onclick=()=>{
      openRuns=runs;
      review(index);
      sheet.showModal();
    };
    item.append(button);
    list.append(item);
  }
}
function showBests(rows) {
  const list = document.getElementById('personal-bests'); list.replaceChildren();
  if (!Array.isArray(rows) || !rows.length) {
    const item = document.createElement('li'); item.textContent = 'No complete-lap personal bests recorded.'; list.append(item); return;
  }
  for (const row of rows.slice(0, 5)) {
    const item = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = `${formName(row) || 'Form'}${row.slice_name ? ` · ${safe(row.slice_name)}` : ''}`;
    const score = document.createElement('span');
    score.textContent = Number.isInteger(row.correct) && Number.isInteger(row.total) ? `${row.correct} / ${row.total}` : 'Score unavailable';
    const model = document.createElement('small');
    model.textContent = [safe(row.model || 'Model unavailable'),safe(row.suite_version).split('/').at(-1),
      row.created && new Date(row.created).toLocaleDateString()].filter(Boolean).join(' · ');
    item.append(title, score, model); list.append(item);
  }
}
function showTelemetry(t) {
  const gpu = Array.isArray(t.gpu) ? t.gpu[0] : null;
  put('gpu-name', gpu?.name || 'GPU metrics unavailable');
  put('gpu-temp', Number.isFinite(gpu?.temperature_c) ? `${gpu.temperature_c}` : '—');
  put('gpu-util', Number.isFinite(gpu?.utilization_percent) ? `${gpu.utilization_percent}` : '—');
  put('gpu-vram', Number.isFinite(gpu?.vram_used_mib) ? `${(gpu.vram_used_mib / 1024).toFixed(1)} GiB` : '—');
  put('gpu-vram-total', Number.isFinite(gpu?.vram_total_mib) ? `of ${(gpu.vram_total_mib / 1024).toFixed(1)} GiB` : 'VRAM');
  put('gpu-power', Number.isFinite(gpu?.power_w) ? `${gpu.power_w}` : '—');
  put('gpu-power-limit', Number.isFinite(gpu?.power_limit_w) ? `of ${gpu.power_limit_w} W` : 'watts');
  const sensors = t.cpu_temperature_sensors;
  const cpu = Array.isArray(sensors) ? sensors[0] : null;
  put('cpu-temp', Number.isFinite(cpu?.temperature_c) ? `${cpu.temperature_c} °C` : 'Unavailable');
  put('cpu-sensor', cpu ? safe(cpu.sensor) : 'No CPU temperature sensor reported');
  const drives = Array.isArray(t.nvme_temperature_sensors) ? t.nvme_temperature_sensors.filter(x => Number.isFinite(x.temperature_c)) : [];
  put('nvme-temp', drives.length ? `${Math.max(...drives.map(x => x.temperature_c)).toFixed(1)} °C` : '—');
  put('ram', fmtBytes(t.memory?.available_bytes)); put('ram-total', `of ${fmtBytes(t.memory?.total_bytes)}`);
  put('disk', fmtBytes(t.root_disk?.free_bytes)); put('disk-total', `of ${fmtBytes(t.root_disk?.total_bytes)}`);
  put('uptime', fmtTime(t.uptime_seconds));
  const assistant = t.assistant || {};
  put('token-rate', Number.isFinite(assistant.generation_tokens_per_second) ? assistant.generation_tokens_per_second.toFixed(1) : '—');
  put('first-token', Number.isFinite(assistant.time_to_first_token_seconds) ? assistant.time_to_first_token_seconds.toFixed(1) : '—');
  put('assistant-state', safe(assistant.phase || 'unknown')); put('assistant-model', safe(assistant.model || 'Model unavailable'));
  put('cpu-load', Number.isFinite(t.cpu_load_1m) ? t.cpu_load_1m.toFixed(2) : '—');
  history.push({temp: gpu?.temperature_c, util: gpu?.utilization_percent});
  if (history.length > 120) history.shift();
  updateChart();
}
async function refresh() {
  const [watch, telemetry] = await Promise.allSettled([api('/api/monitor/watch'), api('/api/telemetry')]);
  if (watch.status === 'fulfilled') {
    showWatch(watch.value);
    put('updated', `Updated ${new Date().toLocaleTimeString()}`);
  } else {
    showDuel(null);
    byId('running-details').hidden = true;
    byId('concurrent-alert').hidden = true;
    byId('watch-state').className = 'pill warning';
    put('updated','Snapshot unavailable');
    put('watch-state', 'Unavailable'); put('activity-title', 'Live feed unavailable');
    put('activity-stage', 'The last snapshot may be stale; retrying automatically.');
    put('watch-note', 'Saved results below may be out of date.');
  }
  showTelemetry(telemetry.status === 'fulfilled' ? telemetry.value : {});
  const failures = [watch, telemetry].filter(value => value.status === 'rejected').length;
  put('connection', failures === 0 ? 'Connected' : failures === 2 ? 'Connection lost' : 'Partial connection');
  document.getElementById('connection').className = failures ? 'bad' : 'ok';
}
async function pollFeed() {
  try {
    if (!document.hidden) await refresh();
  } finally {
    setTimeout(pollFeed, 5000);
  }
}
pollFeed();
