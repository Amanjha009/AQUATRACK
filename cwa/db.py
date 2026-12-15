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


def _parse_legacy_floor(floor_str):
    s = str(floor_str or "").strip().lower()
    if not s or s == "other":
        return None
    if "ground" in s or s == "0":
        return 0
    for ch in s:
        if ch.isdigit() and 0 <= int(ch) <= 4:
            return int(ch)
    return None


def _migrate_water_points_to_dispensers(conn):
    """Safely migrate legacy water_points schema to dispensers while preserving users, complaints, and media."""
    has_wp = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='water_points'"
    ).fetchone()
    has_disp = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='dispensers'"
    ).fetchone()
    if not has_wp or has_disp:
        return

    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        """
        CREATE TABLE dispensers (
            id TEXT PRIMARY KEY,
            code TEXT UNIQUE,
            floor INTEGER NULL CHECK (floor IS NULL OR (floor >= 0 AND floor <= 4)),
            block TEXT NOT NULL DEFAULT '',
            room_no TEXT NOT NULL DEFAULT '',
            room_label TEXT NOT NULL DEFAULT '',
            description TEXT,
            lat REAL NULL,
            lng REAL NULL,
            accuracy_m REAL NULL,
            pin_x_pct REAL NULL,
            pin_y_pct REAL NULL,
            status TEXT NOT NULL CHECK (status IN ('available', 'empty', 'not_verified')) DEFAULT 'not_verified',
            status_updated_at TEXT NULL,
            needs_verification INTEGER NOT NULL DEFAULT 0,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL
        );
        """
    )

    wp_cols = {r["name"] for r in conn.execute("PRAGMA table_info(water_points)").fetchall()}
    rows = conn.execute("SELECT * FROM water_points").fetchall()
    for r in rows:
        rd = dict(r)
        if rd["id"] == "wp-301" or rd.get("is_primary"):
            continue
        floor_int = _parse_legacy_floor(rd.get("floor"))
        code = rd.get("code") if "code" in wp_cols else None
        needs_ver = int(rd.get("needs_verification", 0)) if "needs_verification" in wp_cols else 0
        conn.execute(
            """
            INSERT OR IGNORE INTO dispensers (
                id, code, floor, block, room_no, room_label, description,
                lat, lng, accuracy_m, pin_x_pct, pin_y_pct,
                status, status_updated_at, needs_verification, is_active, created_at
            ) VALUES (?, ?, ?, '', ?, ?, ?, ?, ?, ?, NULL, NULL, ?, ?, ?, ?, ?)
            """,
            (
                rd["id"],
                code,
                floor_int,
                str(rd.get("landmark") or "")[:30],
                str(rd.get("name") or "")[:80],
                rd.get("description"),
                rd.get("lat"),
                rd.get("lng"),
                rd.get("accuracy_m"),
                rd.get("status") or "not_verified",
                rd.get("status_updated_at"),
                needs_ver,
                int(rd.get("is_active", 1)),
                rd.get("created_at") or now_iso(),
            ),
        )

    if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='complaints'").fetchone():
        conn.executescript(
            """
            CREATE TABLE complaints_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL REFERENCES users(id),
                station_id TEXT NULL REFERENCES dispensers(id),
                suggested_location TEXT NULL,
                category TEXT NOT NULL CHECK (category IN ('empty', 'leakage', 'contamination', 'water_quality', 'broken_tap', 'missing_moved', 'other')),
                description TEXT NOT NULL,
                lat REAL NULL,
                lng REAL NULL,
                accuracy_m REAL NULL,
                status TEXT NOT NULL CHECK (status IN ('open', 'assigned', 'in_progress', 'completed_pending_review', 'resolved', 'rejected')) DEFAULT 'open',
                assigned_to INTEGER NULL REFERENCES users(id),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO complaints_new SELECT id, student_id, CASE WHEN station_id = 'wp-301' THEN NULL ELSE station_id END, NULL, category, description, lat, lng, accuracy_m, status, assigned_to, created_at, updated_at FROM complaints;
            DROP TABLE complaints;
            ALTER TABLE complaints_new RENAME TO complaints;
            """
        )
    if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reports'").fetchone():
        conn.executescript(
            """
            CREATE TABLE reports_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                reported_status TEXT NOT NULL CHECK (reported_status = 'empty'),
                note TEXT,
                submitted_at TEXT NOT NULL,
                verification_status TEXT NOT NULL CHECK (verification_status IN ('pending', 'confirmed', 'dismissed', 'resolved')) DEFAULT 'pending',
                reviewed_at TEXT NULL
            );
            INSERT INTO reports_new SELECT id, water_point_id, reported_status, note, submitted_at, verification_status, reviewed_at FROM reports WHERE water_point_id IN (SELECT id FROM dispensers);
            DROP TABLE reports;
            ALTER TABLE reports_new RENAME TO reports;
            """
        )
    if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='status_history'").fetchone():
        conn.executescript(
            """
            CREATE TABLE status_history_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                old_status TEXT,
                new_status TEXT NOT NULL,
                changed_at TEXT NOT NULL,
                source TEXT NOT NULL CHECK (source IN ('staff_update', 'report_confirmed', 'refilled')),
                note TEXT
            );
            INSERT INTO status_history_new SELECT id, water_point_id, old_status, new_status, changed_at, source, note FROM status_history WHERE water_point_id IN (SELECT id FROM dispensers);
            DROP TABLE status_history;
            ALTER TABLE status_history_new RENAME TO status_history;
            """
        )
    if conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='location_history'").fetchone():
        conn.executescript(
            """
            CREATE TABLE location_history_new (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                old_lat REAL NULL,
                old_lng REAL NULL,
                new_lat REAL NULL,
                new_lng REAL NULL,
                source TEXT NULL,
                changed_at TEXT NOT NULL
            );
            INSERT INTO location_history_new SELECT id, water_point_id, old_lat, old_lng, new_lat, new_lng, source, changed_at FROM location_history WHERE water_point_id IN (SELECT id FROM dispensers);
            DROP TABLE location_history;
            ALTER TABLE location_history_new RENAME TO location_history;
            """
        )

    conn.execute("DROP TABLE water_points")
    conn.execute("PRAGMA foreign_keys = ON")


