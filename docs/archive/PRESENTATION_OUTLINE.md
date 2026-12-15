Archived — describes the earlier Classroom 301 version.

# Presentation Outline (8 Minutes)

1. **0:00 – 1:30 | The Problem & Boundary (Unit I & II)**
   - State the exact Draft 4 problem statement for 1st-year CTIS students near Classroom 301.
   - Cite Observation Log Entry 10 (9:50am Friday) and the Unit II boundary (excludes cause, refill schedule, staff responsibility, water quality, and official approval).
2. **1:30 – 3:30 | The Algorithm: Approach B (Unit III & IV)**
   - Explain why Approach B (scan verified alternatives, pick shortest `W1 + C + W2 <= R`) was chosen over Approach A (single alternative only).
   - Walk through Refinement Rounds 1 (availability + access check) and 2 (empty list `best = NONE`).
3. **3:30 – 6:30 | Live Demo & Code as Evidence**
   - Show `/` starting as `Not Verified` and Break Time Check returning `UNKNOWN`.
   - Submit a student report (`/report.html`) -> status becomes `Reported Empty – Awaiting Verification`.
   - Log in to `/staff.html` (`demo1234`), confirm empty, add a verified alternative with stopwatch times, run Break Time Check (`FITS` / `EXCEEDS` + trace), and open `cwa/breakcheck.py` to show the 1-to-1 pseudocode match.
4. **6:30 – 8:00 | Honest Limitations & Next Steps**
   - State what is still `[TO BE MEASURED / VERIFIED]` (F1–F4, E1–E4, S1–S3), demo-only PIN, and stopwatch field timing.
