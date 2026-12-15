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

from .auth import (
    HAS_ACCOUNT_COOKIE,
    clear_login_throttle,
    get_current_user,
    hash_password,
    is_login_throttled,
    login_required,
    login_user,
    logout_user,
    record_failed_login,
    role_required,
    set_has_account_cookie,
    validate_password_strength,
    verify_password,
)
from .breakcheck import break_check
from .config import get_current_break_status
from .db import (
    clear_water_point_location,
    confirm_report,
    confirm_water_point_verification,
    create_report,
    create_user,
    create_water_point,
    dismiss_report,
    get_primary_water_point,
    get_user_by_identifier,
    get_user_by_phone,
    list_active_water_points,
    list_complaints,
    list_history,
    list_public_pending_reports,
    list_staff_reports,
    list_users,
    mark_refilled,
    reset_db,
    set_point_status,
    set_user_active,
    soft_delete_water_point,
    update_water_point,
)
from .extensions import limiter
from .live import publish_change
from .validate import (
    RateLimiter,
    clean_str,
    is_safe_next_url,
    mask_phone,
    normalize_staff_phone,
    normalize_student_email,
    parse_positive_int,
    sanitize_csv_cell,
    validate_report,
    validate_status_update,
    validate_water_point,
)

web_bp = Blueprint("web", __name__)
IST = timezone(timedelta(hours=5, minutes=30))
_web_report_limiter = RateLimiter(max_attempts=5, window_seconds=10 * 60)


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


def _redirect_for_role(role):
    if role == "ground_staff":
        return redirect(url_for("web.admin_ground"))
    if role in ("manager", "admin"):
        return redirect(url_for("web.admin_manager"))
    return redirect(url_for("web.home"))


@web_bp.route("/signup", methods=["GET", "POST"])
@limiter.limit("10 per hour", methods=["POST"])
def signup_page():
    user = get_current_user()
    if user:
        return _redirect_for_role(user["role"])

    db_path = current_app.config["DB_PATH"]
    signup_error = None
    name_val = ""
    email_val = ""

    if request.method == "POST":
        name_val = clean_str(request.form.get("name")) or ""
        raw_email = request.form.get("identifier", "")
        email_val = str(raw_email or "").strip().lower()
        password = request.form.get("password", "")
        confirm_pw = request.form.get("confirm_password", "")
        consent = request.form.get("privacy_consent") == "on"

        norm_email, email_err = normalize_student_email(raw_email)
        if not name_val or len(name_val) < 2 or len(name_val) > 80:
            signup_error = "Name must be between 2 and 80 characters."
        elif email_err:
            signup_error = email_err
        elif not consent:
            signup_error = "Please acknowledge the privacy notice to create an account."
        elif password != confirm_pw:
            signup_error = "Passwords do not match."
        else:
            pw_err = validate_password_strength(password)
            if pw_err:
                signup_error = pw_err
            else:
                created, db_err = create_user(
                    db_path, "student", name_val, norm_email, hash_password(password)
                )
                if db_err == "duplicate":
                    signup_error = "An account with that campus email already exists."
                else:
                    login_user(db_path, created)
                    resp = redirect(url_for("web.home"))
                    return set_has_account_cookie(resp)

        return render_template(
            "signup.html",
            active_page="signup",
            signup_error=signup_error,
            name_val=name_val,
            email_val=email_val,
        ), 400

    return render_template(
        "signup.html",
        active_page="signup",
        signup_error=signup_error,
        name_val=name_val,
        email_val=email_val,
    )


@web_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("10 per 10 minutes", methods=["POST"])
def login_page():
    user = get_current_user()
    if user:
        return _redirect_for_role(user["role"])

    db_path = current_app.config["DB_PATH"]
    error_msg = None
    email_val = ""
    next_url = request.values.get("next", "")

    if request.method == "POST":
        raw_email = request.form.get("identifier", "")
        email_val = str(raw_email or "").strip().lower()
        password = request.form.get("password", "")
        ip = request.remote_addr or "local"

        norm_email, email_err = normalize_student_email(raw_email)
        throttle_key = norm_email or email_val
        throttled, wait_s = is_login_throttled(db_path, ip, throttle_key)
        if throttled:
            error_msg = f"Too many failed attempts. Try again in {wait_s} seconds."
            return render_template(
                "login.html",
                active_page="login",
                error_msg=error_msg,
                email_val=email_val,
                next_url=next_url,
            ), 429

        if email_err:
            record_failed_login(db_path, ip, throttle_key)
            return render_template(
                "login.html",
                active_page="login",
                error_msg=email_err,
                email_val=email_val,
                next_url=next_url,
            ), 400

        found = get_user_by_identifier(db_path, norm_email)
        if (
            not found
            or not found["is_active"]
            or found["role"] != "student"
            or not verify_password(found["password_hash"], password)
        ):
            record_failed_login(db_path, ip, norm_email)
            error_msg = "Invalid credentials."
            return render_template(
                "login.html",
                active_page="login",
                error_msg=error_msg,
                email_val=email_val,
                next_url=next_url,
            ), 401

        clear_login_throttle(db_path, ip, norm_email)
        login_user(db_path, found)
        dest = next_url if is_safe_next_url(next_url) else url_for("web.home")
        resp = redirect(dest)
        return set_has_account_cookie(resp)

    return render_template(
        "login.html",
        active_page="login",
        error_msg=error_msg,
        email_val=email_val,
        next_url=next_url,
    )


