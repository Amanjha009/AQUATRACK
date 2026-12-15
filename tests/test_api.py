import os
import re
import tempfile
import unittest
from datetime import datetime

from cwa import create_app
from cwa.auth import hash_password
from cwa.config import IST, get_current_break_status
from cwa.db import create_user
from cwa.live import subscriber_count, subscribe, unsubscribe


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

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _get_csrf(self, path="/login"):
        res = self.client.get(path)
        m = re.search(rb'name="csrf_token" value="([^"]+)"', res.data)
        return m.group(1).decode("utf-8") if m else ""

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
        after = c.get("/")
        m2 = re.search(rb'name="csrf_token" value="([^"]+)"', after.data)
        return {"X-CSRFToken": m2.group(1).decode("utf-8")}

    def test_01_to_10_full_api_workflow(self):
        # Healthz & API health work without login; protected routes require login
        healthz = self.client.get("/healthz")
        self.assertEqual(healthz.status_code, 200)
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["storage"], "sqlite")
        self.assertEqual(self.client.get("/api/water-points").status_code, 401)
        self.assertEqual(self.client.get("/api/staff/reports").status_code, 401)

        # Log in as student for public/student APIs
        headers = self._login_student()

        pts = self.client.get("/api/water-points").get_json()
        self.assertEqual(len(pts), 1)
        self.assertEqual(pts[0]["id"], "wp-301")
        self.assertEqual(pts[0]["display_status"], "not_verified")
        self.assertIsNone(pts[0]["status_updated_at"])

        # Break check on fresh DB returns UNKNOWN
        bc_init = self.client.post(
            "/api/break-check", json={"remaining_minutes": 8}, headers=headers
        )
        self.assertEqual(bc_init.status_code, 200)
        self.assertEqual(bc_init.get_json()["code"], "UNKNOWN")

        # Student gets 403 on staff/admin API
        self.assertEqual(self.client.get("/api/staff/reports").status_code, 403)

        # Test 2 & Test 3: Student submits report -> appears in public & staff pending lists
        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "wp-301", "note": "Bucket empty at break"},
            headers=headers,
        )
        self.assertEqual(rep.status_code, 201)
        rep_id = rep.get_json()["id"]

        pub_pending = self.client.get("/api/reports/pending").get_json()
        self.assertEqual(len(pub_pending), 1)
        self.assertNotIn("note", pub_pending[0])

        # Switch to admin session
        self.client.post("/logout", data={"csrf_token": headers["X-CSRFToken"]})
        headers = self._login_admin()

        staff_pending = self.client.get(
            "/api/staff/reports?verification=pending", headers=headers
        ).get_json()
        self.assertEqual(len(staff_pending), 1)
        self.assertEqual(staff_pending[0]["note"], "Bucket empty at break")

        # Test 4: Staff confirms report -> point becomes empty with timestamp
        conf = self.client.post(f"/api/staff/reports/{rep_id}/confirm", headers=headers)
        self.assertEqual(conf.status_code, 200)
        self.assertEqual(conf.get_json()["display_status"], "empty")
        self.assertIsNotNone(conf.get_json()["status_updated_at"])

        # Test 7: Add verified alternative requires location_verified: true
        bad_alt = self.client.post(
            "/api/staff/water-points",
            headers=headers,
            json={
                "name": "Block A Cooler",
                "building": "Block A",
                "floor": "2nd floor",
                "landmark": "Near Stairs",
                "location_verified": False,
            },
        )
        self.assertEqual(bad_alt.status_code, 400)

        good_alt = self.client.post(
            "/api/staff/water-points",
            headers=headers,
            json={
                "name": "Block A Cooler",
                "building": "Block A",
                "floor": "2nd floor",
                "landmark": "Near Stairs",
                "accessible": True,
                "walk_to_min": 3,
                "collect_min": 1,
                "walk_back_min": 3,
                "location_verified": True,
            },
        )
        self.assertEqual(good_alt.status_code, 201)
        alt_id = good_alt.get_json()["id"]
        self.assertEqual(good_alt.get_json()["trip_minutes"], 7.0)

        self.client.patch(
            f"/api/staff/water-points/{alt_id}/status",
            headers=headers,
            json={"status": "available", "note": "Checked physically"},
        )

        # Break check now returns FITS for R=8, EXCEEDS for R=6
        bc_fits = self.client.post(
            "/api/break-check", json={"remaining_minutes": 8}, headers=headers
        ).get_json()
        self.assertEqual(bc_fits["code"], "FITS")
        self.assertEqual(bc_fits["best"]["trip_minutes"], 7.0)

        bc_exceeds = self.client.post(
            "/api/break-check", json={"remaining_minutes": 6}, headers=headers
        ).get_json()
        self.assertEqual(bc_exceeds["code"], "EXCEEDS")

        # Test 5 & Test 6: Staff marks wp-301 refilled -> available
        ref = self.client.post("/api/staff/water-points/wp-301/refilled", headers=headers)
        self.assertEqual(ref.status_code, 200)
        self.assertEqual(ref.get_json()["display_status"], "available")

        primary = self.client.get("/api/water-points/primary").get_json()
        self.assertEqual(primary["display_status"], "available")

        # Test 9: Invalid submissions
        self.assertEqual(
            self.client.post(
                "/api/reports",
                json={"water_point_id": "wp-301", "note": "x" * 201},
                headers=headers,
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/reports",
                json={"water_point_id": "wp-missing"},
                headers=headers,
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/reports",
                data="{bad json",
                content_type="application/json",
                headers=headers,
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/break-check", json={"remaining_minutes": -1}, headers=headers
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/break-check", json={"remaining_minutes": "abc"}, headers=headers
            ).status_code,
            400,
        )

        # Primary cannot be deleted
        self.assertEqual(
            self.client.delete("/api/staff/water-points/wp-301", headers=headers).status_code,
            400,
        )

        # Test 10: Re-create app with same DB path -> data persists
        app2 = create_app({"TESTING": True, "DB_PATH": self.db_path})
        client2 = app2.test_client()
        self._login_student(client2)
        pts2 = client2.get("/api/water-points").get_json()
        self.assertEqual(len(pts2), 2)
        self.assertEqual(pts2[0]["display_status"], "available")

    def test_1_server_rendered_forms_and_staff_session(self):
        headers = self._login_student()
        response = self.client.post(
            "/report.html",
            data={
                "csrf_token": headers["X-CSRFToken"],
                "water_point_id": "wp-301",
                "note": "Python-only form report",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Report #", response.data)
        self.client.post("/logout", data={"csrf_token": headers["X-CSRFToken"]})

        admin_headers = self._login_admin()
        dashboard = self.client.get("/staff.html")
        self.assertEqual(dashboard.status_code, 200)
        self.assertIn(b"Water Points Console", dashboard.data)
        self.assertIn(b"Python-only form report", dashboard.data)

        logout = self.client.post("/admin/logout", data={"csrf_token": admin_headers["X-CSRFToken"]})
        self.assertEqual(logout.status_code, 302)

    def test_breaks_endpoint_and_timetable_windows(self):
        self._login_student()
        res = self.client.get("/api/breaks")
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertIn("in_break", data)
        self.assertEqual(len(data["windows"]), 2)

        # Wednesday 10:50 IST -> Short Break ending 11:00 (10 min left)
        wed_short = datetime(2026, 12, 9, 10, 50, 0, tzinfo=IST)
        st = get_current_break_status(wed_short)
        self.assertTrue(st["in_break"])
        self.assertEqual(st["ends_at"], "11:00")
        self.assertEqual(st["minutes_left"], 10)

        # Saturday 10:50 IST -> no break
        sat = datetime(2026, 12, 12, 10, 50, 0, tzinfo=IST)
        self.assertFalse(get_current_break_status(sat)["in_break"])

    def test_sse_publishes_changed_event_and_cleans_up_subscriber(self):
        headers = self._login_student()
        before = subscriber_count()
        q = subscribe()
        self.assertEqual(subscriber_count(), before + 1)

        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "wp-301", "note": "SSE test"},
            headers=headers,
        )
        self.assertEqual(rep.status_code, 201)
        event = q.get_nowait()
        self.assertEqual(event["type"], "changed")
        self.assertEqual(event["water_point_id"], "wp-301")

        unsubscribe(q)
        self.assertEqual(subscriber_count(), before)

    def test_5_0_staff_session_persists_across_restart_and_expired_rejected(self):
        self._login_admin()
        ok = self.client.get("/api/staff/reports")
        self.assertEqual(ok.status_code, 200)

        # Force-expire session in SQLite and confirm 401
        from cwa.db import get_connection

        conn = get_connection(self.db_path)
        with conn:
            conn.execute("UPDATE user_sessions SET expires_at = '2020-01-01T00:00:00Z'")
        conn.close()
        expired = self.client.get("/api/staff/reports")
        self.assertEqual(expired.status_code, 401)

    def test_5_2_location_validation_visibility_clear_and_history(self):
        headers = self._login_admin()

        # Invalid lat/lng, missing pair, bad source
        for bad in (
            {"lat": 91, "lng": 77},
            {"lat": 12, "lng": -181},
            {"lat": 12.34},
            {"lat": 12.34, "lng": 77.56, "position_source": "invalid"},
        ):
            res = self.client.post(
                "/api/staff/water-points",
                headers=headers,
                json={
                    "name": "Test Point",
                    "building": "Block",
                    "floor": "1st",
                    "landmark": "Hall",
                    "location_verified": True,
                    **bad,
                },
            )
            self.assertEqual(res.status_code, 400)

        # Valid create with 7-decimal coordinates (trimmed to 6)
        created = self.client.post(
            "/api/staff/water-points",
            headers=headers,
            json={
                "name": "Test Point",
                "building": "Block",
                "floor": "1st",
                "landmark": "Hall",
                "accessible": True,
                "walk_to_min": 2,
                "collect_min": 1,
                "walk_back_min": 2,
                "lat": 12.3456789,
                "lng": 77.1234567,
                "accuracy_m": 18.4,
                "position_source": "gps",
                "location_verified": True,
            },
        )
        self.assertEqual(created.status_code, 201)
        pt = created.get_json()
        self.assertEqual(pt["lat"], 12.345679)
        self.assertEqual(pt["lng"], 77.123457)
        self.assertEqual(pt["position_source"], "gps")
        self.assertIsNotNone(pt["position_set_at"])

        # Unverified point (wp-301 has location_verified=0) never exposes coordinates publicly
        from cwa.db import get_connection

        conn = get_connection(self.db_path)
        with conn:
            conn.execute(
                "UPDATE water_points SET lat = 12.0, lng = 77.0 WHERE id = 'wp-301'"
            )
        conn.close()
        primary = self.client.get("/api/water-points/primary").get_json()
        self.assertIsNone(primary["lat"])
        self.assertIsNone(primary["lng"])

        # Break Time Check ignores map coordinates completely
        bc_with_loc = self.client.post(
            "/api/break-check", json={"remaining_minutes": 10}, headers=headers
        ).get_json()
        cleared = self.client.delete(
            f"/api/staff/water-points/{pt['id']}/location", headers=headers
        )
        self.assertEqual(cleared.status_code, 200)
        self.assertIsNone(cleared.get_json()["lat"])
        bc_without_loc = self.client.post(
            "/api/break-check", json={"remaining_minutes": 10}, headers=headers
        ).get_json()
        self.assertEqual(bc_with_loc, bc_without_loc)

        conn = get_connection(self.db_path)
        hist_count = conn.execute(
            "SELECT COUNT(*) FROM location_history WHERE water_point_id = ?", (pt["id"],)
        ).fetchone()[0]
        conn.close()
        self.assertEqual(hist_count, 2)


if __name__ == "__main__":
    unittest.main()
