# UI overhaul: implementation and verification report

**Implementation: complete for the agreed scope. Verification: incomplete. Final acceptance: NOT GRANTED** until the Doctor and Instructor roles are verified by their account owners (see `UI_ROLE_VERIFICATION_PROCEDURES.md`). Implementation status and verification status are reported separately in section 13.

Branch `feature/ui-enterprise-overhaul` (from f55476c). Local commits only; nothing pushed or merged; `main` untouched. Frontend only. `git diff f55476c..HEAD` over `Source Code/backend` and `Source Code/gateway` is empty; `src/api/client.js` and `AuthContext.jsx` are unchanged. No routes added (Reports, Settings, AI Copilot, Simulation Lab, Users & Roles do not exist).

## 1. Final scope delivered
Design tokens (light/dark) with legacy aliases; theme engine (pre-paint, persisted); 19-component `src/ui` library; grouped collapsible sidebar and compact top bar (search, palette, real-alert bell, theme toggle, account, sign out); Overview command center on real data; legacy module restyle layer; module polish and contrast fixes; modal accessibility hooks; shared `ConfirmationDialog` and `StatusBadge` adoption; honest unavailable states.

## 2. Modal accessibility (this phase)
- New `hooks/useDialogFocus.js` (focus in, Tab/Shift+Tab trap, focus restore, yields to a portal dialog) and stack-aware `hooks/useEscapeKey.js` (only the topmost dialog closes; previously every open modal closed together).
- Applied to RoomProfile, ZoneDetailModal, InvestigationPanel, ConfirmDialog, ManageOrgModal, DeleteCollegeModal, CourseAssignmentsModal, StaffProfile, RoomIntelPanel; all carry `role="dialog"`, `aria-modal`, an accessible name. Escape added to ManageOrg, DeleteCollege (ignored while busy), CourseAssignments, StaffProfile.
- Verified in Chrome on the real app: Room Profile (focus enters, 40 Tab presses stay inside, Shift+Tab wraps, Escape closes, focus returns to opener); Staff Profile -> "Remove from academic org" confirm (nothing confirmed): confirm takes focus with Cancel focused, Tab stays inside, first Escape closes only the confirm and returns focus to its button, second Escape closes the profile. These used synthetic key events dispatched in the page, except the bell test (real keystrokes, see section 7).
- Background content is not made `inert` (legacy modals render inside the app tree); the focus trap prevents keyboard reach.

## 3. Shared component adoption
See `UI_COMPONENTS.md` (adoption audit). Migrated: `academic/ConfirmDialog` (8 call sites) onto `ConfirmationDialog`; ~30 status pills onto `StatusBadge`; result tones via `components/resultTone.js` (granted/success/sent = ok, denied/failure = bad, queued_no_broker = warn; previously every non-granted value was red). Deliberately not migrated: 20 hand-written tables, large form modals, `physical/ui.jsx` duplicates, loading text (reasons in the audit).

## 4. Defects fixed this phase
Duplicate `<h1>` and heading; breadcrumb/arrow/Smart Building header contrast; Historical Plan pin contrast; map captions/attribution in dark; dark map tiles; Academic toolbar spreading; KPI orphan tile; unlabeled inputs; misleading result colours; Overview showing stale "0 alerts" and a wrong Energy reason when the network failed.

## 5. Responsive verification (method per width)
The browser window could be resized to 1366 and 1920 px earlier in the session; in the final acceptance pass it stopped honouring resize requests (stuck at 1920 px), so narrower widths could only be tested in **same-origin iframes**. An iframe has its own viewport, so media queries and layout are real, but it is not a full browser-window test.
| Width | Method | Tested |
|---|---|---|
| 1920 | Real window (1920x924 viewport) | 8 tabs x 2 themes: no overflow; content capped at 1480 px |
| 1366 | Real window | 8 tabs x 2 themes: no overflow or overlap; Smart Building screenshot reviewed |
| 1024 | **iframe** (1024x768) | Interactive: top bar (6 controls, none clipped); Room Profile dialog (560 px wide, taller than viewport but its overlay scrolls, Close reachable); Staff Profile dialog fits; nested confirm dialog fits with buttons in view; Access Events table scrolls inside its wrapper (827 px table in a 718 px wrapper, no page overflow); Add Door form no overflow/clipping; map controls 5, all on screen, 32 px targets |
| 768 | **iframe** (768x900) | Same checks pass; drawer button visible, drawer opens with focus inside, closes by backdrop and by Escape |
| 390 | **iframe** (390x844) | Drawer, dialogs (358 px wide, nested confirm fits), table scroll contained, form OK. **Defect found and fixed:** Campus Twin map collapsed to 0 px wide at <=720 px (commit 5a4bd5c; the 2A.1 mobile grid rule pushed the map into a 0-width column). After the fix the map is 362 px wide, controls are on screen, panel collapse reveals the map. |
Not tested at narrow widths: Academic modals other than Staff Profile, ZoneDetail/Investigation dialogs, touch gestures, real mobile devices, landscape.

## 6. Theme verification
Scripted scan (bright surfaces in dark, contrast <3:1) across 8 tabs x 2 themes and the 9 Campus Intelligence tabs x 2 themes; toggle and reload persistence tested. Screenshots reviewed (dark and light unless noted): Overview, Command Center, Security (Main Doors light; Access Service dark; Access Events dark), Smart Building, Academic overview and Doctors/Courses (light), Campus Twin (both), Energy AI Live (dark), Energy AI Simulation (both), Occupancy AI (light). Not individually reviewed visually: Historical Plan after the last contrast change, Device Faults, Face ID, Rooms Grid, Occupancy, Academic modals visually (their behavior was tested), and several screens in the theme they were not shown in.

