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
  const response = await fetch(`${path}${auth}`, {cache: 'no-store'});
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
function showWatch(data) {
  const activity = data?.activity || null;
  const conflicts = Array.isArray(data?.concurrent) ? data.concurrent : [];
  const alert = document.getElementById('concurrent-alert');
  const state = document.getElementById('watch-state');
  state.textContent = conflicts.length ? 'Conflict' : activity ? 'Running' : 'Idle';
  state.className = conflicts.length ? 'pill warning' : activity ? 'pill active' : 'pill';
  alert.hidden = !conflicts.length;
  alert.textContent = conflicts.length
    ? `More than one controller reports active: ${conflicts.map(row => safe(row.label)).join(', ')}. Progress is withheld until the host state is clear.` : '';
  if (!activity && !conflicts.length) {
    put('activity-title', 'No activity running');
    put('activity-stage', 'The watch is ready for the next campaign, lap or experiment.');
    put('run-count', '—');
    put('live-item', '—'); put('live-score', '—'); put('live-clock', '—'); put('live-phase', 'Idle');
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
  showRecent(data?.recent_results);
  showBests(data?.personal_bests);
}
function showRecent(rows) {
  const list = document.getElementById('recent-results'); list.replaceChildren();
  if (!Array.isArray(rows) || !rows.length) {
    const item = document.createElement('li'); item.textContent = 'No saved ability results yet.'; list.append(item); return;
  }
  for (const row of rows.slice(0, 5)) {
    const item = document.createElement('li');
    const title = document.createElement('strong');
    title.textContent = safe((row.suite_version || row.suite || 'Ability run').replace(/^ability\//, ''));
    const score = document.createElement('span');
    score.textContent = Number.isInteger(row.correct) && Number.isInteger(row.scored_total) && row.scored_total > 0
      ? `${row.complete === true ? '' : 'Partial '}${row.correct} / ${row.scored_total}`
      : safe(row.state || 'incomplete');
    const detail = document.createElement('small');
    const date = row.created ? new Date(row.created).toLocaleString() : 'Date unavailable';
    detail.textContent = `${safe(row.model || 'Model unavailable')} · ${date}${row.personal_best ? ' · Personal best' : ''}`;
    item.append(title, score, detail); list.append(item);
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
    title.textContent = `${safe((row.suite_version || 'Form').replace(/^ability\//, ''))}${row.slice_name ? ` · ${safe(row.slice_name)}` : ''}`;
    const score = document.createElement('span');
    score.textContent = Number.isInteger(row.correct) && Number.isInteger(row.total) ? `${row.correct} / ${row.total}` : 'Score unavailable';
    item.append(title, score); list.append(item);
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
    put('updated', `Updated ${new Date().toLocaleTimeString()} · host snapshot`);
  } else {
    put('watch-state', 'Unavailable'); put('activity-title', 'Live feed unavailable');
    put('activity-stage', 'The last snapshot may be stale; retrying automatically.');
    put('watch-note', 'Could not read the host activity snapshot.');
  }
  if (telemetry.status === 'fulfilled') showTelemetry(telemetry.value);
  const failures = [watch, telemetry].filter(value => value.status === 'rejected').length;
  put('connection', failures === 0 ? 'Connected' : failures === 2 ? 'Connection lost' : 'Partial connection');
  document.getElementById('connection').className = failures ? 'bad' : 'ok';
}
refresh();
setInterval(refresh, 5000);
