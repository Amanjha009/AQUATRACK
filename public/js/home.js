import { apiRequest } from './api.js';
import { connectLiveUpdates } from './live.js';
import {
  createEl,
  renderErrorState,
  renderPrimaryStatusCard,
  setOfflineBanner,
  setupAutoRefresh,
  setupMobileNav,
} from './ui.js';

setupMobileNav();

const primaryContainer = document.getElementById('primary-status-container');
const form = document.getElementById('break-check-form');
const remInput = document.getElementById('remaining-minutes');
const prefillNote = document.getElementById('break-prefill-note');
const overrideSelect = document.getElementById('bucket-override');
let userEditedBreakInput = false;

remInput.addEventListener('input', () => {
  userEditedBreakInput = true;
});

document.querySelectorAll('[data-preset-min]').forEach((btn) => {
  btn.addEventListener('click', () => {
    remInput.value = btn.getAttribute('data-preset-min');
    userEditedBreakInput = true;
    prefillNote.textContent = `Selected timetable preset: ${btn.textContent}. You can edit this value.`;
    prefillNote.classList.remove('hidden');
  });
});
const resultBox = document.getElementById('break-check-result');
const timelineWrap = document.getElementById('route-timeline-wrap');
const traceWrap = document.getElementById('trace-wrap');
const toggleTraceBtn = document.getElementById('toggle-trace-btn');
const traceDetails = document.getElementById('trace-details');

const REASON_TEXT = {
  ok: 'Accepted',
  not_available: 'Rejected: not currently marked available',
  not_accessible: 'Rejected: student access not confirmed',
  time_not_measured: 'Skipped: trip time not measured yet',
};

toggleTraceBtn.addEventListener('click', () => {
  const hidden = traceDetails.classList.toggle('hidden');
  toggleTraceBtn.textContent = hidden ? 'Show how this was decided' : 'Hide how this was decided';
});

let activeAnimId = null;

function stopTimelineAnimation() {
  if (activeAnimId !== null) {
    cancelAnimationFrame(activeAnimId);
    activeAnimId = null;
  }
}

function renderPlainNoAltIllustration() {
  timelineWrap.replaceChildren();
  const card = createEl('div', 'timeline-card');
  card.appendChild(createEl('h3', '', 'No Verified Route Available'));
  card.appendChild(
    createEl('p', 'small muted', 'Add a physically verified alternative with measured times on the Staff page.')
  );
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('viewBox', '0 0 320 56');
  svg.setAttribute('class', 'timeline-svg');
  svg.style.maxWidth = '320px';
  svg.style.height = '56px';
  svg.setAttribute('aria-hidden', 'true');
  const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  line.setAttribute('x1', '24');
  line.setAttribute('y1', '28');
  line.setAttribute('x2', '296');
  line.setAttribute('y2', '28');
  line.setAttribute('stroke', '#D9E8EB');
  line.setAttribute('stroke-width', '3');
  line.setAttribute('stroke-dasharray', '6 6');
  const c1 = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
  c1.setAttribute('cx', '24');
  c1.setAttribute('cy', '28');
  c1.setAttribute('r', '8');
  c1.setAttribute('fill', '#52667A');
  svg.appendChild(line);
  svg.appendChild(c1);
  card.appendChild(svg);
  timelineWrap.appendChild(card);
  timelineWrap.classList.remove('hidden');
}

