# UI Overhaul: Phase Zero repository audit

Date: 2026-11-15. Branch `feature/ui-enterprise-overhaul`, created from `feature/campus-digital-twin` at f55476c (Phase 3B committed; working tree was clean; nothing pushed). Scope: `Source Code/dashboard` only. Backend and gateway were read for contracts but are not to be modified.

## 1. Stack and baseline

| Item | Finding |
|---|---|
| Framework | React 19.2, Vite 8 (rolldown), no router library, no UI framework, no CSS framework, no state library |
| Dependencies | `react`, `react-dom`, `leaflet` only. Dev: `oxlint`, `@vitejs/plugin-react` |
| Styling | Two hand-written global stylesheets: `src/App.css` (1,112 lines) and `src/components/physical/campus.css` (221 lines); `src/index.css` (81 lines) holds the only token set |
| Tokens today | `:root` in `index.css`: navy/red brand, `--page-bg`, `--border`, `--text`, `--muted`, radii, one shadow. `App.css` uses `var(--...)` 306 times, but still has **68 hard-coded hex colours**; `campus.css` has **100**; JSX files have **30** hex values and **330 inline `style={{}}`** props |
| Theme support | **None.** No `data-theme`, no `prefers-color-scheme`, no stored preference. The only `localStorage` use is the auth token (`api/client.js`) |
| Reduced motion | No `prefers-reduced-motion` handling |
| Responsive | 5 `@media` blocks in `App.css` (900/700 px) and 2 in `campus.css` (1100/720 px). Sidebar has a mobile drawer |
| Frontend tests | **None exist** (no test runner, no test files) |
| Lint baseline | `oxlint`: **15 warnings, 0 errors** (existing; mostly `react-hooks` set-state-in-effect and exhaustive-deps) |
| Build baseline | `vite build` succeeds (319 ms); main chunk 529 kB (136 kB gzip) triggers the existing >500 kB chunk warning. `dist/` is git-ignored |
| Backend baseline | 892 backend tests passing at Phase 3B (unchanged by this work) |
| Browser baseline | Claude in Chrome is available against the user's running app (localhost:5173), signed in as admin |

## 2. Navigation structure (real)

Routing is hash-based and owned by one component, `pages/Dashboard.jsx` (1,130 lines): `#tab=<key>` plus deep-link params (`building`, `room`, `investigate`, `zone`, `aa_section`, `aa_college`, `aa_department`, `aa_staff`, `aa_course`). `isValidTab()` guards `tab`. These URLs are bookmarkable and must keep working.

Admin tabs (`ADMIN_TABS`) grouped into five `DOMAINS`, rendered in `Sidebar.jsx`:

| Domain (sidebar) | Tab keys | Content |
|---|---|---|
| Command Center | `command` | `CommandCenter.jsx`: door status, recent access events, overrides, anomalies, device health (polls) |
| Security | `critical`, `access`, `events` | Main Doors (`DoorCard` grid), Access Service (`BuildingGrid` then rooms), Access Events (`AccessEventsPage`) |
| Smart Building | `smart` | `SmartBuildingDashboard.jsx` with zone cards, `ZoneDetailModal`, sensors, automation rules and log, hardware health |
| Academic Administration | `academic` | `AcademicAdmin.jsx` with its own six-section nav: overview, colleges, departments, staff, courses and related modals/panels |
| Campus Intelligence | `physical` | `PhysicalWorkspace.jsx` tabs: Overview, Campus Twin (Leaflet), Historical Plan, Rooms Grid, Occupancy, Occupancy AI, Energy AI, Device Faults, Face ID |

Plus `home` (`SystemHome.jsx`, the command hub). Other global surfaces: `GlobalSearch` (admin), `CommandPalette` (admin), `AccountMenu` (profile, password, and admin tooling such as scope/audit), `AlertBanner`, `RoomProfile` modal, `InvestigationPanel`.

Pre-auth and role views: `Login.jsx`, `ForcePasswordChange.jsx` (gate in `App.jsx`); non-admin (`doctor`, `instructor`) get a separate simple view: door cards, `RoomProfile`, `StaffToday`, no sidebar.

**Proposed-group mapping (only existing modules):**

| Requested group | Maps to | Notes |
|---|---|---|
| Overview | Home (`SystemHome`) | exists |
| Campus Twin | Campus Intelligence > Campus Twin / Historical Plan / Rooms Grid | exists inside `physical` |
| Operations | Command Center, Smart Building | exists |
| AI Intelligence | Campus Intelligence > Occupancy AI, Energy AI | exists as tabs |
| Security Center | Security (Main Doors, Access Service, Access Events) | exists |
| Simulation Lab | **no standalone page**; simulation lives inside Occupancy AI and Energy AI | will not be invented |
| AI Copilot | **does not exist** | will not be invented |
| Reports | **does not exist** (no reports route in the frontend) | not invented |
| Users & Roles, Administration, Settings | no routes; user/scope/audit/password tooling lives inside `AccountMenu`; Academic Administration manages staff | surfaced under "Management" as Academic Administration only; Account menu stays |

## 3. Reusable components today

`physical/ui.jsx` already provides `Icon`, `Chip`, `State`, `Card`, `Stat`, `KV`, `Tabs` (used by Campus Intelligence). Others are one-offs: `ConfirmDialog` (academic), `Breadcrumb`, `WorkspaceHeader`, `MiniBarChart` (pure SVG, no chart library), `Badges`, `DoorCard`, `ZoneCard`, `StaffCard`. Modals are re-implemented per feature (`RoomProfile`, `ZoneDetailModal`, `ManageOrgModal`, `CourseAssignmentsModal`, `DeleteCollegeModal`, `InvestigationPanel`, `AccountMenu` dialogs) with only `useEscapeKey` shared. There is no shared Button (global `button` element styles plus `.secondary`, `.danger`, `.link-button`), no shared DataTable (tables are hand-written `<table>`), no tooltip, dropdown or toast component.