def init_db(db_path):
    conn = get_connection(db_path)
    try:
        with conn:
            _migrate_water_points_to_dispensers(conn)
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS schema_version (
                    version INTEGER PRIMARY KEY,
                    applied_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS dispensers (
                    id TEXT PRIMARY KEY,
                    code TEXT UNIQUE,
                    floor INTEGER NULL CHECK (floor IS NULL OR (floor >= 0 AND floor <= 4)),
                    block TEXT NOT NULL DEFAULT '',
                    room_no TEXT NOT NULL DEFAULT '',
                    room_label TEXT NOT NULL DEFAULT '',
                    description TEXT,
                    lat REAL NULL,
                    lng REAL NULL,
                    accuracy_m REAL NULL,
                    pin_x_pct REAL NULL,
                    pin_y_pct REAL NULL,
                    status TEXT NOT NULL CHECK (status IN ('available', 'empty', 'not_verified')) DEFAULT 'not_verified',
                    status_updated_at TEXT NULL,
                    needs_verification INTEGER NOT NULL DEFAULT 0,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    role TEXT NOT NULL CHECK (role IN ('student', 'ground_staff', 'manager', 'admin')),
                    name TEXT NOT NULL,
                    identifier TEXT NOT NULL UNIQUE,
                    phone TEXT NULL,
                    email_invalid INTEGER NOT NULL DEFAULT 0,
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

                CREATE TABLE IF NOT EXISTS complaints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL REFERENCES users(id),
                    station_id TEXT NULL REFERENCES dispensers(id),
                    suggested_location TEXT NULL,
                    category TEXT NOT NULL CHECK (category IN ('empty', 'leakage', 'contamination', 'water_quality', 'broken_tap', 'missing_moved', 'other')),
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
                    water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                    old_lat REAL NULL,
                    old_lng REAL NULL,
                    new_lat REAL NULL,
                    new_lng REAL NULL,
                    source TEXT NULL,
                    changed_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                    reported_status TEXT NOT NULL CHECK (reported_status = 'empty'),
                    note TEXT,
                    submitted_at TEXT NOT NULL,
                    verification_status TEXT NOT NULL CHECK (verification_status IN ('pending', 'confirmed', 'dismissed', 'resolved')) DEFAULT 'pending',
                    reviewed_at TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS status_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    water_point_id TEXT NOT NULL REFERENCES dispensers(id),
                    old_status TEXT,
                    new_status TEXT NOT NULL,
                    changed_at TEXT NOT NULL,
                    source TEXT NOT NULL CHECK (source IN ('staff_update', 'report_confirmed', 'refilled', 'student_report')),
                    note TEXT,
                    actor_id INTEGER NULL REFERENCES users(id),
                    actor_role TEXT NULL
                );

                CREATE TABLE IF NOT EXISTS status_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dispenser_id TEXT NOT NULL REFERENCES dispensers(id),
                    user_id INTEGER NOT NULL REFERENCES users(id),
                    reported_status TEXT NOT NULL CHECK (reported_status IN ('available', 'empty')),
                    created_at TEXT NOT NULL,
                    verification_status TEXT NOT NULL CHECK (verification_status IN ('pending', 'confirmed', 'dismissed')) DEFAULT 'pending',
                    reviewed_by INTEGER NULL REFERENCES users(id),
                    reviewed_at TEXT NULL
                );
                """
            )

            shcols = {r["name"] for r in conn.execute("PRAGMA table_info(status_history)").fetchall()}
            if "actor_id" not in shcols:
                conn.execute("ALTER TABLE status_history ADD COLUMN actor_id INTEGER NULL REFERENCES users(id)")
            if "actor_role" not in shcols:
                conn.execute("ALTER TABLE status_history ADD COLUMN actor_role TEXT NULL")

            ccols_info = conn.execute("PRAGMA table_info(complaints)").fetchall()
            ccols = {r["name"] for r in ccols_info}
            if "suggested_location" not in ccols:
                conn.execute("ALTER TABLE complaints ADD COLUMN suggested_location TEXT NULL")
            station_col = next((r for r in ccols_info if r["name"] == "station_id"), None)
            if station_col and station_col["notnull"] == 1:
                conn.execute("PRAGMA foreign_keys = OFF")
                conn.executescript(
                    """
                    CREATE TABLE complaints_fix (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        student_id INTEGER NOT NULL REFERENCES users(id),
                        station_id TEXT NULL REFERENCES dispensers(id),
                        suggested_location TEXT NULL,
                        category TEXT NOT NULL CHECK (category IN ('empty', 'leakage', 'contamination', 'water_quality', 'broken_tap', 'missing_moved', 'other')),
                        description TEXT NOT NULL,
                        lat REAL NULL,
                        lng REAL NULL,
                        accuracy_m REAL NULL,
                        status TEXT NOT NULL CHECK (status IN ('open', 'assigned', 'in_progress', 'completed_pending_review', 'resolved', 'rejected')) DEFAULT 'open',
                        assigned_to INTEGER NULL REFERENCES users(id),
                        created_at TEXT NOT NULL,
                        updated_at TEXT NOT NULL
                    );
                    INSERT INTO complaints_fix SELECT id, student_id, station_id, suggested_location, category, description, lat, lng, accuracy_m, status, assigned_to, created_at, updated_at FROM complaints;
                    DROP TABLE complaints;
                    ALTER TABLE complaints_fix RENAME TO complaints;
                    """
                )
                conn.execute("PRAGMA foreign_keys = ON")

            ucols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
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

            student_rows = conn.execute(
                "SELECT id, identifier FROM users WHERE role = 'student'"
            ).fetchall()
            for sr in student_rows:
                norm_email, _ = normalize_student_email(sr["identifier"])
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

            seed_default_dispensers(conn)
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (5, ?)",
                (now_iso(),),
            )
    finally:
        conn.close()
    try:
        if os.path.exists(db_path):
            os.chmod(db_path, 0o600)
    except OSError:
        pass


def reset_db(db_path):
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("DELETE FROM complaint_events")
            conn.execute("DELETE FROM complaint_media")
            conn.execute("DELETE FROM complaints")
            conn.execute("DELETE FROM status_history")
            conn.execute("DELETE FROM location_history")
            conn.execute("DELETE FROM reports")
            conn.execute("DELETE FROM dispensers")
    finally:
        conn.close()


DEFAULT_SURVEY_DISPENSERS = (
    {
        "id": "disp-a007",
        "code": "A-007",
        "floor": 0,
        "block": "A",
        "room_no": "007",
        "room_label": "Vice Chancellor",
        "lat": 12.642127,
        "lng": 77.440276,
        "pin_x_pct": 32.0,
        "pin_y_pct": 48.0,
        "needs_verification": 1,
        "description": "Coords read from video — verify; approximate pin position",
    },
    {
        "id": "disp-b013",
        "code": "B-013",
        "floor": 0,
        "block": "B",
        "room_no": "013",
        "room_label": "Faculty room",
        "lat": 12.642079,
        "lng": 77.440239,
        "pin_x_pct": 43.0,
        "pin_y_pct": 74.0,
        "needs_verification": 1,
        "description": "Latitude partly unreadable; plan shows 013 — verify",
    },
    {
        "id": "disp-d119",
        "code": "D-119",
        "floor": 1,
        "block": "D",
        "room_no": "119",
        "room_label": "Heat & Mass Transfer Lab",
        "lat": 12.642042,
        "lng": 77.440801,
        "pin_x_pct": 58.0,
        "pin_y_pct": 11.0,
        "needs_verification": 0,
        "description": "Confirmed (approximate pin position)",
    },
    {
        "id": "disp-d206",
        "code": "D-206",
        "floor": 2,
        "block": "D",
        "room_no": "206",
        "room_label": "Lecture Hall",
        "lat": 12.642082,
        "lng": 77.440834,
        "pin_x_pct": 57.0,
        "pin_y_pct": 22.0,
        "needs_verification": 0,
        "description": "Confirmed (approximate pin position)",
    },
    {
        "id": "disp-b207",
        "code": "B-207",
        "floor": 2,
        "block": "B",
        "room_no": "207",
        "room_label": "Lecture Hall",
        "lat": 12.641829,
        "lng": 77.440854,
        "pin_x_pct": 66.0,
        "pin_y_pct": 31.0,
        "needs_verification": 0,
        "description": "Confirmed (approximate pin position)",
    },
    {
        "id": "disp-c312",
        "code": "C-312",
        "floor": 3,
        "block": "C",
        "room_no": "312",
        "room_label": "Lecture Hall",
        "lat": 12.642048,
        "lng": 77.440126,
        "pin_x_pct": 37.0,
        "pin_y_pct": 63.0,
        "needs_verification": 0,
        "description": "Confirmed (approximate pin position)",
    },
    {
        "id": "disp-b407",
        "code": "B-407",
        "floor": 4,
        "block": "B",
        "room_no": "407",
        "room_label": "Lecture Hall",
        "lat": 12.641853,
        "lng": 77.440818,
        "pin_x_pct": 67.0,
        "pin_y_pct": 33.0,
        "needs_verification": 1,
        "description": "Caption partly visible — verify; approximate pin position",
    },
    {
        "id": "disp-f4-unlabelled-1",
        "code": "F4-UNLABELLED-1",
        "floor": 4,
        "block": "",
        "room_no": "",
        "room_label": "Unlabelled 4th-floor point",
        "lat": 12.641700,
        "lng": 77.440808,
        "pin_x_pct": None,
        "pin_y_pct": None,
        "needs_verification": 1,
        "description": "Noted as 406, which is absent from 4th-floor plan — admin to assign real room",
    },
    {
        "id": "disp-unlabelled-1",
        "code": "UNLABELLED-1",
        "floor": None,
        "block": "",
        "room_no": "",
        "room_label": "Unlabelled point 1",
        "lat": 12.641786,
        "lng": 77.440194,
        "pin_x_pct": None,
        "pin_y_pct": None,
        "needs_verification": 1,
        "description": "Floor and room unknown — admin to assign before student dropdown",
    },
    {
        "id": "disp-unlabelled-2",
        "code": "UNLABELLED-2",
        "floor": None,
        "block": "",
        "room_no": "",
        "room_label": "Unlabelled point 2",
        "lat": 12.642098,
        "lng": 77.440801,
        "pin_x_pct": None,
        "pin_y_pct": None,
        "needs_verification": 1,
        "description": "Floor and room unknown — admin to assign before student dropdown",
    },
)


def seed_default_dispensers(conn):
    ts = now_iso()
    inserted = 0
    for d in DEFAULT_SURVEY_DISPENSERS:
        existing = conn.execute(
            "SELECT id FROM dispensers WHERE code = ?", (d["code"],)
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE dispensers
                SET floor = ?, block = ?, room_no = ?, room_label = ?,
                    description = ?, lat = ?, lng = ?,
                    pin_x_pct = COALESCE(pin_x_pct, ?),
                    pin_y_pct = COALESCE(pin_y_pct, ?)
                WHERE code = ?
                """,
                (
                    d["floor"],
                    d["block"],
                    d["room_no"],
                    d["room_label"],
                    d["description"],
                    d["lat"],
                    d["lng"],
                    d["pin_x_pct"],
                    d["pin_y_pct"],
                    d["code"],
                ),
            )
        else:
            conn.execute(
                """
                INSERT INTO dispensers (
                    id, code, floor, block, room_no, room_label, description,
                    lat, lng, accuracy_m, pin_x_pct, pin_y_pct,
                    status, status_updated_at, needs_verification, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?, ?, 'not_verified', NULL, ?, 1, ?)
                """,
                (
                    d["id"],
                    d["code"],
                    d["floor"],
                    d["block"],
                    d["room_no"],
                    d["room_label"],
                    d["description"],
                    d["lat"],
                    d["lng"],
                    d["pin_x_pct"],
                    d["pin_y_pct"],
                    d["needs_verification"],
                    ts,
                ),
            )
            inserted += 1
    return inserted


