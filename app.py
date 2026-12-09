import os
from cwa import create_app

app = create_app()

if __name__ == "__main__":
    host = os.environ.get("HOST") or "127.0.0.1"
    port = int(os.environ.get("PORT") or 3000)
    print(f"Campus Water Access running at http://{host}:{port} (storage: sqlite)")
    app.run(host=host, port=port, debug=False, threaded=True)
