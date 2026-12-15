import math
import re
import time

ALLOWED_STATUSES = ("available", "empty", "not_verified")
ALLOWED_BUCKET_OVERRIDES = ("present", "empty", "unknown")
ALLOWED_POSITION_SOURCES = ("gps", "map_click", "typed")
CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")


def clean_str(val):
    if not isinstance(val, str):
        return None
    return CONTROL_CHARS_RE.sub("", val).strip()


def check_unknown_fields(body, allowed_keys):
    if not isinstance(body, dict):
        return "Request body must be a JSON object."
    unknown = [k for k in body.keys() if k not in allowed_keys]
    if unknown:
        return f"Unknown field(s): {', '.join(unknown)}"
    return None


def validate_report(body):
    err = check_unknown_fields(body, {"water_point_id", "note"})
    if err:
        return None, err

    wp_id = clean_str(body.get("water_point_id"))
    if not wp_id or len(wp_id) > 40:
        return None, "Valid water_point_id is required."

    note = None
    if body.get("note") is not None:
        cleaned = clean_str(body.get("note"))
        if cleaned is None:
            return None, "note must be a string."
        if len(cleaned) > 200:
            return None, "note must be 200 characters or fewer."
        note = cleaned if cleaned else None

    return {"water_point_id": wp_id, "note": note}, None


def validate_break_check(body):
    err = check_unknown_fields(body, {"remaining_minutes", "bucket_status"})
    if err:
        return None, err

    rem = body.get("remaining_minutes")
    if (
        isinstance(rem, bool)
        or not isinstance(rem, (int, float))
        or not math.isfinite(rem)
        or rem < 0
        or rem > 240
    ):
        return None, "remaining_minutes must be a number between 0 and 240."

    bucket_override = body.get("bucket_status")
    if bucket_override is not None:
        cleaned = clean_str(bucket_override)
        if cleaned is None or cleaned not in ALLOWED_BUCKET_OVERRIDES:
            return None, "bucket_status must be present, empty, or unknown."
        bucket_override = cleaned

    return {"remaining_minutes": float(rem), "bucket_status": bucket_override}, None


def validate_pin(body):
    err = check_unknown_fields(body, {"pin"})
    if err:
        return None, err
    pin = clean_str(body.get("pin"))
    if not pin or len(pin) > 64:
        return None, "pin is required."
    return {"pin": pin}, None


def validate_status_update(body):
    err = check_unknown_fields(body, {"status", "note"})
    if err:
        return None, err
    status = clean_str(body.get("status"))
    if not status or status not in ALLOWED_STATUSES:
        return None, f"status must be one of: {', '.join(ALLOWED_STATUSES)}."

    note = None
    if body.get("note") is not None:
        cleaned = clean_str(body.get("note"))
        if cleaned is None:
            return None, "note must be a string."
        if len(cleaned) > 200:
            return None, "note must be 200 characters or fewer."
        note = cleaned if cleaned else None
    return {"status": status, "note": note}, None


def _parse_optional_time(val, field_name):
    if val is None or val == "":
        return None, None
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        return None, f"{field_name} must be a number between 0 and 60."
    if val < 0 or val > 60:
        return None, f"{field_name} must be between 0 and 60."
    return float(val), None


