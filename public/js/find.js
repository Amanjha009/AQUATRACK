import { apiRequest } from './api.js';
import { connectLiveUpdates } from './live.js';
import {
  createEl,
  createStatusBadge,
  formatKolkataDate,
  formatTimestampLabel,
  renderErrorState,
  renderPrimaryStatusCard,
  setOfflineBanner,
  setupAutoRefresh,
  setupMobileNav,
} from './ui.js';

setupMobileNav();

const primaryContainer = document.getElementById('primary-status-container');
const listContainer = document.getElementById('alternatives-list');
const btnAvailable = document.getElementById('filter-available');
const btnAll = document.getElementById('filter-all');

let filterMode = null;
let cachedPoints = [];

function updateChipState() {
  btnAvailable.classList.toggle('active', filterMode === 'available');
  btnAll.classList.toggle('active', filterMode === 'all');
}

function renderAlternatives() {
  listContainer.replaceChildren();
  const nonPrimary = cachedPoints.filter((p) => !p.is_primary);

  if (nonPrimary.length === 0) {
    listContainer.appendChild(
      createEl('p', '', 'No verified alternative water points have been added yet.')
    );
    listContainer.appendChild(
      createEl('p', 'small muted', 'Staff can add verified locations from the Staff page.')
    );
    return;
  }

  const visible =
    filterMode === 'available'
      ? nonPrimary.filter((p) => p.display_status === 'available')
      : nonPrimary;

  if (visible.length === 0) {
    listContainer.appendChild(
      createEl('p', 'muted', 'No alternative is currently marked available.')
    );
    return;
  }

  const grid = createEl('div', 'points-grid');
  for (const pt of visible) {
    const card = createEl('article', 'card');
    const title = createEl('h3', '', pt.name);
    if (pt.is_demo) {
      title.appendChild(document.createTextNode(' '));
      title.appendChild(createEl('span', 'tag-demo', 'DEMO'));
    }
    card.appendChild(title);
    card.appendChild(createEl('p', 'small muted', `Building: ${pt.building} · Floor: ${pt.floor}`));
    card.appendChild(createEl('p', 'small muted', `Landmark: ${pt.landmark}`));
    if (pt.description) card.appendChild(createEl('p', 'small', pt.description));

    const badgeRow = createEl('div', '');
    badgeRow.appendChild(createStatusBadge(pt));
    if (pt.is_stale) badgeRow.appendChild(createEl('span', 'tag-stale', 'May be outdated'));
    card.appendChild(badgeRow);

    card.appendChild(createEl('p', 'small muted', formatTimestampLabel(pt.status_updated_at)));

    const accessLabel = pt.accessible ? 'Yes' : 'No';
    card.appendChild(createEl('p', 'small', `Accessible: ${accessLabel}`));

    if (pt.trip_minutes !== null && pt.times_measured_at) {
      const measuredDate = formatKolkataDate(pt.times_measured_at);
      card.appendChild(
        createEl(
          'p',
          'small',
          `Estimated round trip ${pt.trip_minutes} min (measured by staff on ${measuredDate})`
        )
      );
    } else {
      card.appendChild(createEl('p', 'small muted', 'Trip time not measured yet'));
    }

    grid.appendChild(card);
  }
  listContainer.appendChild(grid);
}

btnAvailable.addEventListener('click', () => {
  filterMode = 'available';
  updateChipState();
  renderAlternatives();
});

btnAll.addEventListener('click', () => {
  filterMode = 'all';
  updateChipState();
  renderAlternatives();
});

async function loadFind() {
  try {
    const [primary, points] = await Promise.all([
      apiRequest('/api/water-points/primary'),
      apiRequest('/api/water-points'),
    ]);
    setOfflineBanner(false);
    cachedPoints = points;

    if (filterMode === null) {
      filterMode =
        primary.display_status === 'empty' || primary.display_status === 'reported_pending'
          ? 'available'
          : 'all';
    }
    updateChipState();
    renderPrimaryStatusCard(primaryContainer, primary, { showActions: false });
    renderAlternatives();
  } catch (err) {
    if (err.isNetwork) {
      setOfflineBanner(true);
      primaryContainer.replaceChildren();
      listContainer.replaceChildren();
    } else {
      setOfflineBanner(false);
      renderErrorState(primaryContainer, err.message, loadFind);
    }
  }
}

loadFind();
setupAutoRefresh(loadFind, 30000);
connectLiveUpdates(loadFind);
