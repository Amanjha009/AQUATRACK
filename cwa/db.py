import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from .status import compute_display_status
from .validate import normalize_staff_phone, normalize_student_email


def now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_connection(db_path):
    os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(db_path):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS water_points (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    building TEXT NOT NULL,
                    floor TEXT NOT NULL,
                    landmark TEXT NOT NULL,
                    description TEXT,
                    status TEXT NOT NULL CHECK (status IN ('available', 'empty', 'not_verified')) DEFAULT 'not_verified',
                    status_updated_at TEXT NULL,
                    is_primary INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    location_verified INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    accessible INTEGER NOT NULL DEFAULT 0,
                    walk_to_min REAL NULL,
                    collect_min REAL NULL,
                    walk_back_min REAL NULL,
                    times_measured_at TEXT NULL,
                    lat REAL NULL,
                    lng REAL NULL,
                    accuracy_m REAL NULL,
                    position_source TEXT NULL,
                    position_set_at TEXT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK (role IN ('student', 'ground_staff', 'manager', 'admin')),
                    name TEXT NOT NULL,
                    identifier TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL,
                    last_login_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS user_sessions (
                    session_id TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS login_attempts (
                    key TEXT PRIMARY KEY,
                    fail_count INTEGER NOT NULL DEFAULT 0,
                    first_fail_at TEXT NOT NULL,
                    locked_until TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS staff_sessions (
                    token_hash TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL REFERENCES users(id),
                    station_id TEXT NULL REFERENCES water_points(id),
                    category TEXT NOT NULL CHECK (category IN ('empty', 'leakage', 'contamination', 'broken_tap', 'other')),
                    description TEXT NOT NULL,
                    lat REAL NULL,
                    lng REAL NULL,
                    accuracy_m REAL NULL,
                    status TEXT NOT NULL CHECK (status IN ('open', 'assigned', 'in_progress', 'completed_pending_review', 'resolved', 'rejected')) DEFAULT 'open',
                    assigned_to INTEGER NULL REFERENCES users(id),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaint_media (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    uploader_id INTEGER NOT NULL REFERENCES users(id),
                    kind TEXT NOT NULL CHECK (kind IN ('before', 'after')),
                    file_key TEXT NOT NULL UNIQUE,
                    mime TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL,
                    sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS complaint_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    complaint_id INTEGER NOT NULL REFERENCES complaints(id) ON DELETE CASCADE,
                    actor_id INTEGER NOT NULL REFERENCES users(id),
                    event TEXT NOT NULL,
                    note TEXT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS location_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    water_point_id TEXT NOT NULL REFERENCES water_points(id),
                    old_lat REAL NULL,
                    old_lng REAL NULL,
                    new_lat REAL NULL,
                    new_lng REAL NULL,
                    source TEXT NULL,
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    water_point_id TEXT NOT NULL REFERENCES water_points(id),
                    reported_status TEXT NOT NULL CHECK (reported_status = 'empty'),
                    note TEXT,
                    submitted_at TEXT NOT NULL,
                    verification_status TEXT NOT NULL CHECK (verification_status IN ('pending', 'confirmed', 'dismissed', 'resolved')) DEFAULT 'pending',
                    reviewed_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS status_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    water_point_id TEXT NOT NULL REFERENCES water_points(id),
                    old_status TEXT,
                    new_status TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('staff_update', 'report_confirmed', 'refilled')),
                    note TEXT
                );
                """
            )
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(water_points)").fetchall()
            }
            if "lat" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN lat REAL NULL")
            if "lng" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN lng REAL NULL")
            if "accuracy_m" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN accuracy_m REAL NULL")
            if "position_source" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN position_source TEXT NULL")
            if "position_set_at" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN position_set_at TEXT NULL")
            if "code" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN code TEXT NULL")
            if "needs_verification" not in cols:
                conn.execute("ALTER TABLE water_points ADD COLUMN needs_verification INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_water_points_code ON water_points(code) WHERE code IS NOT NULL"
            )

            ucols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(users)").fetchall()
            }
            if "phone" not in ucols:
                conn.execute("ALTER TABLE users ADD COLUMN phone TEXT NULL")
            if "email_invalid" not in ucols:
                conn.execute("ALTER TABLE users ADD COLUMN email_invalid INTEGER NOT NULL DEFAULT 0")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_phone ON users(phone) WHERE phone IS NOT NULL"
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_users_identifier_lower ON users(lower(identifier))"
            )

            # Safe migration of existing student emails and staff phones
            student_rows = conn.execute(
                "SELECT id, identifier FROM users WHERE role = 'student'"
            ).fetchall()
            for sr in student_rows:
                norm_email, err = normalize_student_email(sr["identifier"])
                if norm_email:
                    if norm_email != sr["identifier"]:
                        conn.execute(
                            "UPDATE users SET identifier = ?, email_invalid = 0 WHERE id = ?",
                            (norm_email, sr["id"]),
                        )
                else:
                    conn.execute(
                        "UPDATE users SET identifier = ?, email_invalid = 1 WHERE id = ?",
                        (str(sr["identifier"]).strip().lower(), sr["id"]),
                    )

            staff_rows = conn.execute(
                "SELECT id, identifier, phone FROM users WHERE role IN ('ground_staff', 'manager', 'admin')"
            ).fetchall()
            for st in staff_rows:
                if not st["phone"]:
                    norm_phone, _ = normalize_staff_phone(st["identifier"])
                    if norm_phone:
                        conn.execute(
                            "UPDATE users SET phone = ?, identifier = ? WHERE id = ?",
                            (norm_phone, norm_phone, st["id"]),
                        )

            _seed_primary_if_empty(conn)
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (1, ?)",
                (now_iso(),),
            )
    finally:
        conn.close()
    try:
        if os.path.exists(db_path):
            os.chmod(db_path, 0o600)
    except OSError:
        pass


def _seed_primary_if_empty(conn):
    count = conn.execute("SELECT COUNT(*) AS c FROM water_points").fetchone()["c"]
    if count == 0:
        conn.execute(
            """
            INSERT INTO water_points (
                id, name, building, floor, landmark, description,
                status, status_updated_at, is_primary, is_active,
                location_verified, is_demo, accessible,
                walk_to_min, collect_min, walk_back_min, times_measured_at, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "wp-301",
                "Water point near Classroom 301",
                "To be verified",
                "3rd floor",
                "Classroom 301",
                None,
                "not_verified",
                None,
                1,
                1,
                0,
                0,
                0,
                None,
                None,
                None,
                None,
                now_iso(),
            ),
        )


def reset_db(db_path):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM status_history")
            conn.execute("DELETE FROM reports")
            conn.execute("DELETE FROM water_points")
            _seed_primary_if_empty(conn)
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (1, ?)",
                (now_iso(),),
            )
    finally:
        conn.close()
    try:
        if os.path.exists(db_path):
            os.chmod(db_path, 0o600)
    except OSError:
        pass


def _format_point(conn, row):
    if row is None:
        return None
    pt = dict(row)
    pending_count = conn.execute(
        "SELECT COUNT(*) AS c FROM reports WHERE water_point_id = ? AND verification_status = 'pending'",
        (pt["id"],),
    ).fetchone()["c"]
    computed = compute_display_status(pt, pending_count)

    w1 = pt["walk_to_min"]
    c = pt["collect_min"]
    w2 = pt["walk_back_min"]
    trip_minutes = (
        round(float(w1) + float(c) + float(w2), 2)
        if (w1 is not None and c is not None and w2 is not None)
        else None
    )
    refill_row = conn.execute(
        "SELECT changed_at FROM status_history WHERE water_point_id = ? AND source = 'refilled' ORDER BY changed_at DESC, id DESC LIMIT 1",
        (pt["id"],),
    ).fetchone()
    last_refilled_at = refill_row["changed_at"] if refill_row else None

    show_position = (
        bool(pt["is_active"])
        and bool(pt["location_verified"])
        and pt.get("lat") is not None
        and pt.get("lng") is not None
    )

    return {
        "id": pt["id"],
        "name": pt["name"],
        "building": pt["building"],
        "floor": pt["floor"],
        "landmark": pt["landmark"],
        "description": pt["description"],
        "status": pt["status"],
        "display_status": computed["display_status"],
        "display_label": computed["display_label"],
        "status_updated_at": pt["status_updated_at"],
        "is_stale": computed["is_stale"],
        "is_primary": bool(pt["is_primary"]),
        "is_demo": bool(pt["is_demo"]),
        "location_verified": bool(pt["location_verified"]),
        "pending_report_count": computed["pending_report_count"],
        "accessible": bool(pt["accessible"]),
        "walk_to_min": w1,
        "collect_min": c,
        "walk_back_min": w2,
        "trip_minutes": trip_minutes,
        "times_measured_at": pt["times_measured_at"],
        "last_refilled_at": last_refilled_at,
        "lat": pt.get("lat") if show_position else None,
        "lng": pt.get("lng") if show_position else None,
        "accuracy_m": pt.get("accuracy_m") if show_position else None,
        "position_source": pt.get("position_source") if show_position else None,
        "position_set_at": pt.get("position_set_at") if show_position else None,
        "code": pt.get("code"),
        "needs_verification": bool(pt.get("needs_verification", 0)),
    }


def list_active_water_points(db_path):
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM water_points WHERE is_active = 1 ORDER BY is_primary DESC, name ASC"
        ).fetchall()
        return [_format_point(conn, r) for r in rows]
    finally:
        conn.close()


