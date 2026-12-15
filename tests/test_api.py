import os
import re
import tempfile
import unittest

from cwa import create_app
from cwa.auth import hash_password
from cwa.db import create_user, get_connection
from cwa.live import subscriber_count, subscribe, unsubscribe
from scripts.seed_stations import seed_survey_stations


class TestCampusWaterApi(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_cwa.db")
        self.app = create_app({"TESTING": True, "DB_PATH": self.db_path})
        self.client = self.app.test_client()
        create_user(
            self.db_path,
            "admin",
            "Test Admin",
            "+919876543210",
            hash_password("AdminPass1234!"),
            phone="+919876543210",
        )
        create_user(
            self.db_path,
            "student",
            "Test Student",
            "26btrcf001@jainuniversity.ac.in",
            hash_password("StudentPass1234!"),
        )
        seed_survey_stations(self.db_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _login_admin(self, client=None):
        c = client or self.client
        res = c.get("/admin/login")
        m = re.search(rb'name="csrf_token" value="([^"]+)"', res.data)
        tok = m.group(1).decode("utf-8")
        login = c.post(
            "/admin/login",
            data={
                "csrf_token": tok,
                "phone": "9876543210",
                "password": "AdminPass1234!",
            },
        )
        self.assertEqual(login.status_code, 302)
        after = c.get("/admin/manager")
        m2 = re.search(rb'name="csrf_token" value="([^"]+)"', after.data)
        return {"X-CSRFToken": m2.group(1).decode("utf-8")}

    def _login_student(self, client=None):
        c = client or self.client
        res = c.get("/login")
        m = re.search(rb'name="csrf_token" value="([^"]+)"', res.data)
        tok = m.group(1).decode("utf-8")
        login = c.post(
            "/login",
            data={
                "csrf_token": tok,
                "identifier": "26btrcf001@jainuniversity.ac.in",
                "password": "StudentPass1234!",
            },
        )
        self.assertEqual(login.status_code, 302)
        after = c.get("/floors")
        m2 = re.search(rb'name="csrf_token" value="([^"]+)"', after.data)
        return {"X-CSRFToken": m2.group(1).decode("utf-8")}

    def test_full_dispenser_api_workflow(self):
        healthz = self.client.get("/healthz")
        self.assertEqual(healthz.status_code, 200)
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["storage"], "sqlite")
        self.assertEqual(self.client.get("/api/dispensers").status_code, 401)
        self.assertEqual(self.client.get("/api/staff/reports").status_code, 401)

        headers = self._login_student()

        pts = self.client.get("/api/dispensers").get_json()
        self.assertEqual(len(pts), 10)
        self.assertEqual(self.client.get("/api/staff/reports").status_code, 403)

        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "disp-b207", "note": "Dispenser empty on 2nd floor"},
            headers=headers,
        )
        self.assertEqual(rep.status_code, 201)
        rep_id = rep.get_json()["id"]

        pub_pending = self.client.get("/api/reports/pending").get_json()
        self.assertEqual(len(pub_pending), 1)
        self.assertNotIn("note", pub_pending[0])

        self.client.post("/logout", data={"csrf_token": headers["X-CSRFToken"]})
        headers = self._login_admin()

        staff_pending = self.client.get("/api/staff/reports?verification=pending").get_json()
        self.assertEqual(len(staff_pending), 1)
        self.assertEqual(staff_pending[0]["note"], "Dispenser empty on 2nd floor")

        conf = self.client.post(f"/api/staff/reports/{rep_id}/confirm", headers=headers)
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.get_json()["display_status"], "empty")

        ref = self.client.post("/api/staff/dispensers/disp-b207/refilled", headers=headers)
        self.assertEqual(ref.status_code, 200)
        self.assertEqual(ref.get_json()["display_status"], "available")

        created = self.client.post(
            "/api/staff/dispensers",
            headers=headers,
            json={
                "code": "B-208",
                "floor": 2,
                "block": "B",
                "room_no": "208",
                "room_label": "Seminar Hall",
                "lat": 12.64185,
                "lng": 77.44085,
                "pin_x_pct": 50.0,
                "pin_y_pct": 50.0,
            },
        )
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.get_json()["code"], "B-208")

        # Persists across app restart
        app2 = create_app({"TESTING": True, "DB_PATH": self.db_path})
        client2 = app2.test_client()
        self._login_student(client2)
        pts2 = client2.get("/api/dispensers").get_json()
        self.assertEqual(len(pts2), 11)

    def test_server_rendered_report_and_admin_dispensers(self):
        headers = self._login_student()
        response = self.client.post(
            "/report.html",
            data={
                "csrf_token": headers["X-CSRFToken"],
                "water_point_id": "disp-b207",
                "note": "Python-only form report",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Report #", response.data)
        self.client.post("/logout", data={"csrf_token": headers["X-CSRFToken"]})

        admin_headers = self._login_admin()
        dashboard = self.client.get("/admin/dispensers")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Dispensers &amp; Pin Placement", dashboard.data)
        self.assertIn(b"Python-only form report", dashboard.data)

        logout = self.client.post("/admin/logout", data={"csrf_token": admin_headers["X-CSRFToken"]})
        self.assertEqual(logout.status_code, 302)

    def test_sse_publishes_changed_event_and_cleans_up_subscriber(self):
        headers = self._login_student()
        before = subscriber_count()
        q = subscribe()
        self.assertEqual(subscriber_count(), before + 1)

        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "disp-b207", "note": "SSE test"},
            headers=headers,
        )
        self.assertEqual(rep.status_code, 201)
        event = q.get_nowait()
        self.assertEqual(event["type"], "changed")
        self.assertEqual(event["water_point_id"], "disp-b207")

        unsubscribe(q)
        self.assertEqual(subscriber_count(), before)

    def test_session_persists_across_restart_and_expired_rejected(self):
        self._login_admin()
        ok = self.client.get("/api/staff/reports")
        self.assertEqual(ok.status_code, 200)

        conn = get_connection(self.db_path)
        with conn:
            conn.execute("UPDATE user_sessions SET expires_at = '2020-01-01T00:00:00Z'")
        conn.close()
        expired = self.client.get("/api/staff/reports")
        self.assertEqual(expired.status_code, 401)


if __name__ == "__main__":
    unittest.main()