def floor_label_text(floor):
    if floor is None:
        return "Floor unknown"
    if int(floor) == 0:
        return "Ground floor"
    if int(floor) == 1:
        return "1st floor"
    if int(floor) == 2:
        return "2nd floor"
    if int(floor) == 3:
        return "3rd floor"
    return f"{int(floor)}th floor"


def _format_dispenser(conn, row):
    if row is None:
        return None
    pt = dict(row)
    pending_reports = conn.execute(
        "SELECT COUNT(*) AS c FROM reports WHERE water_point_id = ? AND verification_status = 'pending'",
        (pt["id"],),
    ).fetchone()["c"]
    latest_sr = conn.execute(
        """
        SELECT id, reported_status, created_at
        FROM status_reports
        WHERE dispenser_id = ? AND verification_status = 'pending'
        ORDER BY created_at DESC, id DESC
        LIMIT 1
        """,
        (pt["id"],),
    ).fetchone()
    open_complaints = conn.execute(
        "SELECT COUNT(*) AS c FROM complaints WHERE station_id = ? AND status NOT IN ('resolved', 'rejected')",
        (pt["id"],),
    ).fetchone()["c"]
    computed = compute_display_status(pt, pending_reports + (1 if latest_sr else 0))

    status_source = None
    status_actor_at = pt["status_updated_at"]
    is_student_reported = False
    display_status = computed["display_status"]
    display_label = computed["display_label"]

    if latest_sr:
        is_student_reported = True
        status_source = "student"
        status_actor_at = latest_sr["created_at"]
        if latest_sr["reported_status"] == "available":
            display_status = "available"
            display_label = "Reported Filled (student)"
        else:
            display_status = "reported_pending"
            display_label = "Reported Empty (student)"
    elif pt["status_updated_at"]:
        status_source = "staff"

    refill_row = conn.execute(
        "SELECT changed_at FROM status_history WHERE water_point_id = ? AND source = 'refilled' ORDER BY changed_at DESC, id DESC LIMIT 1",
        (pt["id"],),
    ).fetchone()
    last_refilled_at = refill_row["changed_at"] if refill_row else None

    fl = pt.get("floor")
    room_no = pt.get("room_no") or ""
    room_label = pt.get("room_label") or ""
    code = pt.get("code") or pt["id"]
    if fl is not None and room_no:
        display_name = f"{floor_label_text(fl)} · Room {room_no}"
        if room_label:
            display_name += f" — {room_label}"
    else:
        display_name = room_label or code

    return {
        "id": pt["id"],
        "code": code,
        "floor": fl,
        "floor_label": floor_label_text(fl),
        "block": pt.get("block") or "",
        "room_no": room_no,
        "room_label": room_label,
        "name": display_name,
        "description": pt.get("description"),
        "status": pt["status"],
        "display_status": display_status,
        "display_label": display_label,
        "status_updated_at": status_actor_at,
        "status_source": status_source,
        "is_student_reported": is_student_reported,
        "is_stale": computed["is_stale"],
        "needs_verification": bool(pt.get("needs_verification", 0)),
        "pending_report_count": computed["pending_report_count"],
        "open_complaint_count": open_complaints,
        "last_refilled_at": last_refilled_at,
        "lat": pt.get("lat"),
        "lng": pt.get("lng"),
        "accuracy_m": pt.get("accuracy_m"),
        "pin_x_pct": pt.get("pin_x_pct"),
        "pin_y_pct": pt.get("pin_y_pct"),
    }


