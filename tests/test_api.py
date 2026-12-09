import os
import tempfile
import unittest
from datetime import datetime

from cwa import create_app
from cwa.config import IST, get_current_break_status
from cwa.live import subscriber_count, subscribe, unsubscribe


class TestCampusWaterApi(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_cwa.db")
        os.environ["STAFF_PIN"] = "demo1234"
        self.app = create_app({"TESTING": True, "DB_PATH": self.db_path})
        self.client = self.app.test_client()

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _login(self):
        res = self.client.post("/api/staff/login", json={"pin": "demo1234"})
        self.assertEqual(res.status_code, 200)
        return {"Authorization": f"Bearer {res.get_json()['token']}"}

    def test_01_to_10_full_api_workflow(self):
        # Test 1 & Test 8: Initial status is not_verified, no timestamp, only wp-301
        health = self.client.get("/api/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.get_json()["storage"], "sqlite")

        pts = self.client.get("/api/water-points").get_json()
        self.assertEqual(len(pts), 1)
        self.assertEqual(pts[0]["id"], "wp-301")
        self.assertEqual(pts[0]["display_status"], "not_verified")
        self.assertIsNone(pts[0]["status_updated_at"])

        # Break check on fresh DB returns UNKNOWN
        bc_init = self.client.post("/api/break-check", json={"remaining_minutes": 8})
        self.assertEqual(bc_init.status_code, 200)
        self.assertEqual(bc_init.get_json()["code"], "UNKNOWN")

        # Staff route requires token
        self.assertEqual(self.client.get("/api/staff/reports").status_code, 401)
        self.assertEqual(
            self.client.post("/api/staff/login", json={"pin": "wrong"}).status_code, 401
        )
        headers = self._login()

        # Test 2 & Test 3: Student submits report -> appears in public & staff pending lists
        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "wp-301", "note": "Bucket empty at break"},
        )
        self.assertEqual(rep.status_code, 201)
        rep_id = rep.get_json()["id"]

        pub_pending = self.client.get("/api/reports/pending").get_json()
        self.assertEqual(len(pub_pending), 1)
        self.assertNotIn("note", pub_pending[0])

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
        bc_fits = self.client.post("/api/break-check", json={"remaining_minutes": 8}).get_json()
        self.assertEqual(bc_fits["code"], "FITS")
        self.assertEqual(bc_fits["best"]["trip_minutes"], 7.0)

        bc_exceeds = self.client.post("/api/break-check", json={"remaining_minutes": 6}).get_json()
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
                "/api/reports", json={"water_point_id": "wp-301", "note": "x" * 201}
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post(
                "/api/reports", json={"water_point_id": "wp-missing"}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/reports", data="{bad json", content_type="application/json"
            ).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/break-check", json={"remaining_minutes": -1}).status_code,
            400,
        )
        self.assertEqual(
            self.client.post("/api/break-check", json={"remaining_minutes": "abc"}).status_code,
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
        pts2 = client2.get("/api/water-points").get_json()
        self.assertEqual(len(pts2), 2)
        self.assertEqual(pts2[0]["display_status"], "available")

    def test_breaks_endpoint_and_timetable_windows(self):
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
        before = subscriber_count()
        q = subscribe()
        self.assertEqual(subscriber_count(), before + 1)

        rep = self.client.post(
            "/api/reports",
            json={"water_point_id": "wp-301", "note": "SSE test"},
        )
        self.assertEqual(rep.status_code, 201)
        event = q.get_nowait()
        self.assertEqual(event["type"], "changed")
        self.assertEqual(event["water_point_id"], "wp-301")

        unsubscribe(q)
        self.assertEqual(subscriber_count(), before)

    def test_4b_map_off_and_location_validation_and_breakcheck_invariant(self):
        os.environ["ENABLE_MAP"] = "0"
        os.environ["GOOGLE_MAPS_API_KEY"] = ""
        cfg_off = self.client.get("/api/map-config").get_json()
        self.assertFalse(cfg_off["enabled"])

        # Map page serves cleanly when off
        map_page = self.client.get("/map.html")
        self.assertEqual(map_page.status_code, 200)

        headers = self._login()
        # Reject invalid lat/lng
        for bad in ({"lat": 91, "lng": 77}, {"lat": 12, "lng": -181}, {"lat": "x", "lng": 77}):
            res = self.client.patch(
                "/api/staff/water-points/wp-301/location",
                headers=headers,
                json=bad,
            )
            self.assertEqual(res.status_code, 400)

        # Valid lat/lng accepted
        ok = self.client.patch(
            "/api/staff/water-points/wp-301/location",
            headers=headers,
            json={"lat": 12.6418, "lng": 77.4404},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.get_json()["lat"], 12.6418)

        # Break Time Check output is identical with map off vs map on
        bc_off = self.client.post("/api/break-check", json={"remaining_minutes": 10}).get_json()
        os.environ["ENABLE_MAP"] = "1"
        os.environ["GOOGLE_MAPS_API_KEY"] = "test-key"
        bc_on = self.client.post("/api/break-check", json={"remaining_minutes": 10}).get_json()
        self.assertEqual(bc_off, bc_on)
        os.environ["ENABLE_MAP"] = "0"
        os.environ["GOOGLE_MAPS_API_KEY"] = ""


if __name__ == "__main__":
    unittest.main()
