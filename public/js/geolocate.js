(function () {
  var btn = document.getElementById("btn-geolocate");
  var statusEl = document.getElementById("geo-status");
  var latEl = document.getElementById("c-lat");
  var lngEl = document.getElementById("c-lng");
  var accEl = document.getElementById("c-acc");
  if (!btn) return;

  btn.addEventListener("click", function () {
    if (!navigator.geolocation) {
      statusEl.textContent = "Geolocation is not supported by your browser.";
      return;
    }
    statusEl.textContent = "Requesting coordinates...";
    navigator.geolocation.getCurrentPosition(
      function (pos) {
        latEl.value = pos.coords.latitude.toFixed(6);
        lngEl.value = pos.coords.longitude.toFixed(6);
        accEl.value = pos.coords.accuracy ? pos.coords.accuracy.toFixed(1) : "";
        statusEl.textContent = "Coordinates captured.";
        window.location.href =
          "/complaints/new?lat=" +
          encodeURIComponent(latEl.value) +
          "&lng=" +
          encodeURIComponent(lngEl.value) +
          "&accuracy_m=" +
          encodeURIComponent(accEl.value);
      },
      function () {
        statusEl.textContent = "Unable to read GPS; select a station or enter coordinates manually.";
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  });
})();
