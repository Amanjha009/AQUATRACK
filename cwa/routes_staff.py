import csv
import io
from flask import Blueprint, Response, current_app, jsonify, request

from .auth import issue_token, require_staff, verify_pin
from .live import publish_change
from .db import (
    confirm_report,
    create_water_point,
    dismiss_report,
    list_history,
    list_staff_reports,
    mark_refilled,
    set_campus_center,
    set_point_location,
    set_point_status,
    soft_delete_water_point,
    update_water_point,
)
from .validate import (
    RateLimiter,
    validate_lat_lng,
    validate_pin,
    validate_status_update,
    validate_water_point,
)

staff_bp = Blueprint("staff_api", __name__, url_prefix="/api/staff")
_login_limiter = RateLimiter(max_attempts=5, window_seconds=10 * 60)


@staff_bp.post("/login")
def login():
    client_key = request.remote_addr or "local"
    if _login_limiter.is_limited(client_key):
        return (
            jsonify({"error": "Too many failed login attempts. Please wait 10 minutes."}),
            429,
        )

    body = request.get_json(silent=False)
    payload, err = validate_pin(body)
    if err:
        return jsonify({"error": err}), 400

    if not verify_pin(payload["pin"]):
        _login_limiter.record(client_key)
        return jsonify({"error": "Incorrect staff PIN."}), 401

    _login_limiter.reset(client_key)
    return jsonify(issue_token())


@staff_bp.get("/reports")
@require_staff
def staff_reports():
    verification = "all" if request.args.get("verification") == "all" else "pending"
    return jsonify(list_staff_reports(current_app.config["DB_PATH"], verification))


@staff_bp.post("/reports/<int:report_id>/confirm")
@require_staff
def staff_confirm_report(report_id):
    point, err = confirm_report(current_app.config["DB_PATH"], report_id)
    if err == "not_found":
        return jsonify({"error": "Report not found."}), 404
    if err == "conflict":
        return jsonify({"error": "Report is no longer pending."}), 400
    publish_change(point["id"], point["status_updated_at"])
    return jsonify(point)


@staff_bp.post("/reports/<int:report_id>/dismiss")
@require_staff
def staff_dismiss_report(report_id):
    report, err = dismiss_report(current_app.config["DB_PATH"], report_id)
    if err == "not_found":
        return jsonify({"error": "Report not found."}), 404
    if err == "conflict":
        return jsonify({"error": "Report is no longer pending."}), 400
    publish_change(report["water_point_id"], report["reviewed_at"])
    return jsonify(report)


@staff_bp.post("/water-points/<wp_id>/refilled")
@require_staff
def staff_mark_refilled(wp_id):
    point, err = mark_refilled(current_app.config["DB_PATH"], wp_id)
    if err == "not_found":
        return jsonify({"error": "Water point not found."}), 404
    publish_change(wp_id, point["status_updated_at"])
    return jsonify(point)


@staff_bp.patch("/water-points/<wp_id>/status")
@require_staff
def staff_set_status(wp_id):
    body = request.get_json(silent=False)
    payload, err = validate_status_update(body)
    if err:
        return jsonify({"error": err}), 400

    point, db_err = set_point_status(
        current_app.config["DB_PATH"], wp_id, payload["status"], payload["note"]
    )
    if db_err == "not_found":
        return jsonify({"error": "Water point not found."}), 404
    publish_change(wp_id, point["status_updated_at"])
    return jsonify(point)


@staff_bp.post("/water-points")
@require_staff
def staff_create_water_point():
    body = request.get_json(silent=False)
    payload, err = validate_water_point(body, require_verification=True)
    if err:
        return jsonify({"error": err}), 400

    created = create_water_point(current_app.config["DB_PATH"], payload)
    publish_change(created["id"])
    return jsonify(created), 201


@staff_bp.put("/water-points/<wp_id>")
@require_staff
def staff_update_water_point(wp_id):
    body = request.get_json(silent=False)
    payload, err = validate_water_point(body, require_verification=False)
    if err:
        return jsonify({"error": err}), 400

    updated, db_err = update_water_point(current_app.config["DB_PATH"], wp_id, payload)
    if db_err == "not_found":
        return jsonify({"error": "Water point not found."}), 404
    publish_change(wp_id)
    return jsonify(updated)


@staff_bp.delete("/water-points/<wp_id>")
@require_staff
def staff_delete_water_point(wp_id):
    err = soft_delete_water_point(current_app.config["DB_PATH"], wp_id)
    if err == "not_found":
        return jsonify({"error": "Water point not found."}), 404
    if err == "forbidden_primary":
        return jsonify({"error": "The primary Classroom 301 water point cannot be deleted."}), 400
    publish_change(wp_id)
    return jsonify({"ok": True})


@staff_bp.patch("/water-points/<wp_id>/location")
@require_staff
def staff_set_location(wp_id):
    body = request.get_json(silent=False)
    payload, err = validate_lat_lng(body)
    if err:
        return jsonify({"error": err}), 400
    point, db_err = set_point_location(
        current_app.config["DB_PATH"], wp_id, payload["lat"], payload["lng"]
    )
    if db_err == "not_found":
        return jsonify({"error": "Water point not found."}), 404
    publish_change(wp_id)
    return jsonify(point)


@staff_bp.put("/campus-center")
@require_staff
def staff_set_campus_center():
    body = request.get_json(silent=False)
    payload, err = validate_lat_lng(body)
    if err:
        return jsonify({"error": err}), 400
    center = set_campus_center(
        current_app.config["DB_PATH"], payload["lat"], payload["lng"]
    )
    return jsonify(center)


@staff_bp.get("/history")
@require_staff
def staff_history():
    wp_id = request.args.get("water_point_id") or None
    return jsonify(list_history(current_app.config["DB_PATH"], wp_id))


@staff_bp.get("/history.csv")
@require_staff
def staff_history_csv():
    wp_id = request.args.get("water_point_id") or None
    rows = list_history(current_app.config["DB_PATH"], wp_id)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "water_point_id", "water_point_name", "old_status", "new_status", "changed_at", "source", "note"]
    )
    for row in rows:
        writer.writerow(
            [
                row["id"],
                row["water_point_id"],
                row["water_point_name"],
                row["old_status"] or "",
                row["new_status"],
                row["changed_at"],
                row["source"],
                row["note"] or "",
            ]
        )

    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="campus-water-history.csv"'},
    )
