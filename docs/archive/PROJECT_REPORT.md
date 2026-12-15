Archived — describes the earlier Classroom 301 version.

# Project Report — Campus Water Access (25ESCS01 IPS)

**Student:** Aman Kumar Jha | **USN:** 26BTRCF002 | **Section:** CTIS Section A  
**Course:** 25ESCS01 — Introduction to Problem Solving (IPS) | **Faculty In-Charge:** Dr. B. Narmada  
**Institution:** Faculty of Engineering and Technology (FET), JAIN (Deemed-to-be University)

---

## PART A: Solution Design Document (CA2B)

### 1. Problem Statement (Unit II, Draft 4 / CA1 — Exact)
First year CTIS students who use the third floor water point near classroom 301 during schedule breaks find the bucket empty and cannot draw water from that point at that time. As no water cooler was seen immediately beside classroom 301, a student in this situation may spend part of the break checking or reaching another source. This may reduce the time available before the next class; the actual delay and number of affected students have not been measured.

**Boundary:** This problem statement does NOT cover the cause of the empty bucket, refill schedules, staff responsibility, water quality or potability, official drinking-water approval, and all other water points or facilities elsewhere on campus.

**Remaining Assumptions (to confirm):**
1. The bucket is intended as a drinking-water source (to confirm with the responsible campus authority).
2. Other first-year CTIS students experience the same difficulty (to confirm by short field conversations and observation).
3. A short break limits the time available to find another source (to confirm by measuring actual walking and return time).
4. The empty-bucket observation is part of a recurring condition (to confirm by recording repeated checks before claiming a pattern).

### 2. Chosen Algorithm and Justification
- **Chosen:** **Approach B** — scan a list of verified candidate alternatives, select the shortest verified round trip (`walk_to_min + collect_min + walk_back_min`), and compare against remaining break minutes `R`.
- **Justification:** First-year CTIS students near Classroom 301 (**WHO**) cannot draw water when the bucket is empty and must check or reach another source, losing break time (**WHAT**). When more than one verified alternative may exist, scanning all verified candidates and picking the shortest confirmed trip avoids sending a student to an unverified or slower point.

### 3. Rejected Alternative and Why
- **Rejected:** **Approach A** — checks only ONE verified alternative (`T = W1 + C + W2 <= R`). While simpler when only one alternative exists, it cannot compare multiple verified alternatives to find the shortest trip during a short class break.

### 4. Flowchart
*(Student to attach hand-drawn flowchart showing: Input `B, R, candidate_list` -> Decision `B = Present?` -> Decision `B = Unknown?` -> Loop over candidates checking `available = yes AND access = yes AND time >= 0` -> Select minimum `time` -> Decision `best = NONE?` -> Decision `best.time <= R?` -> Output `Fits` or `Exceeds`.)*

### 5. Final Pseudocode and Refinement Rounds
The pseudocode below is the source of truth; `cwa/breakcheck.py` implements it line by line in Python.

```text
BEGIN
  INPUT B, R, candidate_list
  IF B = Present THEN OUTPUT "Bucket recorded Present"; STOP
  IF B = Unknown THEN OUTPUT "Bucket status unknown"; STOP
  best = NONE
  FOR each candidate:
    IF available = yes AND access = yes AND time >= 0 THEN
      IF best = NONE OR time < best.time THEN best = candidate
      END IF
    END IF
  END FOR
  IF best = NONE THEN OUTPUT "No verified alternative"
  ELSE IF best.time <= R THEN OUTPUT best.name, "Fits"
  ELSE OUTPUT best.name, "Exceeds"
  END IF
END
```

- **Refinement Round 1:** *Weakness:* Approach B could select the shortest candidate even when not confirmed available or accessible. *Test:* `R = 8`, candidate A unverified (`time = 4`), candidate B verified (`time = 7`). *Change:* Accept only verified candidates (`available = yes AND access = yes`). *Handles:* Ignores unverified/inaccessible points.
- **Refinement Round 2:** *Weakness:* No clear result when `candidate_list` is empty or all candidates are rejected. *Test:* `B = Empty, R = 10, candidates = []`. *Change:* Initialize `best = NONE` before the scan and test `IF best = NONE` after. *Handles:* Safely outputs `"No verified alternative"`.

### 6. Test Cases and Results (SDD Section 6 — Executed on `cwa/breakcheck.py`)
| Case | Inputs | Actual Output | Status |
|------|--------|---------------|--------|
| Normal | `B=empty, R=8, A(yes,yes,10), B(yes,yes,7)` | `code="FITS"`, `best="B"`, `trip_minutes=7.0` | PASS |
| Boundary | `B=empty, R=7, B(yes,yes,7)` | `code="FITS"`, `best="B"`, `trip_minutes=7.0` | PASS |
| No-action | `B=empty, R=10, candidates=[]` | `code="NO_VERIFIED_ALTERNATIVE"`, `best=None` | PASS |
| Edge 1 | `B=unknown, R=10, candidates=[]` | `code="UNKNOWN"`, `best=None` | PASS |
| Edge 2 | `B=empty, R=6, B(yes,yes,7)` | `code="EXCEEDS"`, `best="B"`, `trip_minutes=7.0` | PASS |

### 7. Known Limitations & AI Evaluation
**Known Limitations:**
1. Depends on users correctly entering availability, access, and time estimates.
2. Cannot discover alternative water sources on its own.
3. Does not test water quality or certify official drinking-water approval.
4. `"Fits"` is only an estimate; actual walking path and time may change.

