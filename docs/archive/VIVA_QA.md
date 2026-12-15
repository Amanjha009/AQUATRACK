Archived — describes the earlier Classroom 301 version.

# Viva Q&A (15 Questions — Grounded in Evidence)

1. **What exact problem does your project solve?**  
   First-year CTIS students near Classroom 301 find the 3rd-floor bucket empty during scheduled breaks and may lose break time searching for another source.
2. **Why does the app not say who refills the bucket?**  
   I don't know yet — the responsible party is still unknown (`S1`) and outside the Unit II problem boundary.
3. **Why does the bucket become empty?**  
   I don't know yet — Why 2–5 in my 5-Why analysis remain unknown and require field investigation.
4. **How many students are affected each break?**  
   I don't know yet — the number of affected students (`F3`) has not been measured.
5. **Why did you choose Approach B over Approach A?**  
   Approach A only checks one alternative; Approach B scans all verified alternatives to find the shortest confirmed trip before comparing with remaining break minutes `R`.
6. **What did Refinement Round 1 fix?**  
   It prevented selecting an unverified or inaccessible candidate just because its time was shorter.
7. **What did Refinement Round 2 fix?**  
   It initialized `best = NONE` so an empty or all-rejected candidate list safely outputs `"No verified alternative"`.
8. **Why does a student report not immediately mark the bucket `Empty`?**  
   To prevent unverified reports from overwriting confirmed status; student reports set `Reported Empty – Awaiting Verification` until staff confirm.
9. **Does your app certify that the water is safe to drink?**  
   No. Water quality, potability, and official approval are explicitly outside the Unit II boundary.
10. **Why is `cwa/breakcheck.py` a pure function?**  
    So the Unit III/IV algorithm is isolated from database I/O and can be unit-tested directly against all SDD Section 6 test cases.
11. **What happens if trip times for an alternative are not measured yet?**  
    `breakcheck.py` skips that candidate with `time_not_measured` instead of inventing a number.
12. **How did you evaluate the AI output in Workbook 4?**  
    Using the 5-question check: it missed WHO, WHAT, the approval boundary, availability checks, and access assumptions.
13. **Is the staff login production-ready?**  
    No. It is a demo-only PIN (`demo1234`) with an in-memory token, clearly disclosed on `/staff.html` and in `README.md`.
14. **How does the app work on phones without internet?**  
    It runs on a laptop over local Wi-Fi with zero external CDNs or fonts; phones access `http://<laptop-IP>:3000`.
15. **What was your biggest assumption shift?**  
    Moving from my initial idea ("install a water cooler") to realizing I needed verified measurements, boundary discipline, and a decision aid first.
