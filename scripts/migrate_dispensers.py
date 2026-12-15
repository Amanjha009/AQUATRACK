import argparse
import os
import shutil
import sys
from datetime import datetime, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.db import init_db


def migrate_with_backup(db_path):
    backup_path = None
    if os.path.exists(db_path):
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = f"{db_path}.bak.{stamp}"
        shutil.copy2(db_path, backup_path)
    init_db(db_path)
    return backup_path


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
    parser = argparse.ArgumentParser(description="Back up and migrate SQLite DB to dispensers schema.")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()
    bak = migrate_with_backup(args.db)
    if bak:
        print(f"Backed up DB to {bak}")
    print(f"Migration complete for {args.db}")


if __name__ == "__main__":
    main()
