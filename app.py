import os
import sys
from cwa import create_app

app = create_app()

if __name__ == "__main__":
    is_prod = os.environ.get("APP_ENV", "").strip().lower() == "production"
    if is_prod:
        print(
            "In production, run with gunicorn: gunicorn -w 2 -b 127.0.0.1:3000 app:app",
            file=sys.stderr,
        )
        sys.exit(1)
    dev_mode = "--dev" in sys.argv
    host = os.environ.get("HOST") or "127.0.0.1"
    port = int(os.environ.get("PORT") or 3000)
    print(f"AquaTrack running at http://{host}:{port} (storage: sqlite)")
    app.run(
        host=host,
        port=port,
        debug=dev_mode,
        use_reloader=dev_mode,
        threaded=True,
    )
