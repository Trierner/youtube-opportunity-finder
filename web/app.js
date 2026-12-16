const $ = (id) => document.getElementById(id);
let currentRun = null;
const number = (value) => new Intl.NumberFormat('es-ES').format(value ?? 0);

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

async function job(path, body, progress) {
  const { job: id } = await request(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  notice(progress);
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    const state = await request(`/api/jobs/${id}`);
    if (state.status === 'error') throw new Error(state.message);
    if (state.status === 'done') return state.run;
  }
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

function render(data) {
  $('results').hidden = false;
  $('channel-title').textContent = data.channel.title || 'Canal de YouTube';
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
  $('weak-count').textContent = `${stats.weak_videos.length} vídeos por debajo de la mitad de la mediana · ${stats.videos_with_views} con datos de visualizaciones`;
  $('report-state').textContent = data.analysis ? 'Completo' : 'Pendiente';
  $('report').classList.toggle('empty-report', !data.analysis);
  if (data.analysis) renderMarkdown(data.analysis);
  else $('report').innerHTML = '<span class="report-symbol">✳</span><p>Cuando tengas los datos, pulsa «Analizar con Codex» para descubrir patrones, oportunidades e ideas de contenido.</p>';
  const downloads = $('download-links');
  downloads.replaceChildren();
  for (const filename of ['videos.csv', 'videos.xlsx', 'channel_analysis.json', 'summary.txt', 'prompt_analysis.txt', ...(data.analysis ? ['codex_analysis.md'] : [])]) {
    const link = add(downloads, 'a', '', filename);
    link.href = `/api/files/${encodeURIComponent(currentRun)}/${filename}`;
    link.download = filename;
  }
}

async function loadRun(name) {
  currentRun = name;
  const data = await request(`/api/runs/${encodeURIComponent(name)}`);
  render(data);
  $('results').scrollIntoView({ behavior: 'smooth', block: 'start' });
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

$('collect-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = $('collect-button');
  button.disabled = true;
  try {
    const limitText = $('limit').value.trim();
    const name = await job('/api/collect', { url: $('channel-url').value.trim(), limit: limitText ? Number(limitText) : null }, 'Recopilando vídeos y calculando métricas. Esto puede tardar varios minutos…');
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
    await job('/api/codex', { run: currentRun }, 'Codex está preparando el informe a partir de los datos del canal…');
    await loadRun(currentRun);
    notice('Informe de Codex completado.');
  } catch (error) { $('report-state').textContent = 'Error'; notice(error.message, true); }
  finally { button.disabled = false; }
});

history().catch((error) => notice(error.message, true));
