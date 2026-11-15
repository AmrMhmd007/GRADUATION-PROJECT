# UI overhaul: implementation report (interim, in progress)

Branch `feature/ui-enterprise-overhaul` (from f55476c). Local commits only; nothing pushed, `main` untouched. Frontend only (`Source Code/dashboard`); no backend, API, auth, schema, MQTT or hardware changes.

## 1. What changed
- Semantic design tokens for light and dark themes, with legacy variable aliases so existing CSS follows the theme.
- Theme engine: pre-paint script (stored choice, else OS preference), `ThemeProvider`, persisted toggle, follows OS until the user chooses.
- `src/ui` component library (19 components, token-only styling).
- New app shell: grouped, collapsible sidebar (Overview / Workspace / Management) and compact top bar (title and breadcrumb, search, command palette, notification bell on real alerts, theme toggle, account menu, sign out). Building selector only on Access Service, where the filter applies.
- Overview rebuilt on real data: KPI row (Energy, Zones occupied, Devices online, Unresolved alerts), campus status, active alerts, recent access activity, AI insights, workspace links. Missing data shows "Unavailable" with a reason; energy carries its REAL/SIMULATED/MIXED badge.
- Legacy restyle layer (`styles/legacy.css`): flat headers, dense tables, token colours for the old `.sb-*`, `.cc-*`, `.aa-*` classes.
- Hard-coded colours in CSS and several JSX files replaced by tokens.

## 2. Files created
`src/styles/{tokens,shell,home,legacy}.css`; `src/theme/{ThemeContext.jsx,themeStore.js,useTheme.js}`; `src/ui/*` (Icon, Button, Surface, StatusBadge, States, Inputs, Tabs, DataTable, Overlay, Popover, Toast, toastContext, useToast, NotificationItem, index, ui.css); `src/components/{TopBar.jsx,alertText.js}`; docs `UI_OVERHAUL_AUDIT.md`, this report, `UI_OVERHAUL_MANUAL_TEST_CHECKLIST.md`.

## 3. Files modified
`index.html`, `src/{index.css,main.jsx,App.css}`, `pages/Dashboard.jsx` (shell markup, DOMAINS group/icon fields only), `components/{Sidebar,SystemHome,AlertBanner,CommandCenter,DoorCard,RoomProfile}.jsx`, `academic/InvestigationPanel.jsx`, `physical/{CampusTwinMap,EnergyIntelligence,OccupancyIntelligence}.jsx`, `physical/campus.css`.

## 4. Pages redesigned
Fully: app shell, Overview. Restyled through tokens and the legacy layer (functionality untouched, per-screen polish still to do): Command Center, Security tabs, Smart Building, Academic Administration, Campus Intelligence, modals.

## 5. Components created
Button, IconButton, Card, MetricCard, PageHeader, SectionHeader, StatusBadge, EmptyState, ErrorState, LoadingSkeleton, SearchInput, FilterBar, Tabs, DataTable, Modal, SidePanel, ConfirmationDialog, Tooltip, Dropdown, Toast, NotificationItem, Icon, TopBar, Sidebar (rewritten).

## 6. Theme implementation
`<html data-theme>` set before first paint; tokens in `tokens.css`; `localStorage["aiu-theme"]`; sidebar collapse state in `aiu-sidebar-collapsed`. Leaflet/SVG take `var(--x)` colours.

## 7. Functionality preserved
Hash routing and all deep-link params, role gating (admin shell vs doctor/instructor view), alert resolve, search/palette, account menu, polling intervals, all API calls. The only new request is the read-only `GET /api/energy-intel/current` on the Overview (already used by Energy AI); a refusal renders "Unavailable".

## 8. Tests and results
No frontend test suite exists. Backend untouched (892 tests at Phase 3B). Verified by lint, build and real-browser checks below.

## 9. Build and lint
`oxlint`: 15 warnings, 0 errors (same as baseline). `vite build`: passes (existing >500 kB chunk warning only).

## 10. Browser verification status
Done in Chrome against the running app (admin, 1550 px wide): shell and Overview in dark and light; Command Center, Smart Building, Campus Intelligence overview in dark; no console errors on the Overview/Command Center session. **Not yet done:** light theme on every module, Security/Academic/Campus Twin/AI tabs visual pass, doctor/instructor view, narrow/tablet widths, keyboard pass. Use the manual checklist.

## 11. Known issues
- Legacy screens keep older spacing and some inline styles (330 inline `style` props) and several raw `#fff` values in `campus.css`/`App.css`.
- Per-module use of `src/ui` components (DataTable, Modal etc.) is not applied yet; legacy modals still have their own structure.
- Sidebar has no Reports, Settings, AI Copilot, Simulation Lab or Users & Roles entries: those routes do not exist and were not invented.

## 12. Remaining work
Per-module polish and migration to `src/ui` components; light-theme and responsive sweeps; accessibility pass; final regression and checklist run.

## 13. Git
Branch `feature/ui-enterprise-overhaul`. Commits: 623077c audit; 12c86be design system, theme, shell; b3cd6b1 Overview; 5919e44 legacy restyle layer.
