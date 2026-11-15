# UI component library (`Source Code/dashboard/src/ui`)

Import from `../ui` (or a deep path such as `../ui/StatusBadge`). All components use design tokens only (`styles/tokens.css`), work in light and dark, and are keyboard accessible.

| Component | Props | Notes |
|---|---|---|
| `Button` | `variant` primary/secondary/ghost/danger, `size` sm/md, `icon`, native button props | `type="button"` by default |
| `IconButton` | `icon`, `label` (required), `active` | `label` is the accessible name and title |
| `Card` | `title`, `icon`, `actions`, `dense`, `as` | Section with optional header |
| `MetricCard` | `label`, `value`, `unit`, `sub`, `tone`, `unavailableReason`, `source` (REAL/SIMULATED/MIXED), `icon`, `onClick` | `value` null/undefined renders "Unavailable" plus the reason, never a made-up number |
| `PageHeader` | `title`, `subtitle`, `breadcrumbs[{label,onClick}]`, `meta`, `actions` | Renders the page `<h1>` |
| `SectionHeader` | `title`, `subtitle`, `actions` | |
| `StatusBadge` | `tone` ok/warn/bad/info/muted, `size` xs/sm, `dot`, `title` | Always pass text; colour is never the only signal |
| `EmptyState` / `ErrorState` / `LoadingSkeleton` | `title`, children, `action` / `onRetry` / `rows`, `height` | |
| `SearchInput` | `value`, `onChange`, `placeholder`, `label` | `label` is its accessible name |
| `FilterBar` | children, `actions` | |
| `Tabs` | `tabs[{key,label}]`, `value`, `onChange`, `label` | Roving focus, arrow keys |
| `DataTable` | `columns`, `rows`, `rowKey`, `onRowClick`, `empty`, `pageSize`, `caption`, `dense`, `initialSort` | Sort and pagination; missing values sort last; scrolls inside its own region |
| `Modal` / `SidePanel` | `open`, `title`, `onClose`, children, footer | Portal, focus trap, Escape, scroll lock, focus return, `data-autofocus` |
| `ConfirmationDialog` | `open`, `title`, `message`, `confirmLabel`, `tone`, `onConfirm`, `onCancel`, `busy` | |
| `Tooltip` | `text`, one child | Hover and focus; `aria-describedby` |
| `Dropdown` | `trigger(open, props)`, `items[{label,onSelect,danger,disabled,separator}]`, `align`, `label` | Arrow keys, Escape |
| `ToastProvider` / `useToast` | | Wrap the app once |
| `NotificationItem` | `severity`, `title`, `detail`, `when`, `source`, `action` | |
| `Icon` | `name`, `size`, `title` | Hand-drawn stroke icons |

## Focus hooks for legacy (non-portal) dialogs (`src/hooks`)
| Hook | Use |
|---|---|
| `useDialogFocus()` | Returns a ref for the `role="dialog"` element (also give it `tabIndex={-1}`). Focus moves in on mount, Tab / Shift+Tab wrap inside the topmost dialog, focus returns to the opener on unmount. Yields to a portal `Modal` opened on top. |
| `useEscapeKey(onClose, active)` | Escape closes; stack-aware, so with nested dialogs only the topmost closes. |

New dialogs should use `Modal`, `SidePanel` or `ConfirmationDialog`; they include all of the above.

## Adoption audit (measured on the current branch)
| Pattern | Shared component | State |
|---|---|---|
| Status / result pills | `StatusBadge` | Migrated at ~30 sites (access-event tables, Command Center, Academic active/inactive, anomaly panels, Overview). 17 hand-written `.aa-status-pill` spans remain (they carry inline style or computed severity classes) and are restyled to look identical. `components/resultTone.js` maps backend result values to tones. |
| Confirmation dialogs | `ConfirmationDialog` | `academic/ConfirmDialog` (8 call sites) now wraps it; props unchanged. |
| Shell, Overview, bell | `Button`, `IconButton`, `Card`, `MetricCard`, `PageHeader`, `Tooltip`, `NotificationItem` | In use. |
| Tables (20 hand-written `<table>` in 20 files) | `DataTable` | **Not migrated, deliberately.** Most carry row actions, inline editing or bespoke cells; `DataTable` adds sorting/pagination that would change behaviour. They are styled by `styles/legacy.css`. Candidates for a later, per-table migration: `LogsTable`, `AccessEventsPage`, `SensorPanel`, `HardwareHealthPanel`. |
| Campus Intelligence `physical/ui.jsx` (`Card`, `Tabs`, `Icon`, `Chip`, `State`) | `Card`, `Tabs`, `Icon`, `StatusBadge`, `EmptyState` | Duplicate of the shared set but visually tuned for that workspace and used by ~12 files; left in place. |
| Large legacy modals (RoomProfile, ZoneDetailModal, InvestigationPanel, ManageOrgModal, CourseAssignmentsModal, StaffProfile, DeleteCollegeModal, RoomIntelPanel) | `Modal` | Not migrated: they contain large stateful forms and bespoke layout. They now have dialog semantics, focus trap, focus restore and stack-aware Escape through the hooks above. |
| Loading text (~17 ad-hoc "Loading…" paragraphs) | `LoadingSkeleton` | Not migrated; text is accessible and consistent enough. |