@web_bp.post("/logout")
@login_required
def logout_page():
    logout_user(current_app.config["DB_PATH"])
    resp = redirect(url_for("web.login_page"))
    return set_has_account_cookie(resp)


@web_bp.route("/admin/login", methods=["GET", "POST"])
@limiter.limit("10 per 10 minutes", methods=["POST"])
def admin_login():
    user = get_current_user()
    if user:
        if user["role"] == "student":
            return render_template("403.html", active_page=""), 403
        return _redirect_for_role(user["role"])

    db_path = current_app.config["DB_PATH"]
    error_msg = None
    phone_val = ""
    if request.method == "POST":
        raw_phone = request.form.get("phone", "")
        phone_val = str(raw_phone or "").strip()
        password = request.form.get("password", "")
        ip = request.remote_addr or "local"
        norm_phone, phone_err = normalize_staff_phone(raw_phone)
        throttle_key = norm_phone or phone_val

        throttled, wait_s = is_login_throttled(db_path, ip, throttle_key)
        if throttled:
            error_msg = f"Too many failed attempts. Try again in {wait_s} seconds."
            return render_template("admin_login.html", active_page="", error_msg=error_msg, phone_val=phone_val), 429

        if phone_err:
            record_failed_login(db_path, ip, throttle_key)
            return render_template(
                "admin_login.html",
                active_page="",
                error_msg="Invalid phone number or password.",
                phone_val=phone_val,
            ), 401

        found = get_user_by_phone(db_path, norm_phone) or get_user_by_identifier(db_path, norm_phone)
        if (
            not found
            or not found["is_active"]
            or found["role"] not in ("ground_staff", "manager", "admin")
            or not verify_password(found["password_hash"], password)
        ):
            record_failed_login(db_path, ip, norm_phone)
            error_msg = "Invalid phone number or password."
            return render_template("admin_login.html", active_page="", error_msg=error_msg, phone_val=phone_val), 401

        clear_login_throttle(db_path, ip, norm_phone)
        login_user(db_path, found)
        return _redirect_for_role(found["role"])

    return render_template("admin_login.html", active_page="", error_msg=error_msg, phone_val=phone_val)


@web_bp.post("/admin/logout")
@login_required
def admin_logout():
    logout_user(current_app.config["DB_PATH"])
    return redirect(url_for("web.admin_login"))


@web_bp.route("/admin/ground", methods=["GET", "POST"])
@role_required("ground_staff", "manager", "admin")
def admin_ground():
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    points = list_active_water_points(db_path)
    complaints = (
        list_complaints(db_path, assigned_to=user["id"])
        if user["role"] == "ground_staff"
        else list_complaints(db_path)
    )
    return render_template(
        "admin_ground.html",
        active_page="ground",
        points=points,
        complaints=complaints,
        format_ist=format_ist,
    )


@web_bp.route("/admin/manager", methods=["GET", "POST"])
@role_required("manager", "admin")
def admin_manager():
    db_path = current_app.config["DB_PATH"]
    status_filter = clean_str(request.args.get("status")) or ""
    station_filter = clean_str(request.args.get("station_id")) or ""
    date_filter = clean_str(request.args.get("date")) or ""

    points = list_active_water_points(db_path)
    pending = list_staff_reports(db_path, "pending")
    history = list_history(db_path)
    ground_users = list_users(db_path, role="ground_staff")
    complaints = list_complaints(
        db_path,
        status=status_filter or None,
        station_id=station_filter or None,
        date_prefix=date_filter or None,
    )
    return render_template(
        "admin_manager.html",
        active_page="manager",
        points=points,
        pending=pending,
        history=history,
        ground_users=ground_users,
        complaints=complaints,
        status_filter=status_filter,
        station_filter=station_filter,
        date_filter=date_filter,
        format_ist=format_ist,
    )


