import { apiRequest } from './api.js';
import { createEl, setOfflineBanner, setupMobileNav } from './ui.js';

setupMobileNav();

const statusCard = document.getElementById('map-status-card');
const mapCard = document.getElementById('map-container-card');
const modeNote = document.getElementById('map-mode-note');
const canvas = document.getElementById('google-map-canvas');

const PIN_COLORS = {
  available: '#1E8E5A',
  empty: '#C0392B',
  reported_pending: '#B7791F',
  not_verified: '#52667A',
};

function showMessage(text, linkHref, linkText) {
  statusCard.replaceChildren();
  statusCard.appendChild(createEl('p', '', text));
  const link = createEl('a', 'btn btn-secondary', linkText);
  link.href = linkHref;
  statusCard.appendChild(link);
  statusCard.classList.remove('hidden');
  mapCard.classList.add('hidden');
}

function loadGoogleMapsScript(apiKey) {
  return new Promise((resolve, reject) => {
    window.gm_authFailure = () => reject(new Error('Google Maps authentication failed.'));
    const script = document.createElement('script');
    script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}`;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error('Google Maps script failed to load.'));
    document.head.appendChild(script);
  });
}

async function initMap() {
  try {
    const [config, points] = await Promise.all([
      apiRequest('/api/map-config'),
      apiRequest('/api/water-points'),
    ]);
    setOfflineBanner(false);

    if (!config.enabled || !config.api_key) {
      showMessage('Map view is switched off', '/', 'Back to Home');
      return;
    }

    const mappedPoints = points.filter(
      (p) => (p.is_primary || p.location_verified) && p.lat !== null && p.lng !== null
    );
    const center =
      config.campus_center ||
      (mappedPoints.length > 0 ? { lat: mappedPoints[0].lat, lng: mappedPoints[0].lng } : null);

    if (!center) {
      showMessage(
        'Campus view centre is not set yet. Staff can place points on the Staff page.',
        '/staff.html',
        'Go to Staff'
      );
      return;
    }

    await loadGoogleMapsScript(config.api_key);
    statusCard.classList.add('hidden');
    mapCard.classList.remove('hidden');

    const map = new window.google.maps.Map(canvas, {
      center,
      zoom: 18,
      mapTypeId: 'satellite',
      tilt: 45,
      heading: 0,
      rotateControl: true,
      tiltControl: true,
    });

    const currentTilt = typeof map.getTilt === 'function' ? map.getTilt() : 0;
    modeNote.textContent =
      currentTilt > 0
        ? 'Satellite view with 3D tilt/rotate enabled where supported.'
        : '2D satellite view (3D tilt not available at this zoom/location).';

    for (const pt of mappedPoints) {
      const color = PIN_COLORS[pt.display_status] || PIN_COLORS.not_verified;
      const marker = new window.google.maps.Marker({
        position: { lat: pt.lat, lng: pt.lng },
        map,
        title: `${pt.name} — ${pt.display_label}`,
        icon: {
          path: window.google.maps.SymbolPath.CIRCLE,
          scale: 9,
          fillColor: color,
          fillOpacity: 1,
          strokeColor: '#FFFFFF',
          strokeWeight: 2,
        },
      });
      const info = new window.google.maps.InfoWindow();
      const box = createEl('div', '');
      box.appendChild(createEl('strong', '', `${pt.name}${pt.is_demo ? ' (DEMO)' : ''}`));
      box.appendChild(createEl('div', '', `Status: ${pt.display_label}`));
      box.appendChild(createEl('div', '', `${pt.building} · ${pt.floor}`));
      info.setContent(box);
      marker.addListener('click', () => info.open(map, marker));
    }
  } catch (err) {
    if (err.isNetwork) setOfflineBanner(true);
    showMessage('Map could not be loaded', '/', 'View schematic route timeline on Home');
  }
}

initMap();
