# AquaTrack — Campus Water Access

A Flask 3.1 + SQLite + Jinja2 web application for reporting and tracking drinking-water availability and maintenance complaints across **all 5 floors (Ground–4th)** of **JU School of Engineering and Technology** (Jain University, Jakkasandra, Karnataka 562112), with interactive college floor maps and before/after photo evidence.

## Requirements
- **Python 3.10+**
- Pinned dependencies in `requirements.txt` (dev/security tools in `requirements-dev.txt`)

## Setup & Local Run
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set SECRET_KEY to a random >=32-byte value
python scripts/create_user.py --role admin
python scripts/seed_stations.py
python app.py
```
Open `http://127.0.0.1:3000` in your browser.

## Environment Variables
| Variable | Default | Description |
|---|---|---|
| `APP_ENV` | `development` | Set to `production` in deployment (enforces `SECRET_KEY`, `Secure` cookies, HSTS, disables debug/demo actions) |
| `SECRET_KEY` | *(required in prod)* | Random secret >= 32 bytes for Flask signed sessions & CSRF |
| `HOST` | `127.0.0.1` | Bind host (`app.py` binds to localhost by default) |
| `PORT` | `3000` | Listen port for dev server |
| `CWA_DB_PATH` | `data/campus-water.db` | SQLite database path (permissions `0600`, WAL mode) |
| `UPLOAD_DIR` | `instance/uploads` | Directory outside `public/` for re-encoded complaint photos |
| `STALE_AFTER_HOURS` | `3` | Hours before a water-point status is marked stale |
| `MEDIA_RETENTION_DAYS` | `30` | Retention window for closed complaint photos |
| `RATELIMIT_STORAGE_URI` | `memory://` | Flask-Limiter backend (use `redis://...` in production) |
| `TRUSTED_PROXY_HOPS` | `0` | Number of trusted reverse-proxy hops for `ProxyFix` |
| `SITE_URL` | *(empty)* | Optional base URL for poster QR generation |

## Roles & Portals
- **`/` (unauthenticated):** Redirects to `/signup` for new visitors, or `/login` if `aq_has_account=1` cookie is set (including after logout).
- **`/signup` & `/login`:** Separate Student Create Account and Sign In pages. Students sign in with their Jain University campus email (`26btrcf001@jainuniversity.ac.in`, min 10-char password).
- **`/floors` (Floor Map):** Default home for logged-in users. 5 floor tabs (Ground, 1st, 2nd, 3rd, 4th) with dispenser pins, zoom controls, details panel, and accessible room table.
- **`/complaints`, `/complaints/new`, `/complaints/<id>`:** Students raise complaints (dispenser dropdown grouped by floor + 1–3 before photos, or "Dispenser not listed" suggestion) and track status + staff after-photos.
- **`/admin/login`:** Separate Staff & Management login portal using 10-digit Indian mobile number + password, routing by role:
  - **`ground_staff` (`/admin/ground`):** View assigned complaints only, mark in progress, upload 1–3 after-photos (`completed_pending_review`).
  - **`manager` (`/admin/manager`, `/admin/dispensers`):** View all complaints (filter by floor/room/status/date), assign ground staff, approve/reject completion, manage dispensers & pin positions, export CSV.
  - **`admin` (`/admin/users` + manager/ground access):** Create/disable `ground_staff`, `manager`, and `admin` accounts.

## Commands
- `python scripts/create_user.py --role admin` — Create the first admin interactively (password prompted via `getpass`).
- `python scripts/seed_stations.py` — Seed the 10 survey dispensers (`A-007`..`B-407`, `F4-UNLABELLED-1`, `UNLABELLED-1/2`) idempotently by `code`.
- `python scripts/migrate_dispensers.py` — Back up an existing SQLite DB and migrate `water_points` → `dispensers`.
- `python -m unittest discover -s tests -v` — Run all 12 unit, security, floor-map, migration, and end-to-end tests.
- `pip-audit -r requirements.txt` — Check dependencies for known vulnerabilities.
- `bandit -r cwa -ll` — Run static security analysis on `cwa/`.
- `gitleaks detect --log-opts="--all"` — Scan git history for secrets.

## Production Deployment Checklist
1. Set `APP_ENV=production` and a strong `SECRET_KEY` (`python -c "import secrets; print(secrets.token_urlsafe(48))"`).
2. Configure `RATELIMIT_STORAGE_URI=redis://127.0.0.1:6379/0` for multi-worker rate limiting.
3. Run behind Gunicorn (`gunicorn -w 2 -b 127.0.0.1:3000 app:app`) and an HTTPS reverse proxy (Nginx/Caddy) with `TRUSTED_PROXY_HOPS=1`. Raise the proxy's request body-size limit (e.g. `client_max_body_size 20m;` in Nginx; similar in ngrok/Cloudflare) so 16 MB photo uploads reach Flask.
4. Schedule daily SQLite backups (`sqlite3 data/campus-water.db ".backup 'backup.db'"`) and periodic `purge_closed_complaint_media` cleanup.
5. **Scaling note:** SQLite (WAL mode) is suitable for a single-campus pilot; migrate to PostgreSQL if deploying across multiple campuses or high write concurrency.

## Known Limitations & Optional Follow-ups
- Water-point status relies on student reports/complaints and staff verification (no IoT sensors).
- Student email validation (`^[0-9]{2}[a-z]{3,8}[0-9]{3,4}@jainuniversity\.ac\.in$`) checks format only, not mailbox ownership. Optional follow-up: add SMTP OTP/verification link before activating student accounts.
- Survey stations marked `needs_verification` (and Unlabelled point A/B) are flagged in the admin UI until confirmed.
- Coordinates are collected from the room dropdown, browser geolocation (HTTPS/`localhost` only), or manual entry; image EXIF is stripped and never used for location inference.
