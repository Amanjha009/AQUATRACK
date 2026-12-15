import os
from flask import (
    Blueprint,
    abort,
    current_app,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from werkzeug.utils import safe_join

from .auth import get_current_user, login_required, role_required
from .db import (
    assign_complaint,
    create_complaint,
    floor_label_text,
    get_complaint_by_id,
    get_media_with_complaint,
    list_active_dispensers,
    list_complaints,
    list_users,
    review_complaint,
    start_complaint_work,
    submit_complaint_completion,
)
from .extensions import _user_or_ip_key, limiter
from .geo import nearest_stations, validate_campus_coordinates
from .routes_web import format_ist
from .uploads import process_and_save_images
from .validate import clean_str, parse_positive_int

complaints_bp = Blueprint("complaints", __name__)

ALLOWED_CATEGORIES = (
    "empty",
    "leakage",
    "water_quality",
    "broken_tap",
    "missing_moved",
    "other",
)


def _group_dispensers_by_floor(dispensers):
    groups = []
    for fl in range(5):
        items = [d for d in dispensers if d.get("floor") == fl]
        if items:
            groups.append({"label": floor_label_text(fl), "points": items})
    return groups


def _can_view_complaint(user, comp):
    if user["role"] in ("manager", "admin"):
        return True
    if user["role"] == "student":
        return comp["student_id"] == user["id"]
    if user["role"] == "ground_staff":
        return comp["assigned_to"] == user["id"]
    return False


@complaints_bp.get("/complaints")
@login_required
def complaints_list():
    user = get_current_user()
    if user["role"] == "ground_staff":
        return redirect(url_for("web.admin_ground"))
    if user["role"] in ("manager", "admin"):
        return redirect(url_for("web.admin_manager"))

    db_path = current_app.config["DB_PATH"]
    items = list_complaints(db_path, student_id=user["id"])
    return render_template(
        "complaints_list.html",
        active_page="complaints",
        complaints=items,
        format_ist=format_ist,
    )


@complaints_bp.route("/complaints/new", methods=["GET", "POST"])
@role_required("student")
@limiter.limit("5 per hour", key_func=_user_or_ip_key, methods=["POST"])
def complaint_new():
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    points = list_active_dispensers(db_path, placed_only=True)
    floor_groups = _group_dispensers_by_floor(points)
    error_msg = None

    raw_lat = request.values.get("lat", "").strip()
    raw_lng = request.values.get("lng", "").strip()
    raw_acc = request.values.get("accuracy_m", "").strip()
    selected_station = (
        request.values.get("station_id", "").strip()
        or request.values.get("dispenser_id", "").strip()
    )
    selected_category = request.values.get("category", "empty").strip()
    desc_val = request.values.get("description", "")
    suggested_loc_val = request.values.get("suggested_location", "")

    suggested = []
    if raw_lat and raw_lng:
        coords_ok, coord_err = validate_campus_coordinates(raw_lat, raw_lng, raw_acc)
        if coords_ok:
            suggested = nearest_stations(coords_ok["lat"], coords_ok["lng"], points, limit=3)
            if not selected_station and suggested and request.method == "GET":
                selected_station = suggested[0]["id"]
        elif request.method == "GET":
            error_msg = coord_err

    if request.method == "POST":
        station_id = clean_str(request.form.get("station_id")) or ""
        category = clean_str(request.form.get("category")) or ""
        description = clean_str(request.form.get("description")) or ""
        suggested_location = clean_str(request.form.get("suggested_location")) or ""
        selected_station = station_id
        selected_category = category
        desc_val = description
        suggested_loc_val = suggested_location

        is_other = station_id == "__other__"
        station = None if is_other else next((p for p in points if p["id"] == station_id), None)

        if not is_other and not station:
            error_msg = "Please select a valid dispenser."
        elif is_other and (len(suggested_location) < 3 or len(suggested_location) > 120):
            error_msg = "Please enter the floor and room/location (3–120 characters)."
        elif category not in ALLOWED_CATEGORIES:
            error_msg = "Please select a valid complaint category."
        elif len(description) < 5 or len(description) > 500:
            error_msg = "Description must be between 5 and 500 characters."
        else:
            coord_err = None
            if station is not None:
                # Ignore client-sent coordinates for a known dispenser; use stored coordinates
                coords = {
                    "lat": station.get("lat"),
                    "lng": station.get("lng"),
                    "accuracy_m": station.get("accuracy_m"),
                }
            elif raw_lat or raw_lng:
                coords, coord_err = validate_campus_coordinates(raw_lat, raw_lng, raw_acc)
            else:
                # GPS is optional; never block "Dispenser not listed" if coordinates are unavailable
                coords = {"lat": None, "lng": None, "accuracy_m": None}

            if coord_err:
                error_msg = coord_err
            else:
                media_items, up_err = process_and_save_images(
                    request.files.getlist("photos"),
                    current_app.config["UPLOAD_DIR"],
                    min_files=0 if is_other else 1,
                    max_files=3,
                )
                if up_err:
                    error_msg = up_err
                else:
                    comp, db_err = create_complaint(
                        db_path,
                        user["id"],
                        None if is_other else station_id,
                        category,
                        description,
                        coords["lat"],
                        coords["lng"],
                        coords["accuracy_m"],
                        media_items,
                        suggested_location=suggested_location if is_other else None,
                    )
                    if db_err:
                        error_msg = "Could not save complaint."
                    else:
                        return redirect(url_for("complaints.complaint_detail", complaint_id=comp["id"]))

        return render_template(
            "complaint_new.html",
            active_page="complaints",
            points=points,
            floor_groups=floor_groups,
            suggested=suggested,
            selected_station=selected_station,
            selected_category=selected_category,
            desc_val=desc_val,
            suggested_loc_val=suggested_loc_val,
            lat=raw_lat,
            lng=raw_lng,
            accuracy_m=raw_acc,
            error_msg=error_msg,
        ), 400

    return render_template(
        "complaint_new.html",
        active_page="complaints",
        points=points,
        floor_groups=floor_groups,
        suggested=suggested,
        selected_station=selected_station,
        selected_category=selected_category,
        desc_val=desc_val,
        suggested_loc_val=suggested_loc_val,
        lat=raw_lat,
        lng=raw_lng,
        accuracy_m=raw_acc,
        error_msg=error_msg,
    )


@complaints_bp.get("/complaints/<int:complaint_id>")
@login_required
def complaint_detail(complaint_id):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    comp = get_complaint_by_id(db_path, complaint_id)
    if not comp:
        abort(404)
    if not _can_view_complaint(user, comp):
        return render_template("403.html", active_page=""), 403

    ground_users = list_users(db_path, role="ground_staff") if user["role"] in ("manager", "admin") else []
    before_media = [m for m in comp["media"] if m["kind"] == "before"]
    after_media = [m for m in comp["media"] if m["kind"] == "after"]

    return render_template(
        "complaint_detail.html",
        active_page="complaints",
        comp=comp,
        before_media=before_media,
        after_media=after_media,
        ground_users=ground_users,
        format_ist=format_ist,
        error_msg=request.args.get("err"),
        success_msg=request.args.get("ok"),
    )


@complaints_bp.post("/complaints/<int:complaint_id>/assign")
@role_required("manager", "admin")
def complaint_assign(complaint_id):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    staff_id = parse_positive_int(request.form.get("ground_staff_id"))
    note = clean_str(request.form.get("note"))
    if staff_id is None:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err="Select a valid ground staff member."))

    _, err = assign_complaint(db_path, complaint_id, user["id"], staff_id, note)
    if err == "not_found":
        abort(404)
    if err:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err="Could not assign complaint."))
    return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, ok="Complaint assigned."))


