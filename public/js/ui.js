const STATUS_SVG = {
  available:
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><path d="m9 12 2 2 4-4"></path></svg>',
  empty:
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><path d="m15 9-6 6"></path><path d="m9 9 6 6"></path></svg>',
  reported_pending:
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><polyline points="12 6 12 12 16 14"></polyline></svg>',
  not_verified:
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="10"></circle><path d="M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3"></path><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
};

const CONTEXT_LINES = {
  available: 'Water is recorded at this point.',
  empty: 'Use the Break Time Check below.',
  reported_pending: 'Reported empty. Not yet verified by staff.',
  not_verified: 'Nobody has confirmed the current status yet.',
};

const kolkataFormatter = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata',
  dateStyle: 'medium',
  timeStyle: 'short',
});

export function formatKolkataDate(isoString) {
  if (!isoString) return '';
  const d = new Date(isoString);
  if (Number.isNaN(d.getTime())) return '';
  return kolkataFormatter.format(d);
}

export function formatRelativeTime(isoString) {
  const ts = Date.parse(isoString);
  if (!Number.isFinite(ts)) return '';
  const diffSec = Math.max(0, Math.floor((Date.now() - ts) / 1000));
  if (diffSec < 60) return 'just now';
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} min ago`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr} hr ago`;
  const diffDays = Math.floor(diffHr / 24);
  return `${diffDays} day${diffDays === 1 ? '' : 's'} ago`;
}

export function formatTimestampLabel(isoString, prefix = 'Last updated') {
  const formatted = formatKolkataDate(isoString);
  if (!formatted) return 'No update recorded yet';
  return `${prefix}: ${formatted} (${formatRelativeTime(isoString)})`;
}

export function createEl(tag, className, text) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  if (text !== undefined && text !== null) el.textContent = String(text);
  return el;
}

export function createStatusBadge(point, { large = false } = {}) {
  const key = point.display_status || 'not_verified';
  const span = createEl('span', `badge badge-${key}${large ? ' badge-lg' : ''}`);
  const wrap = document.createElement('span');
  wrap.innerHTML = STATUS_SVG[key] || STATUS_SVG.not_verified;
  span.appendChild(wrap.firstChild);
  span.appendChild(createEl('span', '', point.display_label || 'Not Verified'));
  return span;
}

export function renderPrimaryStatusCard(container, point, { showActions = false } = {}) {
  container.replaceChildren();
  const card = createEl('section', 'card status-card-enter');
  card.setAttribute('aria-live', 'polite');

  card.appendChild(createEl('h2', '', point.name));
  card.appendChild(createEl('p', 'muted small', `${point.floor} – Near ${point.landmark}`));

  const badgeRow = createEl('div', '');
  badgeRow.appendChild(createStatusBadge(point, { large: true }));
  if (point.is_stale) {
    badgeRow.appendChild(createEl('span', 'tag-stale', 'May be outdated'));
  }
  card.appendChild(badgeRow);
  card.appendChild(createEl('p', 'small muted', formatTimestampLabel(point.status_updated_at)));
  card.appendChild(
    createEl(
      'p',
      'small muted',
      point.last_refilled_at
        ? formatTimestampLabel(point.last_refilled_at, 'Last refilled')
        : 'Last refilled: No refill recorded yet'
    )
  );

  if (point.pending_report_count > 0) {
    card.appendChild(
      createEl('p', 'small', `${point.pending_report_count} report(s) awaiting verification`)
    );
  }

  card.appendChild(
    createEl('p', '', CONTEXT_LINES[point.display_status] || CONTEXT_LINES.not_verified)
  );

  if (showActions) {
    const btnRow = createEl('div', 'btn-row');
    const findLink = createEl('a', 'btn btn-primary', 'Find Available Water');
    findLink.href = '/find.html';
    const reportLink = createEl('a', 'btn btn-secondary', 'Report Empty Water Point');
    reportLink.href = '/report.html';
    btnRow.appendChild(findLink);
    btnRow.appendChild(reportLink);
    card.appendChild(btnRow);
  }

  container.appendChild(card);
}

export function renderErrorState(container, message, onRetry) {
  container.replaceChildren();
  const card = createEl('div', 'card banner banner-error');
  card.setAttribute('role', 'alert');
  card.appendChild(createEl('p', '', message));
  if (onRetry) {
    const btn = createEl('button', 'btn btn-secondary', 'Try again');
    btn.type = 'button';
    btn.addEventListener('click', onRetry);
    card.appendChild(btn);
  }
  container.appendChild(card);
}

export function setOfflineBanner(visible) {
  const banner = document.getElementById('offline-banner');
  if (!banner) return;
  if (visible) {
    banner.textContent = 'Cannot reach the server. Check that it is running.';
    banner.classList.remove('hidden');
  } else {
    banner.classList.add('hidden');
  }
}

export function setupMobileNav() {
  const toggle = document.getElementById('nav-toggle');
  const nav = document.getElementById('site-nav');
  if (!toggle || !nav) return;
  toggle.addEventListener('click', () => {
    const isOpen = nav.classList.toggle('open');
    toggle.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
  });

  fetch('/api/map-config')
    .then((r) => (r.ok ? r.json() : null))
    .then((cfg) => {
      if (cfg && cfg.enabled && !nav.querySelector('a[href="/map.html"]')) {
        const mapLink = createEl('a', '', 'Map');
        mapLink.href = '/map.html';
        if (window.location.pathname === '/map.html') {
          mapLink.setAttribute('aria-current', 'page');
        }
        const staffLink = nav.querySelector('a[href="/staff.html"]');
        if (staffLink) {
          nav.insertBefore(mapLink, staffLink);
        } else {
          nav.appendChild(mapLink);
        }
      }
    })
    .catch(() => {});
}

export function setupAutoRefresh(callback, intervalMs = 30000) {
  const timer = setInterval(() => {
    if (!document.hidden) callback();
  }, intervalMs);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) callback();
  });
  return () => clearInterval(timer);
}