## 4. Styling problems

1. No theme layer; colours are hard-coded in 198 places (CSS + JSX), so a dark theme cannot be switched on by tokens alone.
2. Two design vocabularies coexist: the legacy navy/red portal look (`App.css`, `.sb-*`, `.aa-*`, `.cc-*`) and the `ci-*` Campus Intelligence look. Same concepts (card, stat, pill, table, chip) have 3 to 4 class families.
3. 330 inline styles carry spacing, colour and layout, bypassing any token system.
4. Global element selectors (`button`, `input`, `select`) style every control navy/white; no focus-visible ring, hover and focus states vary by feature.
5. Page chrome is a large banner top bar plus a generic header on each workspace; the Home screen is a card list rather than a status view.
6. Information density is inconsistent: large paddings and 16 px radii in legacy screens, compact in Campus Intelligence.
7. Modals do not share structure, focus trap or size rules.
8. Charts are hand-built SVG with hard-coded fills; maps use OSM tiles with a light-only chrome.
9. Only two breakpoints are consistently handled; several tables rely on page overflow.

## 5. Functional and security dependencies (must not change)

- **Auth:** `AuthContext.jsx` (token in `localStorage`, JWT decode, `getMe`, `onUnauthorized` logout, `must_change_password` gate in `App.jsx`). Not touched.
- **Roles in the frontend:** `admin` gets the sidebar shell, search, palette, overrides, scope tools; `doctor` and `instructor` get the door/`StaffToday` view; `canRequestAccess`, `canControlRoom`, `canOverride` flags in `Dashboard.jsx` gate actions (server enforces too). All of this stays as is; the shell redesign only restyles and regroups.
- **API:** `api/client.js` (495 lines, 158 `request()` calls, ~204 `api.*` references across components). Not modified except to add nothing: no contract changes. Polling intervals (15 to 30 s in several screens; 1 s countdown in the emergency override panel) stay.
- **Deep links:** hash params listed in section 2, popstate handling, `hydrated` guard in `Dashboard.jsx`.
- **Maps and geography:** Leaflet in `CampusTwinMap` (OSM dev basemap, GeoJSON in `src/data/aiu-campus.geojson`), `HistoricalMasterPlan` over `public/master-plan`. Geometry and data stay exactly as they are; only chrome and theme colours around them change.
- **Phase 3 AI views:** Occupancy AI and Energy AI keep their provenance labels (REAL / SIMULATED / MIXED), unavailable states and read-only behaviour.
- **Backend:** no changes; none are expected for this work.

## 6. What is real vs what must not be invented

The Overview can only show data that existing endpoints return: `getCommandCenterSummary` (door status, recent access events, overrides, anomalies, alerts), `listFaculties`, `getAutomationSummary` (zone occupancy), `listHardwareHealth`, `listBuildings`, plus the read-only Phase 3 endpoints (`/api/energy-intel/current|status|series`, `/api/occupancy-intel`). There is **no campus-wide building-level energy trend**, no stored occupancy history for charts, and no notification centre API; those will show as unavailable or be scoped to what the API gives (for example the energy series is shown only when it exists, with its provenance). A "building selector" in the top bar maps to the existing building filter (`buildingFilter` + `listBuildings`) which today applies to the Access Service tab; it will not be presented as a global filter that other pages ignore.

## 7. Recommended implementation sequence

1. **Tokens first, safely.** Add `src/styles/tokens.css` with semantic tokens for light and dark (`[data-theme]`), and **alias the existing variables** (`--navy`, `--page-bg`, `--border`, `--text`, ...) to them. Existing screens then follow the theme without per-screen rewrites.
2. **Replace hard-coded colours** in `App.css`, `campus.css` and the 30 JSX hex values with tokens; map inline colour styles to classes where they carry colour.
3. **Theme engine:** pre-paint script in `index.html` (stored choice, else system preference), a `ThemeProvider`/toggle, persisted in `localStorage`, no flash.
4. **Component library** in `src/ui/` (Button, IconButton, Card, MetricCard, StatusBadge, PageHeader, SectionHeader, SearchInput, FilterBar, DataTable, EmptyState, ErrorState, LoadingSkeleton, ConfirmationDialog, SidePanel, Modal, Tooltip, Dropdown, Tabs, NotificationItem, toast), reusing `physical/ui.jsx` pieces by re-export so Campus Intelligence keeps working.
5. **Shell:** new compact top bar and grouped expanded sidebar in `Dashboard.jsx`/`Sidebar.jsx`, behaviour unchanged (same callbacks, same hash).
6. **Overview** (`SystemHome`) redesign with real data only.
7. **Module pass:** apply tokens/components module by module (Command Center, Security, Smart Building, Academic, Campus Intelligence, modals), preserving every handler.
8. **Responsive and accessibility pass**, then regression: lint, build, browser checks in both themes, manual checklist.

## 8. Risks

- No frontend test suite: regression safety relies on lint, build, the existing jsdom-harness approach and real-browser checks. A manual checklist will be produced.
- Large legacy CSS: renaming classes is avoided; restyling happens through tokens and targeted overrides to keep functionality intact.
- Charts and Leaflet need explicit theme-aware colours (read from tokens at render).
- `Dashboard.jsx` is a 1,130-line component with stateful routing; it will be changed minimally (shell markup only).
