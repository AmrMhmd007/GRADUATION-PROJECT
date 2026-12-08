import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { DataTable, useToast, LoadingSkeleton } from "../../ui";
import ReauthFields from "./ReauthFields";
import { useAuth } from "../../AuthContext";
import SystemHealth from "./SystemHealth";
import HistoryModal from "./HistoryModal";

// Administrator accounts. Every admin needs a different e-mail. Accounts are created here by hand (never imported
// from a file); the list can be downloaded as Excel (names + e-mails, never passwords — those are stored hashed).
export default function AdminsManagement() {
  const { user } = useAuth();
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [adding, setAdding] = useState(false);
  const [saving, setSaving] = useState(false);
  const [del, setDel] = useState(null);
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [hist, setHist] = useState(null);

  const load = useCallback(async () => {
    try { setRows(await api.listAdmins()); setErr(null); } catch (e) { setErr(e.message); }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function create(e) {
    e.preventDefault();
    setSaving(true); setErr(null);
    try {
      await api.createAdmin(form);
      toast.push(`Admin ${form.email.trim().toLowerCase()} created`, "ok");
      setForm({ name: "", email: "", password: "" }); setAdding(false); await load();
    } catch (e2) { setErr(e2.message); } finally { setSaving(false); }
  }
  async function remove() {
    setBusy(true); setErr(null);
    try {
      await api.removeAdmin(del.user_id, user.email, pw);
      toast.push(`Deleted ${del.name}`, "ok"); setDel(null); setPw(""); await load();
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  return (
    <div className="aa-section" style={{ maxWidth: 980 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">Administrators</h2>
          <p className="aa-subtitle">Every admin has their own e-mail and password. Create accounts here by hand; download the list as Excel (passwords are never exported).</p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="secondary" onClick={() => api.downloadTemplate("/api/admins/export", "admins.xlsx").catch((e) => setErr(e.message))}>Download list (Excel)</button>
          <button type="button" onClick={() => setAdding(!adding)}>{adding ? "Cancel" : "+ Add admin"}</button>
        </div>
      </div>
      {err && <div className="form-error">{err}</div>}

      {adding && (
        <form onSubmit={create} className="ph-card" style={{ margin: "10px 0", display: "grid", gap: 8, maxWidth: 460 }}>
          <label>Full name<input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label>E-mail (must be different from every other admin)<input required type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
          <label>Password (at least 8 characters)<input required type="password" autoComplete="new-password" minLength={8} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
          <button type="submit" disabled={saving}>{saving ? "Creating…" : "Create admin"}</button>
        </form>
      )}

      {!rows ? <LoadingSkeleton rows={4} height={16} /> : (
        <DataTable searchable exportName="admins" rowKey={(r) => r.user_id}
          columns={[
            { key: "name", header: "Name", sortValue: (r) => r.name, render: (r) => <strong>{r.name}{r.is_you ? " (you)" : ""}</strong> },
            { key: "email", header: "E-mail" },
            { key: "restricted", header: "Access", sortValue: (r) => (r.restricted ? 1 : 0), render: (r) => (r.restricted ? `Limited to ${r.scope_count} college/department scope(s)` : "Full access") },
            { key: "created_at", header: "Created", sortValue: (r) => r.created_at || "", render: (r) => (r.created_at ? r.created_at.slice(0, 10) : "—") },
            { key: "act", header: "", sortable: false, render: (r) => (<span><button type="button" className="link-button" onClick={() => setHist(r)}>History</button>{!r.is_you && <> <button type="button" className="link-button aa-danger-text" onClick={() => { setDel(r); setPw(""); setErr(null); }}>Delete</button></>}</span>) },
          ]}
          rows={rows} />
      )}

      {del && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Delete admin" style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 80 }}>
          <div className="ph-card" style={{ maxWidth: 420, width: "92%", background: "var(--bg-surface)" }}>
            <h3>Delete admin {del.name}?</h3>
            <p className="muted">{del.email} will no longer be able to sign in. This cannot be undone.</p>
            <ReauthFields password={pw} onPassword={setPw} onEnter={remove} />
            {err && <div className="form-error">{err}</div>}
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" className="aa-danger" disabled={busy || !pw} onClick={remove}>{busy ? "Deleting…" : "Delete admin"}</button>
              <button type="button" className="secondary" onClick={() => { setDel(null); setErr(null); }}>Cancel</button>
            </div>
          </div>
        </div>
      )}
      {hist && <HistoryModal type="user" id={hist.user_id} title={`History: ${hist.name}`} onClose={() => setHist(null)} />}
      <SystemHealth />
    </div>
  );
}
