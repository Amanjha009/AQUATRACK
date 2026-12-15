(function () {
  var floorSel = document.getElementById("pp-floor");
  var dispSel = document.getElementById("pp-dispenser");
  var imgEl = document.getElementById("pp-img");
  var stageEl = document.getElementById("pp-stage");
  var previewEl = document.getElementById("pp-preview");
  var xEl = document.getElementById("pp-x");
  var yEl = document.getElementById("pp-y");
  if (!floorSel || !imgEl || !stageEl) return;

  function setPreview(x, y) {
    if (!previewEl) return;
    if (x === "" || y === "" || isNaN(parseFloat(x)) || isNaN(parseFloat(y))) {
      previewEl.classList.add("hidden");
      return;
    }
    previewEl.style.left = parseFloat(x) + "%";
    previewEl.style.top = parseFloat(y) + "%";
    previewEl.classList.remove("hidden");
  }

  function syncFloorImage() {
    var opt = floorSel.options[floorSel.selectedIndex];
    if (!opt) return;
    imgEl.src = opt.getAttribute("data-img");
    imgEl.width = parseInt(opt.getAttribute("data-w"), 10) || 1264;
    imgEl.height = parseInt(opt.getAttribute("data-h"), 10) || 1244;
  }

  floorSel.addEventListener("change", syncFloorImage);

  if (dispSel) {
    dispSel.addEventListener("change", function () {
      var opt = dispSel.options[dispSel.selectedIndex];
      if (!opt) return;
      var fl = opt.getAttribute("data-floor");
      if (fl !== "" && floorSel.value !== fl) {
        floorSel.value = fl;
        syncFloorImage();
      }
      var dx = opt.getAttribute("data-x") || "";
      var dy = opt.getAttribute("data-y") || "";
      if (dx && dy) {
        xEl.value = dx;
        yEl.value = dy;
        setPreview(dx, dy);
      } else {
        setPreview("", "");
      }
    });
  }

  imgEl.addEventListener("click", function (e) {
    var rect = imgEl.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    var x = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
    var y = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
    xEl.value = x.toFixed(2);
    yEl.value = y.toFixed(2);
    setPreview(xEl.value, yEl.value);
  });
})();
