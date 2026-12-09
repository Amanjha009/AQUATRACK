import { apiRequest, getStaffToken, setStaffToken } from './api.js';
import { createMapPicker } from './map_picker.js';
import {
  createEl,
  createStatusBadge,
  formatTimestampLabel,
  setOfflineBanner,
  setupMobileNav,
} from './ui.js';

setupMobileNav();

const loginSection = document.getElementById('login-section');
const dashboard = document.getElementById('staff-dashboard');
const loginForm = document.getElementById('login-form');
const pinInput = document.getElementById('staff-pin');
const logoutBtn = document.getElementById('logout-btn');
const feedbackEl = document.getElementById('staff-feedback');

const pendingList = document.getElementById('staff-pending-list');
const pointsList = document.getElementById('staff-points-list');
const historyList = document.getElementById('staff-history-list');

const addForm = document.getElementById('add-point-form');
const addVerifiedCheckbox = document.getElementById('add-verified');
const addVerifyError = document.getElementById('add-verify-error');
const addMapPickerEl = document.getElementById('add-map-picker');
const downloadCsvBtn = document.getElementById('download-csv-btn');
let addMapPicker = null;

function showFeedback(type, msg) {
  feedbackEl.className = `banner ${type === 'success' ? 'banner-success' : 'banner-error'}`;
  feedbackEl.textContent = msg;
  feedbackEl.classList.remove('hidden');
}

function showLoginView() {
  loginSection.classList.remove('hidden');
  dashboard.classList.add('hidden');
}

function showDashboardView() {
  loginSection.classList.add('hidden');
  dashboard.classList.remove('hidden');
}

addVerifiedCheckbox.addEventListener('change', () => {
  if (addVerifiedCheckbox.checked && addVerifyError) {
    addVerifyError.classList.add('hidden');
  }
});

function parseOptionalNumber(raw) {
  const s = String(raw || '').trim();
  if (!s) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : NaN;
}

function renderPendingReports(reports) {
  pendingList.replaceChildren();
  if (!reports || reports.length === 0) {
    pendingList.appendChild(createEl('p', 'muted', 'No pending reports.'));
    return;
  }

  const wrap = createEl('div', 'table-wrap');
  const table = createEl('table');
  const thead = createEl('thead');
  const hr = createEl('tr');
  ['Report #', 'Water point', 'Submitted', 'Note', 'Actions'].forEach((h) =>
    hr.appendChild(createEl('th', '', h))
  );
  thead.appendChild(hr);

  const tbody = createEl('tbody');
  for (const r of reports) {
    const tr = createEl('tr');
    tr.appendChild(createEl('td', '', `#${r.id}`));
    tr.appendChild(createEl('td', '', r.water_point_name));
    const subMs = Date.parse(r.submitted_at);
    const waitMin = Number.isFinite(subMs) ? Math.max(0, Math.floor((Date.now() - subMs) / 60000)) : 0;
    tr.appendChild(
      createEl('td', 'muted', `${formatTimestampLabel(r.submitted_at, 'Submitted')} (waiting ${waitMin} min)`)
    );
    tr.appendChild(createEl('td', '', r.note || '-'));

    const actionsTd = createEl('td');
    const row = createEl('div', 'btn-row');
    row.style.marginTop = '0';

    const confirmBtn = createEl('button', 'btn btn-danger', 'Confirm empty');
    confirmBtn.type = 'button';
    confirmBtn.addEventListener('click', () =>
      handleAction(`/api/staff/reports/${r.id}/confirm`, 'POST', null, 'Report confirmed as empty.')
    );

    const dismissBtn = createEl('button', 'btn btn-secondary', 'Dismiss');
    dismissBtn.type = 'button';
    dismissBtn.addEventListener('click', () =>
      handleAction(`/api/staff/reports/${r.id}/dismiss`, 'POST', null, 'Report dismissed.')
    );

    row.appendChild(confirmBtn);
    row.appendChild(dismissBtn);
    actionsTd.appendChild(row);
    tr.appendChild(actionsTd);
    tbody.appendChild(tr);
  }
  table.appendChild(thead);
  table.appendChild(tbody);
  wrap.appendChild(table);
  pendingList.appendChild(wrap);
}

