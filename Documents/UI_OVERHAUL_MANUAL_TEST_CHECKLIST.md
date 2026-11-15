# UI overhaul: manual test checklist

Run `npm run dev` in `Source Code/dashboard`, sign in as admin, then repeat key rows as a doctor/instructor. Test every row in **both** themes (top-bar sun/moon button).

## Theme
- [ ] First visit with no saved choice follows the OS light/dark setting; no flash of the wrong theme on reload.
- [ ] Toggle persists after reload (`localStorage["aiu-theme"]`); changing OS theme does not override an explicit choice.
- [ ] Text/background contrast is readable on every page below; focus ring visible on keyboard Tab.
- [ ] Leaflet map tiles and chart colours readable in dark (Campus Twin, Occupancy AI, Energy AI).

## Shell
- [ ] Sidebar shows Overview, WORKSPACE (Command Center, Security, Smart Building, Campus Intelligence), MANAGEMENT (Academic Administration); sub-items appear for Security and Academic.
- [ ] Collapse/Expand button works and persists after reload; collapsed icons show tooltips.
- [ ] Top bar: title/breadcrumb, Search (click and Cmd/Ctrl+K), Command palette (Cmd/Ctrl+Shift+K), bell, theme toggle, account menu, sign out.
- [ ] Bell count equals unresolved alerts; Resolve in the panel resolves the alert; Escape/click-outside closes it.
- [ ] Building selector appears only on Security > Access Service and filters rooms as before.
- [ ] Doctor/instructor see no sidebar/search/palette; door cards, Room Profile and StaffToday work.

## Routing (must be unchanged)
- [ ] Direct URLs: `#tab=home|command|critical|access|events|smart|academic|physical`, with `building`, `room`, `investigate`, `zone`, `aa_*` params, open the right view; Back/Forward work.

## Overview
- [ ] KPI cards: Energy shows a value only when fresh metered data exists (with REAL/SIMULATED/MIXED badge), otherwise "Unavailable"; Zones occupied, Devices online, Unresolved alerts match Smart Building / Command Center.
- [ ] Alerts, recent access activity (Investigate opens the panel), AI insights, workspace links all navigate correctly.
- [ ] Stop the backend: page shows error/unavailable states, not fake numbers.

## Modules (each: loads, no console errors, actions still work)
- [ ] Command Center (door status, overrides, anomalies, device health)
- [ ] Security: Main Doors (add door, import, lock/unlock), Access Service (building -> rooms), Access Events (filters, investigate)
- [ ] Smart Building (zones, zone detail modal, automation rules/log, hardware health)
- [ ] Academic Administration (all six sections, modals, delete confirmation)
- [ ] Campus Intelligence (all nine tabs, map, historical plan, Occupancy AI, Energy AI, Face ID)
- [ ] Room Profile modal, Investigation panel, Account menu dialogs

## Responsive
- [ ] >=1280 px, 1024, 768, 390 px widths: sidebar becomes a drawer under 900 px (opens from the menu button, Escape/backdrop closes); KPI grid goes 4 -> 2 -> 1 columns; tables scroll inside their card, no page-level horizontal scroll.

## Accessibility
- [ ] Keyboard-only: sidebar, top bar, dropdowns (arrows/Escape), dialogs (focus trapped, focus returns).
- [ ] Reduced-motion OS setting disables transitions.

## Roles (must be run by a person with each credential)
Roles in the app: `admin`, `doctor`, `instructor` (see `models.py`).
- [ ] Doctor: no sidebar/search/palette; door cards, Room Profile, StaffToday work in both themes and at 390 px.
- [ ] Instructor: same as doctor; confirm actions the server forbids stay forbidden.
- [ ] Admin: every row above.

## Error and empty states
- [ ] Stop the backend: Overview shows unavailable/error text, not zeros presented as data; modules show their error states.
- [ ] Fresh database: empty lists show their empty messages.
- [ ] Scoped (non-unrestricted) admin: Overview Energy card shows Unavailable (endpoint refused).

## Keyboard
- [ ] Tab through sidebar, top bar, bell panel, account menu: visible focus ring everywhere, Escape closes popovers/dialogs, focus returns to the trigger.
- [ ] Open Room Profile, Zone detail and an Academic modal: Escape closes; note whether Tab leaves the dialog (known gap for legacy modals).

## Widths
- [ ] 1920, 1550, 1366, 1024, 768, 390 px on every module: no page-level horizontal scroll; tables scroll inside their card.

---
## Role verification guide (BLOCKED for automation: needs each account's own credentials)
Do not share passwords with anyone; sign in yourself at `http://localhost:5173/`. Roles come from `models.User.role` (`admin`, `doctor`, `instructor`). Frontend gates (`pages/Dashboard.jsx`): `canOverride` = admin; `canRequestAccess` = doctor or instructor; `canControlRoom` = admin or doctor (server also requires a doctor to be assigned to the room, `security.require_room_control`; instructors never control rooms).

### Admin (already exercised by automation; repeat the full checklist above)
- Sees: sidebar (Overview, Command Center, Security, Smart Building, Campus Intelligence, Academic Administration), search, command palette, bell, account menu.
- Direct URLs `#tab=home|command|critical|access|events|smart|academic|physical` all open.

### Doctor
1. Sign in. Expect: **no sidebar, no search, no command palette**; top bar with title "Smart Access Control", bell (alerts), theme toggle, account menu, sign out.
2. Page shows "Today" (`StaffToday`), a door search box and door cards. Door card buttons: request access (not direct unlock), View history, open room.
3. Open a room you are assigned to: Room Profile dialog opens (focus moves in, Tab stays inside, Escape closes, focus returns to the card). AC/light/plug toggles work for assigned rooms; for a room you are NOT assigned to the server must answer 403 "You aren't assigned to this room" and the UI must show the error, not change state.
4. Typing an admin URL (`#tab=command`, `#tab=academic`, ...) must NOT show admin screens (non-admin view renders instead); API calls that need admin must be refused.
5. Check dark and light, and widths 1366, 1024, 768, 390.

### Instructor
1. Same as doctor except: **no AC/light/plug control anywhere** (server returns 403 "Not allowed to control this room"); request-access works.
2. Same admin-URL and theme/width checks.

### Unauthorized and session
- Let the token expire or sign out in another tab, then act: app must return to the login screen (existing `onUnauthorized`); no admin data left on screen.
- A user with `must_change_password` is held on the password-change screen in both themes.

Record result for each numbered line as PASS/FAIL with date and viewport.

## Environment-dependent tests still to run by a person
- Stop the backend (`Ctrl+C` the API) and reload: Overview shows Unavailable with reasons, alerts card shows Unavailable (not 0), module screens show their error text. Restart afterwards.
- Real-hardware states (REAL energy, MIXED provenance, fresh readings) need real metering; none exists in this build, so the REAL/MIXED badges are only verified by code reading.
- Screen reader (VoiceOver/NVDA) walkthrough.
- Automated axe/Lighthouse run (no tooling is installed in the repo).

## Related guides
`UI_ROLE_VERIFICATION_PROCEDURES.md` (Doctor and Instructor, separate), `UI_VOICEOVER_TEST_GUIDE.md`, `UI_VISUAL_REVIEW_CHECKLIST.md`.


## Backend-stopped test result
**NOT VERIFIED.** The backend was not stopped (it is the user's running service and was not reachable to stop from the automation environment). A client-side fault-injection substitute (wrapped `fetch`) passed, but it is not recorded as the backend-stopped test. Result to record by the tester: stopped yes/no, Overview state, restarted yes/no, date.
