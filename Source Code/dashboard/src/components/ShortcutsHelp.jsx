import { useEffect, useRef, useState } from "react";

// Keyboard shortcuts + a short in-app guide. "?" opens it, "g" then a letter jumps to a section (the dashboard
// already reacts to the URL hash, so this just changes the hash). Ignored while typing in a field.
const GO = { i: ["inbox", "Inbox"], c: ["command", "Command Center"], d: ["critical", "Main Doors"], s: ["smart", "Building & Automation"],
  a: ["academic", "Academic Administration"], p: ["physical", "Campus Insights"], m: ["admins", "Administrators"], e: ["people", "People"] };
const typing = (e) => { const t = e.target; return t && (/^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName) || t.isContentEditable); };

export default function ShortcutsHelp() {
  const [open, setOpen] = useState(false);
  const gPressed = useRef(0);
  useEffect(() => {
    const onKey = (e) => {
      if (e.key === "Escape") { setOpen(false); return; }
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "?") { setOpen((o) => !o); return; }
      if (e.key === "g") { gPressed.current = Date.now(); return; }
      if (gPressed.current && Date.now() - gPressed.current < 1500 && GO[e.key]) {
        gPressed.current = 0;
        window.location.hash = `#tab=${GO[e.key][0]}`;
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  return (
    <>
      <button type="button" className="help-fab" onClick={() => setOpen(true)} aria-label="Help and keyboard shortcuts" title="Help (?)">?</button>
      {open && (
        <div role="dialog" aria-modal="true" aria-label="Help" onClick={(e) => { if (e.target === e.currentTarget) setOpen(false); }}
          style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 96 }}>
          <div className="ph-card" style={{ maxWidth: 560, width: "94%", maxHeight: "86vh", overflow: "auto", background: "var(--bg-surface)" }}>
            <div className="ph-card-head"><h3>Help</h3><button type="button" className="secondary" style={{ margin: 0 }} onClick={() => setOpen(false)}>Close ✕</button></div>
            <h4>First steps for a new semester</h4>
            <ol className="ph-small">
              <li>Academic Administration → import the timetable PDF, skim the names, apply.</li>
              <li>Inbox → Accounts not activated → generate codes → copy the invitations (or print cards).</li>
              <li>Students: Face ID, then request courses. You approve them in the Inbox.</li>
              <li>Administrators → System health shows if anything needs attention; download a backup before big changes.</li>
            </ol>
            <h4>Keyboard</h4>
            <table className="aa-data-table"><tbody>
              <tr><td><kbd>Ctrl/⌘</kbd> + <kbd>K</kbd></td><td>Search everything / jump anywhere</td></tr>
              <tr><td><kbd>?</kbd></td><td>This help</td></tr>
              <tr><td><kbd>Esc</kbd></td><td>Close menus and dialogs</td></tr>
              {Object.entries(GO).map(([k, [, label]]) => <tr key={k}><td><kbd>g</kbd> then <kbd>{k}</kbd></td><td>{label}</td></tr>)}
            </tbody></table>
            <p className="ph-small muted">The browser Back button also goes back one screen.</p>
          </div>
        </div>
      )}
    </>
  );
}
