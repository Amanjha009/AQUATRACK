import hmac
import os
import secrets
import time
from functools import wraps
from flask import jsonify, request

TOKEN_TTL_SECONDS = 8 * 60 * 60
_TOKENS = {}


def get_staff_pin():
    return os.environ.get("STAFF_PIN") or "demo1234"


def verify_pin(provided):
    expected = get_staff_pin()
    return hmac.compare_digest(str(provided or ""), str(expected))


def issue_token():
    token = secrets.token_hex(24)
    _TOKENS[token] = time.time() + TOKEN_TTL_SECONDS
    return {"token": token, "expires_in": TOKEN_TTL_SECONDS}


def is_valid_token(token):
    if not token:
        return False
    exp = _TOKENS.get(token)
    if not exp:
        return False
    if time.time() > exp:
        _TOKENS.pop(token, None)
        return False
    return True


def require_staff(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            return jsonify({"error": "Authorisation required."}), 401
        token = header[7:].strip()
        if not is_valid_token(token):
            return jsonify({"error": "Invalid or expired staff token."}), 401
        return fn(*args, **kwargs)

    return wrapper
