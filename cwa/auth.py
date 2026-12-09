import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import current_app, jsonify, request

from .db import create_staff_session, is_staff_session_valid

TOKEN_TTL_SECONDS = 8 * 60 * 60


def get_staff_pin():
    return os.environ.get("STAFF_PIN") or "demo1234"


def verify_pin(provided):
    expected = get_staff_pin()
    return hmac.compare_digest(str(provided or ""), str(expected))


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_token(db_path):
    token = secrets.token_hex(24)
    now_dt = datetime.now(timezone.utc)
    expires_dt = now_dt + timedelta(seconds=TOKEN_TTL_SECONDS)
    create_staff_session(
        db_path,
        hash_token(token),
        now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        expires_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    return {"token": token, "expires_in": TOKEN_TTL_SECONDS}


def is_valid_token(db_path, token):
    if not token:
        return False
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return is_staff_session_valid(db_path, hash_token(token), now_iso)


def require_staff(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"error": "Authorisation required."}), 401
        token = header[7:].strip()
        if not is_valid_token(current_app.config["DB_PATH"], token):
            return jsonify({"error": "Session expired. Please sign in again."}), 401
        return fn(*args, **kwargs)

    return wrapper
