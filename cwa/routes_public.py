import json
import os
import queue
from flask import Blueprint, Response, current_app, jsonify, request, stream_with_context

from .breakcheck import break_check
from .config import get_current_break_status
from .db import (
    create_report,
    get_campus_center,
    get_primary_water_point,
    list_active_water_points,
    list_public_pending_reports,
)
from .live import publish_change, subscribe, unsubscribe
from .validate import RateLimiter, validate_break_check, validate_report

public_bp = Blueprint("public_api", __name__, url_prefix="/api")
_report_limiter = RateLimiter(max_attempts=5, window_seconds=10 * 60)


@public_bp.get("/health")
def health():
    return jsonify({"ok": True, "storage": "sqlite"})


@public_bp.get("/water-points")
def water_points():
    return jsonify(list_active_water_points(current_app.config["DB_PATH"]))


@public_bp.get("/water-points/primary")
def primary_water_point():
    primary = get_primary_water_point(current_app.config["DB_PATH"])
    if not primary:
        return jsonify({"error": "Primary water point not found."}), 404
    return jsonify(primary)


@public_bp.post("/reports")
def submit_report():
    client_key = request.remote_addr or "local"
    if _report_limiter.is_limited(client_key):
        return (
            jsonify(
                {
                    "error": "Too many reports submitted recently. Please wait a few minutes before reporting again."
                }
            ),
            429,
        )

    body = request.get_json(silent=False)
    payload, err = validate_report(body)
    if err:
        return jsonify({"error": err}), 400

    report, db_err = create_report(
        current_app.config["DB_PATH"],
        payload["water_point_id"],
        payload["note"],
    )
    if db_err == "not_found":
        return jsonify({"error": "Water point not found."}), 404

    _report_limiter.record(client_key)
    publish_change(payload["water_point_id"], report["submitted_at"])
    return jsonify(report), 201


@public_bp.get("/reports/pending")
def pending_reports():
    return jsonify(list_public_pending_reports(current_app.config["DB_PATH"]))


@public_bp.get("/breaks")
def breaks_info():
    return jsonify(get_current_break_status())


@public_bp.get("/map-config")
def map_config():
    enabled_flag = os.environ.get("ENABLE_MAP", "0").strip() == "1"
    api_key = os.environ.get("GOOGLE_MAPS_API_KEY", "").strip()
    enabled = enabled_flag and bool(api_key)
    center = get_campus_center(current_app.config["DB_PATH"]) if enabled else None
    return jsonify(
        {
            "enabled": enabled,
            "api_key": api_key if enabled else "",
            "campus_center": center,
        }
    )


@public_bp.get("/stream")
def stream_changes():
    def generate():
        q = subscribe()
        try:
            yield ": connected\n\n"
            while True:
                try:
                    event = q.get(timeout=15)
                    yield f"data: {json.dumps(event)}\n\n"
                except queue.Empty:
                    yield ": keepalive\n\n"
        finally:
            unsubscribe(q)

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@public_bp.post("/break-check")
def run_break_check():
    body = request.get_json(silent=False)
    payload, err = validate_break_check(body)
    if err:
        return jsonify({"error": err}), 400

    db_path = current_app.config["DB_PATH"]
    primary = get_primary_water_point(db_path)
    if not primary:
        return jsonify({"error": "Primary water point not found."}), 404

    bucket_used = payload["bucket_status"]
    if bucket_used is None:
        disp = primary["display_status"]
        if disp == "available":
            bucket_used = "present"
        elif disp == "empty":
            bucket_used = "empty"
        else:
            bucket_used = "unknown"

    all_points = list_active_water_points(db_path)
    candidates = [
        {
            "id": pt["id"],
            "name": pt["name"],
            "building": pt["building"],
            "floor": pt["floor"],
            "landmark": pt["landmark"],
            "available": pt["display_status"] == "available",
            "accessible": pt["accessible"],
            "walk_to_min": pt["walk_to_min"],
            "collect_min": pt["collect_min"],
            "walk_back_min": pt["walk_back_min"],
        }
        for pt in all_points
        if not pt["is_primary"] and pt["location_verified"]
    ]

    result = break_check(bucket_used, payload["remaining_minutes"], candidates)
    return jsonify(
        {
            "code": result["code"],
            "bucket_used": bucket_used,
            "remaining": payload["remaining_minutes"],
            "best": result["best"],
            "trace": result["trace"],
            "note": "Estimate only. Actual walking time may change.",
        }
    )