def get_primary_water_point(db_path):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM water_points WHERE is_active = 1 AND is_primary = 1 LIMIT 1"
        ).fetchone()
        return _format_point(conn, row)
    finally:
        conn.close()


def create_report(db_path, water_point_id, note):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT id FROM water_points WHERE id = ? AND is_active = 1",
            (water_point_id,),
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            cur = conn.execute(
                "INSERT INTO reports (water_point_id, reported_status, note, submitted_at, verification_status) VALUES (?, 'empty', ?, ?, 'pending')",
                (water_point_id, note, ts),
            )
            report_id = cur.lastrowid

        return {
            "id": report_id,
            "water_point_id": water_point_id,
            "submitted_at": ts,
            "verification_status": "pending",
        }, None
    finally:
        conn.close()


def list_public_pending_reports(db_path):
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT r.id, w.name AS water_point_name, r.submitted_at
            FROM reports r
            JOIN water_points w ON w.id = r.water_point_id
            WHERE r.verification_status = 'pending' AND w.is_active = 1
            ORDER BY r.submitted_at DESC, r.id DESC
            """
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def list_staff_reports(db_path, verification="pending"):
    conn = get_connection(db_path)
    try:
        if verification == "all":
            rows = conn.execute(
                """
                SELECT r.id, r.water_point_id, w.name AS water_point_name,
                       r.reported_status, r.note, r.submitted_at,
                       r.verification_status, r.reviewed_at
                FROM reports r
                JOIN water_points w ON w.id = r.water_point_id
                ORDER BY r.submitted_at DESC, r.id DESC
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.id, r.water_point_id, w.name AS water_point_name,
                       r.reported_status, r.note, r.submitted_at,
                       r.verification_status, r.reviewed_at
                FROM reports r
                JOIN water_points w ON w.id = r.water_point_id
                WHERE r.verification_status = 'pending'
                ORDER BY r.submitted_at DESC, r.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def confirm_report(db_path, report_id):
    conn = get_connection(db_path)
    try:
        report = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not report:
            return None, "not_found"
        if report["verification_status"] != "pending":
            return None, "conflict"

        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ?", (report["water_point_id"],)
        ).fetchone()
        ts = now_iso()

        with conn:
            conn.execute(
                "UPDATE reports SET verification_status = 'confirmed', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, report["water_point_id"]),
            )
            conn.execute(
                "UPDATE water_points SET status = 'empty', status_updated_at = ? WHERE id = ?",
                (ts, report["water_point_id"]),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note) VALUES (?, ?, 'empty', ?, 'report_confirmed', ?)",
                (
                    report["water_point_id"],
                    point["status"] if point else None,
                    ts,
                    report["note"] or f"Confirmed report #{report_id}",
                ),
            )

        updated = conn.execute(
            "SELECT * FROM water_points WHERE id = ?", (report["water_point_id"],)
        ).fetchone()
        return _format_point(conn, updated), None
    finally:
        conn.close()