**AI Evaluation (Workbook 4):**
- **Prompt used:** Four-part prompt (problem statement, boundary, inputs/outputs, language/notation).
- **Raw AI output:** `input B, R, candidates; if B = Present: output "Go there"; else output "No water is available"`.
- **Five-Question Evaluation:**
  1. *WHO:* Ignored first-year CTIS students (High impact).
  2. *WHAT:* Did not compare trip time against remaining break `R` (High impact).
  3. *Boundary:* Assumed the bucket is an approved drinking-water source (High impact — most significant).
  4. *Logic:* Did not check that a candidate is confirmed available (High impact).
  5. *Hidden Assumption:* Assumed the nearest candidate is open and accessible (High impact).
- **What I kept:** Short `IF/ELSE` structure, adding availability/access checks, empty-list handling, and the `<= R` boundary.

---

## PART B: Project Add-Ons (CA3)

### 8. Location, Observation, 5-Why, Fishbone, and Stakeholders
- **Location:** Third floor, near Classroom 301, Jain University (FET).
- **Unit I Observation (Entry 10, exact):** `"I went to the water point which is on the 3rd floor close to classroom 301 during a class break. There was a bucket kept near the water point which was empty."` (9:50am, Friday; calendar date not recorded; `"I've seen this happen more than once"` — not counted).
- **5-Why:** Why 1: bucket was empty when looked at. Why 2–5: **UNKNOWN** (when last filled, usage count, who refills, repeat log).
- **Fishbone Candidate Causes (not confirmed):** users per break vary; gap between refills may not match use; students may not know how to report; several classes break at once; next water source unknown; bucket may be too small.
- **Stakeholders:** Affected: 1st-year CTIS students near Classroom 301. Responsible party: **UNKNOWN** (`[TO BE MEASURED / VERIFIED]`).

### 9. Observed vs Assumed & Field Visit Log
| Observed (Fact) | Assumed (To Verify) | Unknown |
|-----------------|---------------------|---------|
| Bucket near Classroom 301 was empty at 9:50am Friday (Entry 10) | Bucket is intended for drinking water | Cause of emptiness; refill schedule |
| No water cooler seen immediately beside Classroom 301 | Short break limits reaching another source | Responsible party; affected student count |

**Field Visit Log *(to be completed by the student with real visits)*:**
| Date | Time | Bucket status seen | Notes |
|------|------|--------------------|-------|
| | | | |
| | | | |
| | | | |
| | | | |
| | | | |

### 10. Field Conversation
- **Summary (one classmate, 15 min):** Said the bucket is not filled regularly during break time, so they must find another drinking point, time is wasted, and there are no proper rules to fill the bucket.
- **Confirmed:** Bucket is not filled regularly during breaks.
- **Challenged:** Student can find another drinking water point, so it is not a complete lack of water.
- **Surprising:** Students lose valuable break time searching.
- **New Unknown:** Who is responsible for filling it and why it is not filled regularly.

### 11. Features Mapped to the Problem Statement
- `"must check or reach another source, losing break time"` -> **Break Time Check** (`/` + `cwa/breakcheck.py`).
- `"find the bucket empty"` / visibility -> **Status card**, **Report form** (`/report.html`), and **QR poster** (`poster.html`).
- `"no dated record"` -> **Status history** (`status_history` table + CSV export).
- *Boundary note:* The app does **not** address the cause of the empty bucket, refills, or staff responsibility.

### 12. Measured Impact Table
| Measure | Before | After | How measured |
|---------|--------|-------|--------------|
| Minutes to decide where to get water (no tool) | `[TO BE MEASURED]` | `[TO BE MEASURED]` | Timed observation |
| Minutes with Break Time Check | `[TO BE MEASURED]` | `[TO BE MEASURED]` | Stopwatch during trial |
| Walk there, collect, walk back per verified alternative | `[TO BE MEASURED]` | `[TO BE MEASURED]` | Stopwatch from Classroom 301 |

### 13. Stack, Workflow, Screenshots, Testing, Limitations, Future Ideas, Conclusion
| Layer | Role | In This Project |
|-------|------|-----------------|
| Frontend | Shows page and takes clicks | Plain HTML5, CSS3 ("Aqua Academic"), Vanilla JS (`public/`) |
| Backend | Validates input, runs Approach B, checks PIN | Python 3 + Flask (`cwa/`) |
| Database | Stores water points, reports, history | SQLite (`data/campus-water.db`) |

- **Screenshots:** See [docs/screenshots/README.md](screenshots/README.md).
- **Testing:** See [docs/TEST_RESULTS.md](TEST_RESULTS.md) (12/12 unit & API tests + live HTTP checks passed).
- **Limitations & Future Ideas (not implemented):** Counts, delay, and refill causes remain `[TO BE MEASURED / VERIFIED]`; future ideas include stopwatch timing of floor alternatives, refill log coordination with campus operations, and real staff authentication.
- **Conclusion:** Campus Water Access reduces uncertainty during short breaks while keeping the unverified root cause clearly separated for field investigation.

### 14. Individual Reflection
My first idea was `"the University should install a water-cooler"`, which I later saw was an assumption that a new cooler was the only answer without checking whether the bucket is even an approved drinking-water source, who refills it, or how long it takes to reach existing alternatives. Reviewing the Unit I observation log and field conversation shifted my focus to information, verification, and comparing break time against measured round trips. What remains uncertain is who is responsible for refilling the bucket, why it runs empty during breaks, and the measured delay experienced by students (`[TO BE MEASURED / VERIFIED]`).