function renderRouteTimeline(data) {
  stopTimelineAnimation();
  timelineWrap.replaceChildren();

  if (data.code === 'NO_VERIFIED_ALTERNATIVE') {
    renderPlainNoAltIllustration();
    return;
  }
  if ((data.code !== 'FITS' && data.code !== 'EXCEEDS') || !data.best) {
    timelineWrap.classList.add('hidden');
    return;
  }

  const best = data.best;
  const w1 = Number(best.walk_to_min ?? 0);
  const c = Number(best.collect_min ?? 0);
  const w2 = Number(best.walk_back_min ?? 0);
  const trip = Number(best.trip_minutes ?? w1 + c + w2);
  const r = Number(data.remaining ?? 0);
  const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  const card = createEl('div', 'timeline-card');
  const head = createEl('div', 'timeline-header');
  const titleWrap = createEl('div', '');
  titleWrap.appendChild(createEl('h3', '', 'Estimated Route Timeline'));
  titleWrap.appendChild(
    createEl('p', 'small muted', 'Schematic, not to scale. Times are measured by staff.')
  );
  const replayBtn = createEl('button', 'btn btn-secondary', 'Replay');
  replayBtn.type = 'button';
  head.appendChild(titleWrap);
  head.appendChild(replayBtn);
  card.appendChild(head);

  const svgNS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', '0 0 480 120');
  svg.setAttribute('class', 'timeline-svg');
  svg.setAttribute('role', 'img');
  svg.setAttribute(
    'aria-label',
    `Schematic route from Classroom 301 to ${best.name} and back to Classroom 301`
  );

  const goPath = document.createElementNS(svgNS, 'path');
  goPath.setAttribute('d', 'M 60 50 L 240 50');
  goPath.setAttribute('stroke', '#1F7A8C');
  goPath.setAttribute('stroke-width', '4');
  goPath.setAttribute('fill', 'none');
  goPath.setAttribute('stroke-linecap', 'round');

  const backPath = document.createElementNS(svgNS, 'path');
  backPath.setAttribute('d', 'M 240 50 L 420 50');
  backPath.setAttribute('stroke', '#123B4A');
  backPath.setAttribute('stroke-width', '4');
  backPath.setAttribute('fill', 'none');
  backPath.setAttribute('stroke-linecap', 'round');

  const collectRing = document.createElementNS(svgNS, 'circle');
  collectRing.setAttribute('cx', '240');
  collectRing.setAttribute('cy', '50');
  collectRing.setAttribute('r', '16');
  collectRing.setAttribute('fill', 'none');
  collectRing.setAttribute('stroke', '#F5A623');
  collectRing.setAttribute('stroke-width', '4');

  const stops = [
    { x: 60, label: 'Classroom 301', color: '#123B4A', sub: 'Start' },
    { x: 240, label: best.name, color: '#1F7A8C', sub: `Collect ${c} min` },
    { x: 420, label: 'Classroom 301', color: '#123B4A', sub: 'Return' },
  ];

  svg.appendChild(goPath);
  svg.appendChild(backPath);
  svg.appendChild(collectRing);

  const midPin = document.createElementNS(svgNS, 'g');
  for (let i = 0; i < stops.length; i += 1) {
    const s = stops[i];
    const dot = document.createElementNS(svgNS, 'circle');
    dot.setAttribute('cx', String(s.x));
    dot.setAttribute('cy', '50');
    dot.setAttribute('r', '9');
    dot.setAttribute('fill', s.color);

    const txt = document.createElementNS(svgNS, 'text');
    txt.setAttribute('x', String(s.x));
    txt.setAttribute('y', '84');
    txt.setAttribute('text-anchor', 'middle');
    txt.setAttribute('font-size', '12');
    txt.setAttribute('font-weight', '700');
    txt.setAttribute('fill', '#17323B');
    txt.textContent = s.label.length > 22 ? `${s.label.slice(0, 20)}...` : s.label;

    const sub = document.createElementNS(svgNS, 'text');
    sub.setAttribute('x', String(s.x));
    sub.setAttribute('y', '100');
    sub.setAttribute('text-anchor', 'middle');
    sub.setAttribute('font-size', '11');
    sub.setAttribute('fill', '#5A7580');
    sub.textContent = s.sub;

    if (i === 1) {
      midPin.appendChild(dot);
      midPin.appendChild(txt);
      midPin.appendChild(sub);
      svg.appendChild(midPin);
    } else {
      svg.appendChild(dot);
      svg.appendChild(txt);
      svg.appendChild(sub);
    }
  }

  const drop = document.createElementNS(svgNS, 'circle');
  drop.setAttribute('cx', '60');
  drop.setAttribute('cy', '50');
  drop.setAttribute('r', '7');
  drop.setAttribute('fill', '#F5A623');
  drop.setAttribute('stroke', '#123B4A');
  drop.setAttribute('stroke-width', '2');
  svg.appendChild(drop);

  card.appendChild(svg);

  // Break clock bar
  const clockWrap = createEl('div', 'clock-track-wrap');
  const denom = r > 0 ? Math.max(r, trip) : Math.max(trip, 1);
  const track = createEl('div', 'clock-track');
  const segW1 = createEl('div', 'clock-seg clock-seg-w1', `${w1}m`);
  const segC = createEl('div', 'clock-seg clock-seg-c', `${c}m`);
  const segW2 = createEl(
    'div',
    `clock-seg ${data.code === 'EXCEEDS' ? 'clock-seg-exceed' : 'clock-seg-w2'}`,
    `${w2}m`
  );

  const w1Pct = (w1 / denom) * 100;
  const cPct = (c / denom) * 100;
  const w2Pct = (w2 / denom) * 100;

  track.appendChild(segW1);
  track.appendChild(segC);
  track.appendChild(segW2);
  clockWrap.appendChild(track);

  const summary = createEl('p', 'clock-summary');
  if (data.code === 'FITS') {
    const spare = Math.round((r - trip) * 10) / 10;
    summary.classList.add('clock-summary-fits');
    summary.textContent = `${spare} min to spare`;
  } else {
    const over = Math.round((trip - r) * 10) / 10;
    summary.classList.add('clock-summary-exceeds');
    summary.textContent = `${over} min over`;
  }
  clockWrap.appendChild(summary);
  clockWrap.appendChild(
    createEl(
      'p',
      'small muted',
      `Walk there ${w1} min, collect ${c} min, walk back ${w2} min, total ${trip} of ${r} minutes`
    )
  );
  card.appendChild(clockWrap);

  timelineWrap.appendChild(card);
  timelineWrap.classList.remove('hidden');

  const goLen = goPath.getTotalLength();
  const backLen = backPath.getTotalLength();
  const ringLen = 2 * Math.PI * 16;

  function applyFinalState() {
    goPath.style.strokeDasharray = `${goLen}`;
    goPath.style.strokeDashoffset = '0';
    backPath.style.strokeDasharray = `${backLen}`;
    backPath.style.strokeDashoffset = '0';
    collectRing.style.strokeDasharray = `${ringLen}`;
    collectRing.style.strokeDashoffset = '0';
    midPin.style.opacity = '1';
    midPin.style.transform = 'translateY(0)';
    drop.setAttribute('cx', '420');
    segW1.style.width = `${w1Pct}%`;
    segC.style.width = `${cPct}%`;
    segW2.style.width = `${w2Pct}%`;
  }

  function runAnimation() {
    stopTimelineAnimation();
    if (reducedMotion) {
      applyFinalState();
      return;
    }

    goPath.style.strokeDasharray = `${goLen}`;
    goPath.style.strokeDashoffset = `${goLen}`;
    backPath.style.strokeDasharray = `${backLen}`;
    backPath.style.strokeDashoffset = `${backLen}`;
    collectRing.style.strokeDasharray = `${ringLen}`;
    collectRing.style.strokeDashoffset = `${ringLen}`;
    midPin.style.opacity = '0';
    drop.setAttribute('cx', '60');
    segW1.style.width = '0%';
    segC.style.width = '0%';
    segW2.style.width = '0%';

    const start = performance.now();
    const totalMs = 2500;

    function frame(now) {
      const elapsed = now - start;
      const p = Math.min(1, elapsed / totalMs);

      if (p <= 0.4) {
        const t = p / 0.4;
        goPath.style.strokeDashoffset = String(goLen * (1 - t));
        midPin.style.opacity = String(Math.min(1, t * 1.5));
        const pt = goPath.getPointAtLength(goLen * t);
        drop.setAttribute('cx', String(pt.x));
        segW1.style.width = `${w1Pct * t}%`;
      } else if (p <= 0.6) {
        goPath.style.strokeDashoffset = '0';
        midPin.style.opacity = '1';
        segW1.style.width = `${w1Pct}%`;
        const t = (p - 0.4) / 0.2;
        collectRing.style.strokeDashoffset = String(ringLen * (1 - t));
        drop.setAttribute('cx', '240');
        segC.style.width = `${cPct * t}%`;
      } else {
        collectRing.style.strokeDashoffset = '0';
        segC.style.width = `${cPct}%`;
        const t = (p - 0.6) / 0.4;
        backPath.style.strokeDashoffset = String(backLen * (1 - t));
        const pt = backPath.getPointAtLength(backLen * t);
        drop.setAttribute('cx', String(pt.x));
        segW2.style.width = `${w2Pct * t}%`;
      }

      if (p < 1) {
        activeAnimId = requestAnimationFrame(frame);
      } else {
        applyFinalState();
        activeAnimId = null;
      }
    }

    activeAnimId = requestAnimationFrame(frame);
  }

  replayBtn.addEventListener('click', runAnimation);
  runAnimation();
}