def dismiss_report(db_path, report_id):
    conn = get_connection(db_path)
    try:
        report = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        if not report:
            return None, "not_found"
        if report["verification_status"] != "pending":
            return None, "conflict"

        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE reports SET verification_status = 'dismissed', reviewed_at = ? WHERE id = ?",
                (ts, report_id),
            )
        updated = conn.execute("SELECT * FROM reports WHERE id = ?", (report_id,)).fetchone()
        return dict(updated), None
    finally:
        conn.close()


def mark_refilled(db_path, wp_id):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ? AND is_active = 1", (wp_id,)
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE water_points SET status = 'available', status_updated_at = ? WHERE id = ?",
                (ts, wp_id),
            )
            conn.execute(
                "UPDATE reports SET verification_status = 'resolved', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, wp_id),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note) VALUES (?, ?, 'available', ?, 'refilled', ?)",
                (wp_id, point["status"], ts, "Marked refilled by staff"),
            )

        updated = conn.execute("SELECT * FROM water_points WHERE id = ?", (wp_id,)).fetchone()
        return _format_point(conn, updated), None
    finally:
        conn.close()


def set_point_status(db_path, wp_id, status, note):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ? AND is_active = 1", (wp_id,)
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE water_points SET status = ?, status_updated_at = ? WHERE id = ?",
                (status, ts, wp_id),
            )
            conn.execute(
                "UPDATE reports SET verification_status = 'resolved', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, wp_id),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note) VALUES (?, ?, ?, ?, 'staff_update', ?)",
                (wp_id, point["status"], status, ts, note),
            )

        updated = conn.execute("SELECT * FROM water_points WHERE id = ?", (wp_id,)).fetchone()
        return _format_point(conn, updated), None
    finally:
        conn.close()


