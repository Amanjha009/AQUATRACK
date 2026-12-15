import math

# Campus centre: Jain (Deemed-to-be University), Jakkasandra, Karnataka 562112
CAMPUS_CENTER_LAT = 12.64196
CAMPUS_CENTER_LNG = 77.44057
MAX_CAMPUS_RADIUS_M = 300.0


def haversine_m(lat1, lng1, lat2, lng2):
    r = 6371000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = (
        math.sin(dphi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    )
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def validate_campus_coordinates(lat, lng, accuracy_m=None):
    if lat is None or lng is None:
        return None, "Latitude and longitude are required."
    try:
        lat_f = float(lat)
        lng_f = float(lng)
    except (TypeError, ValueError):
        return None, "Latitude and longitude must be valid numbers."

    if not math.isfinite(lat_f) or lat_f < -90.0 or lat_f > 90.0:
        return None, "Latitude must be between -90 and 90."
    if not math.isfinite(lng_f) or lng_f < -180.0 or lng_f > 180.0:
        return None, "Longitude must be between -180 and 180."

    dist_m = haversine_m(lat_f, lng_f, CAMPUS_CENTER_LAT, CAMPUS_CENTER_LNG)
    if dist_m > MAX_CAMPUS_RADIUS_M:
        return None, f"Coordinates are {int(dist_m)} m from campus centre (max {int(MAX_CAMPUS_RADIUS_M)} m)."

    acc_f = None
    if accuracy_m is not None and str(accuracy_m).strip() != "":
        try:
            acc_f = float(accuracy_m)
        except (TypeError, ValueError):
            return None, "accuracy_m must be a valid number."
        if not math.isfinite(acc_f) or acc_f < 0 or acc_f > 5000:
            return None, "accuracy_m must be between 0 and 5000."
        acc_f = round(acc_f, 2)

    return {
        "lat": round(lat_f, 6),
        "lng": round(lng_f, 6),
        "accuracy_m": acc_f,
    }, None


def nearest_stations(lat, lng, water_points, limit=3):
    located = []
    for pt in water_points:
        if pt.get("lat") is not None and pt.get("lng") is not None:
            d = haversine_m(lat, lng, pt["lat"], pt["lng"])
            located.append({**pt, "distance_m": round(d, 1)})
    located.sort(key=lambda p: p["distance_m"])
    return located[:limit]
