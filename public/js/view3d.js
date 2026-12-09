import { createEl, formatTimestampLabel } from './ui.js';

const STATUS_COLORS = {
  available: '#1E8E5A',
  empty: '#C0392B',
  reported_pending: '#B7791F',
  not_verified: '#52667A',
};

const FLOOR_NAMES = {
  0: 'Ground',
  1: '1st Floor',
  2: '2nd Floor',
  3: '3rd Floor',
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

  const legend = createEl('div', 'btn-row');
  legend.style.marginTop = '8px';
  [
    ['available', 'Verified Available'],
    ['empty', 'Empty'],
    ['reported_pending', 'Reported Empty'],
    ['not_verified', 'Not Verified'],
  ].forEach(([key, label]) => {
    legend.appendChild(createEl('span', `badge badge-${key}`, label));
  });
  container.appendChild(legend);

  const canvas = document.createElement('canvas');
  canvas.width = 760;
  canvas.height = 400;
  canvas.className = 'canvas-3d';
  canvas.setAttribute('aria-label', 'Interactive 3D schematic of campus water points by building and floor');
  container.appendChild(canvas);

  const infoBox = createEl('div', 'small muted', 'Drag to rotate, scroll or use +/− to zoom, tap a marker for details.');
  infoBox.style.marginTop = '8px';
  container.appendChild(infoBox);

  const ctx = canvas.getContext('2d');
  let yaw = -0.52;
  let pitch = 0.42;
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

    const perspective = 680 / (680 + z2);
    const scale = zoom * perspective;
    return {
      sx: canvas.width / 2 + x1 * scale,
      sy: canvas.height / 2 + 28 - y2 * scale,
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

    const pointFloors = currentPoints.map((p) => parseFloorIndex(p.floor));
    const minFloor = Math.min(0, ...pointFloors);
    const maxFloor = Math.max(3, ...pointFloors);
    const floors = [];
    for (let f = minFloor; f <= maxFloor; f += 1) floors.push(f);

    const spacingX = 250;
    const startX = -((buildings.length - 1) * spacingX) / 2;
    const slabW = 105;
    const slabD = 72;
    const floorGap = 54;
    const baseOffset = -((maxFloor - minFloor) * floorGap) / 2;

    buildings.forEach((bName, bIdx) => {
      const cx = startX + bIdx * spacingX;
      const yBottom = baseOffset + minFloor * floorGap;
      const yTop = baseOffset + maxFloor * floorGap;

      // Vertical corner pillars connecting all floor slabs
      const pillarCorners = [
        [cx - slabW, -slabD],
        [cx + slabW, -slabD],
        [cx + slabW, slabD],
        [cx - slabW, slabD],
      ];
      pillarCorners.forEach(([px, pz]) => {
        drawLine3D([px, yBottom, pz], [px, yTop, pz], '#B8CED4', 1.4);
      });

      floors.forEach((flIdx) => {
        const y = baseOffset + flIdx * floorGap;
        const hasPointsHere = currentPoints.some(
          (p) => (p.building || 'Campus') === bName && parseFloorIndex(p.floor) === flIdx
        );
        const isHighlighted =
          selectedFloor === 'all' ? hasPointsHere : Number(selectedFloor) === flIdx;
        const stroke = isHighlighted ? '#1F7A8C' : '#CBD5E1';
        const lineW = isHighlighted ? 2.2 : 1.1;

        const corners = [
          [cx - slabW, y, -slabD],
          [cx + slabW, y, -slabD],
          [cx + slabW, y, slabD],
          [cx - slabW, y, slabD],
        ];
        const pCorners = corners.map((c) => projectPoint(c[0], c[1], c[2]));

        ctx.save();
        ctx.fillStyle = isHighlighted ? 'rgba(31, 122, 140, 0.12)' : 'rgba(203, 213, 225, 0.06)';
        ctx.strokeStyle = stroke;
        ctx.lineWidth = lineW;
        ctx.beginPath();
        ctx.moveTo(pCorners[0].sx, pCorners[0].sy);
        for (let i = 1; i < 4; i += 1) ctx.lineTo(pCorners[i].sx, pCorners[i].sy);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();

        // Floor label on left corner
        const flPos = projectPoint(cx - slabW - 14, y, slabD);
        ctx.fillStyle = isHighlighted ? '#123B4A' : '#5A7580';
        ctx.font = isHighlighted ? '700 11px system-ui, sans-serif' : '600 11px system-ui, sans-serif';
        ctx.textAlign = 'right';
        ctx.fillText(FLOOR_NAMES[flIdx] || `Floor ${flIdx}`, flPos.sx, flPos.sy + 4);
        ctx.restore();
      });

      const baseP = projectPoint(cx, yBottom - 26, slabD + 24);
      ctx.fillStyle = '#123B4A';
      ctx.font = '700 13px system-ui, sans-serif';
      ctx.textAlign = 'center';
      ctx.fillText(bName, baseP.sx, baseP.sy);
    });

    const items = [];
    const perSlotCount = new Map();
    for (const pt of currentPoints) {
      const bIdx = buildings.indexOf(pt.building || 'Campus');
      const flIdx = parseFloorIndex(pt.floor);
      const slotKey = `${bIdx}:${flIdx}`;
      const idxInSlot = perSlotCount.get(slotKey) || 0;
      perSlotCount.set(slotKey, idxInSlot + 1);

      const cx = startX + bIdx * spacingX + (idxInSlot % 3 - 1) * 44;
      const y = baseOffset + flIdx * floorGap;
      const z = (Math.floor(idxInSlot / 3) - 0.3) * 28;
      const proj = projectPoint(cx, y + 14, z);
      items.push({ pt, proj, flIdx, cx, y, z });
    }

    items.sort((a, b) => b.proj.depth - a.proj.depth);
    projectedMarkers = items;

    for (const item of items) {
      const { pt, proj, flIdx, cx, y, z } = item;
      const isHighlighted = selectedFloor === 'all' || Number(selectedFloor) === flIdx;
      const color = STATUS_COLORS[pt.display_status] || STATUS_COLORS.not_verified;

      drawLine3D([cx, y, z], [cx, y + 14, z], color, 2, true);

      ctx.save();
      ctx.globalAlpha = isHighlighted ? 1 : 0.35;
      ctx.beginPath();
      ctx.arc(proj.sx, proj.sy, pt.is_primary ? 11 : 9, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.lineWidth = pt.is_primary ? 3 : 2;
      ctx.strokeStyle = pt.is_primary ? '#F5A623' : '#FFFFFF';
      ctx.stroke();

      // Full readable label with pill background (no truncation)
      ctx.font = '700 12px system-ui, sans-serif';
      const textWidth = ctx.measureText(pt.name).width;
      const boxW = textWidth + 14;
      const boxH = 22;
      const boxX = Math.max(8, Math.min(canvas.width - boxW - 8, proj.sx - boxW / 2));
      const boxY = Math.max(8, proj.sy - 36);

      ctx.fillStyle = 'rgba(255, 255, 255, 0.94)';
      ctx.strokeStyle = color;
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(boxX, boxY, boxW, boxH, 6);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#17323B';
      ctx.textAlign = 'center';
      ctx.fillText(pt.name, boxX + boxW / 2, boxY + 15);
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
    const hit = projectedMarkers.find((m) => Math.hypot(m.proj.sx - x, m.proj.sy - y) <= 18);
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
    yaw = -0.52;
    pitch = 0.42;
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
      const pointFloors = currentPoints.map((p) => parseFloorIndex(p.floor));
      const minFloor = Math.min(0, ...pointFloors);
      const maxFloor = Math.max(3, ...pointFloors);
      floorSelect.replaceChildren();
      const optAll = createEl('option', '', 'All floors');
      optAll.value = 'all';
      floorSelect.appendChild(optAll);
      for (let f = minFloor; f <= maxFloor; f += 1) {
        const opt = createEl('option', '', FLOOR_NAMES[f] || `Floor ${f}`);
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
