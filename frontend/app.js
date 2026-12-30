async function api(path, opts = {}) {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...opts,
  });
  const text = await response.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = null;
  }
  if (!response.ok) {
    const detail = data?.detail || `${response.status} ${response.statusText || 'Request failed'}`;
    throw new Error(detail);
  }
  return data;
}

let selected = 'sdk';
let latest = null;
const grid = document.querySelector('#taskGrid');
const taskIcons = ['01', '02', '03', '04', '05'];

function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, (c) => ({
    '&': '&amp;',
    '<': '&lt;',
    '>': '&gt;',
    '"': '&quot;',
    "'": '&#39;',
  }[c]));
}

function pillClass(status) {
  const normalized = String(status || 'recorded').toLowerCase();
  if (normalized === 'failed' || normalized === 'quarantined') return 'pill pill-failed';
  if (normalized === 'incomplete' || normalized === 'partial') return 'pill pill-warn';
  if (normalized === 'simulated') return 'pill pill-simulated';
  return 'pill';
}

function selectTask(id) {
  selected = id;
  document.querySelectorAll('.task-card').forEach((x) => {
    x.classList.toggle('selected', x.dataset.id === id);
  });
  const task = window.tasks?.find((t) => t.id === id);
  document.querySelector('#selectedTitle').textContent = task?.name || id;
  document.querySelector('.document-field').style.display = id === 'long_context' ? 'block' : 'none';
  document.querySelector('#prompt').parentElement.style.display = id === 'long_context' ? 'none' : 'block';
}

function drawTasks(tasks) {
  window.tasks = tasks;
  grid.innerHTML = tasks
    .map(
      (t, i) => `<article class="task-card ${t.id === selected ? 'selected' : ''}" data-id="${esc(t.id)}">
        <span class="task-num">${taskIcons[i] || String(i + 1).padStart(2, '0')}</span>
        <h3>${esc(t.name)}</h3>
        <p>${esc(t.description)}</p>
      </article>`
    )
    .join('');
  grid.querySelectorAll('.task-card').forEach((c) => {
    c.onclick = () => selectTask(c.dataset.id);
  });
  selectTask(selected);
}

function jsonBlock(value, fallbackStatus) {
  const label = value?.status || fallbackStatus || 'recorded';
  return `<div class="result-content"><span class="${pillClass(label)}">${esc(label)}</span><pre>${esc(JSON.stringify(value, null, 2))}</pre></div>`;
}

function drawRun(run) {
  latest = run;
  document.querySelector('#runBadge').textContent = run.status;
  document.querySelector('#result').className = '';
  document.querySelector('#result').innerHTML = jsonBlock(run.result || { error: run.error || 'Run in progress...' }, run.status);
  const downloadBtn = document.querySelector('#downloadButton');
  const ready = run.status !== 'running';
  downloadBtn.disabled = !ready;
  downloadBtn.onclick = ready
    ? () => { location.href = `/api/runs/${encodeURIComponent(run.id)}/artifact`; }
    : null;

  const traces = run.result?.traces || [];
  document.querySelector('#traceCount').textContent = `${traces.length} events`;
  document.querySelector('#traces').innerHTML = traces.length
    ? traces
        .map(
          (t) => `<div class="trace-row"><i></i><span>${esc(t.event)}${t.provider ? ` · ${esc(t.provider)}` : ''}</span><code>${new Date((t.timestamp || Date.now() / 1000) * 1000).toLocaleTimeString()}</code></div>`
        )
        .join('')
    : '<div class="empty-trace">No events captured.</div>';
  loadHistory();
}

async function waitForRun(run) {
  drawRun(run);
  for (let i = 0; run.status === 'running' && i < 240; i++) {
    await new Promise((r) => setTimeout(r, 1000));
    run = await api(`/api/runs/${encodeURIComponent(run.id)}`);
    drawRun(run);
  }
  if (run.status === 'running') {
    throw new Error('Run is still active; use Recent runs to check its status.');
  }
}

async function loadHistory() {
  try {
    const d = await api('/api/runs');
    document.querySelector('#runCount').textContent = d.runs.length;
    document.querySelector('#historyList').innerHTML = d.runs.length
      ? d.runs
          .map(
            (r) => `<div class="history-row"><strong>${esc(r.task)}</strong><span>${esc(r.mode)} · ${esc(r.status)}</span><code>${new Date(r.created_at).toLocaleString()}</code><button class="quiet" data-run="${esc(r.id)}">View →</button></div>`
          )
          .join('')
      : '<div class="empty-trace">No saved runs.</div>';
    document.querySelectorAll('[data-run]').forEach((b) => {
      b.onclick = async () => {
        try {
          drawRun(await api(`/api/runs/${encodeURIComponent(b.dataset.run)}`));
        } catch (err) {
          document.querySelector('#result').innerHTML = jsonBlock({ status: 'failed', error: err.message }, 'failed');
        }
      };
    });
  } catch {
    document.querySelector('#historyList').innerHTML = '<div class="empty-trace">Unable to load run history.</div>';
  }
}

async function boot() {
  try {
    const [health, data] = await Promise.all([api('/api/health'), api('/api/tasks')]);
    document.querySelector('#health').textContent = health?.status === 'ok' ? 'API connected' : 'API degraded';
    const n = Number(data.providers.anthropic_configured) + Number(data.providers.openai_configured);
    document.querySelector('#keysCount').textContent = `${n} / 2`;
    document.querySelector('#providerStatus').textContent = n
      ? `${n} provider key${n > 1 ? 's' : ''} configured`
      : 'No provider keys configured';
    drawTasks(data.tasks);
    await loadHistory();
  } catch {
    document.querySelector('#health').textContent = 'API unavailable';
    document.querySelector('#providerStatus').textContent = 'Backend API unreachable';
  }
}

document.querySelector('#runButton').onclick = async () => {
  const button = document.querySelector('#runButton');
  button.disabled = true;
  button.firstChild.textContent = 'Running… ';
  document.querySelector('#runBadge').textContent = 'Running';
  try {
    const body = {
      task: selected,
      mode: document.querySelector('#mode').value,
      prompt: document.querySelector('#prompt').value,
      document: document.querySelector('#document').value,
    };
    const d = await api('/api/runs', { method: 'POST', body: JSON.stringify(body) });
    await waitForRun(d.run);
  } catch (e) {
    document.querySelector('#runBadge').textContent = 'Failed';
    document.querySelector('#result').innerHTML = jsonBlock({ status: 'failed', error: e.message }, 'failed');
  } finally {
    button.disabled = false;
    button.firstChild.textContent = 'Run selected task ';
  }
};

document.querySelector('#document').oninput = (e) => {
  const len = e.target.value.length;
  const est = len ? Math.max(1, Math.floor((len + 3) / 4)) : 0;
  document.querySelector('#tokenEstimate').textContent = `Estimated tokens: ${est.toLocaleString()} (rough character estimate)`;
};

document.querySelector('#refreshButton').onclick = loadHistory;
boot();
