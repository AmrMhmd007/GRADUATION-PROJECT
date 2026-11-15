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

## Adoption status
Used in the shell, Overview, notification bell, result badges in access-event tables (`CommandCenter`, `AccessEventsPage`, `LogsTable`). Legacy modals keep their own markup (`.aa-modal`, `.room-profile-card`) but now expose `role="dialog"`, `aria-modal` and a label. Migrating the remaining legacy tables, modals and cards to this library is listed as remaining work in the implementation report.
