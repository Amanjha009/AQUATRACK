import csv
import io

from flask import Blueprint, Response, current_app, redirect, render_template, request, session

from .auth import issue_token, is_valid_token, verify_pin
from .breakcheck import break_check
from .config import get_current_break_status
from .db import (
    clear_water_point_location,
    confirm_report,
    create_report,
    create_water_point,
    dismiss_report,
    get_primary_water_point,
    list_active_water_points,
    list_history,
    list_public_pending_reports,
    list_staff_reports,
    mark_refilled,
    set_point_status,
    soft_delete_water_point,
)
from .live import publish_change
from .validate import validate_water_point


pages_bp = Blueprint("pages", __name__)


def db_path():
    return current_app.config["DB_PATH"]


def staff_logged_in():
    token = session.get("staff_token")
    return bool(token and is_valid_token(db_path(), token))


def require_staff_session():
    if not staff_logged_in():
        return redirect("/staff.html")
    return None


def optional_float(value):
    value = (value or "").strip()
    return float(value) if value else None


@pages_bp.get("/")
def home():
    primary = get_primary_water_point(db_path())
    return render_template(
        "home.html",
        primary=primary,
        break_status=get_current_break_status(),
    )


@pages_bp.post("/")
def run_break_check():
    primary = get_primary_water_point(db_path())
    try:
        remaining = float(request.form.get("remaining_minutes", ""))
        if remaining < 0 or remaining > 240:
            raise ValueError
    except (TypeError, ValueError):
        return render_template(
            "home.html",
            primary=primary,
            break_status=get_current_break_status(),
            flash_message="Remaining minutes must be a number from 0 to 240.",
            flash_type="error",
        ), 400

    bucket = request.form.get("bucket_status") or None
    if bucket is None:
        if primary["display_status"] == "available":
            bucket = "present"
        elif primary["display_status"] == "empty":
            bucket = "empty"
        else:
            bucket = "unknown"

    all_points = list_active_water_points(db_path())
    candidates = [
        {
            "id": point["id"],
            "name": point["name"],
            "building": point["building"],
            "floor": point["floor"],
            "landmark": point["landmark"],
            "available": point["display_status"] == "available",
            "accessible": point["accessible"],
            "walk_to_min": point["walk_to_min"],
            "collect_min": point["collect_min"],
            "walk_back_min": point["walk_back_min"],
        }
        for point in all_points
        if not point["is_primary"] and point["location_verified"]
    ]
    result = break_check(bucket, remaining, candidates)
    return render_template(
        "home.html",
        primary=primary,
        break_status=get_current_break_status(),
        break_result=result,
        remaining=remaining,
        bucket=bucket,
    )


@pages_bp.get("/find.html")
def find_water():
    points = list_active_water_points(db_path())
    primary = get_primary_water_point(db_path())
    show_available = request.args.get("filter") == "available"
    return render_template(
        "find.html",
        points=points,
        primary=primary,
        show_available=show_available,
    )


@pages_bp.route("/report.html", methods=["GET", "POST"])
def report_page():
    points = list_active_water_points(db_path())
    pending = list_public_pending_reports(db_path())
    result = None
    if request.method == "POST":
        water_point_id = (request.form.get("water_point_id") or "").strip()
        note = (request.form.get("note") or "").strip() or None
        if not water_point_id:
            result = ("error", "Please select a water point.")
        elif note is not None and len(note) > 200:
            result = ("error", "Short note must be 200 characters or fewer.")
        else:
            report, err = create_report(db_path(), water_point_id, note)
            if err == "not_found":
                result = ("error", "Water point not found.")
            else:
                publish_change(water_point_id, report["submitted_at"])
                result = ("success", f"Report #{report['id']} submitted. Status: awaiting staff verification.")
                pending = list_public_pending_reports(db_path())
    return render_template("report.html", points=points, pending=pending, result=result)


@pages_bp.get("/about.html")
def about():
    return render_template("about.html")


@pages_bp.get("/map.html")
def map_page():
    points = [
        point
        for point in list_active_water_points(db_path())
        if point["location_verified"] and point["lat"] is not None and point["lng"] is not None
    ]
    return render_template("map.html", points=points)


