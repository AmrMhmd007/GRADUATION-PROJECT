import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useToast } from "../../ui";

// Who is in the room right now, and a one-click correction (with a short reason, recorded in the audit log).
// Also one Excel file for a whole course.
const TONE = { present: "var(--ok)", late: "var(--warn, #d69e2e)", absent: "var(--bad)", pending: "var(--muted)" };

function Session({ s, onChanged }) {
  const toast = useToast();
  const [edit, setEdit] = useState(null); // { student_id, status, reason }
  const [busy, setBusy] = useState(false);
  async function save() {
    if (!edit.reason.trim() || edit.reason.trim().length < 3) { toast.push("Write a short reason (3+ letters)", "warn"); return; }
    setBusy(true);
    try { await api.correctAttendance(s.session_id, edit.student_id, edit.status, edit.reason.trim()); toast.push("Attendance updated", "ok"); setEdit(null); onChanged(); }
    catch (e) { toast.push(e.message, "bad"); } finally { setBusy(false); }
  }
  return (
    <section className="ph-card" style={{ marginBottom: 10 }}>
      <div className="ph-card-head"><h3>{s.course}{s.course_name ? ` — ${s.course_name}` : ""}</h3><span className="ph-pill" data-state="HEALTHY">{s.present + s.late} / {s.total} in the room</span></div>
      <p className="ph-small muted">{s.room || "Room"} · {s.time}</p>
      <table className="aa-data-table">
        <thead><tr><th>Student</th><th>Status</th><th>Time</th><th></th></tr></thead>
        <tbody>
          {s.students.map((x) => (
            <tr key={x.student_id}>
              <td data-label="Student"><strong>{x.name}</strong><div className="muted">{x.student_number || ""}</div></td>
              <td data-label="Status"><span style={{ color: TONE[x.status], fontWeight: 600 }}>{x.status}</span></td>
              <td data-label="Time">{x.time || "—"}</td>
              <td>
                {edit?.student_id === x.student_id ? (
                  <span style={{ display: "inline-flex", gap: 6, flexWrap: "wrap" }}>
                    <select value={edit.status} onChange={(e) => setEdit({ ...edit, status: e.target.value })}><option value="present">present</option><option value="late">late</option><option value="absent">absent</option></select>
                    <input placeholder="Reason (e.g. camera missed him)" value={edit.reason} onChange={(e) => setEdit({ ...edit, reason: e.target.value })} />
                    <button type="button" disabled={busy} onClick={save}>Save</button>
                    <button type="button" className="secondary" onClick={() => setEdit(null)}>Cancel</button>
                  </span>
                ) : (
                  <button type="button" className="link-button" onClick={() => setEdit({ student_id: x.student_id, status: x.status === "present" ? "absent" : "present", reason: "" })}>Correct</button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

export default function LiveAttendance() {
  const toast = useToast();
  const [live, setLive] = useState(null);
  const [courses, setCourses] = useState([]);
  const [courseId, setCourseId] = useState("");
  const load = useCallback(() => api.liveAttendance().then(setLive).catch(() => setLive([])), []);
  useEffect(() => { load(); const id = setInterval(load, 15000); return () => clearInterval(id); }, [load]);
  useEffect(() => { api.attendanceCourses().then(setCourses).catch(() => {}); }, []);
  if (live === null) return null;
  if (!live.length && !courses.length) return null;
  return (
    <div style={{ marginTop: 14 }}>
      {live.length > 0 && <><h3 className="ph-section-title">In the room now</h3>{live.map((s) => <Session key={s.session_id} s={s} onChanged={load} />)}</>}
      {courses.length > 0 && (
        <section className="ph-card">
          <div className="ph-card-head"><h3>Whole-course attendance</h3></div>
          <p className="ph-small muted">One Excel file: a row per student, a column per finished lecture, with totals and attended %.</p>
          <select value={courseId} onChange={(e) => setCourseId(e.target.value)}>
            <option value="">Choose a course…</option>
            {courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.code} — {c.name}</option>)}
          </select>{" "}
          <button type="button" disabled={!courseId} onClick={() => api.downloadTemplate(`/api/attendance/course/${courseId}/export`, `attendance-${courses.find((c) => String(c.course_id) === courseId)?.code || "course"}-all.xlsx`).catch((e) => toast.push(e.message, "bad"))}>Download</button>
        </section>
      )}
    </div>
  );
}
