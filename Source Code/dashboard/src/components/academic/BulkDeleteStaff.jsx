import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { useToast } from "../../ui";
import { useAuth } from "../../AuthContext";
import ReauthFields from "./ReauthFields";

// "Delete all" for Doctors or TAs (optionally only the college / department currently filtered). Shows how many
// people will go, keeps anyone who must stay attributable (e.g. authorized an emergency override), and needs the
// word DELETE typed to confirm.
export default function BulkDeleteStaff({ role, label, facultyId, departmentId, scopeText, onClose, onDone }) {
  const [preview, setPreview] = useState(null);
  const { user } = useAuth();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [done, setDone] = useState(null);
  const body = (dry) => ({ role, faculty_id: facultyId ? Number(facultyId) : null, department_id: departmentId ? Number(departmentId) : null, email: user?.email || "", password: dry ? "" : password, dry_run: dry });

  useEffect(() => {
    api.bulkDeleteStaff(body(true)).then(setPreview).catch((e) => setErr(e.message));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function run() {
    setBusy(true); setErr(null);
    try { const r = await api.bulkDeleteStaff(body(false)); setDone(r); onDone?.(); toast.push(`${r.deleted} ${label.toLowerCase()} deleted`, "ok"); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label={`Delete all ${label}`} className="aa-modal" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>Delete all {label}</h3>
        {err && <div className="form-error">{err}</div>}
        {done ? (
          <>
            <p><strong>{done.deleted}</strong> deleted{done.skipped.length ? `, ${done.skipped.length} kept` : ""}.</p>
            {done.skipped.length > 0 && <ul>{done.skipped.map((s, i) => <li key={i}>{s.name}: {s.reason}</li>)}</ul>}
            <button type="button" onClick={onClose}>Close</button>
          </>
        ) : !preview ? <p className="muted">Counting…</p> : (
          <>
            <p>This will permanently delete <strong>{preview.would_delete}</strong> {label.toLowerCase()} {scopeText}, with their
              class assignments and door access. Students, courses, rooms and past access history stay.</p>
            {preview.skipped.length > 0 && <p className="muted">{preview.skipped.length} outside your scope will be kept.</p>}
            <ReauthFields password={password} onPassword={setPassword} onEnter={() => password && run()} />
            <button type="button" disabled={busy || !password || preview.would_delete === 0} onClick={run}>
              {busy ? "Deleting…" : `Delete ${preview.would_delete}`}
            </button>
          </>
        )}
      </div>
    </div>
  );
}
