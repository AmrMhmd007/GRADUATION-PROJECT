import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAuth } from "../../AuthContext";
import ReauthFields from "./ReauthFields";

// Uploaded timetables: remove one (optionally with the courses/rooms/departments it created, if unused)
// or replace it with a corrected file.
export default function ImportedTimetables({ refreshKey, onChanged, onReplace }) {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [removeCreated, setRemoveCreated] = useState(true);
  const { user } = useAuth();
  const [target, setTarget] = useState(null);
  const [password, setPassword] = useState("");

  async function load() {
    try { setRows(await api.listScheduleImports()); setErr(null); } catch (e) { setErr(e.message); }
  }
  useEffect(() => { load(); }, [refreshKey]);

  async function del() {
    setBusy(true);
    try {
      await api.deleteScheduleImport(target.import_id, removeCreated, user?.email, password);
      setTarget(null); setPassword("");
      await load(); onChanged?.();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  if (!rows.length && !err) return null;
  return (
    <div className="aa-card" style={{ margin: "10px 0" }}>
      <strong>Imported timetables</strong>
      {err && <div className="form-error">{err}</div>}
      <label style={{ display: "block", margin: "6px 0" }}>
        <input type="checkbox" checked={removeCreated} onChange={(e) => setRemoveCreated(e.target.checked)} />{" "}
        When deleting, also remove courses, rooms and departments this upload created (if nothing else uses them)
      </label>
      <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
        {rows.map((r) => (
          <li key={r.import_id} style={{ display: "flex", gap: 8, alignItems: "center", padding: "4px 0" }}>
            <span style={{ flex: 1 }}>{r.filename} <span className="muted">· {r.classes ?? 0} classes · {String(r.created_at || "").slice(0, 10)}</span></span>
            <button type="button" className="secondary" disabled={busy} onClick={() => onReplace(r)}>Replace</button>
            <button type="button" className="secondary" disabled={busy} onClick={() => { setTarget(r); setPassword(""); setErr(null); }}>Delete</button>
          </li>
        ))}
      </ul>
      {target && (
        <div style={{ borderTop: "1px solid var(--border, #ddd)", marginTop: 8, paddingTop: 8 }}>
          <strong>Delete “{target.filename}” ({target.classes} classes)?</strong>
          <ReauthFields password={password} onPassword={setPassword} onEnter={() => password && del()} />
          <button type="button" disabled={busy || !password} onClick={del}>{busy ? "Deleting…" : "Delete now"}</button>{" "}
          <button type="button" className="secondary" onClick={() => setTarget(null)}>Cancel</button>
        </div>
      )}
    </div>
  );
}
