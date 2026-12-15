from datetime import datetime, timedelta, timezone
import csv
import io
from flask import (
    Blueprint,
    Response,
    current_app,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .auth import is_valid_token, issue_token, verify_pin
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
    reset_db,
    set_point_status,
    soft_delete_water_point,
    update_water_point,
)
from .live import publish_change
from .validate import (
    RateLimiter,
    parse_positive_int,
    sanitize_csv_cell,
    validate_report,
    validate_status_update,
    validate_water_point,
)

web_bp = Blueprint("web", __name__)
IST = timezone(timedelta(hours=5, minutes=30))
_web_report_limiter = RateLimiter(max_attempts=5, window_seconds=10 * 60)
_web_login_limiter = RateLimiter(max_attempts=5, window_seconds=10 * 60)


def format_ist(iso_str):
    if not iso_str:
        return "No update recorded yet"
    try:
        dt = datetime.fromisoformat(iso_str.replace("Z", "+00:00")).astimezone(IST)
        return dt.strftime("%d %b %Y, %I:%M %p IST")
    except ValueError:
        return iso_str


def parse_floor_index(floor_str):
    s = str(floor_str or "").lower()
    if "ground" in s or s == "0":
        return 0
    digits = "".join(ch for ch in s if ch.isdigit() or ch == "-")
    try:
        return int(digits) if digits else 0
    except ValueError:
        return 0


def _derive_bucket_status(primary):
    disp = primary["display_status"]
    if disp == "available":
        return "present"
    if disp == "empty":
        return "empty"
    return "unknown"


@web_bp.route("/", methods=["GET", "POST"])
@web_bp.route("/index.html", methods=["GET", "POST"])
def home():
    db_path = current_app.config["DB_PATH"]
    primary = get_primary_water_point(db_path)
    breaks_info = get_current_break_status()

    preset = request.args.get("preset", "").strip()
    remaining_value = ""
    prefill_note = ""

    if preset in ("15", "50"):
        remaining_value = preset
        prefill_note = f"Selected timetable preset: {preset} min."
    elif breaks_info["in_break"]:
        remaining_value = str(breaks_info["minutes_left"])
        prefill_note = f"Prefilled from the timetable break ending at {breaks_info['ends_at']}. Change it if your break differs."

    bucket_override = ""
    bc_result = None
    bc_error = None

    if request.method == "POST":
        raw_rem = request.form.get("remaining_minutes", "").strip()
        remaining_value = raw_rem
        bucket_override = request.form.get("bucket_status", "").strip()
        try:
            rem_num = float(raw_rem)
            if rem_num < 0 or rem_num > 240:
                raise ValueError
        except ValueError:
            bc_error = "Enter remaining break minutes between 0 and 240."
        else:
            bucket_used = bucket_override if bucket_override in ("present", "empty", "unknown") else _derive_bucket_status(primary)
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
            res = break_check(bucket_used, rem_num, candidates)
            branch_labels = {
                "PRESENT": "Bucket recorded Present",
                "UNKNOWN": "Bucket status unknown",
                "NO_VERIFIED_ALTERNATIVE": "No verified alternative",
                "FITS": "Fits",
                "EXCEEDS": "Exceeds",
            }
            bc_result = {
                "code": res["code"],
                "bucket_used": bucket_used.capitalize(),
                "remaining": rem_num,
                "candidates_checked": len(candidates),
                "candidates_passed": sum(1 for item in res["trace"] if item["accepted"]),
                "branch_label": branch_labels.get(res["code"], res["code"]),
                "best": res["best"],
                "trace": res["trace"],
            }

    return render_template(
        "index.html",
        active_page="home",
        primary=primary,
        remaining_value=remaining_value,
        prefill_note=prefill_note,
        bucket_override=bucket_override,
        bc_result=bc_result,
        bc_error=bc_error,
        format_ist=format_ist,
    )


@web_bp.get("/find.html")
@web_bp.get("/find")
def find_water():
    db_path = current_app.config["DB_PATH"]
    primary = get_primary_water_point(db_path)
    all_points = list_active_water_points(db_path)
    non_primary = [p for p in all_points if not p["is_primary"]]

    default_filter = (
        "available"
        if primary and primary["display_status"] in ("empty", "reported_pending")
        else "all"
    )
    filter_mode = request.args.get("filter") or default_filter
    visible = (
        [p for p in non_primary if p["display_status"] == "available"]
        if filter_mode == "available"
        else non_primary
    )
    return render_template(
        "find.html",
        active_page="find",
        primary=primary,
        non_primary=non_primary,
        visible=visible,
        filter_mode=filter_mode,
        format_ist=format_ist,
    )


