Archived — describes the earlier Classroom 301 version.

# Architecture & Design Decisions

1. **Python 3 + Flask + standard-library `sqlite3` (`cwa/db.py`)**:
   - *Reason*: Matches the IPS course Python stack, requires zero C++ compilation for SQLite, and keeps `cwa/breakcheck.py` in pure Python matching Unit III/IV pseudocode.
   - *Alternative rejected*: Node.js + `better-sqlite3` or an ORM.
2. **Pure Approach B function (`cwa/breakcheck.py`)**:
   - *Reason*: Separates the CA2B algorithm from database I/O so it can be unit-tested directly against every notebook test case (`Normal`, `Boundary`, `No-action`, `Edge 1`, `Edge 2`, `Round 1`, `Round 2`).
3. **Single status module (`cwa/status.py`)**:
   - *Reason*: Guarantees `display_status`, `display_label`, and `is_stale` are computed consistently across all routes and pages.
4. **Offline-first "Aqua Academic" CSS (`public/css/theme.css`) with inline SVGs**:
   - *Reason*: Works completely offline with zero external CDNs, Google Fonts, or icon libraries, pairing colour with icon + text for WCAG AA accessibility.
5. **Safe DOM rendering (`textContent` only)**:
   - *Reason*: Prevents XSS from student notes or water-point names.
6. **Tiny hand-written `.env` loader (`cwa/__init__.py`)**:
   - *Reason*: Avoids extra third-party dependencies beyond `Flask` and `segno`.
7. **Demo-only staff PIN in `sessionStorage`**:
   - *Reason*: Matches the academic prototype boundary without inventing student accounts or production auth.