function renderWaterPoints(points) {
  pointsList.replaceChildren();
  const stack = createEl('div', 'points-grid');

  for (const pt of points) {
    const card = createEl('article', 'card');
    const title = createEl('h3', '', pt.name);
    if (pt.is_demo) {
      title.appendChild(document.createTextNode(' '));
      title.appendChild(createEl('span', 'tag-demo', 'DEMO'));
    }
    card.appendChild(title);
    card.appendChild(createEl('p', 'small muted', `${pt.building} · ${pt.floor} · ${pt.landmark}`));
    card.appendChild(createStatusBadge(pt));
    card.appendChild(createEl('p', 'small muted', formatTimestampLabel(pt.status_updated_at)));
    card.appendChild(
      createEl(
        'p',
        'small',
        pt.trip_minutes !== null
          ? `Accessible: ${pt.accessible ? 'Yes' : 'No'} · Trip: ${pt.trip_minutes} min`
          : `Accessible: ${pt.accessible ? 'Yes' : 'No'} · Trip time not measured yet`
      )
    );
    card.appendChild(
      createEl(
        'p',
        'small muted',
        pt.lat !== null && pt.lng !== null
          ? `Outdoor location: ${pt.lat.toFixed(5)}, ${pt.lng.toFixed(5)}`
          : 'Location not set'
      )
    );

    const controls = createEl('div', 'btn-row');
    const refillBtn = createEl('button', 'btn btn-primary', 'Mark refilled (Available)');
    refillBtn.type = 'button';
    refillBtn.addEventListener('click', () =>
      handleAction(`/api/staff/water-points/${pt.id}/refilled`, 'POST', null, `${pt.name} marked Available.`)
    );
    controls.appendChild(refillBtn);

    const statusSelect = createEl('select');
    [
      ['available', 'Available'],
      ['empty', 'Empty'],
      ['not_verified', 'Not Verified'],
    ].forEach(([val, label]) => {
      const opt = createEl('option', '', label);
      opt.value = val;
      if (pt.status === val) opt.selected = true;
      statusSelect.appendChild(opt);
    });
    statusSelect.style.width = 'auto';

    const saveStatusBtn = createEl('button', 'btn btn-secondary', 'Save');
    saveStatusBtn.type = 'button';
    saveStatusBtn.addEventListener('click', () =>
      handleAction(
        `/api/staff/water-points/${pt.id}/status`,
        'PATCH',
        { status: statusSelect.value },
        `Saved check for ${pt.name}.`
      )
    );
    controls.appendChild(statusSelect);
    controls.appendChild(saveStatusBtn);

    const editBtn = createEl('button', 'btn btn-secondary', 'Edit');
    editBtn.type = 'button';
    const editBox = createEl('form', 'hidden');
    editBox.style.marginTop = '12px';

    const nameIn = createEl('input');
    nameIn.type = 'text';
    nameIn.value = pt.name;
    nameIn.required = true;
    const bldIn = createEl('input');
    bldIn.type = 'text';
    bldIn.value = pt.building;
    bldIn.required = true;
    const flrIn = createEl('input');
    flrIn.type = 'text';
    flrIn.value = pt.floor;
    flrIn.required = true;
    const lndIn = createEl('input');
    lndIn.type = 'text';
    lndIn.value = pt.landmark;
    lndIn.required = true;
    const descIn = createEl('input');
    descIn.type = 'text';
    descIn.value = pt.description || '';
    descIn.placeholder = 'Description (optional)';

    const accWrap = createEl('label', 'small');
    accWrap.style.display = 'flex';
    accWrap.style.gap = '8px';
    accWrap.style.alignItems = 'center';
    const accIn = createEl('input');
    accIn.type = 'checkbox';
    accIn.checked = Boolean(pt.accessible);
    accIn.style.width = '18px';
    accIn.style.height = '18px';
    accWrap.appendChild(accIn);
    accWrap.appendChild(createEl('span', '', 'Students can access it'));

    const w1In = createEl('input');
    w1In.type = 'number';
    w1In.step = 'any';
    w1In.placeholder = 'Walk there (min)';
    if (pt.walk_to_min !== null) w1In.value = pt.walk_to_min;

    const cIn = createEl('input');
    cIn.type = 'number';
    cIn.step = 'any';
    cIn.placeholder = 'Collect water (min)';
    if (pt.collect_min !== null) cIn.value = pt.collect_min;

    const w2In = createEl('input');
    w2In.type = 'number';
    w2In.step = 'any';
    w2In.placeholder = 'Walk back (min)';
    if (pt.walk_back_min !== null) w2In.value = pt.walk_back_min;

    const editMapWrap = createEl('div', '');
    const editMapPicker = createMapPicker({
      container: editMapWrap,
      initialLat: pt.lat,
      initialLng: pt.lng,
      initialAccuracy: pt.accuracy_m,
      initialSource: pt.position_source,
      initialSetAt: pt.position_set_at,
      otherPoints: points.filter((p) => p.id !== pt.id && p.lat !== null && p.lng !== null),
      onClearSaved: async () => {
        if (pt.lat !== null && pt.lng !== null) {
          await handleAction(`/api/staff/water-points/${pt.id}/location`, 'DELETE', null, `Cleared location for ${pt.name}.`);
        }
      },
    });

    const saveEditBtn = createEl('button', 'btn btn-primary', 'Save details');
    saveEditBtn.type = 'submit';

    [nameIn, bldIn, flrIn, lndIn, descIn, accWrap, w1In, cIn, w2In, editMapWrap, saveEditBtn].forEach((el) => {
      el.style.marginBottom = '8px';
      editBox.appendChild(el);
    });

    editBtn.addEventListener('click', () => {
      const hidden = editBox.classList.toggle('hidden');
      if (!hidden) {
        setTimeout(() => editMapPicker.invalidateSize(), 50);
      }
    });
    editBox.addEventListener('submit', (e) => {
      e.preventDefault();
      let loc = { lat: null, lng: null, accuracy_m: null, position_source: null };
      try {
        loc = editMapPicker.getValue();
      } catch (err) {
        showFeedback('error', err.message);
        return;
      }
      handleAction(
        `/api/staff/water-points/${pt.id}`,
        'PUT',
        {
          name: nameIn.value,
          building: bldIn.value,
          floor: flrIn.value,
          landmark: lndIn.value,
          description: descIn.value,
          accessible: accIn.checked,
          walk_to_min: parseOptionalNumber(w1In.value),
          collect_min: parseOptionalNumber(cIn.value),
          walk_back_min: parseOptionalNumber(w2In.value),
          ...loc,
        },
        `Updated details for ${nameIn.value}.`
      );
    });
    controls.appendChild(editBtn);

    if (!pt.is_primary) {
      const delBtn = createEl('button', 'btn btn-danger', 'Deactivate');
      delBtn.type = 'button';
      delBtn.addEventListener('click', () => {
        if (window.confirm(`Deactivate ${pt.name}?`)) {
          handleAction(`/api/staff/water-points/${pt.id}`, 'DELETE', null, `Deactivated ${pt.name}.`);
        }
      });
      controls.appendChild(delBtn);
    }

    card.appendChild(controls);
    card.appendChild(editBox);
    stack.appendChild(card);
  }
  pointsList.appendChild(stack);
}