@web_bp.route("/report.html", methods=["GET", "POST"])
@web_bp.route("/report", methods=["GET", "POST"])
def report_page():
    db_path = current_app.config["DB_PATH"]
    points = list_active_water_points(db_path)
    selected_wp = request.args.get("wp", "").strip()
    if not selected_wp:
        prim = next((p for p in points if p["is_primary"]), None)
        selected_wp = prim["id"] if prim else ""

    note_val = ""
    success_report = None
    error_msg = None

    if request.method == "POST":
        client_key = request.remote_addr or "local"
        if _web_report_limiter.is_limited(client_key):
            error_msg = "Too many reports submitted recently. Please wait a few minutes before reporting again."
        else:
            selected_wp = request.form.get("water_point_id", "").strip()
            note_val = request.form.get("note", "")
            payload, err = validate_report({"water_point_id": selected_wp, "note": note_val})
            if err:
                error_msg = err
            else:
                rep, db_err = create_report(db_path, payload["water_point_id"], payload["note"])
                if db_err == "not_found":
                    error_msg = "Water point not found."
                else:
                    _web_report_limiter.record(client_key)
                    publish_change(payload["water_point_id"], rep["submitted_at"])
                    success_report = rep
                    note_val = ""

    pending = list_public_pending_reports(db_path)
    return render_template(
        "report.html",
        active_page="report",
        points=points,
        selected_wp=selected_wp,
        note_val=note_val,
        success_report=success_report,
        error_msg=error_msg,
        pending=pending,
        format_ist=format_ist,
    )


@web_bp.get("/about.html")
@web_bp.get("/about")
def about_page():
    return render_template("about.html", active_page="about")


@web_bp.get("/map.html")
@web_bp.get("/map")
def map_page():
    db_path = current_app.config["DB_PATH"]
    points = list_active_water_points(db_path)
    located = [p for p in points if p["lat"] is not None and p["lng"] is not None]
    floor_filter = request.args.get("floor", "all")

    floors = sorted({0, 1, 2, 3, *(parse_floor_index(p["floor"]) for p in points)})
    return render_template(
        "map.html",
        active_page="map",
        points=points,
        located=located,
        floors=floors,
        floor_filter=floor_filter,
        parse_floor_index=parse_floor_index,
        format_ist=format_ist,
    )


def _staff_authenticated():
    db_path = current_app.config["DB_PATH"]
    token = session.get("staff_token", "")
    if not token:
        return False
    if not is_valid_token(db_path, token):
        session.pop("staff_token", None)
        return False
    return True


def _parse_opt_float(raw):
    s = str(raw or "").strip()
    if not s:
        return None
    return float(s)


