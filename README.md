# Campus Water Access

A lightweight, offline-capable Python + Flask + SQLite web application for reporting and checking drinking-water availability at the third-floor water point near Classroom 301 (FET, JAIN Deemed-to-be University), implementing the Unit III/IV **Break Time Check (Approach B)** algorithm.

> **Demo-only staff access:** Staff login uses a simple PIN from `.env` (`STAFF_PIN`) and an in-memory token stored in `sessionStorage`. This is **not** production-grade authentication.

## Requirements
- **Python 3.10+** (verified on Python 3.14.4)
- `Flask==3.1.3` and `segno==1.6.1`

## Run Locally
```bash
cd campus-water-access
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python app.py
```
Open `http://localhost:3000` in your browser.

## 8-Minute Demo Script (Problem -> Algorithm -> Code Evidence)
1. **Problem & Boundary (`/about.html`, 1.5 min):** Show the exact Unit II Draft 4 problem statement, boundary, and remaining assumptions.
2. **Initial State (`/`, 1 min):** Show `Water point near Classroom 301` starts as **Not Verified** with `"No update recorded yet"`. Run Break Time Check to show it returns **UNKNOWN**.
3. **Empty Alternatives (`/find.html`, 0.5 min):** Show `"No verified alternative water points have been added yet."`
4. **Student Report (`/report.html`, 1 min):** Submit an empty report with an optional note; show the confirmation number and live **Pending verification** list.
5. **Staff Confirm & Measured Alternative (`/staff.html`, 2 min):** Sign in with demo PIN (`demo1234`), confirm the empty report (point becomes **Empty** with timestamp), add a physically verified alternative with stopwatch-measured times, and set it **Available**.
6. **Break Time Check Evidence (`/`, 1 min):** Run Break Time Check with `R = 8` (`FITS`) and `R = 6` (`EXCEEDS`), toggle **"Show how this was decided"** to show the Approach B trace, and point to `cwa/breakcheck.py`.
7. **Refill & History (`/staff.html` -> `/`, 1 min):** Mark `wp-301` **Available**, download the **Status history** CSV, and show Home returning `PRESENT`.

## Commands
- `python app.py` — Start the Flask server (auto-creates `data/campus-water.db` with `wp-301`).
- `python -m unittest discover -s tests -v` — Run all 17 algorithm and API tests.
- `python scripts/reset_db.py` — Reset `data/campus-water.db` to the single `wp-301` (`Not Verified`) row.
- `python scripts/seed_demo.py` — Seed `DEMO – ...` sample points for screenshot demos.
- `python scripts/make_poster.py` — Generate A4 print-ready `public/poster.html` with local SVG QR code.

## Using on Phones (Same Wi-Fi)
1. Find your laptop's local IP (`hostname -I`).
2. Open `http://<laptop-IP>:3000` on phones connected to the **same Wi-Fi network**.
3. Data lives on the laptop in `data/campus-water.db` and is shared across devices **only while that laptop server runs**. It is **not** a hosted service.

## Troubleshooting
- **Port 3000 in use:** Set `PORT=3008` in `.env` and run `python app.py`.
- **Virtual environment missing:** Re-run `python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt`.

## Limitations
- No real usage counts, delay measurements, or refill schedules have been collected yet.
- Cause of emptiness and responsible party remain unknown.
- Relies on students and staff to report and verify status; no sensors or notifications.
- Demo-only staff PIN authentication; runs locally on one laptop.

## Optional Outdoor Map & Staff Pin Picker (Leaflet + OpenStreetMap)
- **No API key or billing required:** Uses locally vendored Leaflet (`public/vendor/leaflet/`) and OpenStreetMap standard tiles (`https://tile.openstreetmap.org/{z}/{x}/{y}.png`, attribution `© OpenStreetMap contributors`).
- **Tile usage policy:** Low-volume academic use only; no bulk downloading, prefetching, or server-side tile caching.
- **How to place a pin (Staff page):** Use **Use my current location** (GPS), tap/drag on the map, or type/paste `lat, lng` coordinates.
- **GPS on phones note:** Browsers allow geolocation (`Use my current location`) only on `https://` or `http://localhost`. When opening `http://<laptop-IP>:3000` on a phone over Wi-Fi, GPS will be blocked by the browser; copy coordinates from a maps app and paste `"lat, lng"` into the Latitude field instead.
- **Optional:** Leaving location blank works identically; the Break Time Check and route timeline never use map coordinates or distances.
