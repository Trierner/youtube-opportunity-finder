const $ = (id) => document.getElementById(id);
let currentRun = null;
let currentData = null;
const number = (value) => new Intl.NumberFormat('es-ES').format(value ?? 0);
const steps = {
  collect: [['connect', 'Conexión'], ['fetch', 'Lectura de vídeos'], ['prepare', 'Métricas'], ['save', 'Exportación']],
  codex: [['prepare', 'Preparación'], ['generate', 'Informe de Codex'], ['save', 'Guardado']]
};

function selectTab(name, focus = false, scroll = true) {
  const explore = name === 'explore';
  $('explore-view').hidden = !explore;
  $('analysis-view').hidden = explore;
  for (const [tab, selected] of [['tab-explore', explore], ['tab-analysis', !explore]]) {
    $(tab).setAttribute('aria-selected', String(selected));
    $(tab).tabIndex = selected ? 0 : -1;
  }
  sessionStorage.setItem('activeTab', name);
  if (focus) $(`tab-${name}`).focus();
  if (scroll) window.scrollTo({ top: 0, behavior: 'smooth' });
}

const resultTabs = ['highlights', 'comparison', 'library'];
function selectResultTab(name, focus = false) {
  if (!resultTabs.includes(name)) name = 'highlights';
  for (const tab of resultTabs) {
    const selected = tab === name;
    $(`result-${tab}`).hidden = !selected;
    $(`result-tab-${tab}`).setAttribute('aria-selected', String(selected));
    $(`result-tab-${tab}`).tabIndex = selected ? 0 : -1;
  }
  sessionStorage.setItem('activeResultTab', name);
  if (focus) $(`result-tab-${name}`).focus();
}

function notice(message, error = false) {
  $('notice').textContent = message;
  $('notice').classList.toggle('error', error);
  $('notice').hidden = !message;
}

async function request(path, options) {
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || data.message || 'No se pudo completar la solicitud.');
  return data;
}

function showProgress(state) {
  $('progress').hidden = false;
  $('progress').classList.toggle('error', state.status === 'error');
  $('progress-kicker').textContent = state.status === 'done' ? 'PROCESO FINALIZADO' : state.status === 'error' ? 'PROCESO DETENIDO' : 'PROCESO EN CURSO';
  $('collect-button').disabled = ['queued', 'running'].includes(state.status);
  $('codex-button').disabled = ['queued', 'running'].includes(state.status);
  $('progress-title').textContent = state.status === 'done' ? 'Proceso completado' : state.status === 'queued' ? 'En cola' : state.kind === 'codex' ? 'Generando informe' : 'Recopilando canal';
  const seconds = state.elapsed || 0;
  $('progress-time').textContent = seconds >= 60 ? `${Math.floor(seconds / 60)} min ${seconds % 60} s` : `${seconds} s`;
  $('progress-detail').textContent = state.status === 'error' ? state.message : state.detail;
  const items = steps[state.kind] || [];
  const active = items.findIndex(([key]) => key === state.phase);
  const root = $('progress-steps');
  root.replaceChildren();
  for (const [index, [, label]] of items.entries()) {
    const item = document.createElement('li');
    item.textContent = label;
    item.className = state.status === 'done' || index < active ? 'done' : index === active ? 'current' : '';
    root.append(item);
  }
}

async function watchJob(id) {
  for (;;) {
    const state = await request(`/api/jobs/${id}`);
    showProgress(state);
    if (state.status === 'error' || state.status === 'done') {
      sessionStorage.removeItem('activeJob');
      if (state.status === 'error') throw new Error(state.message);
      return state.run;
    }
    await new Promise((resolve) => setTimeout(resolve, 1500));
  }
}

async function job(path, body, kind) {
  const { job: id } = await request(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  sessionStorage.setItem('activeJob', JSON.stringify({ id, kind, run: body.run || null }));
  showProgress({ kind, status: 'queued', phase: 'queued', detail: 'Esperando a que comience el trabajo.', elapsed: 0 });
  $('progress').scrollIntoView({ behavior: 'smooth', block: 'center' });
  return watchJob(id);
}

function add(parent, tag, className, value) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (value !== undefined) element.textContent = value;
  parent.append(element);
  return element;
}

function safeUrl(value) {
  try {
    const url = new URL(value);
    return ['https:', 'http:'].includes(url.protocol) && ['youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'].includes(url.hostname) ? url.href : '#';
  } catch { return '#'; }
}

