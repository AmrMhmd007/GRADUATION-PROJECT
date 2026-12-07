import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useToast, LoadingSkeleton, EmptyState } from "../../ui";

// Everything that is waiting for an administrator, in one place: course-registration requests (approve / reject in
// one click), students waiting at a door for a lecturer, password-reset requests, and accounts that were created or
// imported but not activated yet.
function Section({ title, count, hint, children }) {
  return (
    <section className="ph-card" style={{ marginBottom: 14 }}>
      <div className="ph-card-head">
        <h3>{title}</h3>
        <span className="ph-pill" data-state={count ? "WARNING" : "HEALTHY"}>{count ? `${count} waiting` : "All clear"}</span>
      </div>
      {hint && <p className="ph-small muted" style={{ margin: "4px 0 8px" }}>{hint}</p>}
      {count ? children : null}
    </section>
  );
}

const ago = (iso) => {
  if (!iso) return "";
  const m = Math.max(0, Math.round((Date.now() - new Date(String(iso).endsWith("Z") ? iso : iso + "Z").getTime()) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

export default function AdminInbox({ onOpenStudents, onOpenStaff, onChanged }) {
  const toast = useToast();
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = useCallback(async () => {
    try { const d = await api.adminInbox(); setData(d); setErr(null); onChanged?.(d.total); } catch (e) { setErr(e.message); }
  }, [onChanged]);
  useEffect(() => { load(); const id = setInterval(load, 20000); return () => clearInterval(id); }, [load]);

  async function run(key, fn, okMsg) {
    setBusy(key);
    try { await fn(); await load(); if (okMsg) toast.push(okMsg, "ok"); } catch (e) { setErr(e.message); } finally { setBusy(null); }
  }

  if (!data) return <div className="aa-section"><h2 className="aa-title">Inbox</h2>{err ? <div className="form-error">{err}</div> : <LoadingSkeleton rows={5} height={16} />}</div>;
  const c = data.counts;
  return (
    <div className="aa-section" style={{ maxWidth: 980 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">Inbox</h2>
          <p className="aa-subtitle">{data.total ? `${data.total} item(s) need your attention.` : "Nothing is waiting for you."}</p>
        </div>
      </div>
      {err && <div className="form-error">{err}</div>}

      <Section title="Course registration requests" count={c.enrollments} hint="Students asking to register. Approving puts the course in their timetable and starts recording attendance.">
        <table className="aa-data-table">
          <thead><tr><th>Student</th><th>Year</th><th>Courses</th><th>Asked</th><th></th></tr></thead>
          <tbody>
            {data.enrollments.map((s) => (
              <tr key={s.student_id}>
                <td><strong>{s.name}</strong><div className="muted">{s.student_number || "no ID"}</div></td>
                <td>{s.study_year ?? "—"}</td>
                <td>{s.courses.join(", ")}</td>
                <td>{ago(s.requested_at)}</td>
                <td style={{ whiteSpace: "nowrap" }}>
                  <button type="button" disabled={busy === s.student_id} onClick={() => run(s.student_id, () => api.bulkDecideEnrollments(s.enrollment_ids, "approved"), `Approved ${s.courses.length} course(s) for ${s.name}`)}>Approve all</button>{" "}
                  <button type="button" className="secondary" disabled={busy === s.student_id} onClick={() => run(s.student_id, () => api.bulkDecideEnrollments(s.enrollment_ids, "rejected"), `Rejected the requests of ${s.name}`)}>Reject all</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title="Students waiting at a door" count={c.waiting} hint="A student showed their face but the lecturer has not opened the room yet.">
        <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {data.waiting_students.map((w) => (
            <li key={w.alert_id} style={{ display: "flex", gap: 8, alignItems: "center", padding: "4px 0" }}>
              <span style={{ flex: 1 }}><strong>{w.student}</strong> at {w.door} <span className="muted">· {ago(w.alert_time)}</span></span>
              <button type="button" className="secondary" disabled={busy === `w${w.alert_id}`} onClick={() => run(`w${w.alert_id}`, () => api.resolveAlert(w.alert_id), "Dismissed")}>Dismiss</button>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Password reset requests" count={c.password_resets} hint="Review them from the account menu (top right) → Password requests.">
        <ul style={{ margin: 0 }}>{data.password_resets.map((r) => <li key={r.request_id}>{r.name} <span className="muted">{r.email} · {ago(r.requested_at)}</span></li>)}</ul>
      </Section>

      <Section title="Accounts not activated yet" count={c.not_activated} hint="Created or imported, but the person has not used “Activate your account” yet. Send them their e-mail and activation code.">
        <table className="aa-data-table">
          <thead><tr><th>Name</th><th>E-mail</th><th>Role</th><th>Created</th></tr></thead>
          <tbody>
            {data.not_activated.map((u) => (
              <tr key={u.user_id}><td>{u.name}</td><td>{u.email}</td><td>{u.role === "student" ? "Student" : u.role === "doctor" ? "Doctor" : "TA"}</td><td>{ago(u.created_at)}</td></tr>
            ))}
          </tbody>
        </table>
        {c.not_activated > data.not_activated.length && <p className="ph-small muted">Showing the newest {data.not_activated.length} of {c.not_activated}.</p>}
      </Section>
    </div>
  );
}
