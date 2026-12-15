import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.db import get_connection, init_db, now_iso

# Field survey: Jain (Deemed-to-be University), Jakkasandra, Karnataka 562112
SURVEY_STATIONS = [
    {
        "code": "G-007",
        "id": "wp-g007",
        "name": "Ground floor — near Room 007",
        "floor": "Ground",
        "landmark": "Room 007",
        "lat": 12.642127,
        "lng": 77.440276,
        "needs_verification": 1,
        "description": "Read from video — verify",
    },
    {
        "code": "G-013A",
        "id": "wp-g013a",
        "name": "Ground floor — near Room 013-A",
        "floor": "Ground",
        "landmark": "Room 013-A",
        "lat": 12.642079,
        "lng": 77.440239,
        "needs_verification": 1,
        "description": "Latitude partly unreadable — verify",
    },
    {
        "code": "F1-119",
        "id": "wp-f1119",
        "name": "1st floor — near Room 119",
        "floor": "1st",
        "landmark": "Room 119",
        "lat": 12.642042,
        "lng": 77.440801,
        "needs_verification": 0,
        "description": "Confirmed",
    },
    {
        "code": "F2-206",
        "id": "wp-f2206",
        "name": "2nd floor — near Room 206",
        "floor": "2nd",
        "landmark": "Room 206",
        "lat": 12.642082,
        "lng": 77.440834,
        "needs_verification": 0,
        "description": "Confirmed",
    },
    {
        "code": "F2-207",
        "id": "wp-f2207",
        "name": "2nd floor — near Room 207",
        "floor": "2nd",
        "landmark": "Room 207",
        "lat": 12.641829,
        "lng": 77.440854,
        "needs_verification": 0,
        "description": "Confirmed",
    },
    {
        "code": "F3-312",
        "id": "wp-f3312",
        "name": "3rd floor — near Room 312",
        "floor": "3rd",
        "landmark": "Room 312",
        "lat": 12.642048,
        "lng": 77.440126,
        "needs_verification": 0,
        "description": "Confirmed",
    },
    {
        "code": "F4-406",
        "id": "wp-f4406",
        "name": "4th floor — near Room 406",
        "floor": "4th",
        "landmark": "Room 406",
        "lat": 12.641700,
        "lng": 77.440808,
        "needs_verification": 0,
        "description": "Confirmed",
    },
    {
        "code": "F4-407",
        "id": "wp-f4407",
        "name": "4th floor — near Room 407",
        "floor": "4th",
        "landmark": "Room 407",
        "lat": 12.641853,
        "lng": 77.440818,
        "needs_verification": 1,
        "description": "Caption only partly visible — verify",
    },
    {
        "code": "UNL-A",
        "id": "wp-unla",
        "name": "Unlabelled point A",
        "floor": "Other",
        "landmark": "Unlabelled survey point A",
        "lat": 12.641786,
        "lng": 77.440194,
        "needs_verification": 1,
        "description": "Not yet labelled with a room — admin to name",
    },
    {
        "code": "UNL-B",
        "id": "wp-unlb",
        "name": "Unlabelled point B",
        "floor": "Other",
        "landmark": "Unlabelled survey point B",
        "lat": 12.642098,
        "lng": 77.440801,
        "needs_verification": 1,
        "description": "Not yet labelled with a room — admin to name",
    },
]


def seed_survey_stations(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    ts = now_iso()
    upserted = 0
    try:
        with conn:
            for st in SURVEY_STATIONS:
                existing = conn.execute(
                    "SELECT id FROM water_points WHERE code = ?", (st["code"],)
                ).fetchone()
                if existing:
                    conn.execute(
                        """
                        UPDATE water_points
                        SET name = ?, floor = ?, landmark = ?, description = ?,
                            lat = ?, lng = ?, needs_verification = ?,
                            location_verified = 1, position_source = 'gps'
                        WHERE code = ?
                        """,
                        (
                            st["name"],
                            st["floor"],
                            st["landmark"],
                            st["description"],
                            st["lat"],
                            st["lng"],
                            st["needs_verification"],
                            st["code"],
                        ),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO water_points (
                            id, code, name, building, floor, landmark, description,
                            status, status_updated_at, is_primary, is_active,
                            location_verified, needs_verification, is_demo, accessible,
                            lat, lng, accuracy_m, position_source, position_set_at, created_at
                        ) VALUES (?, ?, ?, '', ?, ?, ?, 'not_verified', NULL, 0, 1, 1, ?, 0, 1, ?, ?, NULL, 'gps', ?, ?)
                        """,
                        (
                            st["id"],
                            st["code"],
                            st["name"],
                            st["floor"],
                            st["landmark"],
                            st["description"],
                            st["needs_verification"],
                            st["lat"],
                            st["lng"],
                            ts,
                            ts,
                        ),
                    )
                    upserted += 1
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (3, ?)",
                (ts,),
            )
        return upserted
    finally:
        conn.close()


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
    parser = argparse.ArgumentParser(description="Seed survey water-point coordinates by stable code.")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()
    inserted = seed_survey_stations(args.db)
    print(f"Inserted {inserted} new survey water points (total survey stations: {len(SURVEY_STATIONS)}).")


if __name__ == "__main__":
    main()