def create_water_point(db_path, payload, is_demo=0):
    conn = get_connection(db_path)
    try:
        wp_id = f"wp-{secrets.token_hex(3)}"
        ts = now_iso()
        all_measured = (
            payload["walk_to_min"] is not None
            and payload["collect_min"] is not None
            and payload["walk_back_min"] is not None
        )
        measured_at = ts if all_measured else None

        has_pos = payload.get("lat") is not None and payload.get("lng") is not None
        pos_at = ts if has_pos else None

        with conn:
            conn.execute(
                """
                INSERT INTO water_points (
                    id, name, building, floor, landmark, description,
                    status, status_updated_at, is_primary, is_active,
                    location_verified, is_demo, accessible,
                    walk_to_min, collect_min, walk_back_min, times_measured_at,
                    lat, lng, accuracy_m, position_source, position_set_at, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'not_verified', NULL, 0, 1, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    wp_id,
                    payload["name"],
                    payload["building"],
                    payload["floor"],
                    payload["landmark"],
                    payload["description"],
                    1 if is_demo else 0,
                    payload["accessible"],
                    payload["walk_to_min"],
                    payload["collect_min"],
                    payload["walk_back_min"],
                    measured_at,
                    payload.get("lat"),
                    payload.get("lng"),
                    payload.get("accuracy_m"),
                    payload.get("position_source"),
                    pos_at,
                    ts,
                ),
            )
            if has_pos:
                conn.execute(
                    "INSERT INTO location_history (water_point_id, old_lat, old_lng, new_lat, new_lng, source, changed_at) VALUES (?, NULL, NULL, ?, ?, ?, ?)",
                    (wp_id, payload["lat"], payload["lng"], payload.get("position_source"), ts),
                )

        row = conn.execute("SELECT * FROM water_points WHERE id = ?", (wp_id,)).fetchone()
        return _format_point(conn, row)
    finally:
        conn.close()


def update_water_point(db_path, wp_id, payload):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ? AND is_active = 1", (wp_id,)
        ).fetchone()
        if not point:
            return None, "not_found"

        all_measured = (
            payload["walk_to_min"] is not None
            and payload["collect_min"] is not None
            and payload["walk_back_min"] is not None
        )
        measured_at = now_iso() if all_measured else None

        ts = now_iso()
        has_pos = payload.get("lat") is not None and payload.get("lng") is not None
        new_lat = payload.get("lat") if has_pos else point["lat"]
        new_lng = payload.get("lng") if has_pos else point["lng"]
        new_acc = payload.get("accuracy_m") if has_pos else point["accuracy_m"]
        new_src = payload.get("position_source") if has_pos else point["position_source"]
        new_pos_at = ts if has_pos else point["position_set_at"]

        with conn:
            conn.execute(
                """
                UPDATE water_points
                SET name = ?, building = ?, floor = ?, landmark = ?, description = ?,
                    accessible = ?, walk_to_min = ?, collect_min = ?, walk_back_min = ?,
                    times_measured_at = ?, lat = ?, lng = ?, accuracy_m = ?,
                    position_source = ?, position_set_at = ?
                WHERE id = ?
                """,
                (
                    payload["name"],
                    payload["building"],
                    payload["floor"],
                    payload["landmark"],
                    payload["description"],
                    payload["accessible"],
                    payload["walk_to_min"],
                    payload["collect_min"],
                    payload["walk_back_min"],
                    measured_at,
                    new_lat,
                    new_lng,
                    new_acc,
                    new_src,
                    new_pos_at,
                    wp_id,
                ),
            )
            if has_pos and (new_lat != point["lat"] or new_lng != point["lng"]):
                conn.execute(
                    "INSERT INTO location_history (water_point_id, old_lat, old_lng, new_lat, new_lng, source, changed_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (wp_id, point["lat"], point["lng"], new_lat, new_lng, new_src, ts),
                )

        updated = conn.execute("SELECT * FROM water_points WHERE id = ?", (wp_id,)).fetchone()
        return _format_point(conn, updated), None
    finally:
        conn.close()


def soft_delete_water_point(db_path, wp_id):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ? AND is_active = 1", (wp_id,)
        ).fetchone()
        if not point:
            return "not_found"
        if point["is_primary"]:
            return "forbidden_primary"
        with conn:
            conn.execute("UPDATE water_points SET is_active = 0 WHERE id = ?", (wp_id,))
        return None
    finally:
        conn.close()


def list_history(db_path, water_point_id=None):
    conn = get_connection(db_path)
    try:
        if water_point_id:
            rows = conn.execute(
                """
                SELECT h.id, h.water_point_id, w.name AS water_point_name,
                       h.old_status, h.new_status, h.changed_at, h.source, h.note
                FROM status_history h
                JOIN water_points w ON w.id = h.water_point_id
                WHERE h.water_point_id = ?
                ORDER BY h.changed_at DESC, h.id DESC
                """,
                (water_point_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT h.id, h.water_point_id, w.name AS water_point_name,
                       h.old_status, h.new_status, h.changed_at, h.source, h.note
                FROM status_history h
                JOIN water_points w ON w.id = h.water_point_id
                ORDER BY h.changed_at DESC, h.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def clear_water_point_location(db_path, wp_id):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM water_points WHERE id = ? AND is_active = 1", (wp_id,)
        ).fetchone()
        if not point:
            return None, "not_found"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE water_points SET lat = NULL, lng = NULL, accuracy_m = NULL, position_source = NULL, position_set_at = NULL WHERE id = ?",
                (wp_id,),
            )
            if point["lat"] is not None or point["lng"] is not None:
                conn.execute(
                    "INSERT INTO location_history (water_point_id, old_lat, old_lng, new_lat, new_lng, source, changed_at) VALUES (?, ?, ?, NULL, NULL, 'cleared', ?)",
                    (wp_id, point["lat"], point["lng"], ts),
                )
        updated = conn.execute("SELECT * FROM water_points WHERE id = ?", (wp_id,)).fetchone()
        return _format_point(conn, updated), None
    finally:
        conn.close()


def create_staff_session(db_path, token_hash, created_at, expires_at):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM staff_sessions WHERE expires_at <= ?", (created_at,))
            conn.execute(
                "INSERT INTO staff_sessions (token_hash, created_at, expires_at) VALUES (?, ?, ?)",
                (token_hash, created_at, expires_at),
            )
    finally:
        conn.close()


def is_staff_session_valid(db_path, token_hash, now_str):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT expires_at FROM staff_sessions WHERE token_hash = ?",
            (token_hash,),
        ).fetchone()
        if not row:
            return False
        if row["expires_at"] <= now_str:
            with conn:
                conn.execute("DELETE FROM staff_sessions WHERE token_hash = ?", (token_hash,))
            return False
        return True
    finally:
        conn.close()


# --- Users, Sessions, and Login Throttling ---


def create_user(db_path, role, name, identifier, password_hash, phone=None):
    conn = get_connection(db_path)
    try:
        norm_id = identifier.strip().lower()
        norm_phone = phone.strip() if phone else None
        existing = conn.execute(
            "SELECT id FROM users WHERE lower(identifier) = ? OR (? IS NOT NULL AND phone = ?)",
            (norm_id, norm_phone, norm_phone),
        ).fetchone()
        if existing:
            return None, "duplicate"
        ts = now_iso()
        with conn:
            cur = conn.execute(
                """
                INSERT INTO users (role, name, identifier, phone, password_hash, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, 1, ?)
                """,
                (role, name.strip(), norm_id, norm_phone, password_hash, ts),
            )
            uid = cur.lastrowid
        row = conn.execute(
            "SELECT id, role, name, identifier, phone, email_invalid, is_active, created_at, last_login_at FROM users WHERE id = ?",
            (uid,),
        ).fetchone()
        return dict(row), None
    finally:
        conn.close()


def get_user_by_identifier(db_path, identifier):
    conn = get_connection(db_path)
    try:
        norm_id = str(identifier or "").strip().lower()
        row = conn.execute(
            "SELECT * FROM users WHERE lower(identifier) = ?", (norm_id,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_user_by_phone(db_path, phone):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM users WHERE phone = ?", (phone,)
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_invalid_student_emails(db_path):
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT id, name, identifier FROM users WHERE role = 'student' AND email_invalid = 1"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_user_by_id(db_path, user_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT id, role, name, identifier, phone, email_invalid, is_active, created_at, last_login_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def list_users(db_path, role=None):
    conn = get_connection(db_path)
    try:
        if role:
            rows = conn.execute(
                "SELECT id, role, name, identifier, phone, email_invalid, is_active, created_at, last_login_at FROM users WHERE role = ? ORDER BY id ASC",
                (role,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT id, role, name, identifier, phone, email_invalid, is_active, created_at, last_login_at FROM users ORDER BY role ASC, id ASC"
            ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def set_user_active(db_path, user_id, is_active):
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE users SET is_active = ? WHERE id = ?",
                (1 if is_active else 0, user_id),
            )
        return cur.rowcount > 0
    finally:
        conn.close()


def create_user_session(db_path, session_id_hash, user_id, created_at, expires_at):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (created_at,))
            conn.execute(
                "INSERT INTO user_sessions (session_id, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (session_id_hash, user_id, created_at, expires_at),
            )
            conn.execute(
                "UPDATE users SET last_login_at = ? WHERE id = ?",
                (created_at, user_id),
            )
    finally:
        conn.close()


def get_user_by_session(db_path, session_id_hash, now_str):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT u.id, u.role, u.name, u.identifier, u.is_active, s.expires_at
            FROM user_sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.session_id = ?
            """,
            (session_id_hash,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] <= now_str or not row["is_active"]:
            with conn:
                conn.execute("DELETE FROM user_sessions WHERE session_id = ?", (session_id_hash,))
            return None
        return {
            "id": row["id"],
            "role": row["role"],
            "name": row["name"],
            "identifier": row["identifier"],
            "is_active": bool(row["is_active"]),
        }
    finally:
        conn.close()


def revoke_user_session(db_path, session_id_hash):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM user_sessions WHERE session_id = ?", (session_id_hash,))
    finally:
        conn.close()


def purge_expired_sessions(db_path, now_str):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM user_sessions WHERE expires_at <= ?", (now_str,))
    finally:
        conn.close()


def check_login_throttle(db_path, key):
    """Returns (is_locked, retry_after_seconds)."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT fail_count, first_fail_at, locked_until FROM login_attempts WHERE key = ?",
            (key,),
        ).fetchone()
        if not row or not row["locked_until"]:
            return False, 0
        now_dt = datetime.now(timezone.utc)
        locked_dt = datetime.fromisoformat(row["locked_until"].replace("Z", "+00:00"))
        if now_dt < locked_dt:
            return True, max(1, int((locked_dt - now_dt).total_seconds()))
        return False, 0
    finally:
        conn.close()


def record_login_failure(db_path, key, threshold=5, window_seconds=600):
    conn = get_connection(db_path)
    try:
        now_dt = datetime.now(timezone.utc)
        now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        row = conn.execute(
            "SELECT fail_count, first_fail_at FROM login_attempts WHERE key = ?",
            (key,),
        ).fetchone()

        if row:
            first_dt = datetime.fromisoformat(row["first_fail_at"].replace("Z", "+00:00"))
            if (now_dt - first_dt).total_seconds() > window_seconds:
                fail_count = 1
                first_str = now_str
            else:
                fail_count = row["fail_count"] + 1
                first_str = row["first_fail_at"]
        else:
            fail_count = 1
            first_str = now_str

        locked_until = None
        if fail_count >= threshold:
            lock_secs = min(60 * (2 ** (fail_count - threshold)), 3600)
            locked_until = (now_dt + timedelta(seconds=lock_secs)).strftime("%Y-%m-%dT%H:%M:%SZ")

        with conn:
            conn.execute(
                """
                INSERT INTO login_attempts (key, fail_count, first_fail_at, locked_until)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    fail_count = excluded.fail_count,
                    first_fail_at = excluded.first_fail_at,
                    locked_until = excluded.locked_until
                """,
                (key, fail_count, first_str, locked_until),
            )
    finally:
        conn.close()


def reset_login_throttle(db_path, key):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM login_attempts WHERE key = ?", (key,))
    finally:
        conn.close()


# --- Complaints, Media, and Events ---


def create_complaint(db_path, student_id, station_id, category, description, lat, lng, accuracy_m, media_items):
    conn = get_connection(db_path)
    try:
        if station_id is not None:
            station = conn.execute(
                "SELECT id FROM water_points WHERE id = ? AND is_active = 1",
                (station_id,),
            ).fetchone()
            if not station:
                return None, "station_not_found"

        ts = now_iso()
        with conn:
            cur = conn.execute(
                """
                INSERT INTO complaints (
                    student_id, station_id, category, description,
                    lat, lng, accuracy_m, status, assigned_to, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', NULL, ?, ?)
                """,
                (student_id, station_id, category, description, lat, lng, accuracy_m, ts, ts),
            )
            cid = cur.lastrowid
            for item in media_items:
                conn.execute(
                    """
                    INSERT INTO complaint_media (
                        complaint_id, uploader_id, kind, file_key, mime, size_bytes, sha256, created_at
                    ) VALUES (?, ?, 'before', ?, ?, ?, ?, ?)
                    """,
                    (cid, student_id, item["file_key"], item["mime"], item["size_bytes"], item["sha256"], ts),
                )
            conn.execute(
                """
                INSERT INTO complaint_events (complaint_id, actor_id, event, note, created_at)
                VALUES (?, ?, 'created', ?, ?)
                """,
                (cid, student_id, description[:200], ts),
            )
        return get_complaint_by_id(db_path, cid), None
    finally:
        conn.close()


def get_complaint_by_id(db_path, complaint_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT c.*, COALESCE(w.name, 'Other / unlisted location') AS station_name,
                   s.name AS student_name, s.identifier AS student_identifier,
                   g.name AS assigned_name
            FROM complaints c
            LEFT JOIN water_points w ON w.id = c.station_id
            JOIN users s ON s.id = c.student_id
            LEFT JOIN users g ON g.id = c.assigned_to
            WHERE c.id = ?
            """,
            (complaint_id,),
        ).fetchone()
        if not row:
            return None
        comp = dict(row)
        media = conn.execute(
            """
            SELECT m.*, u.name AS uploader_name
            FROM complaint_media m
            JOIN users u ON u.id = m.uploader_id
            WHERE m.complaint_id = ?
            ORDER BY m.created_at ASC, m.id ASC
            """,
            (complaint_id,),
        ).fetchall()
        events = conn.execute(
            """
            SELECT e.*, u.name AS actor_name, u.role AS actor_role
            FROM complaint_events e
            JOIN users u ON u.id = e.actor_id
            WHERE e.complaint_id = ?
            ORDER BY e.created_at ASC, e.id ASC
            """,
            (complaint_id,),
        ).fetchall()
        comp["media"] = [dict(m) for m in media]
        comp["events"] = [dict(e) for e in events]
        return comp
    finally:
        conn.close()


def list_complaints(db_path, student_id=None, assigned_to=None, status=None, station_id=None, date_prefix=None):
    conn = get_connection(db_path)
    try:
        date_like = f"{date_prefix}%" if date_prefix else None
        rows = conn.execute(
            """
            SELECT c.*, COALESCE(w.name, 'Other / unlisted location') AS station_name,
                   s.name AS student_name, s.identifier AS student_identifier,
                   g.name AS assigned_name
            FROM complaints c
            LEFT JOIN water_points w ON w.id = c.station_id
            JOIN users s ON s.id = c.student_id
            LEFT JOIN users g ON g.id = c.assigned_to
            WHERE (? IS NULL OR c.student_id = ?)
              AND (? IS NULL OR c.assigned_to = ?)
              AND (? IS NULL OR c.status = ?)
              AND (? IS NULL OR c.station_id = ?)
              AND (? IS NULL OR c.created_at LIKE ?)
            ORDER BY c.updated_at DESC, c.id DESC
            """,
            (
                student_id, student_id,
                assigned_to, assigned_to,
                status, status,
                station_id, station_id,
                date_like, date_like,
            ),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def assign_complaint(db_path, complaint_id, manager_id, ground_staff_id, note=None):
    conn = get_connection(db_path)
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not comp:
            return None, "not_found"
        staff = conn.execute(
            "SELECT id, name FROM users WHERE id = ? AND role = 'ground_staff' AND is_active = 1",
            (ground_staff_id,),
        ).fetchone()
        if not staff:
            return None, "staff_not_found"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE complaints SET assigned_to = ?, status = 'assigned', updated_at = ? WHERE id = ?",
                (ground_staff_id, ts, complaint_id),
            )
            conn.execute(
                "INSERT INTO complaint_events (complaint_id, actor_id, event, note, created_at) VALUES (?, ?, 'assigned', ?, ?)",
                (complaint_id, manager_id, note or f"Assigned to {staff['name']}", ts),
            )
        return get_complaint_by_id(db_path, complaint_id), None
    finally:
        conn.close()


def start_complaint_work(db_path, complaint_id, staff_id, note=None):
    conn = get_connection(db_path)
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not comp:
            return None, "not_found"
        if comp["assigned_to"] != staff_id:
            return None, "forbidden"
        if comp["status"] not in ("assigned", "rejected"):
            return None, "invalid_state"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE complaints SET status = 'in_progress', updated_at = ? WHERE id = ?",
                (ts, complaint_id),
            )
            conn.execute(
                "INSERT INTO complaint_events (complaint_id, actor_id, event, note, created_at) VALUES (?, ?, 'in_progress', ?, ?)",
                (complaint_id, staff_id, note or "Work started", ts),
            )
        return get_complaint_by_id(db_path, complaint_id), None
    finally:
        conn.close()


