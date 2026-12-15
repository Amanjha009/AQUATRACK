import io
import os
import re
import tempfile
import unittest

from PIL import Image

from cwa import create_app
from cwa.auth import hash_password
from cwa.db import create_user, get_connection, set_point_status
from cwa.live import MAX_SSE_PER_IP, subscribe, unsubscribe
from cwa.validate import sanitize_csv_cell
from scripts.seed_stations import seed_survey_stations


def _make_jpeg_bytes(width=100, height=100, with_exif=False):
    img = Image.new("RGB", (width, height), color=(16, 185, 129))
    buf = io.BytesIO()
    if with_exif:
        exif = Image.Exif()
        exif[0x013B] = "SecretPhotographer"  # Artist tag
        exif[0x010F] = "TestCamera"  # Make tag
        img.save(buf, format="JPEG", exif=exif.tobytes())
    else:
        img.save(buf, format="JPEG")
    buf.seek(0)
    return buf.getvalue()


class TestSecurityAndComplaints(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "sec_test.db")
        self.upload_dir = os.path.join(self.tmp_dir.name, "uploads")
        self.app = create_app(
            {
                "TESTING": True,
                "DB_PATH": self.db_path,
                "UPLOAD_DIR": self.upload_dir,
            }
        )
        self.client = self.app.test_client()

        self.admin, _ = create_user(
            self.db_path, "admin", "Admin User", "admin@jain.edu", hash_password("AdminStrong99!")
        )
        self.manager, _ = create_user(
            self.db_path, "manager", "Manager User", "mgr@jain.edu", hash_password("ManagerStrong99!")
        )
        self.ground1, _ = create_user(
            self.db_path, "ground_staff", "Ground One", "ground1", hash_password("GroundStrong99!")
        )
        self.ground2, _ = create_user(
            self.db_path, "ground_staff", "Ground Two", "ground2", hash_password("GroundStrong99!")
        )
        self.student1, _ = create_user(
            self.db_path, "student", "Student One", "stu001", hash_password("StudentStrong99!")
        )
        self.student2, _ = create_user(
            self.db_path, "student", "Student Two", "stu002", hash_password("StudentStrong99!")
        )
        seed_survey_stations(self.db_path)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def _csrf(self, client, path="/login"):
        res = client.get(path)
        m = re.search(rb'name="csrf_token" value="([^"]+)"', res.data)
        return m.group(1).decode("utf-8") if m else ""

    def _login(self, client, identifier, password, admin_portal=False):
        path = "/admin/login" if admin_portal else "/login"
        tok = self._csrf(client, path)
        data = {"csrf_token": tok, "identifier": identifier, "password": password}
        if not admin_portal:
            data["action"] = "login"
        res = client.post(path, data=data)
        self.assertEqual(res.status_code, 302)
        after_path = "/admin/ground" if admin_portal else "/"
        return self._csrf(client, after_path)

    def test_role_isolation_and_home_gate(self):
        # Unauthenticated home shows Student Login gate
        home = self.client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"Student Sign In", home.data)
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/complaints").status_code, 302)

        # Student gets 403 on all /admin/* routes
        c_stu = self.app.test_client()
        self._login(c_stu, "stu001", "StudentStrong99!")
        for admin_path in ("/admin/login", "/admin/ground", "/admin/manager", "/admin/users", "/staff.html"):
            self.assertEqual(c_stu.get(admin_path).status_code, 403, f"Expected 403 on {admin_path}")

        # Ground staff gets 403 on manager and admin routes
        c_gnd = self.app.test_client()
        self._login(c_gnd, "ground1", "GroundStrong99!", admin_portal=True)
        self.assertEqual(c_gnd.get("/admin/ground").status_code, 200)
        self.assertEqual(c_gnd.get("/admin/manager").status_code, 403)
        self.assertEqual(c_gnd.get("/admin/users").status_code, 403)

        # Manager gets 403 on admin-only /admin/users and reset_clean
        c_mgr = self.app.test_client()
        mgr_tok = self._login(c_mgr, "mgr@jain.edu", "ManagerStrong99!", admin_portal=True)
        self.assertEqual(c_mgr.get("/admin/manager").status_code, 200)
        self.assertEqual(c_mgr.get("/admin/users").status_code, 403)
        self.assertEqual(
            c_mgr.post("/staff.html", data={"csrf_token": mgr_tok, "action": "reset_clean"}).status_code,
            403,
        )

    def test_csrf_rejection(self):
        c = self.app.test_client()
        self._login(c, "stu001", "StudentStrong99!")
        res = c.post("/report.html", data={"water_point_id": "wp-301", "note": "No CSRF"})
        self.assertEqual(res.status_code, 400)

    def test_password_hashing_and_login_lockout(self):
        conn = get_connection(self.db_path)
        row = conn.execute("SELECT password_hash FROM users WHERE identifier = 'stu001'").fetchone()
        conn.close()
        self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        self.assertNotIn("StudentStrong99!", row["password_hash"])

        # 5 failed logins trigger lockout (429)
        c = self.app.test_client()
        tok = self._csrf(c, "/login")
        for i in range(5):
            r = c.post(
                "/login",
                data={"csrf_token": tok, "action": "login", "identifier": "stu001", "password": f"WrongPass{i}!!"},
            )
            self.assertEqual(r.status_code, 401)
            self.assertIn(b"Invalid credentials", r.data)
        locked = c.post(
            "/login",
            data={"csrf_token": tok, "action": "login", "identifier": "stu001", "password": "StudentStrong99!"},
        )
        self.assertEqual(locked.status_code, 429)

    def test_full_complaint_e2e_idor_and_exif_stripping(self):
        # 1. Student 1 signs up via /login
        c_stu1 = self.app.test_client()
        tok1 = self._csrf(c_stu1, "/login")
        signup = c_stu1.post(
            "/login",
            data={
                "csrf_token": tok1,
                "action": "signup",
                "name": "New Student",
                "identifier": "newstu99",
                "password": "NewStudentPass99!",
                "confirm_password": "NewStudentPass99!",
                "privacy_consent": "on",
            },
        )
        self.assertEqual(signup.status_code, 302)
        tok1 = self._csrf(c_stu1, "/complaints/new")

        # 2. Student 1 raises complaint with EXIF-laden JPEG and path-traversal filename
        exif_jpg = _make_jpeg_bytes(with_exif=True)
        create_res = c_stu1.post(
            "/complaints/new",
            data={
                "csrf_token": tok1,
                "station_id": "wp-s1",
                "category": "empty",
                "description": "Water cooler is completely empty",
                "lat": "12.642098",
                "lng": "77.440801",
                "accuracy_m": "8.5",
                "photos": (io.BytesIO(exif_jpg), "../../etc/passwd.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(create_res.status_code, 302)
        comp_url = create_res.headers["Location"]
        comp_id = int(comp_url.rstrip("/").split("/")[-1])

        detail = c_stu1.get(f"/complaints/{comp_id}")
        self.assertEqual(detail.status_code, 200)
        m = re.search(rb"/media/([A-Za-z0-9_.-]+)", detail.data)
        self.assertIsNotNone(m)
        before_key = m.group(1).decode("utf-8")
        self.assertNotIn("passwd", before_key)

        # Verify EXIF stripped on served image + nosniff header
        media_res = c_stu1.get(f"/media/{before_key}")
        self.assertEqual(media_res.status_code, 200)
        self.assertEqual(media_res.headers.get("X-Content-Type-Options"), "nosniff")
        with Image.open(io.BytesIO(media_res.data)) as served_img:
            self.assertEqual(len(served_img.getexif()), 0)

        # 3. IDOR: Student 2 gets 403 on Student 1's complaint and media
        c_stu2 = self.app.test_client()
        self._login(c_stu2, "stu002", "StudentStrong99!")
        self.assertEqual(c_stu2.get(f"/complaints/{comp_id}").status_code, 403)
        self.assertEqual(c_stu2.get(f"/media/{before_key}").status_code, 403)

        # 4. Manager assigns to ground1
        c_mgr = self.app.test_client()
        mgr_tok = self._login(c_mgr, "mgr@jain.edu", "ManagerStrong99!", admin_portal=True)
        assign_res = c_mgr.post(
            f"/complaints/{comp_id}/assign",
            data={"csrf_token": mgr_tok, "ground_staff_id": str(self.ground1["id"]), "note": "Please refill"},
        )
        self.assertEqual(assign_res.status_code, 302)

        # Ground2 (not assigned) gets 403
        c_gnd2 = self.app.test_client()
        self._login(c_gnd2, "ground2", "GroundStrong99!", admin_portal=True)
        self.assertEqual(c_gnd2.get(f"/complaints/{comp_id}").status_code, 403)

        # 5. Ground1 uploads after-photo -> completed_pending_review
        c_gnd1 = self.app.test_client()
        gnd_tok = self._login(c_gnd1, "ground1", "GroundStrong99!", admin_portal=True)
        after_jpg = _make_jpeg_bytes(with_exif=False)
        comp_res = c_gnd1.post(
            f"/complaints/{comp_id}/complete",
            data={
                "csrf_token": gnd_tok,
                "note": "Refilled tank",
                "photos": (io.BytesIO(after_jpg), "after.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(comp_res.status_code, 302)

        # 6. Manager approves -> resolved
        rev_res = c_mgr.post(
            f"/complaints/{comp_id}/review",
            data={"csrf_token": mgr_tok, "decision": "resolved", "note": "Verified"},
        )
        self.assertEqual(rev_res.status_code, 302)

        # Student sees resolved status and both before/after photos
        final_detail = c_stu1.get(f"/complaints/{comp_id}")
        self.assertEqual(final_detail.status_code, 200)
        self.assertIn(b"resolved", final_detail.data)
        self.assertIn(b"After photo", final_detail.data)

    def test_upload_rejections_and_geofence(self):
        c = self.app.test_client()
        tok = self._login(c, "stu001", "StudentStrong99!")

        # Coordinates > 300m from campus rejected
        far_res = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "wp-s1",
                "category": "empty",
                "description": "Far away coordinates test",
                "lat": "12.9716",
                "lng": "77.5946",
                "photos": (io.BytesIO(_make_jpeg_bytes()), "ok.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(far_res.status_code, 400)

        # Wrong file type (text masquerading as .jpg) rejected
        bad_type = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "wp-s1",
                "category": "empty",
                "description": "Bad file type test",
                "lat": "12.642098",
                "lng": "77.440801",
                "photos": (io.BytesIO(b"<html>not an image</html>"), "fake.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_type.status_code, 400)

        # Oversize (> 5 MB) rejected
        big = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "wp-s1",
                "category": "empty",
                "description": "Oversize file test",
                "lat": "12.642098",
                "lng": "77.440801",
                "photos": (io.BytesIO(b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024 + 100)), "big.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertIn(big.status_code, (400, 413))

    def test_security_headers_exposed_files_csv_and_prod_guard(self):
        # Exposed files return 404
        for p in ("/.env", "/.git/HEAD", "/data/campus-water.db", "/instance/", "/requirements.txt", "/app.py"):
            self.assertEqual(self.client.get(p).status_code, 404, f"Exposed path {p} did not return 404")

        # Security headers present
        res = self.client.get("/login")
        self.assertIn("default-src 'self'", res.headers.get("Content-Security-Policy", ""))
        self.assertEqual(res.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(res.headers.get("X-Frame-Options"), "DENY")
        self.assertEqual(res.headers.get("Referrer-Policy"), "same-origin")
        self.assertIn("geolocation=(self)", res.headers.get("Permissions-Policy", ""))

        # CSV formula injection neutralised
        self.assertEqual(sanitize_csv_cell("=CMD()"), "'=CMD()")
        self.assertEqual(sanitize_csv_cell("+1+1"), "'+1+1")
        self.assertEqual(sanitize_csv_cell("-1"), "'-1")
        self.assertEqual(sanitize_csv_cell("@SUM(A1)"), "'@SUM(A1)")

        # Production refuses weak/short SECRET_KEY and disables DEBUG
        with self.assertRaises(RuntimeError):
            create_app({"APP_ENV": "production", "SECRET_KEY": "demo1234", "DB_PATH": self.db_path})
        prod_app = create_app(
            {
                "APP_ENV": "production",
                "SECRET_KEY": "a" * 40,
                "DB_PATH": self.db_path,
                "UPLOAD_DIR": self.upload_dir,
            }
        )
        self.assertFalse(prod_app.debug)

        # SSE per-IP cap
        qs = [subscribe("10.0.0.1") for _ in range(MAX_SSE_PER_IP)]
        self.assertTrue(all(q is not None for q in qs))
        self.assertIsNone(subscribe("10.0.0.1"))
        for q in qs:
            unsubscribe(q)


if __name__ == "__main__":
    unittest.main()