function renderBreakResult(data) {
  resultBox.replaceChildren();
  const code = data.code;
  const best = data.best;
  const r = data.remaining;

  let bannerClass = 'banner-warn';
  let text = '';

  if (code === 'PRESENT') {
    bannerClass = 'banner-success';
    text = 'Bucket recorded as having water. Go there.';
  } else if (code === 'UNKNOWN') {
    bannerClass = 'banner-warn';
    text = 'Bucket status unknown. Check it in person or report it.';
  } else if (code === 'NO_VERIFIED_ALTERNATIVE') {
    bannerClass = 'banner-warn';
    text = 'No verified alternative with a measured trip time has been added yet.';
  } else if (code === 'FITS') {
    bannerClass = 'banner-success';
    text = `${best.name}, ${best.building}, ${best.floor}, near ${best.landmark}. Estimated round trip ${best.trip_minutes} min. Fits within your ${r} min.`;
  } else if (code === 'EXCEEDS') {
    bannerClass = 'banner-error';
    text = `Shortest verified option: ${best.name}, estimated ${best.trip_minutes} min. This is longer than your ${r} min.`;
  }

  resultBox.className = `banner ${bannerClass}`;
  resultBox.appendChild(createEl('p', '', text));
  resultBox.appendChild(createEl('p', 'small', data.note || 'Estimate only. Actual walking time may change.'));
  resultBox.classList.remove('hidden');

  renderRouteTimeline(data);

  traceDetails.replaceChildren();
  traceDetails.appendChild(
    createEl('p', 'small muted', 'Rule: trip = walk there + collect + walk back')
  );

  if (!data.trace || data.trace.length === 0) {
    traceDetails.appendChild(createEl('p', 'small muted', 'No verified alternative candidates to scan.'));
  } else {
    const list = createEl('ul', 'small');
    for (const item of data.trace) {
      const li = createEl('li', '');
      const timeStr = item.trip_minutes !== null && item.trip_minutes !== undefined ? `${item.trip_minutes} min` : 'not measured';
      const reasonStr = REASON_TEXT[item.reason] || item.reason;
      li.textContent = `${item.name} (${timeStr}) — ${reasonStr}`;
      list.appendChild(li);
    }
    traceDetails.appendChild(list);
  }
  traceWrap.classList.remove('hidden');
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const raw = remInput.value.trim();
  const num = Number(raw);
  if (raw === '' || Number.isNaN(num) || num < 0 || num > 240) {
    resultBox.className = 'banner banner-error';
    resultBox.textContent = 'Enter remaining break minutes between 0 and 240.';
    resultBox.classList.remove('hidden');
    timelineWrap.classList.add('hidden');
    traceWrap.classList.add('hidden');
    return;
  }

  const payload = { remaining_minutes: num };
  if (overrideSelect.value) {
    payload.bucket_status = overrideSelect.value;
  }

  try {
    const res = await apiRequest('/api/break-check', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    setOfflineBanner(false);
    renderBreakResult(res);
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
    resultBox.className = 'banner banner-error';
    resultBox.textContent = err.message || 'Could not run Break Time Check.';
    resultBox.classList.remove('hidden');
  }
});

