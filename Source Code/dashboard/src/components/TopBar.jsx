import { useEffect, useRef, useState } from "react";
import { parseUtc } from "./physical/util";
import { IconButton, Button } from "../ui/Button";
import { Tooltip } from "../ui/Popover";
import { NotificationItem } from "../ui/NotificationItem";
import { describeAlert } from "./alertText";
import { useTheme } from "../theme/useTheme";

// Compact top bar. Every control maps to existing behaviour: search/palette
// and the account menu are passed in as nodes, the notification bell lists the
// real unresolved alerts (same data and Resolve handler as the alert banner),
// and the building selector only renders where Dashboard supplies one (the
// Access Service tab, where the building filter actually applies).
export default function TopBar({ title, crumb, showMenu, onMenu, tools, alerts, canResolve, onResolve, buildings, buildingValue, onBuilding, account, onLogout }) {
  const { theme, toggleTheme } = useTheme();
  const [open, setOpen] = useState(false);
  const wrap = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    function out(e) { if (wrap.current && !wrap.current.contains(e.target)) setOpen(false); }
    function key(e) { if (e.key === "Escape") setOpen(false); }
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", key); };
  }, [open]);

  const n = alerts?.length || 0;
  return (
    <header className="topbar">
      <div className="topbar-left">
        {showMenu && (
          <IconButton className="topbar-menu" label="Open navigation menu" icon="menu" onClick={onMenu}
            aria-expanded={false} aria-controls="app-sidebar-nav" />
        )}
        <div className="topbar-heading">
          <span className="topbar-title">{title}</span>
          {crumb && crumb !== title && <><span className="topbar-sep" aria-hidden="true">/</span><span className="topbar-crumb">{crumb}</span></>}
        </div>
      </div>
      <div className="topbar-right">
        {buildings && (
          <select className="topbar-bldg" aria-label="Building" value={buildingValue} onChange={(e) => onBuilding(e.target.value)}>
            <option value="">All buildings</option>
            {buildings.map((b) => <option key={b.building_id} value={b.name}>{b.name}</option>)}
          </select>
        )}
        {tools}
        {alerts && (
          <div className="notif-wrap" ref={wrap}>
            <Tooltip text="Notifications">
              <IconButton label={n ? `Notifications, ${n} active` : "Notifications"} icon="bell" onClick={() => setOpen((o) => !o)} aria-expanded={open} />
            </Tooltip>
            {n > 0 && <span className="notif-count" aria-hidden="true">{n > 99 ? "99+" : n}</span>}
            {open && (
              <div className="notif-panel" role="dialog" aria-label="Active alerts">
                <header><span>Active alerts</span><span>{n}</span></header>
                {n === 0 && <div className="notif-empty">No active alerts.</div>}
                {alerts.map((a) => (
                  <NotificationItem key={a.alert_id} severity="bad" title={describeAlert(a)}
                    when={parseUtc(a.alert_time).toLocaleTimeString()}
                    action={canResolve ? <Button size="sm" variant="secondary" onClick={() => onResolve(a.alert_id)}>Resolve</Button> : null} />
                ))}
              </div>
            )}
          </div>
        )}
        <Tooltip text={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}>
          <IconButton label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"} icon={theme === "dark" ? "sun" : "moon"} onClick={toggleTheme} />
        </Tooltip>
        {account}
        <Tooltip text="Sign out"><IconButton label="Sign out" icon="logout" onClick={onLogout} /></Tooltip>
      </div>
    </header>
  );
}
