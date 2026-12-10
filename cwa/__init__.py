import os
import secrets
from flask import Flask, jsonify, request, send_from_directory
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge

from .db import init_db
from .routes_public import public_bp
from .routes_staff import staff_bp
from .routes_web import web_bp


def load_env_file(env_path):
    if not os.path.exists(env_path):
        print(
            "[config] .env not found; using defaults (STAFF_PIN=demo1234, PORT=3000, STALE_AFTER_HOURS=3)."
        )
        return False
    with open(env_path, "r", encoding="utf-8") as fh:
        for raw_line in fh:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val
    return True


def create_app(test_config=None):
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_env_file(os.path.join(base_dir, ".env"))

    public_dir = os.path.join(base_dir, "public")
    data_dir = os.path.join(base_dir, "data")
    data_writable = os.access(data_dir, os.W_OK) if os.path.exists(data_dir) else os.access(base_dir, os.W_OK)
    if os.environ.get("VERCEL") or not data_writable:
        default_db = os.path.join("/tmp", "cwa.db")
    else:
        default_db = os.path.join(data_dir, "campus-water.db")

    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=public_dir,
        static_url_path="",
    )
    app.secret_key = (
        os.environ.get("FLASK_SECRET_KEY")
        or os.environ.get("CWA_SECRET_KEY")
        or secrets.token_hex(32)
    )
    app.config["DB_PATH"] = os.environ.get("CWA_DB_PATH") or default_db
    app.config["MAX_CONTENT_LENGTH"] = 10 * 1024

    if test_config:
        app.config.update(test_config)

    init_db(app.config["DB_PATH"])

    app.register_blueprint(web_bp)
    app.register_blueprint(public_bp)
    app.register_blueprint(staff_bp)

    @app.errorhandler(RequestEntityTooLarge)
    def handle_too_large(_err):
        return jsonify({"error": "Request body exceeds 10 KB limit."}), 400

    @app.errorhandler(BadRequest)
    def handle_bad_request(_err):
        return jsonify({"error": "Malformed JSON or bad request."}), 400

    @app.errorhandler(404)
    def handle_not_found(_err):
        if request.path.startswith("/api/"):
            return jsonify({"error": "API route not found."}), 404
        not_found = os.path.join(public_dir, "404.html")
        if os.path.exists(not_found):
            return send_from_directory(public_dir, "404.html"), 404
        return jsonify({"error": "Not found."}), 404

    @app.errorhandler(Exception)
    def handle_unexpected(err):
        app.logger.exception("Unexpected error: %s", err)
        return jsonify({"error": "Unexpected server error."}), 500

    return app