def list_active_dispensers(db_path, floor=None, placed_only=False):
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM dispensers
            WHERE is_active = 1
              AND (? IS NULL OR floor = ?)
              AND (? = 0 OR (floor IS NOT NULL AND room_no != ''))
            ORDER BY CASE WHEN floor IS NULL THEN 99 ELSE floor END ASC, room_no ASC, code ASC
            """,
            (floor, floor, 1 if placed_only else 0),
        ).fetchall()
        return [_format_dispenser(conn, r) for r in rows]
    finally:
        conn.close()


def get_dispenser_by_id(db_path, dispenser_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1",
            (dispenser_id,),
        ).fetchone()
        return _format_dispenser(conn, row)
    finally:
        conn.close()


def create_dispenser(db_path, payload):
    conn = get_connection(db_path)
    try:
        disp_id = f"wp-{secrets.token_hex(3)}"
        code = payload.get("code") or disp_id.upper()
        ts = now_iso()
        with conn:
            conn.execute(
                """
                INSERT INTO dispensers (
                    id, code, floor, block, room_no, room_label, description,
                    lat, lng, accuracy_m, pin_x_pct, pin_y_pct,
                    status, status_updated_at, needs_verification, is_active, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'not_verified', NULL, ?, 1, ?)
                """,
                (
                    disp_id,
                    code,
                    payload.get("floor"),
                    payload.get("block", ""),
                    payload.get("room_no", ""),
                    payload.get("room_label", ""),
                    payload.get("description"),
                    payload.get("lat"),
                    payload.get("lng"),
                    payload.get("accuracy_m"),
                    payload.get("pin_x_pct"),
                    payload.get("pin_y_pct"),
                    int(payload.get("needs_verification", 0)),
                    ts,
                ),
            )
        row = conn.execute("SELECT * FROM dispensers WHERE id = ?", (disp_id,)).fetchone()
        return _format_dispenser(conn, row)
    finally:
        conn.close()


def update_dispenser(db_path, dispenser_id, payload):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not point:
            return None, "not_found"
        with conn:
            conn.execute(
                """
                UPDATE dispensers
                SET code = COALESCE(?, code),
                    floor = ?,
                    block = ?,
                    room_no = ?,
                    room_label = ?,
                    description = ?,
                    lat = ?,
                    lng = ?,
                    needs_verification = ?
                WHERE id = ?
                """,
                (
                    payload.get("code"),
                    payload.get("floor"),
                    payload.get("block", ""),
                    payload.get("room_no", ""),
                    payload.get("room_label", ""),
                    payload.get("description"),
                    payload.get("lat"),
                    payload.get("lng"),
                    int(payload.get("needs_verification", 0)),
                    dispenser_id,
                ),
            )
        updated = conn.execute("SELECT * FROM dispensers WHERE id = ?", (dispenser_id,)).fetchone()
        return _format_dispenser(conn, updated), None
    finally:
        conn.close()


def update_dispenser_pin(db_path, dispenser_id, pin_x_pct, pin_y_pct):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not point:
            return None, "not_found"
        with conn:
            conn.execute(
                "UPDATE dispensers SET pin_x_pct = ?, pin_y_pct = ? WHERE id = ?",
                (pin_x_pct, pin_y_pct, dispenser_id),
            )
        updated = conn.execute("SELECT * FROM dispensers WHERE id = ?", (dispenser_id,)).fetchone()
        return _format_dispenser(conn, updated), None
    finally:
        conn.close()


def soft_delete_dispenser(db_path, dispenser_id):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not point:
            return "not_found"
        with conn:
            conn.execute("UPDATE dispensers SET is_active = 0 WHERE id = ?", (dispenser_id,))
        return None
    finally:
        conn.close()


def confirm_dispenser_verification(db_path, dispenser_id):
    conn = get_connection(db_path)
    try:
        with conn:
            cur = conn.execute(
                "UPDATE dispensers SET needs_verification = 0 WHERE id = ? AND is_active = 1",
                (dispenser_id,),
            )
        return cur.rowcount > 0
    finally:
        conn.close()


def create_report(db_path, dispenser_id, note):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT id FROM dispensers WHERE id = ? AND is_active = 1",
            (dispenser_id,),
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            cur = conn.execute(
                "INSERT INTO reports (water_point_id, reported_status, note, submitted_at, verification_status) VALUES (?, 'empty', ?, ?, 'pending')",
                (dispenser_id, note, ts),
            )
            report_id = cur.lastrowid

        return {
            "id": report_id,
            "water_point_id": dispenser_id,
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
            SELECT r.id, COALESCE(d.room_label, d.code) AS water_point_name, r.submitted_at
            FROM reports r
            JOIN dispensers d ON d.id = r.water_point_id
            WHERE r.verification_status = 'pending' AND d.is_active = 1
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
                SELECT r.id, r.water_point_id,
                       COALESCE(d.room_label, d.code) AS water_point_name,
                       d.floor, d.room_no,
                       r.reported_status, r.note, r.submitted_at,
                       r.verification_status, r.reviewed_at
                FROM reports r
                JOIN dispensers d ON d.id = r.water_point_id
                ORDER BY r.submitted_at DESC, r.id DESC
                """
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT r.id, r.water_point_id,
                       COALESCE(d.room_label, d.code) AS water_point_name,
                       d.floor, d.room_no,
                       r.reported_status, r.note, r.submitted_at,
                       r.verification_status, r.reviewed_at
                FROM reports r
                JOIN dispensers d ON d.id = r.water_point_id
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
            "SELECT * FROM dispensers WHERE id = ?", (report["water_point_id"],)
        ).fetchone()
        ts = now_iso()

        with conn:
            conn.execute(
                "UPDATE reports SET verification_status = 'confirmed', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, report["water_point_id"]),
            )
            conn.execute(
                "UPDATE dispensers SET status = 'empty', status_updated_at = ? WHERE id = ?",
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
            "SELECT * FROM dispensers WHERE id = ?", (report["water_point_id"],)
        ).fetchone()
        return _format_dispenser(conn, updated), None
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


