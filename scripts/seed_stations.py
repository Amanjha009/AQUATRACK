import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.db import get_connection, init_db, now_iso

# JU School of Engineering and Technology — Floor plans + 15 Dec 2026 GPS survey
SURVEY_DISPENSERS = [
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
        "description": "Latitude partly unreadable; plan shows 013 (noted as 013-A) — verify",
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
]


def seed_survey_stations(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    ts = now_iso()
    inserted = 0
    try:
        with conn:
            for d in SURVEY_DISPENSERS:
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
                            pin_y_pct = COALESCE(pin_y_pct, ?),
                            needs_verification = ?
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
                            d["needs_verification"],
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
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (5, ?)",
                (ts,),
            )
        return inserted
    finally:
        conn.close()


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
    parser = argparse.ArgumentParser(description="Seed survey dispensers by stable code.")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()
    inserted = seed_survey_stations(args.db)
    print(f"Inserted {inserted} new dispensers (total survey dispensers: {len(SURVEY_DISPENSERS)}).")


if __name__ == "__main__":
    main()
