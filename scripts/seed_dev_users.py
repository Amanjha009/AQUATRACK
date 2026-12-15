import argparse
import os
import secrets
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.auth import hash_password
from cwa.db import create_user, init_db

DEV_ACCOUNTS = (
    ("admin", "Dev Admin", "+919876543210"),
    ("manager", "Dev Manager", "+919876543211"),
    ("ground_staff", "Dev Ground Staff", "+919876543212"),
)


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)
    app_env = (os.environ.get("APP_ENV") or "development").strip().lower()
    if app_env == "production":
        print("Error: seed_dev_users.py refuses to run in production.", file=sys.stderr)
        sys.exit(1)

    parser = argparse.ArgumentParser(description="Create throw-away dev staff accounts.")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()

    init_db(args.db)
    print("Seeding dev staff accounts (non-production only):")
    for role, name, phone in DEV_ACCOUNTS:
        pw = secrets.token_urlsafe(12)
        user, err = create_user(args.db, role, name, phone, hash_password(pw), phone=phone)
        if err == "duplicate":
            print(f"  [{role}] {phone} already exists (skipped)")
        else:
            print(f"  [{role}] phone={phone} password={pw}")


if __name__ == "__main__":
    main()
