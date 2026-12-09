import { createEl, formatTimestampLabel } from './ui.js';

const STATUS_COLORS = {
  available: '#1E8E5A',
  empty: '#C0392B',
  reported_pending: '#B7791F',
  not_verified: '#52667A',
};

function parseFloorIndex(floorStr) {
  const s = String(floorStr || '').toLowerCase();
  if (s.includes('ground') || s === '0') return 0;
  const match = s.match(/(-?\d+)/);
  return match ? Number(match[1]) : 0;
}

export function createCampus3DView(container) {
  container.replaceChildren();

  const header = createEl('div', 'timeline-header');
  const titleBox = createEl('div', '');
  titleBox.appendChild(createEl('h2', '', '3D Campus Schematic View'));
  titleBox.appendChild(
    createEl(
      'p',
      'small muted',
      '3D Schematic View (Approximate / Not to Scale — verify physical locations and stopwatch times on site)'
    )
  );
  header.appendChild(titleBox);

  const controls = createEl('div', 'btn-row');
  controls.style.marginTop = '0';

  const floorSelect = createEl('select');
  floorSelect.setAttribute('aria-label', 'Highlight floor');
  floorSelect.style.width = 'auto';
  const allOpt = createEl('option', '', 'All floors');
  allOpt.value = 'all';
  floorSelect.appendChild(allOpt);

  const zoomInBtn = createEl('button', 'btn btn-secondary', '+');
  zoomInBtn.type = 'button';
  zoomInBtn.setAttribute('aria-label', 'Zoom in 3D view');

  const zoomOutBtn = createEl('button', 'btn btn-secondary', '−');
  zoomOutBtn.type = 'button';
  zoomOutBtn.setAttribute('aria-label', 'Zoom out 3D view');

  const resetBtn = createEl('button', 'btn btn-secondary', 'Reset view');
  resetBtn.type = 'button';

  controls.appendChild(floorSelect);
  controls.appendChild(zoomInBtn);
  controls.appendChild(zoomOutBtn);
  controls.appendChild(resetBtn);
  header.appendChild(controls);
  container.appendChild(header);

  const canvas = document.createElement('canvas');
  canvas.width = 760;
  canvas.height = 380;
  canvas.className = 'canvas-3d';
  canvas.setAttribute('aria-label', 'Interactive 3D schematic of campus water points by building and floor');
  container.appendChild(canvas);

  const infoBox = createEl('div', 'small muted', 'Drag to rotate, scroll or use +/− to zoom, tap a marker for details.');
  infoBox.style.marginTop = '8px';
  container.appendChild(infoBox);

  const ctx = canvas.getContext('2d');
  let yaw = -0.55;
  let pitch = 0.45;
  let zoom = 1.0;
  let selectedFloor = 'all';
  let currentPoints = [];
  let projectedMarkers = [];
  let dragging = false;
  let lastX = 0;
  let lastY = 0;

  function projectPoint(x, y, z) {
    const cosY = Math.cos(yaw);
    const sinY = Math.sin(yaw);
    const cosP = Math.cos(pitch);
    const sinP = Math.sin(pitch);

    const x1 = x * cosY - z * sinY;
    const z1 = x * sinY + z * cosY;
    const y2 = y * cosP - z1 * sinP;
    const z2 = y * sinP + z1 * cosP;

    const perspective = 620 / (620 + z2);
    const scale = zoom * perspective;
    return {
      sx: canvas.width / 2 + x1 * scale,
      sy: canvas.height / 2 + 20 - y2 * scale,
      depth: z2,
      scale,
    };
  }

  function drawLine3D(a, b, color, width = 1.5, dashed = false) {
    const pa = projectPoint(a[0], a[1], a[2]);
    const pb = projectPoint(b[0], b[1], b[2]);
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    if (dashed) ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(pa.sx, pa.sy);
    ctx.lineTo(pb.sx, pb.sy);
    ctx.stroke();
    ctx.restore();
  }

  function render() {
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = '#F7FBFC';
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    const buildings = [...new Set(currentPoints.map((p) => p.building || 'Campus'))];
    if (buildings.length === 0) {
      ctx.fillStyle = '#5A7580';
      ctx.font = '600 15px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText('No water points available to display.', canvas.width / 2, canvas.height / 2);
      return;
    }

    const floors = [...new Set(currentPoints.map((p) => parseFloorIndex(p.floor)))].sort((a, b) => a - b);
    const spacingX = 210;
    const startX = -((buildings.length - 1) * spacingX) / 2;
    const slabW = 75;
    const slabD = 55;
    const floorGap = 48;

    // Draw building floor slabs
    buildings.forEach((bName, bIdx) => {
      const cx = startX + bIdx * spacingX;
      floors.forEach((flIdx) => {
        const y = flIdx * floorGap - 30;
        const isHighlighted = selectedFloor === 'all' || Number(selectedFloor) === flIdx;
        const stroke = isHighlighted ? '#1F7A8C' : '#CBD5E1';
        const lineW = isHighlighted ? 2 : 1;

        const corners = [
          [cx - slabW, y, -slabD],
          [cx + slabW, y, -slabD],
          [cx + slabW, y, slabD],
          [cx - slabW, y, slabD],
        ];
        const pCorners = corners.map((c) => projectPoint(c[0], c[1], c[2]));

        ctx.save();
        ctx.fillStyle = isHighlighted ? 'rgba(31, 122, 140, 0.08)' : 'rgba(203, 213, 225, 0.08)';
        ctx.strokeStyle = stroke;
        ctx.lineWidth = lineW;
        ctx.beginPath();
        ctx.moveTo(pCorners[0].sx, pCorners[0].sy);
        for (let i = 1; i < 4; i += 1) ctx.lineTo(pCorners[i].sx, pCorners[i].sy);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        ctx.restore();
      });

      const baseP = projectPoint(cx, -56, slabD + 22);
      ctx.fillStyle = '#123B4A';
      ctx.font = '700 12px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(bName.slice(0, 24), baseP.sx, baseP.sy);
    });

    // Project and sort markers back-to-front
    const items = [];
    const perSlotCount = new Map();
    for (const pt of currentPoints) {
      const bIdx = buildings.indexOf(pt.building || 'Campus');
      const flIdx = parseFloorIndex(pt.floor);
      const slotKey = `${bIdx}:${flIdx}`;
      const idxInSlot = perSlotCount.get(slotKey) || 0;
      perSlotCount.set(slotKey, idxInSlot + 1);

      const cx = startX + bIdx * spacingX + (idxInSlot % 3 - 1) * 38;
      const y = flIdx * floorGap - 30;
      const z = (Math.floor(idxInSlot / 3) - 0.5) * 26;
      const proj = projectPoint(cx, y + 10, z);
      items.push({ pt, proj, flIdx, cx, y, z });
    }

    items.sort((a, b) => b.proj.depth - a.proj.depth);
    projectedMarkers = items;

    for (const item of items) {
      const { pt, proj, flIdx, cx, y, z } = item;
      const isHighlighted = selectedFloor === 'all' || Number(selectedFloor) === flIdx;
      const color = STATUS_COLORS[pt.display_status] || STATUS_COLORS.not_verified;

      drawLine3D([cx, y, z], [cx, y + 10, z], color, 1.5, true);

      ctx.save();
      ctx.globalAlpha = isHighlighted ? 1 : 0.35;
      ctx.beginPath();
      ctx.arc(proj.sx, proj.sy, pt.is_primary ? 11 : 8.5, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.lineWidth = pt.is_primary ? 3 : 2;
      ctx.strokeStyle = pt.is_primary ? '#F5A623' : '#FFFFFF';
      ctx.stroke();

      ctx.fillStyle = '#17323B';
      ctx.font = '600 11px system-ui, sans-serif';
      ctx.textAlign = 'center';
      const label = pt.name.length > 20 ? `${pt.name.slice(0, 18)}…` : pt.name;
      ctx.fillText(label, proj.sx, proj.sy - 14);
      ctx.restore();
    }
  }

  canvas.addEventListener('pointerdown', (e) => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });

  canvas.addEventListener('pointermove', (e) => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX;
    lastY = e.clientY;
    yaw += dx * 0.008;
    pitch = Math.max(-1.1, Math.min(1.1, pitch + dy * 0.008));
    render();
  });

  canvas.addEventListener('pointerup', (e) => {
    dragging = false;
    const rect = canvas.getBoundingClientRect();
    const x = ((e.clientX - rect.left) / rect.width) * canvas.width;
    const y = ((e.clientY - rect.top) / rect.height) * canvas.height;
    const hit = projectedMarkers.find(
      (m) => Math.hypot(m.proj.sx - x, m.proj.sy - y) <= 16
    );
    if (hit) {
      const pt = hit.pt;
      infoBox.textContent = `${pt.name} (${pt.building}, ${pt.floor}) — ${pt.display_label} · ${formatTimestampLabel(pt.status_updated_at)}`;
    }
  });

  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    zoom = Math.max(0.55, Math.min(2.2, zoom + (e.deltaY < 0 ? 0.1 : -0.1)));
    render();
  }, { passive: false });

  zoomInBtn.addEventListener('click', () => {
    zoom = Math.min(2.2, zoom + 0.15);
    render();
  });
  zoomOutBtn.addEventListener('click', () => {
    zoom = Math.max(0.55, zoom - 0.15);
    render();
  });
  resetBtn.addEventListener('click', () => {
    yaw = -0.55;
    pitch = 0.45;
    zoom = 1.0;
    selectedFloor = 'all';
    floorSelect.value = 'all';
    render();
  });
  floorSelect.addEventListener('change', () => {
    selectedFloor = floorSelect.value;
    render();
  });

  return {
    update(points) {
      currentPoints = points || [];
      const prev = floorSelect.value;
      const floors = [...new Set(currentPoints.map((p) => parseFloorIndex(p.floor)))].sort((a, b) => a - b);
      floorSelect.replaceChildren();
      const optAll = createEl('option', '', 'All floors');
      optAll.value = 'all';
      floorSelect.appendChild(optAll);
      for (const f of floors) {
        const opt = createEl('option', '', f === 0 ? 'Ground floor (0)' : `Floor ${f}`);
        opt.value = String(f);
        floorSelect.appendChild(opt);
      }
      if ([...floorSelect.options].some((o) => o.value === prev)) {
        floorSelect.value = prev;
      } else {
        selectedFloor = 'all';
      }
      render();
    },
  };
}
