import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.db import get_connection, init_db, now_iso

# Field survey: Jain (Deemed-to-be University), Jakkasandra, Karnataka 562112 (15 Dec 2026)
# S6 and S7 share identical coordinates (12.642082, 77.440834) and are de-duplicated into Water Point S6 (alias S7).
SURVEY_STATIONS = [
    {"id": "wp-s1", "name": "Water Point S1", "lat": 12.642098, "lng": 77.440801, "landmark": "Survey ref S1 (East cluster)", "description": "Plus code Jcrr+g7m"},
    {"id": "wp-s2", "name": "Water Point S2", "lat": 12.641700, "lng": 77.440808, "landmark": "Survey ref S2 (East cluster)", "description": "Plus code Jcrr+g7m"},
    {"id": "wp-s3", "name": "Water Point S3", "lat": 12.641853, "lng": 77.440818, "landmark": "Survey ref S3 (East cluster)", "description": "Plus code Jcrr+g7m"},
    {"id": "wp-s4", "name": "Water Point S4", "lat": 12.641786, "lng": 77.440194, "landmark": "Survey ref S4 (West cluster)", "description": "Plus code Jcrr+g7m"},
    {"id": "wp-s5", "name": "Water Point S5", "lat": 12.642048, "lng": 77.440126, "landmark": "Survey ref S5 (West cluster)", "description": "Plus code Jcrr+v57"},
    {"id": "wp-s6", "name": "Water Point S6", "lat": 12.642082, "lng": 77.440834, "landmark": "Survey ref S6 (alias S7, East cluster)", "description": "Plus code Jcrr+g7m; de-duplicated S6/S7"},
    {"id": "wp-s8", "name": "Water Point S7", "lat": 12.641829, "lng": 77.440854, "landmark": "Survey ref S8 (East cluster)", "description": "Plus code Jcrr+g7m"},
    {"id": "wp-s9", "name": "Water Point S8", "lat": 12.642070, "lng": 77.440229, "landmark": "Survey ref S9 (West cluster)", "description": "Plus code Jcrr+v57"},
    {"id": "wp-s10", "name": "Water Point S9", "lat": 12.642042, "lng": 77.440801, "landmark": "Survey ref S10 (East cluster)", "description": "Plus code Jcrr+g7m"},
]


def seed_survey_stations(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    ts = now_iso()
    inserted = 0
    try:
        with conn:
            for st in SURVEY_STATIONS:
                existing = conn.execute(
                    "SELECT id FROM water_points WHERE id = ?", (st["id"],)
                ).fetchone()
                if existing:
                    continue
                conn.execute(
                    """
                    INSERT INTO water_points (
                        id, name, building, floor, landmark, description,
                        status, status_updated_at, is_primary, is_active,
                        location_verified, is_demo, accessible,
                        lat, lng, accuracy_m, position_source, position_set_at, created_at
                    ) VALUES (?, ?, '', '', ?, ?, 'not_verified', NULL, 0, 1, 1, 0, 1, ?, ?, NULL, 'gps', ?, ?)
                    """,
                    (
                        st["id"],
                        st["name"],
                        st["landmark"],
                        st["description"],
                        st["lat"],
                        st["lng"],
                        ts,
                        ts,
                    ),
                )
                inserted += 1
            conn.execute(
                "INSERT OR IGNORE INTO schema_version (version, applied_at) VALUES (2, ?)",
                (ts,),
            )
        return inserted
    finally:
        conn.close()


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
    parser = argparse.ArgumentParser(description="Seed survey water-point coordinates.")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()
    count = seed_survey_stations(args.db)
    print(f"Seeded {count} survey water points (total unique survey stations: {len(SURVEY_STATIONS)}).")


if __name__ == "__main__":
    main()