def mark_refilled(db_path, dispenser_id, actor_id=None, actor_role=None):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE dispensers SET status = 'available', status_updated_at = ? WHERE id = ?",
                (ts, dispenser_id),
            )
            conn.execute(
                "UPDATE reports SET verification_status = 'resolved', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, dispenser_id),
            )
            conn.execute(
                "UPDATE status_reports SET verification_status = 'confirmed', reviewed_by = ?, reviewed_at = ? WHERE dispenser_id = ? AND verification_status = 'pending'",
                (actor_id, ts, dispenser_id),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note, actor_id, actor_role) VALUES (?, ?, 'available', ?, 'refilled', ?, ?, ?)",
                (dispenser_id, point["status"], ts, "Marked refilled by staff", actor_id, actor_role),
            )

        updated = conn.execute("SELECT * FROM dispensers WHERE id = ?", (dispenser_id,)).fetchone()
        return _format_dispenser(conn, updated), None
    finally:
        conn.close()


def set_dispenser_status(db_path, dispenser_id, status, note, actor_id=None, actor_role=None):
    conn = get_connection(db_path)
    try:
        point = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not point:
            return None, "not_found"

        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE dispensers SET status = ?, status_updated_at = ? WHERE id = ?",
                (status, ts, dispenser_id),
            )
            conn.execute(
                "UPDATE reports SET verification_status = 'resolved', reviewed_at = ? WHERE water_point_id = ? AND verification_status = 'pending'",
                (ts, dispenser_id),
            )
            conn.execute(
                "UPDATE status_reports SET verification_status = 'confirmed', reviewed_by = ?, reviewed_at = ? WHERE dispenser_id = ? AND verification_status = 'pending'",
                (actor_id, ts, dispenser_id),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note, actor_id, actor_role) VALUES (?, ?, ?, ?, 'staff_update', ?, ?, ?)",
                (dispenser_id, point["status"], status, ts, note, actor_id, actor_role),
            )

        updated = conn.execute("SELECT * FROM dispensers WHERE id = ?", (dispenser_id,)).fetchone()
        return _format_dispenser(conn, updated), None
    finally:
        conn.close()


