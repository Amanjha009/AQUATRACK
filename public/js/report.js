import { apiRequest } from './api.js';
import { connectLiveUpdates } from './live.js';
import {
  createEl,
  formatTimestampLabel,
  setOfflineBanner,
  setupAutoRefresh,
  setupMobileNav,
} from './ui.js';

setupMobileNav();

const form = document.getElementById('report-form');
const selectEl = document.getElementById('water-point-select');
const noteEl = document.getElementById('report-note');
const counterEl = document.getElementById('note-counter');
const submitBtn = document.getElementById('submit-report-btn');
const feedbackEl = document.getElementById('report-feedback');
const pendingContainer = document.getElementById('pending-list');

const urlParams = new URLSearchParams(window.location.search);
const requestedWp = urlParams.get('wp') || '';
let defaultPrimaryId = '';

noteEl.addEventListener('input', () => {
  counterEl.textContent = `${noteEl.value.length} / 200`;
});

function showFeedback(type, lines) {
  feedbackEl.className = `banner ${type === 'success' ? 'banner-success' : 'banner-error'}`;
  feedbackEl.replaceChildren();
  for (const line of lines) {
    feedbackEl.appendChild(createEl('p', '', line));
  }
  feedbackEl.classList.remove('hidden');
}

function renderPending(items) {
  pendingContainer.replaceChildren();
  if (!items || items.length === 0) {
    pendingContainer.appendChild(createEl('p', 'muted', 'No reports are waiting.'));
    return;
  }

  const wrap = createEl('div', 'table-wrap');
  const table = createEl('table');
  const thead = createEl('thead');
  const hr = createEl('tr');
  hr.appendChild(createEl('th', '', 'Report #'));
  hr.appendChild(createEl('th', '', 'Water point'));
  hr.appendChild(createEl('th', '', 'Submitted'));
  thead.appendChild(hr);

  const tbody = createEl('tbody');
  for (const item of items) {
    const tr = createEl('tr');
    tr.appendChild(createEl('td', '', `#${item.id}`));
    tr.appendChild(createEl('td', '', item.water_point_name));
    tr.appendChild(createEl('td', 'muted', formatTimestampLabel(item.submitted_at, 'Submitted')));
    tbody.appendChild(tr);
  }
  table.appendChild(thead);
  table.appendChild(tbody);
  wrap.appendChild(table);
  pendingContainer.appendChild(wrap);
}

async function loadData() {
  try {
    const [points, pending] = await Promise.all([
      apiRequest('/api/water-points'),
      apiRequest('/api/reports/pending'),
    ]);
    setOfflineBanner(false);

    const prevSelected = selectEl.value;
    selectEl.replaceChildren();
    for (const pt of points) {
      const opt = createEl('option', '', pt.name);
      opt.value = pt.id;
      if (pt.is_primary) defaultPrimaryId = pt.id;
      selectEl.appendChild(opt);
    }

    if (prevSelected && points.some((p) => p.id === prevSelected)) {
      selectEl.value = prevSelected;
    } else if (requestedWp && points.some((p) => p.id === requestedWp)) {
      selectEl.value = requestedWp;
    } else if (defaultPrimaryId) {
      selectEl.value = defaultPrimaryId;
    }

    renderPending(pending);
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
  }
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  feedbackEl.classList.add('hidden');

  const waterPointId = selectEl.value.trim();
  const note = noteEl.value.trim();

  if (!waterPointId) {
    showFeedback('error', ['Please select a water point.']);
    return;
  }
  if (note.length > 200) {
    showFeedback('error', ['Short note must be 200 characters or fewer.']);
    return;
  }

  submitBtn.disabled = true;
  submitBtn.textContent = 'Sending...';

  try {
    const res = await apiRequest('/api/reports', {
      method: 'POST',
      body: JSON.stringify({ water_point_id: waterPointId, note }),
    });
    setOfflineBanner(false);
    showFeedback('success', [
      `Report #${res.id} submitted.`,
      formatTimestampLabel(res.submitted_at, 'Submitted'),
      'Status: Awaiting staff verification',
    ]);
    noteEl.value = '';
    counterEl.textContent = '0 / 200';
    if (defaultPrimaryId) selectEl.value = defaultPrimaryId;
    await loadData();
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
    showFeedback('error', [err.message || 'Could not submit report.']);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = 'Submit report';
  }
});

loadData();
setupAutoRefresh(loadData, 30000);
connectLiveUpdates(loadData);
