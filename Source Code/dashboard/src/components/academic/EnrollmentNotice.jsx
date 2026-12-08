import { useEffect, useState } from "react";
import { api } from "../../api/client";

// Admin notification: a student asked to register for courses. One click approves/rejects all of that
// student's pending requests; no need to open the Courses page.
export default function EnrollmentNotice({ onNavigate }) {
  const [rows, setRows] = useState([]);
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState(null);

  async function load() {
    try { setRows(await api.listEnrollmentRequests("pending")); setErr(null); } catch { /* keep the last list */ }
  }
  useEffect(() => {
    load();
    const id = setInterval(load, 20000);
    return () => clearInterval(id);
  }, []);

  if (!rows.length) return null;
  const byStudent = new Map();
  for (const r of rows) {
    if (!byStudent.has(r.student_id)) byStudent.set(r.student_id, { name: r.student_name, number: r.student_number, items: [] });
    byStudent.get(r.student_id).items.push(r);
  }

  async function decide(sid, group, decision) {
    let note = null;
    if (decision === "reject") { note = window.prompt("Why are you rejecting this request? (the student will see this)", ""); if (note === null) return; }
    setBusy(sid);
    try { await api.bulkDecideEnrollments(group.items.map((i) => i.enrollment_id), decision, note); await load(); }
    catch (e) { setErr(e.message); } finally { setBusy(null); }
  }

  return (
    <div className="alert-banner" role="status">
      <strong>{byStudent.size} student{byStudent.size > 1 ? "s" : ""} waiting for course registration approval</strong>
      {err && <div className="form-error">{err}</div>}
      <ul>
        {[...byStudent.entries()].map(([sid, g]) => (
          <li key={sid}>
            {g.name} ({g.number || "no ID"}) asked for {g.items.map((i) => i.code).join(", ")}
            <button className="link-button" disabled={busy === sid} onClick={() => decide(sid, g, "approve")}>Approve all</button>
            <button className="link-button" disabled={busy === sid} onClick={() => decide(sid, g, "reject")}>Reject all</button>
            {onNavigate && <button className="link-button" onClick={onNavigate}>Review</button>}
          </li>
        ))}
      </ul>
    </div>
  );
}
