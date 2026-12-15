(function () {
  var MAX_EDGE = 1600;
  var JPEG_QUALITY = 0.8;

  function resizeFile(file) {
    return new Promise(function (resolve) {
      if (!file || !file.type || !file.type.startsWith("image/")) {
        resolve(file);
        return;
      }
      var reader = new FileReader();
      reader.onerror = function () { resolve(file); };
      reader.onload = function (ev) {
        var img = new Image();
        img.onerror = function () { resolve(file); };
        img.onload = function () {
          var w = img.naturalWidth || img.width;
          var h = img.naturalHeight || img.height;
          if (!w || !h) {
            resolve(file);
            return;
          }
          var scale = Math.min(1, MAX_EDGE / Math.max(w, h));
          if (scale >= 1 && file.size <= 1.5 * 1024 * 1024) {
            resolve(file);
            return;
          }
          var targetW = Math.max(1, Math.round(w * scale));
          var targetH = Math.max(1, Math.round(h * scale));
          var canvas = document.createElement("canvas");
          canvas.width = targetW;
          canvas.height = targetH;
          var ctx = canvas.getContext("2d");
          if (!ctx) {
            resolve(file);
            return;
          }
          ctx.drawImage(img, 0, 0, targetW, targetH);
          canvas.toBlob(
            function (blob) {
              if (!blob || blob.size >= file.size) {
                resolve(file);
                return;
              }
              try {
                var resized = new File([blob], "photo.jpg", { type: "image/jpeg" });
                resolve(resized);
              } catch (_err) {
                resolve(file);
              }
            },
            "image/jpeg",
            JPEG_QUALITY
          );
        };
        img.src = ev.target.result;
      };
      reader.readAsDataURL(file);
    });
  }

  document.querySelectorAll('form[enctype="multipart/form-data"]').forEach(function (form) {
    var fileInput = form.querySelector('input[type="file"][name="photos"]');
    if (!fileInput || typeof DataTransfer === "undefined") return;

    var submitting = false;
    form.addEventListener("submit", function (e) {
      if (submitting || !fileInput.files || fileInput.files.length === 0) return;
      e.preventDefault();
      var files = Array.prototype.slice.call(fileInput.files, 0, 3);
      Promise.all(files.map(resizeFile)).then(function (resizedFiles) {
        try {
          var dt = new DataTransfer();
          resizedFiles.forEach(function (f) { dt.items.add(f); });
          fileInput.files = dt.files;
        } catch (_err) {
          // Graceful fallback: submit original files if DataTransfer assignment is unsupported
        }
        submitting = true;
        form.submit();
      });
    });
  });
})();
