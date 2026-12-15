from flask import g, request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_wtf.csrf import CSRFProtect


def _user_or_ip_key():
    user = getattr(g, "current_user", None)
    if user and user.get("id"):
        return f"user:{user['id']}"
    return get_remote_address()


csrf = CSRFProtect()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[],
)
