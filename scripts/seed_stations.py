import argparse
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.db import DEFAULT_SURVEY_DISPENSERS, get_connection, init_db, seed_default_dispensers


def seed_survey_stations(db_path):
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        with conn:
            return seed_default_dispensers(conn)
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
    print(f"Inserted {inserted} new dispensers (total survey dispensers: {len(DEFAULT_SURVEY_DISPENSERS)}).")


if __name__ == "__main__":
    main()