function computeTimeEmptyMap(rows) {
  const byPoint = new Map();
  const chronological = [...rows].reverse();
  const openEmptyStart = new Map();

  for (const row of chronological) {
    const wp = row.water_point_id;
    if (row.new_status === 'empty' && !openEmptyStart.has(wp)) {
      openEmptyStart.set(wp, Date.parse(row.changed_at));
    } else if (row.new_status === 'available' && openEmptyStart.has(wp)) {
      const startMs = openEmptyStart.get(wp);
      const endMs = Date.parse(row.changed_at);
      openEmptyStart.delete(wp);
      if (Number.isFinite(startMs) && Number.isFinite(endMs) && endMs >= startMs) {
        const mins = Math.round((endMs - startMs) / 60000);
        byPoint.set(row.id, `${mins} min`);
      }
    }
  }
  return byPoint;
}

function renderHistory(rows) {
  historyList.replaceChildren();
  if (!rows || rows.length === 0) {
    historyList.appendChild(createEl('p', 'muted', 'No status history recorded yet.'));
    return;
  }

  const timeEmptyMap = computeTimeEmptyMap(rows);
  const wrap = createEl('div', 'table-wrap');
  const table = createEl('table');
  const thead = createEl('thead');
  const hr = createEl('tr');
  ['Time', 'Water point', 'Old', 'New', 'Source', 'Note', 'Time empty'].forEach((h) =>
    hr.appendChild(createEl('th', '', h))
  );
  thead.appendChild(hr);

  const tbody = createEl('tbody');
  for (const row of rows) {
    const tr = createEl('tr');
    tr.appendChild(createEl('td', 'muted', formatTimestampLabel(row.changed_at, 'Changed')));
    tr.appendChild(createEl('td', '', row.water_point_name));
    tr.appendChild(createEl('td', '', row.old_status || '-'));
    tr.appendChild(createEl('td', '', row.new_status));
    tr.appendChild(createEl('td', '', row.source));
    tr.appendChild(createEl('td', '', row.note || '-'));
    tr.appendChild(createEl('td', '', timeEmptyMap.get(row.id) || 'No data yet'));
    tbody.appendChild(tr);
  }
  table.appendChild(thead);
  table.appendChild(tbody);
  wrap.appendChild(table);
  historyList.appendChild(wrap);
}