function inline(parent, value) {
  const pattern = /(\[([^\]]+)\]\((https?:\/\/[^)]+)\)|\*\*([^*]+)\*\*|`([^`]+)`)/g;
  let start = 0;
  for (const match of value.matchAll(pattern)) {
    parent.append(document.createTextNode(value.slice(start, match.index)));
    if (match[2]) {
      const link = add(parent, 'a', '', match[2]);
      link.href = match[3];
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
    } else if (match[4]) add(parent, 'strong', '', match[4]);
    else add(parent, 'code', '', match[5]);
    start = match.index + match[0].length;
  }
  parent.append(document.createTextNode(value.slice(start)));
}

function renderMarkdown(raw) {
  const root = $('report');
  root.replaceChildren();
  root.classList.remove('empty-report');
  let list = null;
  let table = null;
  for (const original of raw.split('\n')) {
    const line = original.trim();
    if (!line) { list = null; table = null; continue; }
    if (line.startsWith('|') && line.endsWith('|')) {
      if (/^\|[\s:|\-]+\|$/.test(line)) continue;
      if (!table) table = add(root, 'table');
      const row = add(table, 'tr');
      for (const cell of line.slice(1, -1).split('|')) inline(add(row, table.rows.length === 1 ? 'th' : 'td'), cell.trim());
      continue;
    }
    table = null;
    const heading = line.match(/^(#{1,3})\s+(.+)/);
    if (heading) { inline(add(root, heading[1].length === 1 ? 'h2' : 'h3'), heading[2]); list = null; continue; }
    const bullet = line.match(/^(?:[-*]|\d+\.)\s+(.+)/);
    if (bullet) { if (!list) list = add(root, 'ul'); inline(add(list, 'li'), bullet[1]); continue; }
    if (line === '---') { add(root, 'hr'); continue; }
    inline(add(root, 'p'), line.replace(/^>\s*/, ''));
    list = null;
  }
}

function renderGroups(id, groups) {
  const root = $(id);
  root.replaceChildren();
  if (!groups.length) add(root, 'p', 'comparison-note', 'No hay suficientes datos para comparar.');
  for (const group of groups) {
    const row = add(root, 'div', 'comparison-row');
    const label = add(row, 'span', '', group.label);
    add(label, 'small', '', `${group.count} ${group.count === 1 ? 'vídeo' : 'vídeos'}`);
    add(row, 'strong', '', group.count < 5 ? 'Muestra pequeña' : `${number(group.median_views)} vistas`);
  }
}

function renderVideoTable() {
  if (!currentData) return;
  const query = $('video-search').value.trim().toLocaleLowerCase('es');
  const age = $('age-filter').value;
  const format = $('format-filter').value;
  const groups = new Map((currentData.stats.by_age || []).map((group) => [group.label, group]));
  const ratio = (video) => {
    const group = groups.get(video.age_group);
    return group && group.count >= 5 && group.median_views > 0 && typeof video.views === 'number' ? video.views / group.median_views : null;
  };
  const videos = currentData.videos.filter((video) =>
    (!query || video.title.toLocaleLowerCase('es').includes(query)) &&
    (!age || video.age_group === age) && (!format || video.format === format)
  );
  const sort = $('video-sort').value;
  videos.sort((a, b) => sort === 'date' ? (b.date || '').localeCompare(a.date || '') : sort === 'relative' ? (ratio(b) ?? -1) - (ratio(a) ?? -1) : (b.views ?? -1) - (a.views ?? -1));
  $('video-count').textContent = `${videos.length} de ${currentData.videos.length} vídeos`;
  const root = $('video-table');
  root.replaceChildren();
  if (!videos.length) {
    const cell = add(add(root, 'tr'), 'td', '', 'No hay vídeos con estos filtros.');
    cell.colSpan = 6;
  }
  for (const video of videos) {
    const row = add(root, 'tr');
    const link = add(add(row, 'td'), 'a', '', video.title);
    link.href = safeUrl(video.url);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    add(row, 'td', '', video.date || 'Sin fecha');
    add(row, 'td', '', video.age_group || 'Sin fecha');
    add(row, 'td', '', video.format || 'Sin duración');
    add(row, 'td', 'views-cell', typeof video.views === 'number' ? number(video.views) : 'Sin dato');
    add(row, 'td', 'ratio-cell', ratio(video) == null ? '—' : `${new Intl.NumberFormat('es-ES', { maximumFractionDigits: 2 }).format(ratio(video))}×`);
  }
}

function renderSummary(data) {
  const root = $('analysis-summary');
  root.replaceChildren();
  let inside = false;
  const bullets = [];
  for (const raw of data.analysis.split('\n')) {
    const line = raw.trim();
    if (/^#{1,3}\s+Resumen ejecutivo/i.test(line)) { inside = true; continue; }
    if (inside && /^#{1,3}\s+/.test(line)) break;
    if (inside && /^[-*]\s+/.test(line)) bullets.push(line.replace(/^[-*]\s+/, ''));
  }
  if (bullets.length < 3) {
    const conclusion = data.analysis.split('\n').find((line) => /^(?:\*\*)?Conclusión:/i.test(line.trim()));
    bullets.splice(0, bullets.length,
      `${number(data.stats.video_count)} vídeos analizados; mediana de ${number(data.stats.median_views)} visualizaciones.`,
      `${data.stats.highlighted_videos.length} destacados y ${data.stats.weak_videos.length} con como máximo la mitad de la mediana.`,
      conclusion ? `${conclusion.replace(/\*\*/g, '').replace(/^Conclusión:\s*/i, '').split(/\.\s+/)[0].replace(/\.$/, '')}.` : 'Compara vídeos de antigüedad y duración similares antes de aplicar estos patrones.'
    );
  }
  for (const [index, bullet] of bullets.slice(0, 3).entries()) {
    const card = add(root, 'div', 'summary-item');
    add(card, 'span', '', `IDEA ${String(index + 1).padStart(2, '0')}`);
    inline(add(card, 'p'), bullet);
  }
}

function render(data) {
  currentData = data;
  $('results').hidden = false;
  selectResultTab(sessionStorage.getItem('activeResultTab'));
  $('channel-title').textContent = data.channel.title || 'Canal de YouTube';
  $('analysis-channel').textContent = `${data.channel.title || 'Canal de YouTube'} · ${number(data.stats.video_count)} vídeos analizados`;
  $('codex-button').disabled = !!sessionStorage.getItem('activeJob');
  $('open-analysis').textContent = data.analysis ? 'Leer informe ↗' : 'Ir al análisis ↗';
  $('channel-link').href = safeUrl(data.channel.url);
  const stats = data.stats;
  const metrics = $('metrics');
  metrics.replaceChildren();
  for (const [label, value, featured] of [
    ['Vídeos analizados', stats.video_count, false],
    ['Mediana de vistas', stats.median_views, true],
    ['Promedio de vistas', stats.average_views, false],
    ['Vídeos destacados', stats.highlighted_videos.length, false]
  ]) {
    const card = add(metrics, 'div', `metric${featured ? ' featured' : ''}`);
    add(card, 'span', '', label);
    add(card, 'strong', '', number(value));
  }
  renderGroups('age-comparison', stats.by_age || []);
  renderGroups('format-comparison', stats.by_format || []);
  for (const [id, groups] of [['age-filter', stats.by_age || []], ['format-filter', stats.by_format || []]]) {
    const select = $(id);
    select.replaceChildren();
    add(select, 'option', '', id === 'age-filter' ? 'Todas' : 'Todos').value = '';
    for (const group of groups) {
      const option = add(select, 'option', '', group.label);
      option.value = group.label;
    }
  }
  renderVideoTable();
  const videos = $('top-videos');
  videos.replaceChildren();
  if (!stats.highlighted_videos.length) add(videos, 'div', 'empty-line', 'No hay vídeos que superen 3× la mediana.');
  for (const [index, video] of stats.highlighted_videos.slice(0, 5).entries()) {
    const row = add(videos, 'div', 'video-row');
    add(row, 'span', 'video-rank', String(index + 1).padStart(2, '0'));
    const title = add(row, 'div');
    const link = add(title, 'a', '', video.title);
    link.href = safeUrl(video.url);
    link.target = '_blank';
    link.rel = 'noopener noreferrer';
    add(title, 'small', '', video.date || 'Sin fecha');
    add(row, 'strong', '', number(video.views));
  }
  $('weak-count').textContent = `${stats.weak_videos.length} vídeos con como máximo la mitad de la mediana · ${stats.videos_with_views} con datos de visualizaciones`;
  $('report-state').textContent = data.analysis ? 'Completo' : 'Pendiente';
  $('report-placeholder').hidden = !!data.analysis;
  $('analysis-summary').hidden = !data.analysis;
  $('report-details').hidden = !data.analysis;
  if (data.analysis) { renderSummary(data); renderMarkdown(data.analysis); }
  else $('report-placeholder').innerHTML = '<span class="report-symbol">✳</span><p>Pulsa «Analizar con Codex» para descubrir patrones, oportunidades e ideas de contenido.</p>';
  $('analysis-download').hidden = !data.analysis;
  if (data.analysis) $('analysis-download').href = `/api/files/${encodeURIComponent(currentRun)}/codex_analysis.md`;
  const downloads = $('download-links');
  downloads.replaceChildren();
  for (const filename of ['videos.csv', 'videos.xlsx', 'channel_analysis.json', 'summary.txt', 'prompt_analysis.txt']) {
    const link = add(downloads, 'a', '', filename);
    link.href = `/api/files/${encodeURIComponent(currentRun)}/${filename}`;
    link.download = filename;
  }
}

async function loadRun(name, tabName = 'explore', scroll = true) {
  currentRun = name;
  sessionStorage.setItem('selectedRun', name);
  const data = await request(`/api/runs/${encodeURIComponent(name)}`);
  render(data);
  selectTab(tabName, false, false);
  if (scroll) $(tabName === 'analysis' ? 'analysis-view' : 'results').scrollIntoView({ behavior: 'smooth', block: 'start' });
}

async function history() {
  const { runs } = await request('/api/runs');
  const root = $('history');
  root.replaceChildren();
  if (!runs.length) add(root, 'span', 'muted-small', 'Todavía no hay análisis.');
  for (const run of runs.slice(0, 12)) {
    const button = add(root, 'button', '', run.replace(/_\d{8}_\d{6}$/, '').replaceAll('_', ' '));
    button.type = 'button';
    button.title = run;
    button.addEventListener('click', () => loadRun(run).catch((error) => notice(error.message, true)));
  }
}

for (const name of ['explore', 'analysis']) {
  const tab = $(`tab-${name}`);
  tab.addEventListener('click', () => selectTab(name));
  tab.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      selectTab(name === 'explore' ? 'analysis' : 'explore', true);
    }
  });
}
for (const name of resultTabs) {
  const tab = $(`result-tab-${name}`);
  tab.addEventListener('click', () => selectResultTab(name));
  tab.addEventListener('keydown', (event) => {
    if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
    event.preventDefault();
    const next = (resultTabs.indexOf(name) + (event.key === 'ArrowRight' ? 1 : -1) + resultTabs.length) % resultTabs.length;
    selectResultTab(resultTabs[next], true);
  });
}
$('open-analysis').addEventListener('click', () => selectTab('analysis'));
for (const id of ['video-search', 'age-filter', 'format-filter', 'video-sort']) $(id).addEventListener(id === 'video-search' ? 'input' : 'change', renderVideoTable);

$('collect-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = $('collect-button');
  button.disabled = true;
  try {
    const limitText = $('limit').value.trim();
    const name = await job('/api/collect', { url: $('channel-url').value.trim(), limit: limitText ? Number(limitText) : null }, 'collect');
    await history();
    await loadRun(name);
    notice('Datos listos. Puedes revisar el canal o generar el informe con Codex.');
  } catch (error) { notice(error.message, true); }
  finally { button.disabled = false; }
});

$('codex-button').addEventListener('click', async () => {
  if (!currentRun) return;
  const button = $('codex-button');
  button.disabled = true;
  $('report-state').textContent = 'Analizando…';
  try {
    await job('/api/codex', { run: currentRun }, 'codex');
    await loadRun(currentRun, 'analysis');
    notice('Informe de Codex completado.');
  } catch (error) { $('report-state').textContent = 'Error'; notice(error.message, true); }
  finally { button.disabled = false; }
});

history().catch((error) => notice(error.message, true));
const selectedRun = sessionStorage.getItem('selectedRun');
if (selectedRun) loadRun(selectedRun, sessionStorage.getItem('activeTab') || 'explore', false).catch((error) => {
  sessionStorage.removeItem('selectedRun');
  currentRun = null;
  selectTab('explore', false, false);
  notice(error.message, true);
});
const pending = sessionStorage.getItem('activeJob');
if (pending) {
  const active = JSON.parse(pending);
  showProgress({ kind: active.kind, status: 'queued', phase: 'queued', detail: 'Recuperando el estado del trabajo.', elapsed: 0 });
  $('progress').scrollIntoView({ behavior: 'smooth', block: 'center' });
  watchJob(active.id).then(async (name) => {
    await history();
    await loadRun(active.kind === 'codex' ? active.run : name, active.kind === 'codex' ? 'analysis' : 'explore');
    notice('Proceso completado.');
  }).catch((error) => { sessionStorage.removeItem('activeJob'); notice(error.message, true); });
}
