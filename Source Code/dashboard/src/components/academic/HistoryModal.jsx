import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { LoadingSkeleton } from "../../ui";

// "Who changed this and when" for any record, from the audit log.
export default function HistoryModal({ type, id, title, onClose }) {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { api.recordHistory(type, id).then(setRows).catch((e) => setErr(e.message)); }, [type, id]);
  useEffect(() => { const k = (e) => { if (e.key === "Escape") onClose(); }; document.addEventListener("keydown", k); return () => document.removeEventListener("keydown", k); }, [onClose]);
  return (
    <div role="dialog" aria-modal="true" aria-label="History" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
      style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 85 }}>
      <div className="ph-card" style={{ maxWidth: 640, width: "95%", maxHeight: "86vh", overflow: "auto", background: "var(--bg-surface)" }}>
        <div className="ph-card-head"><h3>{title || "History"}</h3><button type="button" className="secondary" style={{ margin: 0 }} onClick={onClose}>Close ✕</button></div>
        {err && <div className="form-error">{err}</div>}
        {!rows && !err && <LoadingSkeleton rows={4} height={14} />}
        {rows && rows.length === 0 && <p className="muted">Nothing recorded yet.</p>}
        {rows && rows.length > 0 && (
          <ul className="ph-small" style={{ margin: 0, paddingInlineStart: 18 }}>
            {rows.map((r, i) => <li key={i}><span className="muted">{new Date(String(r.when).endsWith("Z") ? r.when : r.when + "Z").toLocaleString()}</span> — {r.who || "system"}: {r.action} {r.what || ""}{r.result === "failure" ? " (failed)" : ""}{r.note ? ` — ${r.note}` : ""}</li>)}
          </ul>
        )}
      </div>
    </div>
  );
}
