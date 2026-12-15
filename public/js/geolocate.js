(function () {
  var selectEl = document.getElementById("c-station");
  var latEl = document.getElementById("c-lat");
  var lngEl = document.getElementById("c-lng");
  var accEl = document.getElementById("c-acc");
  var coordDisplay = document.getElementById("coord-display");
  var manualBox = document.getElementById("manual-coords");
  var suggestedBox = document.getElementById("suggested-loc-box");
  var suggestedInput = document.getElementById("c-suggested-loc");
  var btn = document.getElementById("btn-geolocate");
  var statusEl = document.getElementById("geo-status");

  function syncStationSelection() {
    if (!selectEl) return;
    var opt = selectEl.options[selectEl.selectedIndex];
    if (!opt) return;

    if (opt.value === "__other__") {
      if (suggestedBox) suggestedBox.classList.remove("hidden");
      if (suggestedInput) suggestedInput.required = true;
      if (manualBox) manualBox.classList.remove("hidden");
      if (latEl) latEl.readOnly = false;
      if (lngEl) lngEl.readOnly = false;
      if (coordDisplay) coordDisplay.textContent = "Enter floor & room above (coordinates optional).";
      return;
    }

    if (suggestedBox) suggestedBox.classList.add("hidden");
    if (suggestedInput) suggestedInput.required = false;

    var dLat = opt.getAttribute("data-lat") || "";
    var dLng = opt.getAttribute("data-lng") || "";
    if (dLat && dLng) {
      if (latEl) { latEl.value = dLat; latEl.readOnly = true; }
      if (lngEl) { lngEl.value = dLng; lngEl.readOnly = true; }
      if (manualBox) manualBox.classList.add("hidden");
      if (coordDisplay) coordDisplay.textContent = "Location: " + dLat + ", " + dLng;
    } else if (opt.value) {
      if (manualBox) manualBox.classList.remove("hidden");
      if (latEl) latEl.readOnly = false;
      if (lngEl) lngEl.readOnly = false;
      if (coordDisplay) coordDisplay.textContent = "Dispenser coordinates not set.";
    } else {
      if (manualBox) manualBox.classList.add("hidden");
      if (coordDisplay) coordDisplay.textContent = "Select a dispenser to auto-fill coordinates.";
    }
  }

  if (selectEl) {
    selectEl.addEventListener("change", syncStationSelection);
    syncStationSelection();
  }

  if (!btn) return;
  btn.addEventListener("click", function () {
    if (!window.isSecureContext) {
      statusEl.textContent = "GPS requires HTTPS or http://localhost. Select a dispenser from the list instead.";
      return;
    }
    if (!navigator.geolocation) {
      statusEl.textContent = "Geolocation is not supported by your browser. Select a dispenser from the list.";
      return;
    }
    statusEl.textContent = "Requesting GPS coordinates...";
    navigator.geolocation.getCurrentPosition(
      function (pos) {
        var gLat = pos.coords.latitude.toFixed(6);
        var gLng = pos.coords.longitude.toFixed(6);
        var gAcc = pos.coords.accuracy ? pos.coords.accuracy.toFixed(1) : "";
        if (latEl) latEl.value = gLat;
        if (lngEl) lngEl.value = gLng;
        if (accEl) accEl.value = gAcc;
        statusEl.textContent = "Coordinates captured; loading nearest suggestions...";
        window.location.href =
          "/complaints/new?lat=" +
          encodeURIComponent(gLat) +
          "&lng=" +
          encodeURIComponent(gLng) +
          "&accuracy_m=" +
          encodeURIComponent(gAcc);
      },
      function (err) {
        if (err && err.code === 1) {
          statusEl.textContent = "GPS permission denied. Select a dispenser from the list instead.";
        } else if (err && err.code === 2) {
          statusEl.textContent = "GPS position unavailable on this device. Select a dispenser from the list.";
        } else if (err && err.code === 3) {
          statusEl.textContent = "GPS timed out. Select a dispenser from the list instead.";
        } else {
          statusEl.textContent = "Could not read GPS. Select a dispenser from the list instead.";
        }
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  });
})();