@web_bp.route("/staff.html", methods=["GET", "POST"])
@web_bp.route("/staff", methods=["GET", "POST"])
def staff_page():
    db_path = current_app.config["DB_PATH"]
    error_msg = None
    success_msg = None

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "login" or (not action and "pin" in request.form):
            client_key = request.remote_addr or "local"
            if _web_login_limiter.is_limited(client_key):
                error_msg = "Too many attempts. Try again in a few minutes."
            else:
                pin = request.form.get("pin", "")
                if not verify_pin(pin):
                    _web_login_limiter.record(client_key)
                    error_msg = "Incorrect PIN"
                else:
                    _web_login_limiter.reset(client_key)
                    session["staff_token"] = issue_token(db_path)["token"]
                    return redirect(url_for("web.staff_page"))

        elif action == "logout":
            session.pop("staff_token", None)
            return redirect(url_for("web.staff_page"))

        elif not _staff_authenticated():
            error_msg = "Session expired. Please sign in again."

        elif action == "confirm_report":
            rid = parse_positive_int(request.form.get("report_id"))
            if rid is None:
                error_msg = "Invalid report ID."
            else:
                pt, err = confirm_report(db_path, rid)
                if err:
                    error_msg = "Report could not be confirmed."
                else:
                    publish_change(pt["id"], pt["status_updated_at"])
                    success_msg = "Report confirmed as empty."

        elif action == "dismiss_report":
            rid = parse_positive_int(request.form.get("report_id"))
            if rid is None:
                error_msg = "Invalid report ID."
            else:
                rep, err = dismiss_report(db_path, rid)
                if err:
                    error_msg = "Report could not be dismissed."
                else:
                    publish_change(rep["water_point_id"], rep["reviewed_at"])
                    success_msg = "Report dismissed."

        elif action == "mark_refilled":
            wp_id = request.form.get("water_point_id", "")
            pt, err = mark_refilled(db_path, wp_id)
            if err:
                error_msg = "Water point not found."
            else:
                publish_change(wp_id, pt["status_updated_at"])
                success_msg = f"{pt['name']} marked Available."

        elif action == "set_status":
            wp_id = request.form.get("water_point_id", "")
            payload, err = validate_status_update(
                {"status": request.form.get("status", ""), "note": request.form.get("note", "")}
            )
            if err:
                error_msg = err
            else:
                pt, db_err = set_point_status(db_path, wp_id, payload["status"], payload["note"])
                if db_err:
                    error_msg = "Water point not found."
                else:
                    publish_change(wp_id, pt["status_updated_at"])
                    success_msg = f"Saved check for {pt['name']}."

        elif action in ("add_point", "edit_point"):
            try:
                raw_lat = request.form.get("lat", "").strip()
                raw_lng = request.form.get("lng", "").strip()
                if "," in raw_lat and not raw_lng:
                    parts = [p.strip() for p in raw_lat.split(",")]
                    if len(parts) == 2:
                        raw_lat, raw_lng = parts[0], parts[1]
                body = {
                    "name": request.form.get("name", ""),
                    "building": request.form.get("building", ""),
                    "floor": request.form.get("floor", ""),
                    "landmark": request.form.get("landmark", ""),
                    "description": request.form.get("description", ""),
                    "accessible": request.form.get("accessible") == "on",
                    "walk_to_min": _parse_opt_float(request.form.get("walk_to_min")),
                    "collect_min": _parse_opt_float(request.form.get("collect_min")),
                    "walk_back_min": _parse_opt_float(request.form.get("walk_back_min")),
                    "lat": float(raw_lat) if raw_lat else None,
                    "lng": float(raw_lng) if raw_lng else None,
                }
                if body["lat"] is not None:
                    body["position_source"] = "typed"
                if action == "add_point":
                    body["location_verified"] = request.form.get("location_verified") == "on"
            except ValueError:
                error_msg = "Invalid number in time or coordinate field."
                body = None

            if body is not None:
                payload, err = validate_water_point(
                    body, require_verification=(action == "add_point")
                )
                if err:
                    error_msg = err
                elif action == "add_point":
                    pt = create_water_point(db_path, payload)
                    publish_change(pt["id"])
                    success_msg = f"Added verified water point: {pt['name']}."
                else:
                    wp_id = request.form.get("water_point_id", "")
                    pt, db_err = update_water_point(db_path, wp_id, payload)
                    if db_err:
                        error_msg = "Water point not found."
                    else:
                        publish_change(wp_id)
                        success_msg = f"Updated details for {pt['name']}."

        elif action == "clear_location":
            wp_id = request.form.get("water_point_id", "")
            pt, db_err = clear_water_point_location(db_path, wp_id)
            if db_err:
                error_msg = "Water point not found."
            else:
                publish_change(wp_id)
                success_msg = f"Cleared location for {pt['name']}."

        elif action == "deactivate_point":
            wp_id = request.form.get("water_point_id", "")
            err = soft_delete_water_point(db_path, wp_id)
            if err == "forbidden_primary":
                error_msg = "The primary Classroom 301 water point cannot be deleted."
            elif err:
                error_msg = "Water point not found."
            else:
                publish_change(wp_id)
                success_msg = "Water point deactivated."

        elif action == "load_demo":
            existing_demo = any(
                p["is_demo"] for p in list_active_water_points(db_path)
            )
            if not existing_demo:
                demo_pt = create_water_point(
                    db_path,
                    {
                        "name": "[DEMO] 2nd Floor Cooler",
                        "building": "FET Main Block",
                        "floor": "2",
                        "landmark": "Near Lab 204",
                        "description": "Temporary sample alternative for Viva demonstration.",
                        "status": "available",
                        "accessible": True,
                        "walk_to_min": 3.0,
                        "collect_min": 1.0,
                        "walk_back_min": 3.0,
                        "location_verified": True,
                        "lat": None,
                        "lng": None,
                        "position_source": None,
                    },
                    is_demo=1,
                )
                set_point_status(db_path, demo_pt["id"], "available", "Viva demo alternative")
                publish_change(demo_pt["id"])
            set_point_status(db_path, "wp-301", "empty", "Viva demo: Classroom 301 set Empty")
            publish_change("wp-301")
            success_msg = "Loaded [DEMO] 2nd Floor Cooler (7 min round trip) and set Classroom 301 to Empty."

        elif action == "reset_clean":
            reset_db(db_path)
            publish_change("wp-301")
            success_msg = "Reset database to clean state (only Classroom 301 as Not Verified)."

    logged_in = _staff_authenticated()
    pending = list_staff_reports(db_path, "pending") if logged_in else []
    points = list_active_water_points(db_path) if logged_in else []
    history = list_history(db_path) if logged_in else []

    return render_template(
        "staff.html",
        active_page="staff",
        logged_in=logged_in,
        staff_token=session.get("staff_token", ""),
        pending=pending,
        points=points,
        history=history,
        error_msg=error_msg,
        success_msg=success_msg,
        format_ist=format_ist,
    )


@web_bp.post("/staff/logout")
def staff_logout_web():
    session.pop("staff_token", None)
    return redirect(url_for("web.staff_page"))


@web_bp.get("/staff/history.csv")
def staff_history_csv_web():
    if not _staff_authenticated():
        return redirect(url_for("web.staff_page"))
    rows = list_history(current_app.config["DB_PATH"])
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        ["id", "water_point_id", "water_point_name", "old_status", "new_status", "changed_at", "source", "note"]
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
        headers={"Content-Disposition": 'attachment; filename="campus-water-history.csv"'},
    )