def validate_water_point(body, require_verification=True):
    allowed = {
        "name",
        "building",
        "floor",
        "landmark",
        "description",
        "accessible",
        "walk_to_min",
        "collect_min",
        "walk_back_min",
        "lat",
        "lng",
        "accuracy_m",
        "position_source",
    }
    if require_verification:
        allowed.add("location_verified")

    err = check_unknown_fields(body, allowed)
    if err:
        return None, err

    if require_verification and body.get("location_verified") is not True:
        return None, "Confirm you have physically verified this location"

    name = clean_str(body.get("name"))
    if not name or len(name) < 3 or len(name) > 80:
        return None, "name must be between 3 and 80 characters."

    building = clean_str(body.get("building"))
    if not building or len(building) < 1 or len(building) > 80:
        return None, "building must be between 1 and 80 characters."

    floor = clean_str(body.get("floor"))
    if not floor or len(floor) < 1 or len(floor) > 30:
        return None, "floor must be between 1 and 30 characters."

    landmark = clean_str(body.get("landmark"))
    if not landmark or len(landmark) < 1 or len(landmark) > 80:
        return None, "landmark must be between 1 and 80 characters."

    description = None
    if body.get("description") is not None:
        cleaned = clean_str(body.get("description"))
        if cleaned is None:
            return None, "description must be a string."
        if len(cleaned) > 200:
            return None, "description must be 200 characters or fewer."
        description = cleaned if cleaned else None

    accessible_raw = body.get("accessible", False)
    if not isinstance(accessible_raw, bool):
        return None, "accessible must be a boolean."

    w1, err1 = _parse_optional_time(body.get("walk_to_min"), "walk_to_min")
    if err1:
        return None, err1
    c, err2 = _parse_optional_time(body.get("collect_min"), "collect_min")
    if err2:
        return None, err2
    w2, err3 = _parse_optional_time(body.get("walk_back_min"), "walk_back_min")
    if err3:
        return None, err3

    raw_lat = body.get("lat")
    raw_lng = body.get("lng")
    if raw_lat == "":
        raw_lat = None
    if raw_lng == "":
        raw_lng = None
    if (raw_lat is None) != (raw_lng is None):
        return None, "Both lat and lng must be provided together."

    lat = None
    lng = None
    accuracy_m = None
    position_source = None

    if raw_lat is not None and raw_lng is not None:
        if (
            isinstance(raw_lat, bool)
            or not isinstance(raw_lat, (int, float))
            or not math.isfinite(raw_lat)
            or raw_lat < -90
            or raw_lat > 90
        ):
            return None, "lat must be a number between -90 and 90."
        if (
            isinstance(raw_lng, bool)
            or not isinstance(raw_lng, (int, float))
            or not math.isfinite(raw_lng)
            or raw_lng < -180
            or raw_lng > 180
        ):
            return None, "lng must be a number between -180 and 180."
        lat = round(float(raw_lat), 6)
        lng = round(float(raw_lng), 6)

        raw_acc = body.get("accuracy_m")
        if raw_acc is not None and raw_acc != "":
            if (
                isinstance(raw_acc, bool)
                or not isinstance(raw_acc, (int, float))
                or not math.isfinite(raw_acc)
                or raw_acc < 0
                or raw_acc > 5000
            ):
                return None, "accuracy_m must be between 0 and 5000."
            accuracy_m = round(float(raw_acc), 2)

        raw_src = body.get("position_source")
        if raw_src is not None:
            cleaned_src = clean_str(raw_src)
            if cleaned_src not in ALLOWED_POSITION_SOURCES:
                return None, f"position_source must be one of: {', '.join(ALLOWED_POSITION_SOURCES)}."
            position_source = cleaned_src
        else:
            position_source = "typed"

    return {
        "name": name,
        "building": building,
        "floor": floor,
        "landmark": landmark,
        "description": description,
        "accessible": 1 if accessible_raw else 0,
        "walk_to_min": w1,
        "collect_min": c,
        "walk_back_min": w2,
        "lat": lat,
        "lng": lng,
        "accuracy_m": accuracy_m,
        "position_source": position_source,
        "location_verified": 1 if require_verification else None,
    }, None


def validate_lat_lng(body):
    err = check_unknown_fields(body, {"lat", "lng"})
    if err:
        return None, err
    lat = body.get("lat")
    lng = body.get("lng")
    if (
        isinstance(lat, bool)
        or not isinstance(lat, (int, float))
        or not math.isfinite(lat)
        or lat < -90
        or lat > 90
    ):
        return None, "lat must be a number between -90 and 90."
    if (
        isinstance(lng, bool)
        or not isinstance(lng, (int, float))
        or not math.isfinite(lng)
        or lng < -180
        or lng > 180
    ):
        return None, "lng must be a number between -180 and 180."
    return {"lat": float(lat), "lng": float(lng)}, None


class RateLimiter:
    def __init__(self, max_attempts, window_seconds):
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.hits = {}

    def _prune(self, key, now):
        arr = [ts for ts in self.hits.get(key, []) if now - ts < self.window_seconds]
        if arr:
            self.hits[key] = arr
        else:
            self.hits.pop(key, None)
        return arr

    def is_limited(self, key):
        return len(self._prune(key, time.monotonic())) >= self.max_attempts

    def record(self, key):
        now = time.monotonic()
        arr = self._prune(key, now)
        arr.append(now)
        self.hits[key] = arr

    def reset(self, key):
        self.hits.pop(key, None)


def sanitize_csv_cell(val):
    if val is None:
        return ""
    s = str(val)
    if s and s[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def parse_positive_int(raw):
    try:
        val = int(str(raw).strip())
        return val if val > 0 else None
    except (TypeError, ValueError):
        return None
