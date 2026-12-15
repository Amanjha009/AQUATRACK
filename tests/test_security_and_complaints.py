import io
import os
import re
import tempfile
import unittest

from PIL import Image

from cwa import create_app
from cwa.auth import hash_password
from cwa.db import create_user, get_connection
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
            self.db_path, "admin", "Admin User", "+919876543200", hash_password("AdminStrong99!"), phone="+919876543200"
        )
        self.manager, _ = create_user(
            self.db_path, "manager", "Manager User", "+919876543201", hash_password("ManagerStrong99!"), phone="+919876543201"
        )
        self.ground1, _ = create_user(
            self.db_path, "ground_staff", "Ground One", "+919876543202", hash_password("GroundStrong99!"), phone="+919876543202"
        )
        self.ground2, _ = create_user(
            self.db_path, "ground_staff", "Ground Two", "+919876543203", hash_password("GroundStrong99!"), phone="+919876543203"
        )
        self.student1, _ = create_user(
            self.db_path, "student", "Student One", "26btrcf001@jainuniversity.ac.in", hash_password("StudentStrong99!")
        )
        self.student2, _ = create_user(
            self.db_path, "student", "Student Two", "26btrcf002@jainuniversity.ac.in", hash_password("StudentStrong99!")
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
        if admin_portal:
            data = {"csrf_token": tok, "phone": identifier, "password": password}
        else:
            data = {"csrf_token": tok, "identifier": identifier, "password": password}
        res = client.post(path, data=data)
        self.assertEqual(res.status_code, 302)
        after_path = "/admin/ground" if admin_portal else "/water"
        return self._csrf(client, after_path)

    def test_role_isolation_and_home_gate(self):
        # Unauthenticated home redirects to /signup for new visitor (no aq_has_account cookie)
        home = self.client.get("/")
        self.assertEqual(home.status_code, 302)
        self.assertIn("/signup", home.headers["Location"])
        signup_page = self.client.get("/signup")
        self.assertEqual(signup_page.status_code, 200)
        self.assertIn(b"Create your student account", signup_page.data)
        self.assertNotIn(b"Student Sign In", signup_page.data)
        self.assertEqual(self.client.get("/healthz").status_code, 200)
        self.assertEqual(self.client.get("/complaints").status_code, 302)

        # Student gets 403 on all /admin/* routes
        c_stu = self.app.test_client()
        stu_tok = self._login(c_stu, "26btrcf001@jainuniversity.ac.in", "StudentStrong99!")
        for admin_path in ("/admin/login", "/admin/ground", "/admin/manager", "/admin/users", "/staff.html"):
            self.assertEqual(c_stu.get(admin_path).status_code, 403, f"Expected 403 on {admin_path}")

        # Logout redirects to /login and sets aq_has_account=1 so / also goes to /login
        out = c_stu.post("/logout", data={"csrf_token": stu_tok})
        self.assertEqual(out.status_code, 302)
        self.assertIn("/login", out.headers["Location"])
        home_after_logout = c_stu.get("/")
        self.assertEqual(home_after_logout.status_code, 302)
        self.assertIn("/login", home_after_logout.headers["Location"])

        # Ground staff gets 403 on manager and admin routes
        c_gnd = self.app.test_client()
        self._login(c_gnd, "9876543202", "GroundStrong99!", admin_portal=True)
        self.assertEqual(c_gnd.get("/admin/ground").status_code, 200)
        self.assertEqual(c_gnd.get("/admin/manager").status_code, 403)
        self.assertEqual(c_gnd.get("/admin/users").status_code, 403)

        # Manager gets 403 on admin-only /admin/users and reset_clean
        c_mgr = self.app.test_client()
        mgr_tok = self._login(c_mgr, "+919876543201", "ManagerStrong99!", admin_portal=True)
        self.assertEqual(c_mgr.get("/admin/manager").status_code, 200)
        self.assertEqual(c_mgr.get("/admin/users").status_code, 403)
        self.assertEqual(
            c_mgr.post("/staff.html", data={"csrf_token": mgr_tok, "action": "reset_clean"}).status_code,
            403,
        )

    def test_csrf_rejection(self):
        c = self.app.test_client()
        self._login(c, "26btrcf001@jainuniversity.ac.in", "StudentStrong99!")
        res = c.post("/logout", data={})
        self.assertEqual(res.status_code, 400)

    def test_password_hashing_and_login_lockout(self):
        conn = get_connection(self.db_path)
        row = conn.execute("SELECT password_hash FROM users WHERE identifier = '26btrcf001@jainuniversity.ac.in'").fetchone()
        conn.close()
        self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        self.assertNotIn("StudentStrong99!", row["password_hash"])

        # 5 failed logins trigger lockout (429)
        c = self.app.test_client()
        tok = self._csrf(c, "/login")
        for i in range(5):
            r = c.post(
                "/login",
                data={"csrf_token": tok, "identifier": "26btrcf001@jainuniversity.ac.in", "password": f"WrongPass{i}!!"},
            )
            self.assertEqual(r.status_code, 401)
            self.assertIn(b"Invalid credentials", r.data)
        locked = c.post(
            "/login",
            data={"csrf_token": tok, "identifier": "26btrcf001@jainuniversity.ac.in", "password": "StudentStrong99!"},
        )
        self.assertEqual(locked.status_code, 429)

    def test_full_complaint_e2e_idor_and_exif_stripping(self):
        # 1. Student 1 signs up via /signup
        c_stu1 = self.app.test_client()
        tok1 = self._csrf(c_stu1, "/signup")
        signup = c_stu1.post(
            "/signup",
            data={
                "csrf_token": tok1,
                "name": "New Student",
                "identifier": "26btrcf099@jainuniversity.ac.in",
                "password": "NewStudentPass99!",
                "confirm_password": "NewStudentPass99!",
                "privacy_consent": "on",
            },
        )
        self.assertEqual(signup.status_code, 302)
        tok1 = self._csrf(c_stu1, "/complaints/new")

        # 2. Student 1 raises complaint with EXIF-laden JPEG and path-traversal filename
        # Server must ignore client-sent lat/lng for a known dispenser and use disp-b207's stored coords
        exif_jpg = _make_jpeg_bytes(with_exif=True)
        create_res = c_stu1.post(
            "/complaints/new",
            data={
                "csrf_token": tok1,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "Water cooler is completely empty",
                "lat": "12.999999",
                "lng": "77.999999",
                "photos": (io.BytesIO(exif_jpg), "../../etc/passwd.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(create_res.status_code, 302)
        comp_url = create_res.headers["Location"]
        comp_id = int(comp_url.rstrip("/").split("/")[-1])

        detail = c_stu1.get(f"/complaints/{comp_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn(b"12.641829", detail.data)
        self.assertIn(b"77.440854", detail.data)
        self.assertNotIn(b"12.999999", detail.data)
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
        self._login(c_stu2, "26btrcf002@jainuniversity.ac.in", "StudentStrong99!")
        self.assertEqual(c_stu2.get(f"/complaints/{comp_id}").status_code, 403)
        self.assertEqual(c_stu2.get(f"/media/{before_key}").status_code, 403)

        # 4. Manager assigns to ground1
        c_mgr = self.app.test_client()
        mgr_tok = self._login(c_mgr, "9876543201", "ManagerStrong99!", admin_portal=True)
        assign_res = c_mgr.post(
            f"/complaints/{comp_id}/assign",
            data={"csrf_token": mgr_tok, "ground_staff_id": str(self.ground1["id"]), "note": "Please refill"},
        )
        self.assertEqual(assign_res.status_code, 302)

        # Ground2 (not assigned) gets 403
        c_gnd2 = self.app.test_client()
        self._login(c_gnd2, "9876543203", "GroundStrong99!", admin_portal=True)
        self.assertEqual(c_gnd2.get(f"/complaints/{comp_id}").status_code, 403)

        # 5. Ground1 uploads after-photo -> completed_pending_review
        c_gnd1 = self.app.test_client()
        gnd_tok = self._login(c_gnd1, "9876543202", "GroundStrong99!", admin_portal=True)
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
        tok = self._login(c, "26btrcf001@jainuniversity.ac.in", "StudentStrong99!")

        # Check room dropdown optgroups, unlabelled exclusion, and GPS suggestion
        form_page = c.get("/complaints/new?lat=12.641829&lng=77.440854")
        self.assertEqual(form_page.status_code, 200)
        self.assertIn(b'<optgroup label="2nd floor">', form_page.data)
        self.assertIn(b"Room 207 \xe2\x80\x94 Lecture Hall (B-207)", form_page.data)
        self.assertNotIn(b"UNLABELLED-1", form_page.data)
        self.assertNotIn(b"F4-UNLABELLED-1", form_page.data)
        self.assertIn(b"Nearest dispensers to you", form_page.data)

        # Coordinates > 300m from campus rejected on "Dispenser not listed"
        far_res = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "__other__",
                "suggested_location": "2nd floor near stairs",
                "category": "empty",
                "description": "Far away coordinates test",
                "lat": "12.9716",
                "lng": "77.5946",
                "photos": (io.BytesIO(_make_jpeg_bytes()), "ok.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(far_res.status_code, 400)
        self.assertNotIn(b'{"error"', far_res.data)

        # .exe renamed to .jpg rejected with friendly HTML message
        exe_res = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "Fake exe upload test",
                "photos": (io.BytesIO(b"MZ\x90\x00\x03\x00\x00\x00fake_pe"), "malware.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(exe_res.status_code, 400)
        self.assertIn(b"Only JPEG, PNG, and WebP", exe_res.data)
        self.assertNotIn(b'{"error"', exe_res.data)

        # 4 MB JPEG succeeds (proves upload limit > 10 KB runs before CSRFProtect)
        img_4mb = Image.new("RGB", (2400, 1800), color=(36, 87, 197))
        import random
        rng = random.Random(42)
        px = img_4mb.load()
        for y in range(0, 1800, 2):
            for x in range(0, 2400, 2):
                px[x, y] = (rng.randint(0, 255), rng.randint(0, 255), rng.randint(0, 255))
        buf_4mb = io.BytesIO()
        img_4mb.save(buf_4mb, format="JPEG", quality=90)
        raw_4mb = buf_4mb.getvalue()
        self.assertGreater(len(raw_4mb), 500 * 1024)
        self.assertLess(len(raw_4mb), 5 * 1024 * 1024)
        ok_4mb = c.post(
            "/complaints/new",
            data={
                "csrf_token": tok,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "Large phone photo upload test",
                "photos": (io.BytesIO(raw_4mb), "phone.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(ok_4mb.status_code, 302)

        # Switch to student2 so we don't hit student1's 5/hour complaint limit
        c2 = self.app.test_client()
        tok2 = self._login(c2, "26btrcf002@jainuniversity.ac.in", "StudentStrong99!")

        # "Dispenser not listed" creates a suggested_location without creating a dispenser
        other_ok = c2.post(
            "/complaints/new",
            data={
                "csrf_token": tok2,
                "station_id": "__other__",
                "suggested_location": "2nd floor near Room 215",
                "category": "leakage",
                "description": "Leakage near unlisted courtyard tap",
                "photos": (io.BytesIO(_make_jpeg_bytes()), "other.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(other_ok.status_code, 302)
        other_detail = c2.get(other_ok.headers["Location"])
        self.assertIn(b"Suggested: 2nd floor near Room 215", other_detail.data)

        # 20 MB upload rejected with friendly HTML 413 (not raw JSON)
        too_big = c2.post(
            "/complaints/new",
            data={
                "csrf_token": tok2,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "20 MB upload test",
                "photos": (io.BytesIO(b"\xff\xd8\xff" + b"0" * (20 * 1024 * 1024)), "huge.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(too_big.status_code, 413)
        self.assertNotIn(b'{"error"', too_big.data)
        self.assertIn(b"Upload is too large", too_big.data)

        # Wrong file type (text masquerading as .jpg) rejected
        bad_type = c2.post(
            "/complaints/new",
            data={
                "csrf_token": tok2,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "Bad file type test",
                "photos": (io.BytesIO(b"<html>not an image</html>"), "fake.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(bad_type.status_code, 400)

        # Oversize (> 5 MB) rejected
        big = c2.post(
            "/complaints/new",
            data={
                "csrf_token": tok2,
                "station_id": "disp-b207",
                "category": "empty",
                "description": "Oversize file test",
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

    def test_student_email_staff_phone_open_redirect_and_cache_control(self):
        from cwa.validate import mask_phone, normalize_staff_phone, normalize_student_email

        # Student email strict validation
        ok_email, err = normalize_student_email("  26BTRCF001@JAINUNIVERSITY.AC.IN ")
        self.assertIsNone(err)
        self.assertEqual(ok_email, "26btrcf001@jainuniversity.ac.in")
        for bad in ("abc@gmail.com", "26btrcf001", "26btrcf001@jainuniversity.ac.in.evil.com", "26btrcf001+x@jainuniversity.ac.in"):
            val, e = normalize_student_email(bad)
            self.assertIsNone(val)
            self.assertIn("26btrcf001@jainuniversity.ac.in", e)

        # Staff phone normalization & masking
        for raw in ("9876543210", "+91 98765-43210", "919876543210"):
            ph, e = normalize_staff_phone(raw)
            self.assertIsNone(e)
            self.assertEqual(ph, "+919876543210")
        self.assertEqual(mask_phone("+919876543210"), "+91 98•••••210")

        # Open redirect guard on next=
        c = self.app.test_client()
        tok = self._csrf(c, "/login")
        r = c.post(
            "/login",
            data={
                "csrf_token": tok,
                "identifier": "26btrcf001@jainuniversity.ac.in",
                "password": "StudentStrong99!",
                "next": "https://evil.com/phish",
            },
        )
        self.assertEqual(r.status_code, 302)
        self.assertNotIn("evil.com", r.headers["Location"])

        # Authenticated page sends Cache-Control: no-store
        comp_res = c.get("/complaints")
        self.assertEqual(comp_res.status_code, 200)
        self.assertEqual(comp_res.headers.get("Cache-Control"), "no-store")

    def test_floors_seed_pins_removed_routes_and_migration(self):
        import sqlite3

        # 1. /floors requires login; students can load it and all 5 floor WebPs return 200
        self.assertEqual(self.client.get("/floors").status_code, 302)
        c_stu = self.app.test_client()
        stu_tok = self._login(c_stu, "26btrcf001@jainuniversity.ac.in", "StudentStrong99!")
        fl_res = c_stu.get("/floors")
        self.assertEqual(fl_res.status_code, 200)
        for i in range(5):
            self.assertIn(f'data-floor="{i}"'.encode(), fl_res.data)
            img_res = self.client.get(f"/img/floors/floor-{i}.webp")
            self.assertEqual(img_res.status_code, 200)
            img_res.close()

        # 2. Seed script is idempotent and flags needs_verification rows
        seed_survey_stations(self.db_path)
        conn = get_connection(self.db_path)
        total = conn.execute("SELECT COUNT(*) FROM dispensers").fetchone()[0]
        flagged = {
            r["code"]
            for r in conn.execute("SELECT code FROM dispensers WHERE needs_verification = 1").fetchall()
        }
        conn.close()
        self.assertEqual(total, 10)
        self.assertTrue({"A-007", "B-013", "B-407", "F4-UNLABELLED-1", "UNLABELLED-1", "UNLABELLED-2"}.issubset(flagged))

        # 3. Pin percentages outside 0-100 rejected; students get 403 on dispenser admin & pin routes
        self.assertEqual(c_stu.get("/admin/dispensers").status_code, 403)
        self.assertEqual(
            c_stu.post("/admin/dispensers/disp-b207/pin", data={"csrf_token": stu_tok, "pin_x_pct": "50", "pin_y_pct": "50"}).status_code,
            403,
        )
        c_mgr = self.app.test_client()
        mgr_tok = self._login(c_mgr, "9876543201", "ManagerStrong99!", admin_portal=True)
        for bad_x, bad_y in (("-1", "50"), ("101", "50"), ("50", "105")):
            r_bad = c_mgr.post(
                "/admin/dispensers/disp-b207/pin",
                data={"csrf_token": mgr_tok, "pin_x_pct": bad_x, "pin_y_pct": bad_y},
            )
            self.assertEqual(r_bad.status_code, 400)
        r_ok = c_mgr.post(
            "/admin/dispensers/disp-b207/pin",
            data={"csrf_token": mgr_tok, "pin_x_pct": "66.5", "pin_y_pct": "31.25"},
        )
        self.assertEqual(r_ok.status_code, 302)

        # 4. Removed routes return 404
        for gone in ("/find", "/find.html", "/map", "/map.html", "/api/breaks", "/api/water-points/primary"):
            self.assertEqual(c_stu.get(gone).status_code, 404, f"{gone} should be 404")
        self.assertEqual(
            c_stu.post("/api/break-check", json={"remaining_minutes": 10}, headers={"X-CSRFToken": stu_tok}).status_code,
            404,
        )

        # 5. Legacy water_points migration preserves users, complaints, and media
        legacy_db = os.path.join(self.tmp_dir.name, "legacy.db")
        lconn = sqlite3.connect(legacy_db)
        lconn.executescript(
            """
            CREATE TABLE water_points (
                id TEXT PRIMARY KEY, name TEXT, building TEXT, floor TEXT, landmark TEXT,
                description TEXT, status TEXT, status_updated_at TEXT, is_primary INTEGER,
                is_active INTEGER, location_verified INTEGER, is_demo INTEGER, accessible INTEGER,
                lat REAL, lng REAL, accuracy_m REAL, created_at TEXT
            );
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, role TEXT, name TEXT, identifier TEXT UNIQUE,
                password_hash TEXT, is_active INTEGER, created_at TEXT, last_login_at TEXT
            );
            CREATE TABLE complaints (
                id INTEGER PRIMARY KEY AUTOINCREMENT, student_id INTEGER, station_id TEXT,
                category TEXT, description TEXT, lat REAL, lng REAL, accuracy_m REAL,
                status TEXT, assigned_to INTEGER, created_at TEXT, updated_at TEXT
            );
            CREATE TABLE complaint_media (
                id INTEGER PRIMARY KEY AUTOINCREMENT, complaint_id INTEGER, uploader_id INTEGER,
                kind TEXT, file_key TEXT UNIQUE, mime TEXT, size_bytes INTEGER, sha256 TEXT, created_at TEXT
            );
            INSERT INTO water_points VALUES ('wp-301', 'Near 301', 'Main', '3rd', '301', NULL, 'not_verified', NULL, 1, 1, 0, 0, 0, NULL, NULL, NULL, '2026-01-01T00:00:00Z');
            INSERT INTO water_points VALUES ('wp-207', 'Room 207', 'Main', '2nd', '207', NULL, 'available', NULL, 0, 1, 1, 0, 1, 12.641829, 77.440854, 5.0, '2026-01-01T00:00:00Z');
            INSERT INTO users VALUES (1, 'student', 'Legacy Stu', '26btrcf005@jainuniversity.ac.in', 'hash', 1, '2026-01-01T00:00:00Z', NULL);
            INSERT INTO complaints VALUES (1, 1, 'wp-207', 'empty', 'Legacy empty', 12.641829, 77.440854, 5.0, 'open', NULL, '2026-01-01T00:00:00Z', '2026-01-01T00:00:00Z');
            INSERT INTO complaint_media VALUES (1, 1, 1, 'before', 'legacykey.jpg', 'image/jpeg', 123, 'abc', '2026-01-01T00:00:00Z');
            """
        )
        lconn.commit()
        lconn.close()

        from scripts.migrate_dispensers import migrate_with_backup
        bak = migrate_with_backup(legacy_db)
        self.assertTrue(bak and os.path.exists(bak))

        mconn = get_connection(legacy_db)
        self.assertEqual(mconn.execute("SELECT COUNT(*) FROM users").fetchone()[0], 1)
        self.assertEqual(mconn.execute("SELECT COUNT(*) FROM complaints").fetchone()[0], 1)
        self.assertEqual(mconn.execute("SELECT COUNT(*) FROM complaint_media").fetchone()[0], 1)
        self.assertEqual(mconn.execute("SELECT COUNT(*) FROM dispensers WHERE id = 'wp-301'").fetchone()[0], 0)
        self.assertEqual(mconn.execute("SELECT floor FROM dispensers WHERE id = 'wp-207'").fetchone()[0], 2)
        mconn.close()

    def test_qa_matrix_water_and_auth(self):
        # Row 1: Fresh DB auto-seeds dispensers without running seed_stations manually
        fresh_db = os.path.join(self.tmp_dir.name, "fresh.db")
        fresh_app = create_app({"TESTING": True, "DB_PATH": fresh_db, "UPLOAD_DIR": self.upload_dir})
        fconn = get_connection(fresh_db)
        self.assertEqual(fconn.execute("SELECT COUNT(*) FROM dispensers").fetchone()[0], 10)
        fconn.close()

        # Row 2: Student signs up with valid email -> auto-login, lands on /water
        fc = fresh_app.test_client()
        tok = self._csrf(fc, "/signup")
        su = fc.post(
            "/signup",
            data={
                "csrf_token": tok,
                "name": "Fresher One",
                "identifier": "26btrcf001@jainuniversity.ac.in",
                "password": "FresherPass99!",
                "confirm_password": "FresherPass99!",
                "privacy_consent": "on",
            },
        )
        self.assertEqual(su.status_code, 302)
        self.assertIn("/water", su.headers["Location"])

        # Row 3: Invalid emails rejected with friendly message
        fc2 = fresh_app.test_client()
        tok2 = self._csrf(fc2, "/signup")
        for bad_email in ("abc@gmail.com", "26btrcf001", "26btrcf001@jainuniversity.ac.in.evil.com"):
            r = fc2.post(
                "/signup",
                data={
                    "csrf_token": tok2,
                    "name": "Bad",
                    "identifier": bad_email,
                    "password": "FresherPass99!",
                    "confirm_password": "FresherPass99!",
                    "privacy_consent": "on",
                },
            )
            self.assertEqual(r.status_code, 400)
            self.assertIn(b"26btrcf001@jainuniversity.ac.in", r.data)

        # Row 4, 5, 6: Search 207, lab/ground/B, zzz
        r207 = fc.get("/water?q=207")
        self.assertEqual(r207.status_code, 200)
        self.assertIn(b"Room 207", r207.data)
        self.assertIn(b"Lecture Hall", r207.data)

        for q in ("lab", "ground", "B"):
            rq = fc.get(f"/water?q={q}")
            self.assertEqual(rq.status_code, 200)
            self.assertNotIn(b"No dispensers matched", rq.data)

        rzzz = fc.get("/water?q=zzz")
        self.assertEqual(rzzz.status_code, 200)
        self.assertIn(b"No dispensers matched your search", rzzz.data)
        self.assertIn(b"5 dispensers by floor", rzzz.data)

        # Row 19: SQLi and XSS in search treated as plain text & escaped
        rsqli = fc.get("/water?q='; DROP TABLE users;--")
        self.assertEqual(rsqli.status_code, 200)
        rxss = fc.get("/water?q=<script>alert(1)</script>")
        self.assertEqual(rxss.status_code, 200)
        self.assertNotIn(b"<script>alert(1)</script>", rxss.data)
        self.assertIn(b"&lt;script&gt;alert(1)&lt;/script&gt;", rxss.data)

        # Row 7 & 8: Student marks 207 empty -> student-reported; repeat within 10 min -> 429 in-page
        wtok = self._csrf(fc, "/water")
        m1 = fc.post("/water/disp-b207/status", data={"csrf_token": wtok, "status": "empty"})
        self.assertEqual(m1.status_code, 302)
        w_after = fc.get("/water?q=207")
        self.assertIn(b"Reported by a student", w_after.data)

        m2 = fc.post("/water/disp-b207/status", data={"csrf_token": wtok, "status": "available"})
        self.assertEqual(m2.status_code, 429)
        self.assertIn(b"last 10 minutes", m2.data)
        self.assertNotIn(b'{"error"', m2.data)

        # Row 10: Student calling staff confirm endpoint gets 403
        self.assertEqual(
            fc.post("/admin/status-reports/1/confirm", data={"csrf_token": wtok}).status_code,
            403,
        )

        # Row 9: Ground staff confirms -> "Confirmed by staff" + status_history row
        create_user(
            fresh_db, "ground_staff", "Ground Dev", "+919876543202", hash_password("GroundStrong99!"), phone="+919876543202"
        )
        fg = fresh_app.test_client()
        gtok = self._login(fg, "9876543202", "GroundStrong99!", admin_portal=True)
        conf = fg.post("/admin/status-reports/1/confirm", data={"csrf_token": gtok})
        self.assertEqual(conf.status_code, 302)
        w_conf = fc.get("/water?q=207")
        self.assertIn(b"Confirmed by staff", w_conf.data)

        fconn = get_connection(fresh_db)
        hist_cnt = fconn.execute(
            "SELECT COUNT(*) FROM status_history WHERE water_point_id = 'disp-b207' AND source = 'report_confirmed'"
        ).fetchone()[0]
        fconn.close()
        self.assertGreaterEqual(hist_cnt, 1)

        # Row 15: Staff login works with both 9876543202 and +919876543202
        fg2 = fresh_app.test_client()
        self._login(fg2, "+919876543202", "GroundStrong99!", admin_portal=True)


if __name__ == "__main__":
    unittest.main()