@complaints_bp.post("/complaints/<int:complaint_id>/start")
@role_required("ground_staff")
def complaint_start(complaint_id):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    note = clean_str(request.form.get("note"))
    _, err = start_complaint_work(db_path, complaint_id, user["id"], note)
    if err == "not_found":
        abort(404)
    if err == "forbidden":
        return render_template("403.html", active_page=""), 403
    if err:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err="Cannot start work in current state."))
    return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, ok="Marked in progress."))


@complaints_bp.post("/complaints/<int:complaint_id>/complete")
@role_required("ground_staff")
@limiter.limit("10 per hour", key_func=_user_or_ip_key, methods=["POST"])
def complaint_complete(complaint_id):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    comp = get_complaint_by_id(db_path, complaint_id)
    if not comp:
        abort(404)
    if comp["assigned_to"] != user["id"]:
        return render_template("403.html", active_page=""), 403

    note = clean_str(request.form.get("note"))
    media_items, up_err = process_and_save_images(
        request.files.getlist("photos"),
        current_app.config["UPLOAD_DIR"],
        min_files=1,
        max_files=3,
    )
    if up_err:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err=up_err))

    _, err = submit_complaint_completion(db_path, complaint_id, user["id"], media_items, note)
    if err:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err="Could not submit completion proof."))
    return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, ok="Completion proof submitted for manager review."))


@complaints_bp.post("/complaints/<int:complaint_id>/review")
@role_required("manager", "admin")
def complaint_review(complaint_id):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    decision = clean_str(request.form.get("decision"))
    note = clean_str(request.form.get("note"))
    _, err = review_complaint(db_path, complaint_id, user["id"], decision, note)
    if err == "not_found":
        abort(404)
    if err:
        return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, err="Could not update review decision."))
    return redirect(url_for("complaints.complaint_detail", complaint_id=complaint_id, ok=f"Complaint marked {decision}."))


@complaints_bp.get("/media/<file_key>")
@login_required
def serve_media(file_key):
    db_path = current_app.config["DB_PATH"]
    user = get_current_user()
    media = get_media_with_complaint(db_path, file_key)
    if not media:
        abort(404)

    if not _can_view_complaint(user, media):
        return render_template("403.html", active_page=""), 403

    upload_dir = current_app.config["UPLOAD_DIR"]
    safe_path = safe_join(upload_dir, media["file_key"])
    if not safe_path or not os.path.isfile(safe_path):
        abort(404)

    resp = make_response(send_from_directory(upload_dir, media["file_key"], mimetype=media["mime"]))
    resp.headers["Content-Disposition"] = "inline"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp
