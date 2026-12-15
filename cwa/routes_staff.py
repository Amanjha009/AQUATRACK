import csv
import io
from flask import Blueprint, Response, current_app, jsonify, request

from .auth import role_required
from .db import (
    confirm_report,
    create_dispenser,
    dismiss_report,
    list_history,
    list_staff_reports,
    mark_refilled,
    set_dispenser_status,
    soft_delete_dispenser,
    update_dispenser,
    update_dispenser_pin,
)
from .live import publish_change
from .validate import (
    sanitize_csv_cell,
    validate_dispenser,
    validate_pin_coords,
    validate_status_update,
)

staff_bp = Blueprint("staff_api", __name__, url_prefix="/api/staff")


@staff_bp.get("/reports")
@role_required("manager", "admin")
def staff_reports():
    verification = "all" if request.args.get("verification") == "all" else "pending"
    return jsonify(list_staff_reports(current_app.config["DB_PATH"], verification))


@staff_bp.post("/reports/<int:report_id>/confirm")
@role_required("manager", "admin")
def staff_confirm_report(report_id):
    point, err = confirm_report(current_app.config["DB_PATH"], report_id)
    if err == "not_found":
        return jsonify({"error": "Report not found."}), 404
    if err == "conflict":
        return jsonify({"error": "Report is no longer pending."}), 400
    publish_change(point["id"], point["status_updated_at"])
    return jsonify(point)


@staff_bp.post("/reports/<int:report_id>/dismiss")
@role_required("manager", "admin")
def staff_dismiss_report(report_id):
    report, err = dismiss_report(current_app.config["DB_PATH"], report_id)
    if err == "not_found":
        return jsonify({"error": "Report not found."}), 404
    if err == "conflict":
        return jsonify({"error": "Report is no longer pending."}), 400
    publish_change(report["water_point_id"], report["reviewed_at"])
    return jsonify(report)


@staff_bp.post("/water-points/<wp_id>/refilled")
@staff_bp.post("/dispensers/<wp_id>/refilled")
@role_required("ground_staff", "manager", "admin")
def staff_mark_refilled(wp_id):
    point, err = mark_refilled(current_app.config["DB_PATH"], wp_id)
    if err == "not_found":
        return jsonify({"error": "Dispenser not found."}), 404
    publish_change(wp_id, point["status_updated_at"])
    return jsonify(point)


@staff_bp.patch("/water-points/<wp_id>/status")
@staff_bp.patch("/dispensers/<wp_id>/status")
@role_required("ground_staff", "manager", "admin")
def staff_set_status(wp_id):
    body = request.get_json(silent=False)
    payload, err = validate_status_update(body)
    if err:
        return jsonify({"error": err}), 400

    point, db_err = set_dispenser_status(
        current_app.config["DB_PATH"], wp_id, payload["status"], payload["note"]
    )
    if db_err == "not_found":
        return jsonify({"error": "Dispenser not found."}), 404
    publish_change(wp_id, point["status_updated_at"])
    return jsonify(point)


@staff_bp.post("/water-points")
@staff_bp.post("/dispensers")
@role_required("manager", "admin")
def staff_create_dispenser():
    body = request.get_json(silent=False)
    payload, err = validate_dispenser(body)
    if err:
        return jsonify({"error": err}), 400

    created = create_dispenser(current_app.config["DB_PATH"], payload)
    publish_change(created["id"])
    return jsonify(created), 201


@staff_bp.put("/water-points/<wp_id>")
@staff_bp.put("/dispensers/<wp_id>")
@role_required("manager", "admin")
def staff_update_dispenser(wp_id):
    body = request.get_json(silent=False)
    payload, err = validate_dispenser(body)
    if err:
        return jsonify({"error": err}), 400

    updated, db_err = update_dispenser(current_app.config["DB_PATH"], wp_id, payload)
    if db_err == "not_found":
        return jsonify({"error": "Dispenser not found."}), 404
    publish_change(wp_id)
    return jsonify(updated)


@staff_bp.patch("/dispensers/<wp_id>/pin")
@role_required("manager", "admin")
def staff_update_pin(wp_id):
    body = request.get_json(silent=False)
    if not isinstance(body, dict):
        return jsonify({"error": "JSON object required."}), 400
    x, y, err = validate_pin_coords(body.get("pin_x_pct"), body.get("pin_y_pct"), required=True)
    if err:
        return jsonify({"error": err}), 400
    updated, db_err = update_dispenser_pin(current_app.config["DB_PATH"], wp_id, x, y)
    if db_err == "not_found":
        return jsonify({"error": "Dispenser not found."}), 404
    publish_change(wp_id)
    return jsonify(updated)


@staff_bp.delete("/water-points/<wp_id>")
@staff_bp.delete("/dispensers/<wp_id>")
@role_required("manager", "admin")
def staff_delete_dispenser(wp_id):
    err = soft_delete_dispenser(current_app.config["DB_PATH"], wp_id)
    if err == "not_found":
        return jsonify({"error": "Dispenser not found."}), 404
    publish_change(wp_id)
    return jsonify({"ok": True})


@staff_bp.get("/history")
@role_required("manager", "admin")
def staff_history():
    wp_id = request.args.get("water_point_id") or None
    return jsonify(list_history(current_app.config["DB_PATH"], wp_id))


@staff_bp.get("/history.csv")
@role_required("manager", "admin")
def staff_history_csv():
    wp_id = request.args.get("water_point_id") or None
    rows = list_history(current_app.config["DB_PATH"], wp_id)

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "dispenser_id", "dispenser_name", "old_status", "new_status", "changed_at", "source", "note"]
    )
    for row in rows:
        writer.writerow(
            [
                sanitize_csv_cell(row["id"]),
                sanitize_csv_cell(row["water_point_id"]),
                sanitize_csv_cell(row["water_point_name"]),
                sanitize_csv_cell(row["old_status"] or ""),
                sanitize_csv_cell(row["new_status"]),
                sanitize_csv_cell(row["changed_at"]),
                sanitize_csv_cell(row["source"]),
                sanitize_csv_cell(row["note"] or ""),
            ]
        )

    return Response(
        buf.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="aquatrack-history.csv"'},
    )