@web_bp.route("/admin/users", methods=["GET", "POST"])
@role_required("admin")
def admin_users():
    db_path = current_app.config["DB_PATH"]
    error_msg = None
    success_msg = None
    if request.method == "POST":
        action = request.form.get("action", "")
        if action == "create_user":
            name = clean_str(request.form.get("name"))
            raw_phone = request.form.get("phone", "")
            role = clean_str(request.form.get("role"))
            password = request.form.get("password", "")
            norm_phone, phone_err = normalize_staff_phone(raw_phone)
            if role not in ("ground_staff", "manager", "admin"):
                error_msg = "Role must be ground_staff, manager, or admin."
            elif not name or len(name) < 2 or len(name) > 80:
                error_msg = "Name must be between 2 and 80 characters."
            elif phone_err:
                error_msg = phone_err
            else:
                pw_err = validate_password_strength(password)
                if pw_err:
                    error_msg = pw_err
                else:
                    created, db_err = create_user(
                        db_path, role, name, norm_phone, hash_password(password), phone=norm_phone
                    )
                    if db_err == "duplicate":
                        error_msg = "A user with that phone number already exists."
                    else:
                        success_msg = f"Created {role} account for {created['name']}."
        elif action == "toggle_active":
            uid = parse_positive_int(request.form.get("user_id"))
            active = request.form.get("is_active") == "1"
            me = get_current_user()
            if uid is None:
                error_msg = "Invalid user ID."
            elif uid == me["id"] and not active:
                error_msg = "You cannot deactivate your own account."
            elif set_user_active(db_path, uid, active):
                success_msg = "Updated user status."
            else:
                error_msg = "User not found."

    users = list_users(db_path)
    return render_template(
        "admin_users.html",
        active_page="users",
        users=users,
        error_msg=error_msg,
        success_msg=success_msg,
        format_ist=format_ist,
    )


@web_bp.route("/", methods=["GET", "POST"])
@web_bp.route("/index.html", methods=["GET", "POST"])
def home():
    user = get_current_user()
    if not user:
        if request.cookies.get(HAS_ACCOUNT_COOKIE) == "1":
            return redirect(url_for("web.login_page"))
        return redirect(url_for("web.signup_page"))
    if user["role"] != "student":
        return _redirect_for_role(user["role"])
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
@login_required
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
@login_required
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
@login_required
def about_page():
    return render_template("about.html", active_page="about")


@web_bp.get("/map.html")
@web_bp.get("/map")
@login_required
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


def _parse_opt_float(raw):
    s = str(raw or "").strip()
    if not s:
        return None
    return float(s)


@web_bp.route("/staff.html", methods=["GET", "POST"])
@web_bp.route("/staff", methods=["GET", "POST"])
@role_required("manager", "admin")
def staff_page():
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    error_msg = None
    success_msg = None

    if request.method == "POST":
        action = request.form.get("action", "")

        if action == "logout":
            logout_user(db_path)
            return redirect(url_for("web.admin_login"))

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

        elif action == "confirm_verification":
            wp_id = request.form.get("water_point_id", "")
            if confirm_water_point_verification(db_path, wp_id):
                publish_change(wp_id)
                success_msg = "Confirmed water point coordinates/label."
            else:
                error_msg = "Water point not found."

        elif action == "load_demo":
            if user["role"] != "admin" or current_app.config.get("APP_ENV") == "production":
                return render_template("403.html", active_page=""), 403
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
            if user["role"] != "admin" or current_app.config.get("APP_ENV") == "production":
                return render_template("403.html", active_page=""), 403
            reset_db(db_path)
            publish_change("wp-301")
            success_msg = "Reset database to clean state (only Classroom 301 as Not Verified)."

    pending = list_staff_reports(db_path, "pending")
    points = list_active_water_points(db_path)
    history = list_history(db_path)

    return render_template(
        "staff.html",
        active_page="staff",
        logged_in=True,
        pending=pending,
        points=points,
        history=history,
        error_msg=error_msg,
        success_msg=success_msg,
        format_ist=format_ist,
    )


@web_bp.post("/staff/logout")
@role_required("manager", "admin")
def staff_logout_web():
    logout_user(current_app.config["DB_PATH"])
    return redirect(url_for("web.admin_login"))


@web_bp.get("/staff/history.csv")
@role_required("manager", "admin")
def staff_history_csv_web():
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
