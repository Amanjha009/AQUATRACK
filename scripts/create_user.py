import argparse
import getpass
import os
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from dotenv import load_dotenv

from cwa.auth import hash_password, validate_password_strength
from cwa.db import create_user, init_db
from cwa.validate import normalize_staff_phone, normalize_student_email


def main():
    load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)

    parser = argparse.ArgumentParser(description="Create an AquaTrack user account.")
    parser.add_argument(
        "--role",
        required=True,
        choices=["student", "ground_staff", "manager", "admin"],
        help="Role for the new user",
    )
    parser.add_argument("--name", help="Full name")
    parser.add_argument("--phone", help="10-digit Indian mobile number (for staff/manager/admin)")
    parser.add_argument("--email", help="Campus email (for student)")
    parser.add_argument(
        "--db",
        default=os.environ.get("CWA_DB_PATH")
        or os.path.join(BASE_DIR, "data", "campus-water.db"),
        help="Path to SQLite database",
    )
    args = parser.parse_args()

    name = (args.name or input("Full name: ")).strip()
    if len(name) < 2 or len(name) > 80:
        print("Error: Name must be between 2 and 80 characters.", file=sys.stderr)
        sys.exit(1)

    phone = None
    if args.role == "student":
        raw_email = (args.email or input("Campus email (e.g. 26btrcf001@jainuniversity.ac.in): ")).strip()
        identifier, err = normalize_student_email(raw_email)
        if err:
            print(f"Error: {err}", file=sys.stderr)
            sys.exit(1)
    else:
        raw_phone = (args.phone or input("Mobile number (e.g. 9876543210): ")).strip()
        identifier, err = normalize_staff_phone(raw_phone)
        if err:
            print(f"Error: {err}", file=sys.stderr)
            sys.exit(1)
        phone = identifier

    pw = getpass.getpass("Password (min 10 chars): ")
    pw2 = getpass.getpass("Confirm password: ")
    if pw != pw2:
        print("Error: Passwords do not match.", file=sys.stderr)
        sys.exit(1)

    pw_err = validate_password_strength(pw)
    if pw_err:
        print(f"Error: {pw_err}", file=sys.stderr)
        sys.exit(1)

    init_db(args.db)
    user, err = create_user(args.db, args.role, name, identifier, hash_password(pw), phone=phone)
    if err == "duplicate":
        print("Error: A user with that email or phone number already exists.", file=sys.stderr)
        sys.exit(1)

    print(f"Created {user['role']} user #{user['id']} ({user['identifier']}).")


if __name__ == "__main__":
    main()
