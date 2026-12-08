import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useAuth } from "../../AuthContext";
import { useToast, LoadingSkeleton } from "../../ui";
import ReauthFields from "./ReauthFields";

// One screen that answers "is everything OK?" plus a database backup (needs the admin's password).
const DOT = { ok: "var(--ok)", warn: "var(--warn, #d69e2e)", bad: "var(--bad)" };

export default function SystemHealth() {
  const { user } = useAuth();
  const toast = useToast();
  const [h, setH] = useState(null);
  const [err, setErr] = useState(null);
  const [asking, setAsking] = useState(false);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(async () => { try { setH(await api.adminHealth()); setErr(null); } catch (e) { setErr(e.message); } }, []);
  useEffect(() => { load(); }, [load]);

  async function backup() {
    setBusy(true); setErr(null);
    try { await api.downloadBackup(user.email, pw); toast.push("Backup downloaded", "ok"); setAsking(false); setPw(""); await load(); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  return (
    <section className="ph-card" style={{ marginTop: 18 }}>
      <div className="ph-card-head">
        <h3>System health</h3>
        <button type="button" className="secondary" onClick={load} style={{ margin: 0 }}>Refresh</button>
      </div>
      {err && <div className="form-error">{err}</div>}
      {!h ? <LoadingSkeleton rows={4} height={14} /> : (
        <ul style={{ listStyle: "none", padding: 0, margin: "8px 0" }}>
          {h.checks.map((c) => (
            <li key={c.key} style={{ display: "flex", gap: 10, alignItems: "baseline", padding: "4px 0" }}>
              <span aria-hidden style={{ width: 10, height: 10, borderRadius: 5, background: DOT[c.status], display: "inline-block", flex: "none" }} />
              <strong style={{ minWidth: 190 }}>{c.label}</strong>
              <span className="muted">{c.detail}</span>
            </li>
          ))}
        </ul>
      )}
      {!asking ? (
        <button type="button" onClick={() => { setAsking(true); setErr(null); }}>Download database backup</button>
      ) : (
        <div style={{ maxWidth: 380 }}>
          <p className="ph-small muted">The backup contains every account (passwords are hashed). Keep it somewhere private.</p>
          <ReauthFields password={pw} onPassword={setPw} onEnter={backup} />
          <div style={{ display: "flex", gap: 8 }}>
            <button type="button" disabled={busy || !pw} onClick={backup}>{busy ? "Preparing…" : "Download backup"}</button>
            <button type="button" className="secondary" onClick={() => { setAsking(false); setPw(""); }}>Cancel</button>
          </div>
        </div>
      )}
    </section>
  );
}
