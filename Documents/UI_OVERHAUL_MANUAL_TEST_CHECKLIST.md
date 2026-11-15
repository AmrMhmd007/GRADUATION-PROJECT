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
