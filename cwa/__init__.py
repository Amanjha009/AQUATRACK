import os
import secrets
import tempfile
from datetime import timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request, send_from_directory
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import BadRequest, HTTPException, RequestEntityTooLarge
from werkzeug.middleware.proxy_fix import ProxyFix

from .auth import get_current_user
from .db import init_db
from .extensions import csrf, limiter
from .routes_complaints import complaints_bp
from .routes_public import public_bp
from .routes_staff import staff_bp
from .routes_web import web_bp

_WEAK_SECRETS = frozenset({"demo1234", "secret", "changeme", "dev", "password", "aquatrack"})


def _resolve_secret_key(app_env, test_config):
    key = ""
    if test_config and test_config.get("SECRET_KEY"):
        key = str(test_config["SECRET_KEY"]).strip()
    else:
        key = (
            os.environ.get("SECRET_KEY")
            or os.environ.get("FLASK_SECRET_KEY")
            or os.environ.get("CWA_SECRET_KEY")
            or ""
        ).strip()

    if app_env == "production":
        if len(key.encode("utf-8")) < 32 or key.lower() in _WEAK_SECRETS:
            raise RuntimeError(
                "SECRET_KEY must be set to a random value of at least 32 bytes in production."
            )
        return key

    if not key:
        if test_config and test_config.get("TESTING"):
            return "test-only-ephemeral-secret-key-32bytes!!"
        # Dev fallback: stable per-process random key (set SECRET_KEY in .env for persistence)
        return secrets.token_hex(32)
    return key


def create_app(test_config=None):
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_dotenv(os.path.join(base_dir, ".env"), override=False)

    app_env = (os.environ.get("APP_ENV") or "development").strip().lower()
    if test_config and "APP_ENV" in test_config:
        app_env = str(test_config["APP_ENV"]).strip().lower()

    public_dir = os.path.join(base_dir, "public")
    data_dir = os.path.join(base_dir, "data")
    data_writable = (
        os.access(data_dir, os.W_OK)
        if os.path.exists(data_dir)
        else os.access(base_dir, os.W_OK)
    )
    if os.environ.get("VERCEL") or not data_writable:
        default_db = os.path.join(tempfile.gettempdir(), "cwa.db")
    else:
        default_db = os.path.join(data_dir, "campus-water.db")

    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=public_dir,
        static_url_path="",
    )

    app.config["APP_ENV"] = app_env
    app.config["SECRET_KEY"] = _resolve_secret_key(app_env, test_config)
    app.config["DB_PATH"] = os.environ.get("CWA_DB_PATH") or default_db
    app.config["UPLOAD_DIR"] = os.environ.get("UPLOAD_DIR") or os.path.join(
        base_dir, "instance", "uploads"
    )
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SECURE"] = app_env == "production"
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=8)
    app.config["WTF_CSRF_TIME_LIMIT"] = 8 * 60 * 60
    app.config["RATELIMIT_STORAGE_URI"] = os.environ.get("RATELIMIT_STORAGE_URI") or "memory://"
    app.config["RATELIMIT_HEADERS_ENABLED"] = True

    if test_config:
        app.config.update(test_config)
        if "APP_ENV" in test_config and "SESSION_COOKIE_SECURE" not in test_config:
            app.config["SESSION_COOKIE_SECURE"] = app.config["APP_ENV"] == "production"

    if app.config.get("APP_ENV") == "production":
        app.config["DEBUG"] = False

    trusted_hops = int(os.environ.get("TRUSTED_PROXY_HOPS") or 0)
    if trusted_hops > 0:
        app.wsgi_app = ProxyFix(
            app.wsgi_app,
            x_for=trusted_hops,
            x_proto=trusted_hops,
            x_host=trusted_hops,
            x_prefix=trusted_hops,
        )

    @app.before_request
    def _set_upload_limit():
        if request.method == "POST" and (
            request.path == "/complaints/new"
            or (request.path.startswith("/complaints/") and request.path.endswith("/complete"))
        ):
            request.max_content_length = 16 * 1024 * 1024

    csrf.init_app(app)
    limiter.init_app(app)
    init_db(app.config["DB_PATH"])

    @app.context_processor
    def inject_user():
        return {"current_user": get_current_user()}

    @app.get("/healthz")
    def healthz():
        return jsonify({"ok": True, "storage": "sqlite"})

    app.register_blueprint(web_bp)
    app.register_blueprint(complaints_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(staff_bp)

    @app.after_request
    def _add_security_headers(resp):
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "img-src 'self' data:; "
            "script-src 'self'; "
            "style-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Permissions-Policy"] = "geolocation=(self), camera=(), microphone=()"
        if app.config.get("APP_ENV") == "production" or request.is_secure:
            resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if get_current_user() and not request.path.startswith(("/css/", "/js/", "/favicon.svg", "/manifest.json")):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(429)
    def handle_rate_limit(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "Rate limit exceeded. Please try again later."}), 429
        return render_template("error.html", code=429, message="Too many requests. Please slow down and try again later."), 429

    @app.errorhandler(CSRFError)
    def handle_csrf_error(err):
        if request.path.startswith("/api/"):
            return jsonify({"error": f"CSRF validation failed: {err.description}"}), 400
        return render_template("error.html", code=400, message="Session or form token expired. Please reload and try again."), 400

    @app.errorhandler(RequestEntityTooLarge)
    def handle_too_large(_err):
        msg = "Upload is too large. Keep each photo under 5 MB (max 16 MB total)."
        if request.path.startswith("/api/"):
            return jsonify({"error": msg}), 413
        return render_template("error.html", code=413, message=msg), 413

    @app.errorhandler(BadRequest)
    def handle_bad_request(_err):
        msg = "Malformed request or invalid form submission."
        if request.path.startswith("/api/"):
            return jsonify({"error": msg}), 400
        return render_template("error.html", code=400, message=msg), 400

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "API route not found."}), 404
        not_found = os.path.join(public_dir, "404.html")
        if os.path.exists(not_found):
            return send_from_directory(public_dir, "404.html"), 404
        return jsonify({"error": "Not found."}), 404

    @app.errorhandler(HTTPException)
    def handle_http_exception(err):
        if err.code == 405 and request.path.startswith("/api/"):
            return jsonify({"error": "API route not found."}), 404
        if request.path.startswith("/api/"):
            return jsonify({"error": err.description}), err.code
        return render_template("error.html", code=err.code, message=err.description), err.code

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        ref_id = secrets.token_hex(4)
        app.logger.exception("Unhandled error [ref=%s]: %s", ref_id, err)
        if request.path.startswith("/api/"):
            return jsonify({"error": "Unexpected server error.", "ref": ref_id}), 500
        return (
            render_template(
                "error.html",
                code=500,
                message="An unexpected server error occurred.",
                ref_id=ref_id,
            ),
            500,
        )

    return app
