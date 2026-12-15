Archived — describes the earlier Classroom 301 version.

# Test Results — Campus Water Access (v2)

**Date Executed:** 2026-12-09  
**Suite:** `.venv/bin/python -m unittest discover -s tests -v` (12 tests, 0.032s) + live Flask HTTP verification on `http://127.0.0.1:3009`.

| Test | Scope | Status | Evidence |
|------|-------|--------|----------|
| BreakCheck: `test_normal` | B=empty, R=8, A(10), B(7) -> `FITS` B (7.0) | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_boundary` | B=empty, R=7, B(7) -> `FITS` B (7.0) | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_no_action` | B=empty, R=10, `[]` -> `NO_VERIFIED_ALTERNATIVE` | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_edge_1` | B=unknown, R=10, `[]` -> `UNKNOWN` | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_edge_2` | B=empty, R=6, B(7) -> `EXCEEDS` B (7.0) | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_round_1` | Unverified A(4) ignored, verified B(7) chosen | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_round_2` | Empty candidate list -> `NO_VERIFIED_ALTERNATIVE` | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_bucket_present_stops_even_when_candidates_exist` | B=present stops with `PRESENT` | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_invalid_remaining_rejected` | `-1`, `"abc"`, `None`, `241` raise `ValueError` | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_unmeasured_time_skipped` | NULL time skipped (`time_not_measured`) | PASS | `tests/test_breakcheck.py` |
| BreakCheck: `test_tie_goes_to_first_listed` | Tie picks first listed candidate | PASS | `tests/test_breakcheck.py` |
| API Tests 1–10 | Fresh DB `wp-301`, report `201`, pending lists, confirm `empty`, add verified alt (`400` without tick), `FITS`/`EXCEEDS`, refill `available`, bad input `400`/`404`/`401`, restart persistence | PASS | `tests/test_api.py` |
| Live HTTP + Extra Checks | All HTML/CSS/JS assets `200`, `/about.html` verbatim Draft 4 check, XSS note stored & rendered via `textContent`, 6th report `429`, `seed_demo.py` & `reset_db.py` | PASS | Live Flask server check (`3009`) |
| Part 5.0 Staff Sessions | Token stored hashed in `staff_sessions`, survives restart, expired returns `401` | PASS | `tests/test_api.py` (`test_5_0_staff_session_persists_across_restart_and_expired_rejected`) |
| Part 5.2 Location API | `lat`/`lng` validation, 6-decimal rounding, unverified hidden, `DELETE .../location`, `location_history` | PASS | `tests/test_api.py` (`test_5_2_location_validation_visibility_clear_and_history`) |
| Part 5.3–5.5 & 3D View Assets | Vendored Leaflet 1.9.4 (`leaflet.js`, `leaflet.css`, `images/`), `map.html`, `js/map.js`, `js/map_picker.js`, `js/view3d.js` all served `200 OK` | PASS | Live Flask HTTP check |
| Browser Screenshots | 390px / 1280px visual capture & Leaflet GPS browser tests | NOT RUN | No Chrome/Chromium/Playwright binary available in environment |
