import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
from flask import current_app, g, jsonify, redirect, render_template, request, session, url_for

from .db import (
    check_login_throttle,
    create_user_session,
    get_user_by_session,
    purge_expired_sessions,
    record_login_failure,
    reset_login_throttle,
    revoke_user_session,
)

SESSION_TTL_SECONDS = 8 * 60 * 60
MIN_PASSWORD_LENGTH = 10
HAS_ACCOUNT_COOKIE = "aq_has_account"


def set_has_account_cookie(response):
    response.set_cookie(
        HAS_ACCOUNT_COOKIE,
        "1",
        max_age=365 * 24 * 60 * 60,
        httponly=True,
        secure=current_app.config.get("APP_ENV") == "production",
        samesite="Lax",
    )
    return response

_COMMON_PASSWORDS = frozenset(
    {
        "1234567890",
        "12345678901",
        "123456789012",
        "password12",
        "password123",
        "password1234",
        "qwerty1234",
        "qwertyuiop",
        "admin12345",
        "letmein123",
        "welcome123",
        "aquatrack1",
        "demo123456",
        "campus1234",
        "changeme12",
        "iloveyou12",
    }
)

_ph = PasswordHasher()


def hash_password(password):
    return _ph.hash(password)


def verify_password(password_hash, password):
    if not password_hash or not password:
        return False
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def validate_password_strength(password):
    if not isinstance(password, str):
        return "Password must be text."
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Password must be at least {MIN_PASSWORD_LENGTH} characters."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if password.strip().lower() in _COMMON_PASSWORDS:
        return "Password is too common. Choose a stronger password."
    return None


def hash_token(token):
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _now_utc():
    return datetime.now(timezone.utc)


def login_user(db_path, user):
    raw_sid = secrets.token_urlsafe(32)
    now_dt = _now_utc()
    expires_dt = now_dt + timedelta(seconds=SESSION_TTL_SECONDS)
    purge_expired_sessions(db_path, now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    create_user_session(
        db_path,
        hash_token(raw_sid),
        user["id"],
        now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        expires_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    session.clear()
    session.permanent = True
    session["sid"] = raw_sid
    session["uid"] = user["id"]
    session["role"] = user["role"]
    g.current_user = {
        "id": user["id"],
        "role": user["role"],
        "name": user["name"],
        "identifier": user["identifier"],
        "is_active": bool(user.get("is_active", 1)),
    }


def logout_user(db_path):
    raw_sid = session.get("sid")
    if raw_sid:
        revoke_user_session(db_path, hash_token(raw_sid))
    session.clear()
    g.current_user = None


def get_current_user():
    if hasattr(g, "current_user"):
        return g.current_user
    raw_sid = session.get("sid")
    if not raw_sid:
        g.current_user = None
        return None
    now_iso = _now_utc().strftime("%Y-%m-%dT%H:%M:%SZ")
    user = get_user_by_session(current_app.config["DB_PATH"], hash_token(raw_sid), now_iso)
    if not user:
        session.clear()
        g.current_user = None
        return None
    g.current_user = user
    return user


def _is_api_request():
    return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"


def _unauthenticated_response():
    if request.path.startswith("/api/"):
        return jsonify({"error": "Authentication required."}), 401
    if request.path.startswith("/admin"):
        return redirect(url_for("web.admin_login"))
    return redirect(url_for("web.login_page"))


def _forbidden_response():
    if request.path.startswith("/api/"):
        return jsonify({"error": "Forbidden: insufficient permissions."}), 403
    return render_template("403.html", active_page=""), 403


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        user = get_current_user()
        if not user:
            return _unauthenticated_response()
        return fn(*args, **kwargs)

    return wrapper


def role_required(*roles):
    allowed = set(roles)

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            user = get_current_user()
            if not user:
                return _unauthenticated_response()
            if user["role"] not in allowed:
                return _forbidden_response()
            return fn(*args, **kwargs)

        return wrapper

    return decorator


def is_login_throttled(db_path, ip_addr, identifier):
    ip_key = f"ip:{ip_addr or 'local'}"
    acct_key = f"acct:{str(identifier or '').strip().lower()}"
    locked_ip, wait_ip = check_login_throttle(db_path, ip_key)
    locked_acct, wait_acct = check_login_throttle(db_path, acct_key)
    if locked_ip or locked_acct:
        return True, max(wait_ip, wait_acct)
    return False, 0


def record_failed_login(db_path, ip_addr, identifier):
    ip_key = f"ip:{ip_addr or 'local'}"
    acct_key = f"acct:{str(identifier or '').strip().lower()}"
    record_login_failure(db_path, ip_key)
    if identifier:
        record_login_failure(db_path, acct_key)


def clear_login_throttle(db_path, ip_addr, identifier):
    ip_key = f"ip:{ip_addr or 'local'}"
    acct_key = f"acct:{str(identifier or '').strip().lower()}"
    reset_login_throttle(db_path, ip_key)
    if identifier:
        reset_login_throttle(db_path, acct_key)
