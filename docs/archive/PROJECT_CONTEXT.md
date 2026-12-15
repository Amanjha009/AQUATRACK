Archived — describes the earlier Classroom 301 version.

# PROJECT CONTEXT (Verbatim Source of Truth)

## MY PROBLEM (Unit II, Draft 4 / CA1)
First year CTIS students who use the third floor water point near classroom 301 during schedule breaks find the bucket empty and cannot draw water from that point at that time. As no water cooler was seen immediately beside classroom 301, a student in this situation may spend part of the break checking or reaching another source. This may reduce the time available before the next class; the actual delay and number of affected students have not been measured.

**BOUNDARY:** the cause of the empty bucket, refill schedules, staff responsibility, water quality or potability, official drinking-water approval, and all other water points or facilities elsewhere on campus. So the app must NEVER claim or display: why the bucket is empty, who refills it, a refill schedule, water quality, or that a point is officially approved. (Verified alternatives are entered only as data for my algorithm. The app is not a study of campus water facilities.)

**REMAINING ASSUMPTIONS:**
1. The bucket is intended as a drinking-water source (to confirm with the responsible campus authority).
2. Other first-year CTIS students experience the same difficulty (to confirm by short field conversations and observation).
3. A short break limits the time available to find another source (to confirm by measuring actual walking and return time).
4. The empty-bucket observation is part of a recurring condition (to confirm by recording repeated checks before claiming a pattern).

## MY REAL EVIDENCE
- Student: Aman Kumar Jha, 26BTRCF002, CTIS Section A. Faculty in-charge: Dr. B. Narmada.
- Observation (Unit I log, entry 10, exact): "I went to the water point which is on the 3rd floor close to classroom 301 during a class break. There was a bucket kept near the water point which was empty." Third floor, near Classroom 301, 9:50am, Friday (calendar date not recorded). Affected: CTIS students in or near Classroom 301. "I've seen this happen more than once" (not counted).
- 5-Why: Why 1 the bucket was empty when I looked. Why 2 onward unknown (when last filled, how much used, who refills, how repeat cases are recorded). Symptom: the bucket was empty during a class break. Problem (human experience): during their short break, 1st-year CTIS students cannot get water here and must find water elsewhere. Root cause: UNKNOWN.
- Fishbone (candidate causes only, none confirmed): users per break vary; gap between refills may not match use; students may not know how to report; several classes may break at once; next water source unknown; bucket may be too small.
- Stakeholders: affected are 1st-year CTIS students near Classroom 301; responsible party UNKNOWN (possibly housekeeping, campus operations or an admin office); beneficiaries are students and staff using that facility.
- Field conversation (one classmate, 15 min). They said: the bucket is not filled regularly during break time; because of that they must find another drinking point; their time is wasted; there are no proper rules to fill the bucket. Confirmed my statement: the bucket is not filled regularly during breaks. Challenged it: the student can find another drinking water point, so the problem is not a complete lack of water. Surprised me: students lose valuable break time searching. New unknown: who is responsible for filling it and why it is not filled regularly.
- Known-Unknown priorities. Factual: F1 how many checks find the bucket empty during the stated break window; F2 how long it stays empty after an empty check; F3 how many students visit per break; F4 what other water points exist on the same floor. Experiential: E1 what students do when empty; E2 how much break time they feel they lose; E3 whether they carry bottles; E4 how often they personally found it empty. Systemic: S1 who is responsible; S2 whether a refill/inspection schedule exists; S3 whether the bucket is an approved drinking-water provision. (Not priority: F5 measured return time to each alternative, F6 cooler beside 301, E5, E6, S4.)
- Class timetable (my section, official timetable image, Monday to Friday). The only formal breaks shown: SHORT BREAK 10:45 am to 11:00 am (15 min) and LUNCH 12:00 noon to 12:50 pm (50 min). Saturday is club activities (no breaks listed). Period slots: 8:45-9:45, 9:45-10:45, 11:00-12:00, 12:50-1:50, 1:50-2:50, 2:50-3:50. [Transcribed from an image; verify.]
- My reflection (own words): I first thought "the University should install a water-cooler"; after the observation walk and 5-Why I saw I was confusing assumptions with facts (empty bucket = seen; broken process = assumed).
- Everything else (counts, times, distances, who refills, how often it is empty) is UNKNOWN. Never invent any of it.

## MY ALGORITHM (Unit III/IV)
Sub-problem: decide whether the estimated total time to reach a verified alternative water source, collect water and return fits within the remaining break time. It does not claim to solve the campus water supply and does not explain why the bucket is empty.

Approach A (rejected as main method): check ONE verified alternative: T = W1 + C + W2 and compare T <= R. Simpler, but cannot compare several alternatives.
Approach B (CHOSEN): scan a list of candidates and select the shortest verified trip, then compare with R. Recommended when more than one verified alternative is known; A is simpler when only one is known.
Inputs: B = bucket status {Present, Empty, Unknown}; R = remaining break minutes; candidate list, each with name, available (yes/no), access (yes/no), time (minutes = W1 walk there + C collect + W2 walk back).

FINAL PSEUDOCODE (after two refinement rounds):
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

Round 1: weakness, B could select the shortest candidate even when not confirmed available or accessible. Test: R=8, candidate A unverified time 4, candidate B verified time 7. Expected: ignore A, select B. Change: accept only verified candidates.
Round 2: weakness, no clear result when the list is empty or all are rejected. Test: B=Empty, R=10, candidates=[]. Expected: "No verified alternative". Change: best=NONE before the scan and test it after.
My test table (SDD Section 6) [transcribed; verify]: Normal B=Empty, R=8, A(yes,yes,10) and B(yes,yes,7) gives Select B, Fits (7<=8). Boundary B=Empty, R=7, B(yes,yes,7) gives Fits exactly. No-action B=Empty, R=10, empty list gives No verified alternative. Edge 1 B=Unknown, R=10, empty list gives Bucket status unknown. Edge 2 B=Empty, R=6, B(yes,yes,7) gives Select B, Exceeds.
Known limitations (mine): depends on users correctly entering availability, access and time estimates; cannot discover alternative water sources; does not test water quality; "Fits" is only an estimate, actual walking path and time may change.
AI step (Workbook 4): ChatGPT with a four-part prompt (problem statement, boundary, inputs and outputs, language and notation). Its output was only: input B, R, candidates; if B=Present: output "Go there"; else output "No water is available". My five-question evaluation found a discrepancy in all five (high impact each): ignored first-year CTIS students (WHO); did not compare a trip with the break (WHAT); assumed the bucket is an approved source (boundary); did not check a candidate is confirmed available (logic); assumed the nearest candidate is open and accessible (hidden assumption). Most significant: it assumed the bucket is safe to drink from. I kept its short IF/ELSE structure and added availability and access checks, an empty-list case and the boundary.

## MAPPING
Present = Available. Empty = Empty. Unknown = Not Verified. "Reported Empty – Awaiting Verification" counts as Unknown for the algorithm unless the student states what they see (see Break Time Check).