@pages_bp.route("/staff.html", methods=["GET", "POST"])
def staff_page():
    if request.method == "POST":
        pin = (request.form.get("pin") or "").strip()
        if not verify_pin(pin):
            return render_template(
                "staff.html",
                logged_in=False,
                result=("error", "Incorrect PIN."),
            ), 401
        session["staff_token"] = issue_token(db_path())["token"]
        return redirect("/staff.html")

    if not staff_logged_in():
        return render_template("staff.html", logged_in=False)

    return render_staff_dashboard(None)


def render_staff_dashboard(result):
    return render_template(
        "staff.html",
        logged_in=True,
        reports=list_staff_reports(db_path(), "pending"),
        points=list_active_water_points(db_path()),
        history=list_history(db_path()),
        result=result,
    )


@pages_bp.post("/staff/logout")
def staff_logout():
    session.pop("staff_token", None)
    return redirect("/staff.html")


@pages_bp.post("/staff/reports/<int:report_id>/confirm")
def staff_confirm_report(report_id):
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response
    point, err = confirm_report(db_path(), report_id)
    if err:
        return render_staff_dashboard(("error", "Report not found or no longer pending.")), 400
    publish_change(point["id"], point["status_updated_at"])
    return render_staff_dashboard(("success", f"Report #{report_id} confirmed as empty."))


@pages_bp.post("/staff/reports/<int:report_id>/dismiss")
def staff_dismiss_report(report_id):
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response
    report, err = dismiss_report(db_path(), report_id)
    if err:
        return render_staff_dashboard(("error", "Report not found or no longer pending.")), 400
    publish_change(report["water_point_id"], report["reviewed_at"])
    return render_staff_dashboard(("success", f"Report #{report_id} dismissed."))


@pages_bp.post("/staff/water-points/<wp_id>/refilled")
def staff_refilled(wp_id):
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response
    point, err = mark_refilled(db_path(), wp_id)
    if err:
        return render_staff_dashboard(("error", "Water point not found.")), 404
    publish_change(wp_id, point["status_updated_at"])
    return render_staff_dashboard(("success", f"{point['name']} marked available."))


@pages_bp.post("/staff/water-points/<wp_id>/status")
def staff_status(wp_id):
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response
    status = (request.form.get("status") or "").strip()
    note = (request.form.get("note") or "").strip() or None
    point, err = set_point_status(db_path(), wp_id, status, note)
    if err:
        return render_staff_dashboard(("error", "Invalid status or water point.")), 400
    publish_change(wp_id, point["status_updated_at"])
    return render_staff_dashboard(("success", f"Saved status for {point['name']}."))


@pages_bp.post("/staff/water-points")
def staff_add_water_point():
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response
    try:
        lat = optional_float(request.form.get("lat"))
        lng = optional_float(request.form.get("lng"))
        payload = {
            "name": request.form.get("name"),
            "building": request.form.get("building"),
            "floor": request.form.get("floor"),
            "landmark": request.form.get("landmark"),
            "description": request.form.get("description") or None,
            "accessible": request.form.get("accessible") == "on",
            "walk_to_min": optional_float(request.form.get("walk_to_min")),
            "collect_min": optional_float(request.form.get("collect_min")),
            "walk_back_min": optional_float(request.form.get("walk_back_min")),
            "lat": lat,
            "lng": lng,
            "accuracy_m": optional_float(request.form.get("accuracy_m")),
            "position_source": request.form.get("position_source") or None,
            "location_verified": request.form.get("location_verified") == "on",
        }
    except (TypeError, ValueError):
        return render_staff_dashboard(("error", "One or more numeric values are invalid.")), 400

    payload, err = validate_water_point(payload, require_verification=True)
    if err:
        return render_staff_dashboard(("error", err)), 400

    created = create_water_point(db_path(), payload)
    publish_change(created["id"])
    return render_staff_dashboard(("success", f"Added verified water point {created['name']}."))


@pages_bp.get("/staff/history.csv")
def staff_history_csv_page():
    redirect_response = require_staff_session()
    if redirect_response:
        return redirect_response

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(
        [
            "id",
            "water_point_id",
            "water_point_name",
            "old_status",
            "new_status",
            "changed_at",
            "source",
            "note",
        ]
    )
    for row in list_history(db_path()):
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
        output.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="campus-water-history.csv"'},
    )