async function loadStaffData() {
  try {
    const [pending, points, history] = await Promise.all([
      apiRequest('/api/staff/reports?verification=pending', { auth: true }),
      apiRequest('/api/water-points'),
      apiRequest('/api/staff/history', { auth: true }),
    ]);
    setOfflineBanner(false);
    showDashboardView();
    renderPendingReports(pending);
    renderWaterPoints(points);
    renderHistory(history);
    if (!addMapPicker && addMapPickerEl) {
      addMapPicker = createMapPicker({
        container: addMapPickerEl,
        otherPoints: points.filter((p) => p.lat !== null && p.lng !== null),
      });
    } else if (addMapPicker) {
      setTimeout(() => addMapPicker.invalidateSize(), 50);
    }
  } catch (err) {
    if (err.isNetwork) {
      setOfflineBanner(true);
    } else if (err.status === 401) {
      showLoginView();
      showFeedback('error', 'Session expired. Please sign in again.');
    } else {
      showFeedback('error', err.message || 'Failed to load staff data.');
    }
  }
}

async function handleAction(url, method, body, successMsg) {
  try {
    await apiRequest(url, {
      method,
      auth: true,
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    showFeedback('success', successMsg);
    await loadStaffData();
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
    if (err.status === 401) showLoginView();
    showFeedback('error', err.message || 'Action failed.');
  }
}

loginForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  feedbackEl.classList.add('hidden');
  try {
    const data = await apiRequest('/api/staff/login', {
      method: 'POST',
      body: JSON.stringify({ pin: pinInput.value }),
    });
    setStaffToken(data.token);
    pinInput.value = '';
    setOfflineBanner(false);
    await loadStaffData();
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
    showFeedback('error', err.message || 'Login failed.');
  }
});

logoutBtn.addEventListener('click', () => {
  setStaffToken('');
  showLoginView();
  showFeedback('success', 'Logged out.');
});

addForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!addVerifiedCheckbox.checked) {
    if (addVerifyError) {
      addVerifyError.textContent =
        "Please check 'I have physically visited and verified this location' before adding this water point.";
      addVerifyError.classList.remove('hidden');
    }
    addVerifiedCheckbox.focus();
    return;
  }
  if (addVerifyError) addVerifyError.classList.add('hidden');

  let loc = { lat: null, lng: null, accuracy_m: null, position_source: null };
  if (addMapPicker) {
    try {
      loc = addMapPicker.getValue();
    } catch (err) {
      showFeedback('error', err.message);
      return;
    }
  }
  const payload = {
    name: document.getElementById('add-name').value.trim(),
    building: document.getElementById('add-building').value.trim(),
    floor: document.getElementById('add-floor').value.trim(),
    landmark: document.getElementById('add-landmark').value.trim(),
    description: document.getElementById('add-desc').value.trim(),
    accessible: document.getElementById('add-accessible').checked,
    walk_to_min: parseOptionalNumber(document.getElementById('add-w1').value),
    collect_min: parseOptionalNumber(document.getElementById('add-c').value),
    walk_back_min: parseOptionalNumber(document.getElementById('add-w2').value),
    ...loc,
    location_verified: addVerifiedCheckbox.checked,
  };
  await handleAction('/api/staff/water-points', 'POST', payload, 'Added verified water point.');
  addForm.reset();
  if (addMapPicker) addMapPicker.reset();
});

downloadCsvBtn.addEventListener('click', async () => {
  try {
    const res = await fetch('/api/staff/history.csv', {
      headers: { Authorization: `Bearer ${getStaffToken()}` },
    });
    if (res.status === 401) {
      setStaffToken('');
      showLoginView();
      showFeedback('error', 'Session expired. Please sign in again.');
      return;
    }
    if (!res.ok) throw new Error('Could not download CSV.');
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'campus-water-history.csv';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } catch (err) {
    showFeedback('error', err.message || 'CSV download failed.');
  }
});

if (getStaffToken()) {
  loadStaffData();
} else {
  feedbackEl.classList.add('hidden');
  showLoginView();
}
