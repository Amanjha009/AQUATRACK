import math


def break_check(bucket, remaining, candidates):
    """Pure Approach B implementation matching Unit III/IV Final Pseudocode."""
    if not isinstance(bucket, str) or bucket not in ("present", "empty", "unknown"):
        raise ValueError("Invalid input")
    if (
        isinstance(remaining, bool)
        or not isinstance(remaining, (int, float))
        or not math.isfinite(remaining)
        or remaining < 0
        or remaining > 240
    ):
        raise ValueError("Invalid input")
    if not isinstance(candidates, list):
        raise ValueError("Invalid input")

    trace = []

    # BEGIN
    #   INPUT B, R, candidate_list
    #   IF B = Present THEN OUTPUT "Bucket recorded Present"; STOP
    if bucket == "present":
        return {"code": "PRESENT", "best": None, "trace": trace}

    #   IF B = Unknown THEN OUTPUT "Bucket status unknown"; STOP
    if bucket == "unknown":
        return {"code": "UNKNOWN", "best": None, "trace": trace}

    #   best = NONE
    best = None

    #   FOR each candidate:
    for candidate in candidates:
        name = candidate.get("name", "")
        available = bool(candidate.get("available"))
        accessible = bool(candidate.get("accessible"))
        w1 = candidate.get("walk_to_min")
        c = candidate.get("collect_min")
        w2 = candidate.get("walk_back_min")

        times_measured = (
            w1 is not None
            and c is not None
            and w2 is not None
            and not isinstance(w1, bool)
            and not isinstance(c, bool)
            and not isinstance(w2, bool)
        )
        trip_time = (float(w1) + float(c) + float(w2)) if times_measured else None

        if not available:
            trace.append(
                {
                    "name": name,
                    "accepted": False,
                    "trip_minutes": trip_time,
                    "reason": "not_available",
                }
            )
            continue

        if not accessible:
            trace.append(
                {
                    "name": name,
                    "accepted": False,
                    "trip_minutes": trip_time,
                    "reason": "not_accessible",
                }
            )
            continue

        if not times_measured or trip_time < 0:
            trace.append(
                {
                    "name": name,
                    "accepted": False,
                    "trip_minutes": None,
                    "reason": "time_not_measured",
                }
            )
            continue

        #     IF available = yes AND access = yes AND time >= 0 THEN
        accepted_candidate = {
            "id": candidate.get("id"),
            "name": name,
            "building": candidate.get("building"),
            "floor": candidate.get("floor"),
            "landmark": candidate.get("landmark"),
            "walk_to_min": float(w1),
            "collect_min": float(c),
            "walk_back_min": float(w2),
            "trip_minutes": round(trip_time, 2),
        }
        trace.append(
            {
                "name": name,
                "accepted": True,
                "trip_minutes": accepted_candidate["trip_minutes"],
                "reason": "ok",
            }
        )

        #       IF best = NONE OR time < best.time THEN best = candidate
        if best is None or accepted_candidate["trip_minutes"] < best["trip_minutes"]:
            best = accepted_candidate
        #       END IF
        #     END IF
    #   END FOR

    #   IF best = NONE THEN OUTPUT "No verified alternative"
    if best is None:
        return {"code": "NO_VERIFIED_ALTERNATIVE", "best": None, "trace": trace}

    #   ELSE IF best.time <= R THEN OUTPUT best.name, "Fits"
    if best["trip_minutes"] <= remaining:
        return {"code": "FITS", "best": best, "trace": trace}

    #   ELSE OUTPUT best.name, "Exceeds"
    return {"code": "EXCEEDS", "best": best, "trace": trace}
    #   END IF
    # END
