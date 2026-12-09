import { createEl, formatKolkataDate } from './ui.js';

const INDIA_OVERVIEW = { lat: 20.59, lng: 78.96, zoom: 5 };

export function createMapPicker({
  container,
  initialLat = null,
  initialLng = null,
  initialAccuracy = null,
  initialSource = null,
  initialSetAt = null,
  otherPoints = [],
  onClearSaved = null,
}) {
  container.replaceChildren();
  const box = createEl('div', 'map-picker-box');
  box.appendChild(createEl('h3', '', 'Location on map (optional)'));
  box.appendChild(
    createEl(
      'p',
      'small muted',
      'Stand at the water point, then use your location, or tap the map to place the pin. Drag the pin to adjust.'
    )
  );

  const tileWarn = createEl('div', 'banner banner-warn hidden');
  tileWarn.textContent = 'Map tiles could not be loaded. You can still type latitude and longitude.';
  box.appendChild(tileWarn);

  const statusLine = createEl('p', 'small muted');
  box.appendChild(statusLine);

  const mapDiv = createEl('div', 'leaflet-box');
  mapDiv.setAttribute('aria-label', 'Interactive campus location picker map');
  box.appendChild(mapDiv);

  const btnRow = createEl('div', 'btn-row');
  const gpsBtn = createEl('button', 'btn btn-secondary', 'Use my current location');
  gpsBtn.type = 'button';
  const clearBtn = createEl('button', 'btn btn-secondary', 'Clear location');
  clearBtn.type = 'button';
  btnRow.appendChild(gpsBtn);
  btnRow.appendChild(clearBtn);
  box.appendChild(btnRow);

  const coordGrid = createEl('div', 'coord-grid');
  const latGroup = createEl('div', 'form-group');
  const latId = `lat-${Math.random().toString(36).slice(2, 8)}`;
  const latLabel = createEl('label', '', 'Latitude');
  latLabel.setAttribute('for', latId);
  const latInput = createEl('input');
  latInput.id = latId;
  latInput.type = 'text';
  latInput.inputMode = 'decimal';
  latInput.placeholder = 'e.g. 12.641800 (or paste "lat, lng")';
  latGroup.appendChild(latLabel);
  latGroup.appendChild(latInput);

  const lngGroup = createEl('div', 'form-group');
  const lngId = `lng-${Math.random().toString(36).slice(2, 8)}`;
  const lngLabel = createEl('label', '', 'Longitude');
  lngLabel.setAttribute('for', lngId);
  const lngInput = createEl('input');
  lngInput.id = lngId;
  lngInput.type = 'text';
  lngInput.inputMode = 'decimal';
  lngInput.placeholder = 'e.g. 77.440400';
  lngGroup.appendChild(lngLabel);
  lngGroup.appendChild(lngInput);

  coordGrid.appendChild(latGroup);
  coordGrid.appendChild(lngGroup);
  box.appendChild(coordGrid);

  const inlineErr = createEl('p', 'small banner banner-error hidden');
  const readOnlyMeta = createEl('p', 'small muted');
  box.appendChild(inlineErr);
  box.appendChild(readOnlyMeta);
  container.appendChild(box);

  let currentLat = initialLat !== null && initialLat !== undefined ? Number(initialLat) : null;
  let currentLng = initialLng !== null && initialLng !== undefined ? Number(initialLng) : null;
  let currentAcc = initialAccuracy !== null && initialAccuracy !== undefined ? Number(initialAccuracy) : null;
  let currentSource = initialSource || null;
  let currentSetAt = initialSetAt || null;

  let map = null;
  let marker = null;
  let accCircle = null;

  function updateMetaText() {
    if (currentLat !== null && currentLng !== null) {
      if (currentSetAt && currentSource) {
        readOnlyMeta.textContent = `Position set ${formatKolkataDate(currentSetAt)} via ${currentSource}`;
      } else if (currentSource) {
        readOnlyMeta.textContent = `Position selected via ${currentSource} (save to record)`;
      } else {
        readOnlyMeta.textContent = '';
      }
      if (currentSource === 'gps' && currentAcc !== null) {
        const isMobile = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent || '');
        if (!isMobile || currentAcc < 5) {
          statusLine.textContent = `Approximate browser/network location (reported accuracy ~${Math.round(currentAcc)} m). Verify and drag the pin manually—indoor/desktop accuracy is often unreliable.`;
        } else {
          statusLine.textContent = `Accuracy about ${Math.round(currentAcc)} m (GPS). Indoor accuracy is often poor. Check the pin and drag it if needed.`;
        }
      } else {
        statusLine.textContent = '';
      }
    } else {
      readOnlyMeta.textContent = '';
      if (otherPoints.length === 0) {
        statusLine.textContent = 'No location set yet. Use your location or tap the map.';
      } else {
        statusLine.textContent = '';
      }
    }
  }

  function showInlineError(msg) {
    if (msg) {
      inlineErr.textContent = msg;
      inlineErr.classList.remove('hidden');
    } else {
      inlineErr.classList.add('hidden');
    }
  }

  function placePin(lat, lng, source, accuracy = null, zoomTo = false) {
    currentLat = Number(lat.toFixed(6));
    currentLng = Number(lng.toFixed(6));
    currentSource = source;
    currentAcc = accuracy;
    latInput.value = String(currentLat);
    lngInput.value = String(currentLng);
    showInlineError('');
    updateMetaText();

    if (!map || typeof window.L === 'undefined') return;
    const latLng = [currentLat, currentLng];
    if (!marker) {
      marker = window.L.marker(latLng, { draggable: true }).addTo(map);
      marker.on('dragend', () => {
        const pos = marker.getLatLng();
        placePin(pos.lat, pos.lng, 'map_click', null, false);
      });
    } else {
      marker.setLatLng(latLng);
    }

    if (accCircle) {
      map.removeLayer(accCircle);
      accCircle = null;
    }
    if (source === 'gps' && accuracy !== null) {
      accCircle = window.L.circle(latLng, {
        radius: accuracy,
        color: '#1F7A8C',
        fillColor: '#1F7A8C',
        fillOpacity: 0.15,
      }).addTo(map);
    }
    if (zoomTo) {
      map.setView(latLng, 19);
    }
  }

  function initLeaflet() {
    if (typeof window.L === 'undefined') {
      tileWarn.classList.remove('hidden');
      return;
    }

    let center = [INDIA_OVERVIEW.lat, INDIA_OVERVIEW.lng];
    let zoom = INDIA_OVERVIEW.zoom;

    if (currentLat !== null && currentLng !== null) {
      center = [currentLat, currentLng];
      zoom = 19;
    }

    map = window.L.map(mapDiv, { center, zoom });
    const tiles = window.L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
    });
    tiles.on('tileerror', () => {
      tileWarn.classList.remove('hidden');
    });
    tiles.addTo(map);

    if (currentLat !== null && currentLng !== null) {
      placePin(currentLat, currentLng, currentSource || 'typed', currentAcc, true);
    } else if (otherPoints.length > 0) {
      const bounds = window.L.latLngBounds(otherPoints.map((p) => [p.lat, p.lng]));
      map.fitBounds(bounds, { padding: [30, 30], maxZoom: 18 });
    }

    map.on('click', (e) => {
      placePin(e.latlng.lat, e.latlng.lng, 'map_click', null, false);
    });

    if (typeof ResizeObserver !== 'undefined') {
      const ro = new ResizeObserver(() => {
        if (map) map.invalidateSize();
      });
      ro.observe(mapDiv);
    }
    window.addEventListener('resize', () => {
      if (map) map.invalidateSize();
    });
  }

  function validateTypedAndSync() {
    const rawLat = latInput.value.trim();
    const rawLng = lngInput.value.trim();

    if (rawLat.includes(',') && !rawLng) {
      const parts = rawLat.split(',').map((s) => s.trim());
      if (parts.length === 2) {
        latInput.value = parts[0];
        lngInput.value = parts[1];
      }
    }

    const latValStr = latInput.value.trim();
    const lngValStr = lngInput.value.trim();
    if (!latValStr && !lngValStr) {
      showInlineError('');
      return;
    }
    if (!latValStr || !lngValStr) {
      showInlineError('Enter both Latitude and Longitude.');
      return;
    }

    const latNum = Number(latValStr);
    const lngNum = Number(lngValStr);
    if (!Number.isFinite(latNum) || latNum < -90 || latNum > 90) {
      showInlineError('Latitude must be a number between -90 and 90.');
      return;
    }
    if (!Number.isFinite(lngNum) || lngNum < -180 || lngNum > 180) {
      showInlineError('Longitude must be a number between -180 and 180.');
      return;
    }
    placePin(latNum, lngNum, 'typed', null, true);
  }

  latInput.addEventListener('change', validateTypedAndSync);
  latInput.addEventListener('paste', () => setTimeout(validateTypedAndSync, 0));
  lngInput.addEventListener('change', validateTypedAndSync);

  gpsBtn.addEventListener('click', () => {
    showInlineError('');
    if (!navigator.geolocation) {
      showInlineError(
        'Geolocation is not supported. GPS needs a secure page: use http://localhost on this computer, or enter the position another way.'
      );
      return;
    }
    gpsBtn.disabled = true;
    gpsBtn.textContent = 'Locating...';
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        gpsBtn.disabled = false;
        gpsBtn.textContent = 'Use my current location';
        placePin(pos.coords.latitude, pos.coords.longitude, 'gps', pos.coords.accuracy, true);
      },
      (err) => {
        gpsBtn.disabled = false;
        gpsBtn.textContent = 'Use my current location';
        let reason = 'Location unavailable.';
        if (err.code === 1) reason = 'Permission denied.';
        else if (err.code === 2) reason = 'Position unavailable.';
        else if (err.code === 3) reason = 'Location request timed out.';
        showInlineError(
          `${reason} GPS needs a secure page: use http://localhost on this computer, or enter the position another way.`
        );
      },
      { enableHighAccuracy: true, timeout: 15000, maximumAge: 0 }
    );
  });

  clearBtn.addEventListener('click', async () => {
    if (!window.confirm('Clear the saved map location for this water point?')) return;
    currentLat = null;
    currentLng = null;
    currentAcc = null;
    currentSource = null;
    currentSetAt = null;
    latInput.value = '';
    lngInput.value = '';
    showInlineError('');
    if (map && marker) {
      map.removeLayer(marker);
      marker = null;
    }
    if (map && accCircle) {
      map.removeLayer(accCircle);
      accCircle = null;
    }
    updateMetaText();
    if (onClearSaved) {
      await onClearSaved();
    }
  });

  if (currentLat !== null && currentLng !== null) {
    latInput.value = String(currentLat);
    lngInput.value = String(currentLng);
  }
  updateMetaText();
  setTimeout(initLeaflet, 0);

  return {
    invalidateSize() {
      if (map) map.invalidateSize();
    },
    getValue() {
      const rawLat = latInput.value.trim();
      const rawLng = lngInput.value.trim();
      if (!rawLat && !rawLng) {
        return { lat: null, lng: null, accuracy_m: null, position_source: null };
      }
      const latNum = Number(rawLat);
      const lngNum = Number(rawLng);
      if (
        !rawLat ||
        !rawLng ||
        !Number.isFinite(latNum) ||
        latNum < -90 ||
        latNum > 90 ||
        !Number.isFinite(lngNum) ||
        lngNum < -180 ||
        lngNum > 180
      ) {
        throw new Error('Enter valid Latitude (-90 to 90) and Longitude (-180 to 180).');
      }
      return {
        lat: Number(latNum.toFixed(6)),
        lng: Number(lngNum.toFixed(6)),
        accuracy_m: currentAcc,
        position_source: currentSource || 'typed',
      };
    },
    reset() {
      currentLat = null;
      currentLng = null;
      currentAcc = null;
      currentSource = null;
      currentSetAt = null;
      latInput.value = '';
      lngInput.value = '';
      showInlineError('');
      if (map && marker) {
        map.removeLayer(marker);
        marker = null;
      }
      if (map && accCircle) {
        map.removeLayer(accCircle);
        accCircle = null;
      }
      updateMetaText();
    },
  };
}
