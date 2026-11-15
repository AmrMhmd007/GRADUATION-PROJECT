# Visual review checklist (human inspection, both themes)

"Seen" means a screenshot of that exact screen/theme was visually inspected by the implementer during the overhaul. Scripted scans (contrast, bright-surface and overflow detectors) were also run on the top-level tabs and Campus Intelligence tabs, but **a scan is not a visual inspection** and is not counted here. Browser: Chrome at ~1550-1920 px unless noted.

| Screen | Dark | Light |
|---|---|---|
| Login | TO REVIEW | TO REVIEW |
| Force password change | TO REVIEW | TO REVIEW |
| Overview | Seen | Seen |
| Command Center | Seen (before later polish, low resolution; re-check) | Seen |
| Security > Main Doors | TO REVIEW | Seen |
| Security > Access Service (building grid) | Seen | TO REVIEW |
| Security > Access Service > rooms list | TO REVIEW | TO REVIEW |
| Security > Access Events | Seen | TO REVIEW |
| Smart Building (dashboard) | Seen | Seen |
| Smart Building > zone detail modal | TO REVIEW | TO REVIEW |
| Smart Building > sensors, automation rules/log, hardware health panels (scrolled lower page) | TO REVIEW | TO REVIEW |
| Academic > Overview | TO REVIEW | Seen |
| Academic > Colleges / Departments | TO REVIEW | TO REVIEW |
| Academic > Doctors / Instructors | TO REVIEW | Seen |
| Academic > Teaching Assistants | TO REVIEW | TO REVIEW |
| Academic > Courses | TO REVIEW | Seen |
| Academic > Staff profile modal; Manage organization; Course assignments; Delete college; Confirm dialog | TO REVIEW | TO REVIEW |
| Campus Intelligence > Overview | Seen (early, re-check) | TO REVIEW |
| > Campus Twin | Seen | Seen |
| > Historical Plan | TO REVIEW | TO REVIEW |
| > Rooms Grid | TO REVIEW | TO REVIEW |
| > Occupancy | TO REVIEW | TO REVIEW |
| > Occupancy AI (Simulation) | TO REVIEW | Seen |
| > Occupancy AI (Live zone) | TO REVIEW | TO REVIEW |
| > Energy AI (Live) | Seen | TO REVIEW |
| > Energy AI (Simulation) | Seen | Seen |
| > Energy AI (Evaluation) | TO REVIEW | TO REVIEW |
| > Device Faults | TO REVIEW | TO REVIEW |
| > Face ID | TO REVIEW | TO REVIEW |
| Room Profile modal | TO REVIEW | TO REVIEW |
| Investigation panel | TO REVIEW | TO REVIEW |
| Account menu and its dialogs (profile, password, buildings, scope, audit log) | TO REVIEW | TO REVIEW |
| Global search overlay; command palette; notification panel | TO REVIEW | TO REVIEW |
| Doctor view (door cards, StaffToday, Room Profile) | BLOCKED (credentials) | BLOCKED (credentials) |
| Instructor view | BLOCKED (credentials) | BLOCKED (credentials) |

For each TO REVIEW row check: text contrast, surface colours, clipped content, chart legibility, map readability, badge correctness, spacing, dialog fit, control alignment. Log defects with page, theme, width and screenshot.


---
## Results log (acceptance review of 0038e48)
The project owner reported that the manual visual review passed with no defects. The first table is left as originally written (it records only what the implementer saw); the owner-reported review covers the remaining cells. Page-by-page notes, viewports and dates were not supplied and are not invented. Record new findings below as: page | theme | viewport | defect or "no defect" | reviewer | date.

| Page | Theme | Viewport | Result | Reviewer / date |
|---|---|---|---|---|
| All screens/themes on this checklist, incl. Doctor and Instructor views | Dark and Light | not supplied | PASS, no defects reported | project owner (self-reported) |

### Known defects log
| ID | Page / width | Defect | Impact | Status |
|---|---|---|---|---|
| D1 | Campus Twin, <=720 px | Map collapsed to 0 px width | Map unusable on narrow screens | FIXED in 5a4bd5c; verified in 390 px iframe |
| D2 (minor, open) | Academic > Doctors table | Department text such as "Electronics and comm" is truncated by existing cell styling | Cosmetic; full text not visible without widening. Smallest safe fix: add `title` attribute with full text, or allow wrapping in that column | OPEN, not critical |