def submit_complaint_completion(db_path, complaint_id, staff_id, media_items, note=None):
    conn = get_connection(db_path)
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not comp:
            return None, "not_found"
        if comp["assigned_to"] != staff_id:
            return None, "forbidden"
        if comp["status"] not in ("assigned", "in_progress", "rejected"):
            return None, "invalid_state"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE complaints SET status = 'completed_pending_review', updated_at = ? WHERE id = ?",
                (ts, complaint_id),
            )
            for item in media_items:
                conn.execute(
                    """
                    INSERT INTO complaint_media (
                        complaint_id, uploader_id, kind, file_key, mime, size_bytes, sha256, created_at
                    ) VALUES (?, ?, 'after', ?, ?, ?, ?, ?)
                    """,
                    (complaint_id, staff_id, item["file_key"], item["mime"], item["size_bytes"], item["sha256"], ts),
                )
            conn.execute(
                "INSERT INTO complaint_events (complaint_id, actor_id, event, note, created_at) VALUES (?, ?, 'completed_pending_review', ?, ?)",
                (complaint_id, staff_id, note or "Submitted completion proof", ts),
            )
        return get_complaint_by_id(db_path, complaint_id), None
    finally:
        conn.close()


def review_complaint(db_path, complaint_id, manager_id, decision, note=None):
    if decision not in ("resolved", "rejected"):
        return None, "invalid_decision"
    conn = get_connection(db_path)
    try:
        comp = conn.execute("SELECT * FROM complaints WHERE id = ?", (complaint_id,)).fetchone()
        if not comp:
            return None, "not_found"
        if comp["status"] != "completed_pending_review":
            return None, "invalid_state"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE complaints SET status = ?, updated_at = ? WHERE id = ?",
                (decision, ts, complaint_id),
            )
            conn.execute(
                "INSERT INTO complaint_events (complaint_id, actor_id, event, note, created_at) VALUES (?, ?, ?, ?, ?)",
                (complaint_id, manager_id, decision, note or f"Marked {decision}", ts),
            )
        return get_complaint_by_id(db_path, complaint_id), None
    finally:
        conn.close()


def get_media_with_complaint(db_path, file_key):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT m.*, c.student_id, c.assigned_to
            FROM complaint_media m
            JOIN complaints c ON c.id = m.complaint_id
            WHERE m.file_key = ?
            """,
            (file_key,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def purge_closed_complaint_media(db_path, upload_dir, retention_days=30):
    """Delete stored media files for closed complaints older than retention_days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=int(retention_days))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    conn = get_connection(db_path)
    removed = 0
    try:
        rows = conn.execute(
            """
            SELECT m.id, m.file_key
            FROM complaint_media m
            JOIN complaints c ON c.id = m.complaint_id
            WHERE c.status IN ('resolved', 'rejected') AND c.updated_at <= ?
            """,
            (cutoff,),
        ).fetchall()
        with conn:
            for r in rows:
                path = os.path.join(upload_dir, r["file_key"])
                if os.path.isfile(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                conn.execute("DELETE FROM complaint_media WHERE id = ?", (r["id"],))
                removed += 1
        return removed
    finally:
        conn.close()


def confirm_water_point_verification(db_path, wp_id):
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE water_points SET needs_verification = 0 WHERE id = ? AND is_active = 1",
                (wp_id,),
            )
        return cur.rowcount > 0
    finally:
        conn.close()
