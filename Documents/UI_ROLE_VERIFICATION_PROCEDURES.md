# Doctor and Instructor verification procedures

**Status: PASS, reported by the project owner (see results log). Originally BLOCKED for automation.** Only an admin session was available to automation, and automation does not enter passwords. Nothing below has been executed; the expected results come from reading the code (`pages/Dashboard.jsx`, `App.jsx`, `backend/app/security.py`, `routers/doors.py`, `routers/device_faults.py`). The account owner runs these steps and records PASS/FAIL. Do not change role rules to make a step pass; report a mismatch instead.

Setup: start backend and dashboard, open `http://localhost:5173/`. Use a browser profile with DevTools open (Network and Console tabs). Test each role in Light and Dark (top-bar sun/moon). Have an admin pre-assign at least one door/room to the test account (doors are scoped by `DoorAssignment`) and leave one door unassigned.

Common expectations for both roles:
- Login: email + password on the login screen; if the account has `must_change_password` the password-change screen appears first and the app is unusable until it is changed.
- After login the URL becomes `#tab=home`; the screen is the **non-admin door view**, not the admin shell.
- **No sidebar, no menu button, no global search, no command palette.** Top bar shows title "Smart Access Control", the alert bell, theme toggle, account menu and sign-out.
- Admin hashes (`#tab=command|critical|access|events|smart|academic|physical`) must not render admin screens (the non-admin view renders instead). Try each.
- API: `GET /api/doors` returns only assigned doors; `GET /api/doors/{id}` and `/logs` for an unassigned door return 403 "You aren't assigned to this door"; admin-only endpoints (`/api/command-center/summary`, building/door create/delete, alert resolve, credentials, audit logs, device identities, `/api/energy-intel/*`) return 403 "Admin role required".

## A. Doctor
| # | Step | Expected |
|---|---|---|
| A1 | Sign in as the doctor | Non-admin door view; "Today" panel (`StaffToday`: my classes, device faults visible to me); door search + door cards for assigned doors only |
| A2 | Bell | Lists alerts visible to the doctor; no Resolve button (resolve is admin-only) |
| A3 | Door card actions | "Request access" (not direct unlock), View history, open room; no override/lock-control buttons |
| A4 | Open an assigned room | Room Profile dialog: focus moves into it, Tab stays inside, Escape closes, focus returns to the card; AC / light / plug toggles **work** (doctor + assigned room) |
| A5 | Try the same toggle on an unassigned room (URL `#tab=home&room=<id>`) | Server 403 "You aren't assigned to this room"; the UI shows the error and the switch does not change |
| A6 | Request access on an assigned door | Request succeeds and appears as an alert for the admin; nothing unlocks directly |
| A7 | Admin hash URLs | Each of the 8 admin hashes shows the door view, not admin content; Network shows no admin-only 200 responses |
| A8 | Theme and widths | Dark/Light; 1366, 1024, 768, 390: no horizontal page scroll, dialogs fit, bell and account menu reachable |
| A9 | Sign out / token expiry | Returns to login; no data left on screen; 401 handled by redirect |

## B. Instructor
| # | Step | Expected |
|---|---|---|
| B1 | Sign in as the instructor | Same shell as the doctor (non-admin view, no sidebar/search/palette) |
| B2 | "Today" panel | `StaffToday` visible (instructor is included) |
| B3 | Door cards | Assigned doors only; "Request access" works; no direct lock control |
| B4 | Open an assigned room | Room Profile opens (same focus behaviour); **AC / light / plug controls do not change anything**: server answers 403 "Not allowed to control this room" and the UI shows that error (frontend `canControlRoom` is false for instructors, so controls should be absent or disabled; record which) |
| B5 | Unassigned door by id | 403 "You aren't assigned to this door" |
| B6 | Admin hash URLs and admin API calls | As A7; every admin endpoint 403 |
| B7 | Theme, widths, sign-out | As A8, A9 |

Record: tester, date, browser, theme, width, PASS/FAIL, screenshot or HAR for each failing step.


---
## Results log (acceptance review of 0038e48)
Entries are only what a tester actually reports or what was observed. The project owner reported that all Doctor (A1-A9) and Instructor (B1-B7) steps passed. These entries are owner-reported; no per-step detail, date, browser, theme or width was supplied and none is invented here. Do not edit a row to PASS or FAIL without tester, date, browser, theme and width.

| Step | Result | Tester / date / browser / theme / width | Notes |
|---|---|---|---|
| A1 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A2 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A3 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A4 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A5 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A6 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A7 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A8 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| A9 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B1 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B2 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B3 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B4 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B5 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B6 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
| B7 | PASS | project owner (self-reported); date, browser, theme, width not supplied | owner reported all steps passed; no per-step detail supplied |
