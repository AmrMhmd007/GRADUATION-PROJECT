import { useEffect, useState } from "react";
import { api } from "../../api/client";

// Course registrations students asked for; nothing counts (timetable, attendance) until an admin approves.
export default function EnrollmentRequests() {
  const [rows, setRows] = useState([]);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);

  async function load() {
    try { setRows(await api.listEnrollmentRequests("pending")); setErr(null); } catch (e) { setErr(e.message); }
  }
  useEffect(() => { load(); }, []);

  async function decide(r, decision) {
    setBusy(r.enrollment_id);
    try { await api.decideEnrollment(r.enrollment_id, decision); await load(); } catch (e) { setErr(e.message); } finally { setBusy(null); }
  }

  if (!rows.length && !err) return null;
  return (
    <section className="aa-inline-form aa-inline-form-wide" style={{ display: "block", marginBottom: 16 }}>
      <strong>Course registration requests ({rows.length})</strong>
      {err && <div className="form-error">{err}</div>}
      <table className="aa-data-table">
        <thead><tr><th>Student</th><th>ID</th><th>Year</th><th>Course</th><th></th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.enrollment_id}>
              <td>{r.student_name}<div className="muted">{r.department_name}</div></td>
              <td>{r.student_number}</td><td>{r.study_year ? `Year ${r.study_year}` : "—"}</td>
              <td><strong>{r.code}</strong> {r.name}</td>
              <td>
                <button type="button" className="link-button" disabled={busy === r.enrollment_id} onClick={() => decide(r, "approve")}>Approve</button>
                <button type="button" className="link-button aa-danger-text" disabled={busy === r.enrollment_id} onClick={() => decide(r, "reject")}>Reject</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
