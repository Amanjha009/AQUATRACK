import { apiRequest } from './api.js';
import { connectLiveUpdates } from './live.js';
import { createCampus3DView } from './view3d.js';
import {
  createEl,
  createStatusBadge,
  formatKolkataDate,
  formatTimestampLabel,
  setOfflineBanner,
  setupAutoRefresh,
  setupMobileNav,
} from './ui.js';

setupMobileNav();

const emptyState = document.getElementById('map-empty-state');
const mapCard = document.getElementById('public-map-card');
const mapCanvas = document.getElementById('public-map-canvas');
const tileBanner = document.getElementById('tile-error-banner');
const view3dCard = document.getElementById('campus-3d-card');
const campus3D = view3dCard ? createCampus3DView(view3dCard) : null;

const STATUS_STYLE = {
  available: { color: '#1E8E5A', glyph: '✓' },
  empty: { color: '#C0392B', glyph: '✕' },
  reported_pending: { color: '#B7791F', glyph: '◷' },
  not_verified: { color: '#52667A', glyph: '?' },
};

let map = null;
let markerLayer = null;

function createMarkerIcon(pt) {
  const st = STATUS_STYLE[pt.display_status] || STATUS_STYLE.not_verified;
  const ring = pt.is_primary ? '#F5A623' : '#FFFFFF';
  const ringWidth = pt.is_primary ? 3.5 : 2;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">
    <circle cx="16" cy="16" r="13" fill="${st.color}" stroke="${ring}" stroke-width="${ringWidth}"/>
    <text x="16" y="21" text-anchor="middle" font-size="14" font-weight="700" fill="#FFFFFF" font-family="sans-serif">${st.glyph}</text>
  </svg>`;
  return window.L.divIcon({
    html: svg,
    className: 'cwa-map-marker',
    iconSize: [32, 32],
    iconAnchor: [16, 16],
  });
}

function buildPopupElement(pt) {
  const box = createEl('div', '');
  box.appendChild(createEl('strong', '', `${pt.name}${pt.is_demo ? ' (DEMO)' : ''}`));
  box.appendChild(createEl('div', 'small muted', `${pt.building} · ${pt.floor} · ${pt.landmark}`));
  const badgeWrap = createEl('div', '');
  badgeWrap.style.margin = '6px 0';
  badgeWrap.appendChild(createStatusBadge(pt));
  box.appendChild(badgeWrap);
  box.appendChild(createEl('div', 'small muted', formatTimestampLabel(pt.status_updated_at)));
  if (pt.position_set_at && pt.position_source) {
    box.appendChild(
      createEl(
        'div',
        'small muted',
        `Position set ${formatKolkataDate(pt.position_set_at)} via ${pt.position_source}`
      )
    );
  }
  if (pt.accuracy_m !== null && pt.accuracy_m !== undefined) {
    box.appendChild(
      createEl('div', 'small muted', `Position accuracy about ${Math.round(pt.accuracy_m)} m`)
    );
  }
  return box;
}

function ensureMapInitialized(locatedPoints) {
  if (map || typeof window.L === 'undefined') return;
  map = window.L.map(mapCanvas);
  const tiles = window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom: 19,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
  });
  tiles.on('tileerror', () => {
    tileBanner.classList.remove('hidden');
  });
  tiles.addTo(map);
  markerLayer = window.L.layerGroup().addTo(map);

  const bounds = window.L.latLngBounds(locatedPoints.map((p) => [p.lat, p.lng]));
  map.fitBounds(bounds, { padding: [40, 40], maxZoom: 18 });
  setTimeout(() => map.invalidateSize(), 50);
  if (typeof ResizeObserver !== 'undefined') {
    new ResizeObserver(() => map.invalidateSize()).observe(mapCanvas);
  }
}

async function loadPublicMap() {
  try {
    const points = await apiRequest('/api/water-points');
    setOfflineBanner(false);
    if (campus3D) campus3D.update(points);

    const located = points.filter((p) => p.lat !== null && p.lng !== null);
    if (located.length === 0) {
      mapCard.classList.add('hidden');
      emptyState.classList.remove('hidden');
      return;
    }

    emptyState.classList.add('hidden');
    mapCard.classList.remove('hidden');
    ensureMapInitialized(located);

    if (markerLayer) {
      markerLayer.clearLayers();
      for (const pt of located) {
        const marker = window.L.marker([pt.lat, pt.lng], {
          icon: createMarkerIcon(pt),
          title: `${pt.name} — ${pt.display_label}`,
        });
        marker.bindPopup(buildPopupElement(pt));
        marker.addTo(markerLayer);
      }
    }
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
  }
}

loadPublicMap();
setupAutoRefresh(loadPublicMap, 30000);
connectLiveUpdates(loadPublicMap);