async function loadHome() {
  try {
    const [primary, breaksInfo] = await Promise.all([
      apiRequest('/api/water-points/primary'),
      apiRequest('/api/breaks'),
    ]);
    setOfflineBanner(false);
    renderPrimaryStatusCard(primaryContainer, primary, { showActions: true });
    overrideSelect.options[0].textContent = `Use the recorded status (${primary.display_label})`;

    if (breaksInfo && breaksInfo.in_break && !userEditedBreakInput) {
      remInput.value = breaksInfo.minutes_left;
      prefillNote.textContent = `Prefilled from the timetable break ending at ${breaksInfo.ends_at}. Change it if your break differs.`;
      prefillNote.classList.remove('hidden');
    } else if (!userEditedBreakInput) {
      prefillNote.classList.add('hidden');
    }
  } catch (err) {
    if (err.isNetwork) {
      setOfflineBanner(true);
      primaryContainer.replaceChildren();
    } else {
      setOfflineBanner(false);
      renderErrorState(primaryContainer, err.message, loadHome);
    }
  }
}

loadHome();
setupAutoRefresh(loadHome, 30000);
connectLiveUpdates(async () => {
  await loadHome();
  if (remInput.value.trim() !== '' && !resultBox.classList.contains('hidden')) {
    form.dispatchEvent(new Event('submit', { cancelable: true }));
  }
});
