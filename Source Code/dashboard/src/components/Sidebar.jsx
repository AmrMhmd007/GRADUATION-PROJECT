import { useEffect, useRef, useState } from "react";
import Icon from "../ui/Icon";

// Expanded, role-aware navigation shell. Owns no routing state: `domains` and
// `contextualItems` come from Dashboard.jsx (the only reader/writer of the URL
// hash) and every click calls back into its existing handlers. Only real,
// existing destinations are listed. Groups (WORKSPACE / MANAGEMENT) come from
// each domain's `group` field.
const GROUPS = [
  { key: "workspace", label: "Workspace" },
  { key: "management", label: "Management" },
];
const COLLAPSE_KEY = "aiu-sidebar-collapsed";

function readCollapsed() {
  try { return window.localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; }
}

export default function Sidebar({ domains, activeDomain, contextualItems, isHome, onHome, onSelectDomain, mobileOpen, onCloseMobile }) {
  const firstRef = useRef(null);
  const [collapsed, setCollapsed] = useState(readCollapsed);

  function toggleCollapsed() {
    setCollapsed((c) => {
      const next = !c;
      try { window.localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0"); } catch { /* storage unavailable */ }
      return next;
    });
  }

  // Mobile drawer: Escape closes it; opening moves focus into it.
  useEffect(() => {
    if (!mobileOpen) return undefined;
    firstRef.current?.focus();
    function onKeyDown(e) { if (e.key === "Escape") onCloseMobile(); }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mobileOpen]);

  const isCollapsed = collapsed && !mobileOpen;
  return (
    <>
      {mobileOpen && <button type="button" className="sidebar-backdrop" aria-label="Close navigation" onClick={onCloseMobile} />}
      <aside id="app-sidebar-nav" className={`app-sidebar${isCollapsed ? " collapsed" : ""}${mobileOpen ? " open" : ""}`} aria-label="Primary navigation">
        <div className="sb-brand">
          <img src="/aiu-logo.png" alt="" />
          <div className="sb-brand-text sb-label">
            <strong>AIU Smart Campus</strong>
            <span>Operations platform</span>
          </div>
        </div>

        <nav className="sb-nav">
          <button ref={firstRef} type="button" className={`sb-item${isHome ? " active" : ""}`} onClick={onHome}
            aria-current={isHome ? "page" : undefined} title={isCollapsed ? "Overview" : undefined}>
            <Icon name="home" size={16} /><span className="sb-label">Overview</span>
          </button>

          {GROUPS.map((g) => {
            const items = domains.filter((d) => d.group === g.key);
            if (!items.length) return null;
            return (
              <div key={g.key} role="group" aria-label={g.label}>
                <div className="sb-group">{g.label}</div>
                {items.map((d) => {
                  const isActive = activeDomain?.key === d.key;
                  return (
                    <div key={d.key}>
                      <button type="button" className={`sb-item${isActive ? " active" : ""}`}
                        onClick={() => { if (!isActive) onSelectDomain(d); }}
                        aria-current={isActive ? "page" : undefined} title={isCollapsed ? d.label : undefined}>
                        <Icon name={d.icon} size={16} /><span className="sb-label">{d.label}</span>{d.badge ? <span className="sb-badge" aria-label={`${d.badge} waiting`}>{d.badge}</span> : null}
                      </button>
                      {isActive && contextualItems.length > 1 && (
                        <div className="sb-sub">
                          {contextualItems.map((item, i) => (
                            <div key={item.key}>
                              {item.group && item.group !== contextualItems[i - 1]?.group && (
                                <div className="sb-sub-group">{item.group}</div>
                              )}
                              <button type="button" className={`sb-item${item.active ? " active" : ""}`}
                                onClick={item.onClick} aria-current={item.active ? "page" : undefined}>
                                <span className="sb-label">{item.label}</span>
                              </button>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            );
          })}
        </nav>

        <div className="sb-foot">
          <button type="button" className="sb-item" onClick={toggleCollapsed} aria-pressed={collapsed}
            title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}>
            <Icon name="panelLeft" size={16} /><span className="sb-label">{collapsed ? "Expand" : "Collapse"}</span>
          </button>
        </div>
      </aside>
    </>
  );
}
