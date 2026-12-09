import os
from datetime import datetime, timezone

DISPLAY_LABELS = {
    "available": "Available",
    "empty": "Empty",
    "not_verified": "Not Verified",
    "reported_pending": "Reported Empty – Awaiting Verification",
}


def get_stale_after_hours():
    raw = os.environ.get("STALE_AFTER_HOURS", "3")
    try:
        val = float(raw)
        return val if val > 0 else 3.0
    except ValueError:
        return 3.0


def compute_display_status(point, pending_report_count, now_utc=None):
    pending_count = int(pending_report_count or 0)
    display_status = "reported_pending" if pending_count > 0 else point["status"]

    is_stale = False
    updated_at = point.get("status_updated_at")
    if point["status"] in ("available", "empty") and updated_at:
        try:
            ts = datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
            now_dt = now_utc or datetime.now(timezone.utc)
            age_hours = (now_dt - ts).total_seconds() / 3600.0
            is_stale = age_hours > get_stale_after_hours()
        except ValueError:
            is_stale = False

    return {
        "display_status": display_status,
        "display_label": DISPLAY_LABELS.get(display_status, "Not Verified"),
        "is_stale": is_stale,
        "pending_report_count": pending_count,
    }
