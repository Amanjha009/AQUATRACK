import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from cwa import create_app


def main():
    os.environ["STAFF_PIN"] = "demo1234"
    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = os.path.join(tmp_dir, "smoke.db")
        app = create_app({"TESTING": True, "DB_PATH": db_path})
        client = app.test_client()

        health = client.get("/api/health")
        assert health.status_code == 200 and health.get_json()["ok"] is True

        primary = client.get("/api/water-points/primary")
        assert primary.status_code == 200
        assert primary.get_json()["display_status"] == "not_verified"

        rep = client.post(
            "/api/reports",
            json={"water_point_id": "wp-301", "note": "Smoke test empty"},
        )
        assert rep.status_code == 201

        login = client.post("/api/staff/login", json={"pin": "demo1234"})
        assert login.status_code == 200
        assert "token" in login.get_json()

        bc = client.post("/api/break-check", json={"remaining_minutes": 10})
        assert bc.status_code == 200
        assert bc.get_json()["code"] == "UNKNOWN"

    print("SMOKE TEST PASSED: health, status, report, staff login, break-check")


if __name__ == "__main__":
    main()