def list_history(db_path, dispenser_id=None):
    conn = get_connection(db_path)
    try:
        if dispenser_id:
            rows = conn.execute(
                """
                SELECT h.id, h.water_point_id,
                       COALESCE(d.room_label, d.code) AS water_point_name,
                       h.old_status, h.new_status, h.changed_at, h.source, h.note
                FROM status_history h
                JOIN dispensers d ON d.id = h.water_point_id
                WHERE h.water_point_id = ?
                ORDER BY h.changed_at DESC, h.id DESC
                """,
                (dispenser_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT h.id, h.water_point_id,
                       COALESCE(d.room_label, d.code) AS water_point_name,
                       h.old_status, h.new_status, h.changed_at, h.source, h.note
                FROM status_history h
                JOIN dispensers d ON d.id = h.water_point_id
                ORDER BY h.changed_at DESC, h.id DESC
                """
            ).fetchall()
        return [dict(r) for r in rows]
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


def create_complaint(
    db_path,
    student_id,
    dispenser_id,
    category,
    description,
    lat,
    lng,
    accuracy_m,
    media_items,
    suggested_location=None,
):
    conn = get_connection(db_path)
    try:
        if dispenser_id is not None:
            station = conn.execute(
                "SELECT id FROM dispensers WHERE id = ? AND is_active = 1",
                (dispenser_id,),
            ).fetchone()
            if not station:
                return None, "station_not_found"

        ts = now_iso()
        with conn:
            cur = conn.execute(
                """
                INSERT INTO complaints (
                    student_id, station_id, suggested_location, category, description,
                    lat, lng, accuracy_m, status, assigned_to, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', NULL, ?, ?)
                """,
                (
                    student_id,
                    dispenser_id,
                    suggested_location,
                    category,
                    description,
                    lat,
                    lng,
                    accuracy_m,
                    ts,
                    ts,
                ),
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


def _format_complaint_row(row):
    comp = dict(row)
    fl = comp.get("dispenser_floor")
    room_no = comp.get("dispenser_room_no") or ""
    room_label = comp.get("dispenser_room_label") or ""
    if fl is not None and room_no:
        loc_str = f"{floor_label_text(fl)} · Room {room_no}"
        if room_label:
            loc_str += f" ({room_label})"
        comp["station_name"] = loc_str
    elif comp.get("suggested_location"):
        comp["station_name"] = f"Suggested: {comp['suggested_location']}"
    else:
        comp["station_name"] = "Unlisted location"
    return comp


def get_complaint_by_id(db_path, complaint_id):
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT c.*,
                   d.code AS dispenser_code, d.floor AS dispenser_floor,
                   d.block AS dispenser_block, d.room_no AS dispenser_room_no,
                   d.room_label AS dispenser_room_label,
                   s.name AS student_name, s.identifier AS student_identifier,
                   g.name AS assigned_name
            FROM complaints c
            LEFT JOIN dispensers d ON d.id = c.station_id
            JOIN users s ON s.id = c.student_id
            LEFT JOIN users g ON g.id = c.assigned_to
            WHERE c.id = ?
            """,
            (complaint_id,),
        ).fetchone()
        if not row:
            return None
        comp = _format_complaint_row(row)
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


def list_complaints(
    db_path,
    student_id=None,
    assigned_to=None,
    status=None,
    station_id=None,
    date_prefix=None,
    floor=None,
    room_no=None,
):
    conn = get_connection(db_path)
    try:
        date_like = f"{date_prefix}%" if date_prefix else None
        room_like = f"%{room_no}%" if room_no else None
        rows = conn.execute(
            """
            SELECT c.*,
                   d.code AS dispenser_code, d.floor AS dispenser_floor,
                   d.block AS dispenser_block, d.room_no AS dispenser_room_no,
                   d.room_label AS dispenser_room_label,
                   s.name AS student_name, s.identifier AS student_identifier,
                   g.name AS assigned_name
            FROM complaints c
            LEFT JOIN dispensers d ON d.id = c.station_id
            JOIN users s ON s.id = c.student_id
            LEFT JOIN users g ON g.id = c.assigned_to
            WHERE (? IS NULL OR c.student_id = ?)
              AND (? IS NULL OR c.assigned_to = ?)
              AND (? IS NULL OR c.status = ?)
              AND (? IS NULL OR c.station_id = ?)
              AND (? IS NULL OR c.created_at LIKE ?)
              AND (? IS NULL OR d.floor = ?)
              AND (? IS NULL OR d.room_no LIKE ?)
            ORDER BY c.updated_at DESC, c.id DESC
            """,
            (
                student_id, student_id,
                assigned_to, assigned_to,
                status, status,
                station_id, station_id,
                date_like, date_like,
                floor, floor,
                room_like, room_like,
            ),
        ).fetchall()
        return [_format_complaint_row(r) for r in rows]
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


def submit_student_status_report(db_path, dispenser_id, user_id, reported_status):
    if reported_status not in ("available", "empty"):
        return None, "invalid_status"
    conn = get_connection(db_path)
    try:
        disp = conn.execute(
            "SELECT * FROM dispensers WHERE id = ? AND is_active = 1", (dispenser_id,)
        ).fetchone()
        if not disp:
            return None, "not_found"

        now_dt = datetime.now(timezone.utc)
        ten_min_ago = (now_dt - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        one_hr_ago = (now_dt - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

        recent_same = conn.execute(
            "SELECT id FROM status_reports WHERE dispenser_id = ? AND user_id = ? AND created_at > ?",
            (dispenser_id, user_id, ten_min_ago),
        ).fetchone()
        if recent_same:
            return None, "rate_limit_dispenser"

        hourly_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM status_reports WHERE user_id = ? AND created_at > ?",
            (user_id, one_hr_ago),
        ).fetchone()["c"]
        if hourly_cnt >= 20:
            return None, "rate_limit_hourly"

        ts = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        with conn:
            cur = conn.execute(
                """
                INSERT INTO status_reports (dispenser_id, user_id, reported_status, created_at, verification_status)
                VALUES (?, ?, ?, ?, 'pending')
                """,
                (dispenser_id, user_id, reported_status, ts),
            )
            rep_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note, actor_id, actor_role)
                VALUES (?, ?, ?, ?, 'student_report', ?, ?, 'student')
                """,
                (dispenser_id, disp["status"], reported_status, ts, f"Student reported {reported_status}", user_id),
            )
        return {"id": rep_id, "dispenser_id": dispenser_id, "reported_status": reported_status, "created_at": ts}, None
    finally:
        conn.close()


def list_pending_status_reports(db_path):
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT sr.id, sr.dispenser_id, sr.reported_status, sr.created_at,
                   d.code, d.floor, d.room_no, d.room_label,
                   u.name AS student_name
            FROM status_reports sr
            JOIN dispensers d ON d.id = sr.dispenser_id
            JOIN users u ON u.id = sr.user_id
            WHERE sr.verification_status = 'pending' AND d.is_active = 1
            ORDER BY sr.created_at DESC, sr.id DESC
            """
        ).fetchall()
        out = []
        for r in rows:
            item = dict(r)
            item["dispenser_name"] = f"{floor_label_text(item['floor'])} · Room {item['room_no'] or item['code']}"
            out.append(item)
        return out
    finally:
        conn.close()


def confirm_student_status_report(db_path, report_id, staff_id, staff_role):
    conn = get_connection(db_path)
    try:
        sr = conn.execute("SELECT * FROM status_reports WHERE id = ?", (report_id,)).fetchone()
        if not sr:
            return None, "not_found"
        if sr["verification_status"] != "pending":
            return None, "conflict"
        disp = conn.execute("SELECT * FROM dispensers WHERE id = ?", (sr["dispenser_id"],)).fetchone()
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE status_reports SET verification_status = 'confirmed', reviewed_by = ?, reviewed_at = ? WHERE dispenser_id = ? AND verification_status = 'pending'",
                (staff_id, ts, sr["dispenser_id"]),
            )
            conn.execute(
                "UPDATE dispensers SET status = ?, status_updated_at = ? WHERE id = ?",
                (sr["reported_status"], ts, sr["dispenser_id"]),
            )
            conn.execute(
                "INSERT INTO status_history (water_point_id, old_status, new_status, changed_at, source, note, actor_id, actor_role) VALUES (?, ?, ?, ?, 'report_confirmed', ?, ?, ?)",
                (
                    sr["dispenser_id"],
                    disp["status"] if disp else None,
                    sr["reported_status"],
                    ts,
                    f"Confirmed student report #{report_id}",
                    staff_id,
                    staff_role,
                ),
            )
        updated = conn.execute("SELECT * FROM dispensers WHERE id = ?", (sr["dispenser_id"],)).fetchone()
        return _format_dispenser(conn, updated), None
    finally:
        conn.close()


def dismiss_student_status_report(db_path, report_id, staff_id):
    conn = get_connection(db_path)
    try:
        sr = conn.execute("SELECT * FROM status_reports WHERE id = ?", (report_id,)).fetchone()
        if not sr:
            return None, "not_found"
        if sr["verification_status"] != "pending":
            return None, "conflict"
        ts = now_iso()
        with conn:
            conn.execute(
                "UPDATE status_reports SET verification_status = 'dismissed', reviewed_by = ?, reviewed_at = ? WHERE id = ?",
                (staff_id, ts, report_id),
            )
        return dict(sr), None
    finally:
        conn.close()
