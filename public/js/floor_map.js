(function () {
  var tabs = document.querySelectorAll(".floor-tab");
  var panels = document.querySelectorAll(".floor-panel");
  var detailPanel = document.getElementById("pin-detail-panel");
  var pdTitle = document.getElementById("pd-title");
  var pdMeta = document.getElementById("pd-meta");
  var pdCoords = document.getElementById("pd-coords");
  var pdStatus = document.getElementById("pd-status");
  var pdLink = document.getElementById("pd-report-link");
  var pdFillForm = document.getElementById("pd-fill-form");
  var pdEmptyForm = document.getElementById("pd-empty-form");

  var zoomIn = document.getElementById("zoom-in");
  var zoomOut = document.getElementById("zoom-out");
  var zoomReset = document.getElementById("zoom-reset");
  var currentZoom = 1;

  // Position all pins from data-x / data-y without inline styles in HTML
  document.querySelectorAll(".floor-pin").forEach(function (pin) {
    var x = parseFloat(pin.getAttribute("data-x"));
    var y = parseFloat(pin.getAttribute("data-y"));
    if (!isNaN(x) && !isNaN(y)) {
      pin.style.left = x + "%";
      pin.style.top = y + "%";
    }
    pin.addEventListener("click", function () {
      showPinDetails(pin);
    });
    pin.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        showPinDetails(pin);
      }
    });
  });

  function showPinDetails(pin) {
    if (!detailPanel) return;
    var room = pin.getAttribute("data-room");
    var label = pin.getAttribute("data-label");
    var floor = pin.getAttribute("data-floor");
    var block = pin.getAttribute("data-block");
    var code = pin.getAttribute("data-code");
    var lat = pin.getAttribute("data-lat");
    var lng = pin.getAttribute("data-lng");
    var status = pin.getAttribute("data-status");
    var updated = pin.getAttribute("data-updated");
    var openCount = pin.getAttribute("data-open");
    var dispId = pin.getAttribute("data-id");

    pdTitle.textContent = floor + " — Room " + room + (label ? " (" + label + ")" : "");
    pdMeta.textContent = "Code: " + code + " · Block: " + block + " · Open complaints: " + openCount;
    pdCoords.textContent = (lat && lng) ? ("Coordinates: " + lat + ", " + lng) : "Coordinates: not set";
    pdStatus.textContent = "Status: " + status + " · Last updated: " + updated;
    if (pdLink) {
      pdLink.href = "/complaints/new?dispenser_id=" + encodeURIComponent(dispId);
    }
    if (pdFillForm) {
      pdFillForm.action = "/water/" + encodeURIComponent(dispId) + "/status";
    }
    if (pdEmptyForm) {
      pdEmptyForm.action = "/water/" + encodeURIComponent(dispId) + "/status";
    }
    document.querySelectorAll(".floor-pin").forEach(function (p) {
      p.classList.toggle("pin-selected", p === pin);
    });
    detailPanel.classList.remove("hidden");
    detailPanel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  function selectFloor(floorNum, updateHash) {
    tabs.forEach(function (t) {
      var active = t.getAttribute("data-floor") === String(floorNum);
      t.classList.toggle("active", active);
      t.setAttribute("aria-selected", active ? "true" : "false");
    });
    panels.forEach(function (p) {
      var match = p.getAttribute("data-floor-panel") === String(floorNum);
      p.classList.toggle("hidden", !match);
    });
    if (updateHash) {
      history.replaceState(null, "", "#floor-" + floorNum);
    }
  }

  tabs.forEach(function (t) {
    t.addEventListener("click", function () {
      selectFloor(t.getAttribute("data-floor"), true);
    });
  });

  function applyZoom(z) {
    currentZoom = Math.max(1, Math.min(2.5, Math.round(z * 100) / 100));
    document.querySelectorAll(".floor-stage").forEach(function (st) {
      st.style.width = (currentZoom * 100) + "%";
    });
    if (zoomReset) zoomReset.textContent = Math.round(currentZoom * 100) + "%";
  }

  if (zoomIn) zoomIn.addEventListener("click", function () { applyZoom(currentZoom + 0.25); });
  if (zoomOut) zoomOut.addEventListener("click", function () { applyZoom(currentZoom - 0.25); });
  if (zoomReset) zoomReset.addEventListener("click", function () { applyZoom(1); });

  var hashMatch = /^#floor-([0-4])$/.exec(window.location.hash || "");
  if (hashMatch) {
    selectFloor(hashMatch[1], false);
  }

  var params = new URLSearchParams(window.location.search);
  var targetCode = params.get("dispenser");
  if (targetCode) {
    var targetPin = document.querySelector('.floor-pin[data-code="' + targetCode.replace(/"/g, "") + '"]');
    if (targetPin) {
      var panel = targetPin.closest(".floor-panel");
      if (panel) {
        selectFloor(panel.getAttribute("data-floor-panel"), false);
      }
      showPinDetails(targetPin);
    }
  }
})();
