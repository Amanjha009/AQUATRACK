Archived — describes the earlier Classroom 301 version.

# Screenshots

Headless browser screenshots (`01-home-not-verified.png` through `16-test-results.png`) were **not captured** in this environment because neither Google Chrome/Chromium (with remote debugging) nor Playwright is installed on this machine.

To capture them locally on a machine with Chrome/Playwright:
1. Run `python scripts/seed_demo.py` for screenshots showing `DEMO – ...` alternatives.
2. Open `http://localhost:3000` at `1280x800` (desktop) and `390x844` (mobile) and save screenshots into `docs/screenshots/`.
3. Run `python scripts/reset_db.py` afterwards so `data/campus-water.db` contains only `wp-301` (`Not Verified`).