## 7. Keyboard and accessibility
- Real keystrokes: 22 consecutive Tab presses on the Overview traverse metrics, links, workspace tiles and the sidebar in DOM order; every stop shows a focus ring; Enter on the bell opens its panel (`aria-expanded` true), Escape closes it and focus stays on the bell.
- Scripted scan across 8 tabs: accessible names, form labels, alt text, one `h1`, `main` landmark: clean after fixes.
- Reduced motion: `prefers-reduced-motion` rule present in `tokens.css`; not exercised with the OS setting.
- VoiceOver procedure: `UI_VOICEOVER_TEST_GUIDE.md` (not performed).
- Visual review checklist with per-theme status: `UI_VISUAL_REVIEW_CHECKLIST.md`.
- **Not done:** screen-reader testing (none used), automated axe/Lighthouse (no tooling in the repo), full keyboard-only pass of every module (tables, map controls, Academic forms), dropdown arrow-key and Tabs arrow-key behaviour were not exercised in the browser.

## 8. API error and empty states
Method: client-side fault injection (wrapping `window.fetch` in the page; backend untouched and not stopped).
| Case | Result |
|---|---|
| Energy endpoint refused (403) | Energy card "Unavailable: Energy data could not be loaded (forbidden)"; other cards unaffected |
| Network down for all `/api` calls | Zones, Devices, Energy and Unresolved alerts all "Unavailable" with reasons plus an error banner; no zeros shown (fixed during this phase) |
| Empty hardware-health and faculties | "Unavailable: No hardware has reported a heartbeat yet", no fake values |
| 401 | **Not tested** (would sign the user out; re-login needs a password) |
| Missing metric / SIMULATED / stale | Seen live: Energy AI shows SIMULATED badges, stale flags and "Unavailable" known total |
| REAL, MIXED provenance | **Not observed**: no real metering exists in this build; badge logic verified only by code reading |

## 9. Role verification
**BLOCKED / NOT VERIFIED.** Separate Doctor and Instructor procedures are in `UI_ROLE_VERIFICATION_PROCEDURES.md`. Only the admin session was available, and automation must not type passwords. Doctor and instructor experiences are unverified. The exact steps, expected navigation and expected 403 behaviours are in `UI_OVERHAUL_MANUAL_TEST_CHECKLIST.md` (Role verification guide), based on `Dashboard.jsx` role gates and `security.py`.

## 10. Lint, build, tests
- `oxlint`: 15 warnings, 0 errors, identical to the baseline (checked after every change).
- `vite build`: passes (existing >500 kB main chunk warning only).
- Frontend automated tests: **none exist**; none were run or removed.
- Backend tests: not re-run (no backend change, no contract change; the one added request, `GET /api/energy-intel/current`, is an existing read-only endpoint).
- Browser smoke: Chrome against the running app as admin, no console errors observed in the sessions checked (console was not re-polled after every change).

## 11. Known limitations
Legacy tables/modals keep custom markup; many inline styles remain; `Departments` cell text such as "Electronics and comm" is truncated by existing cell styling; background of legacy modals is not `inert`; narrow-width tables/modals/maps not inspected; no screen-reader or axe verification; doctor/instructor not verified.

## 12. Git
Branch `feature/ui-enterprise-overhaul`. Commits: 623077c, 12c86be, b3cd6b1, 5919e44, 62859e2, eaded23, 682c854, cb7096d, 5a61449, ef9ebae (modal focus), 99c3494 (shared dialog/badges), bb474da (result tones, toolbar, honest states), 5a4bd5c (Campus Twin map width fix at <=720 px), 3c0b292 (previous final report) and the final acceptance-docs commit.

## 13. Requirement classification
### Implementation status
| Requirement | Status |
|---|---|
| Design system, themes, shell, Overview | PASS (implemented) |
| Module polish and legacy restyle | PASS (implemented) |
| Modal focus trap / restore / nested Escape | PASS (implemented) |
| Shared component adoption | PARTIAL (badges, confirm dialog, shell; tables and large modals intentionally unmigrated) |
| Responsive layouts | PASS (implemented; one defect found and fixed in this pass) |
| Reports, Settings, AI Copilot, Simulation Lab, Users & Roles | NOT IMPLEMENTED (routes do not exist; deliberately not invented) |

### Verification status
| Item | Status |
|---|---|
| Lint 15 warnings / 0 errors; build | PASS |
| Backend/API/auth/permission unchanged | PASS (diff empty) |
| 1366 and 1920 px, real window | PASS |
| 1024 / 768 / 390 px interactive tests | PARTIAL (iframe method only; drawer, dialogs, nested dialog, tables, form, map controls tested) |
| Keyboard (real keystrokes on Overview and bell; synthetic on dialogs) | PARTIAL |
| Dark and Light visual review | PARTIAL (about 12 of ~35 screen/theme cells seen; list in `UI_VISUAL_REVIEW_CHECKLIST.md`) |
| Error/empty/stale/SIMULATED states | PARTIAL (401, REAL, MIXED unexercised) |
| Doctor role | BLOCKED (credentials) |
| Instructor role | BLOCKED (credentials) |
| VoiceOver / any screen reader | BLOCKED (not performed; guide written) |
| Automated axe/Lighthouse | BLOCKED (no tooling installed) |
| Frontend automated tests | N/A (none exist) |

**Acceptance decision: NOT ACCEPTED YET.** Required to accept: Doctor and Instructor procedures passed; the TO REVIEW rows of the visual checklist inspected; a VoiceOver pass (recommended).
