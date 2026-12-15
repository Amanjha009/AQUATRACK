import hashlib
import io
import os
import secrets

from PIL import Image, UnidentifiedImageError

MAX_FILE_BYTES = 5 * 1024 * 1024  # 5 MB per file
MAX_FILES_PER_REQUEST = 3
MAX_DIMENSION = 6000

# Hard ceiling against decompression bombs
Image.MAX_IMAGE_PIXELS = MAX_DIMENSION * MAX_DIMENSION

_ALLOWED_FORMATS = {
    "JPEG": ("image/jpeg", ".jpg"),
    "PNG": ("image/png", ".png"),
    "WEBP": ("image/webp", ".webp"),
}


def _detect_magic(header_bytes):
    if len(header_bytes) < 12:
        return None
    if header_bytes[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if header_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if header_bytes[:4] == b"RIFF" and header_bytes[8:12] == b"WEBP":
        return "WEBP"
    return None


def process_and_save_images(file_storages, upload_dir, min_files=1, max_files=MAX_FILES_PER_REQUEST):
    """
    Validate, decode, strip EXIF/GPS via Pillow re-encoding, and save 1..3 images.
    Returns (saved_items, error_message).
    """
    files = [f for f in (file_storages or []) if f and getattr(f, "filename", "")]
    if len(files) < min_files:
        return None, f"Please upload at least {min_files} photo."
    if len(files) > max_files:
        return None, f"You can upload at most {max_files} photos."

    os.makedirs(upload_dir, exist_ok=True)
    processed = []

    for fs in files:
        raw = fs.stream.read(MAX_FILE_BYTES + 1)
        if not raw:
            return None, "Uploaded file is empty."
        if len(raw) > MAX_FILE_BYTES:
            return None, "Each photo must be 5 MB or smaller."

        magic_fmt = _detect_magic(raw[:16])
        if not magic_fmt:
            return None, "Only JPEG, PNG, and WebP images are allowed."

        try:
            with Image.open(io.BytesIO(raw)) as img:
                if img.format != magic_fmt:
                    return None, "Image header does not match file content."
                w, h = img.size
                if w <= 0 or h <= 0 or w > MAX_DIMENSION or h > MAX_DIMENSION:
                    return None, f"Image dimensions must be at most {MAX_DIMENSION}x{MAX_DIMENSION}."
                # Full decode (catches truncated/corrupt/bomb payloads)
                img.load()

                # Re-encode into a fresh image to strip all EXIF/GPS/polyglot data
                target_mode = "RGBA" if (magic_fmt == "PNG" and img.mode in ("RGBA", "LA", "P")) else "RGB"
                clean_img = img.convert(target_mode)
                out_buf = io.BytesIO()
                if magic_fmt == "JPEG":
                    clean_img.save(out_buf, format="JPEG", quality=85, optimize=True)
                elif magic_fmt == "PNG":
                    clean_img.save(out_buf, format="PNG", optimize=True)
                else:
                    clean_img.save(out_buf, format="WEBP", quality=85)
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError):
            return None, "Invalid or corrupted image file."

        clean_bytes = out_buf.getvalue()
        mime, ext = _ALLOWED_FORMATS[magic_fmt]
        file_key = f"{secrets.token_urlsafe(24)}{ext}"
        sha256 = hashlib.sha256(clean_bytes).hexdigest()
        processed.append(
            {
                "file_key": file_key,
                "mime": mime,
                "size_bytes": len(clean_bytes),
                "sha256": sha256,
                "bytes": clean_bytes,
            }
        )

    saved = []
    try:
        for item in processed:
            dest = os.path.join(upload_dir, item["file_key"])
            with open(dest, "wb") as fh:
                fh.write(item["bytes"])
            saved.append(
                {
                    "file_key": item["file_key"],
                    "mime": item["mime"],
                    "size_bytes": item["size_bytes"],
                    "sha256": item["sha256"],
                }
            )
        return saved, None
    except OSError:
        for item in saved:
            try:
                os.remove(os.path.join(upload_dir, item["file_key"]))
            except OSError:
                pass
        return None, "Failed to store uploaded image."
