import { Fragment, useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../AuthContext";
import FaceIdCard from "../components/physical/FaceIdCard";

// The only screen a student sees: set up Face ID, register for courses (an admin approves), see the weekly
// timetable that comes from the approved courses, and their own attendance. Students never open doors.
export default function StudentPortal() {
  const { user, logout } = useAuth();
  const [courses, setCourses] = useState([]);
  const [tt, setTt] = useState({ lectures: [], enrollments: [] });
  const [att, setAtt] = useState({ summary: [], records: [] });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = useCallback(async () => {
    try {
      const [c, t, a] = await Promise.all([api.studentCourses(), api.studentTimetable(), api.studentAttendance()]);
      setCourses(c); setTt(t); setAtt(a); setErr(null);
    } catch (e) {
      setErr(e.message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function act(key, fn) {
    setBusy(key);
    try { await fn(); await load(); } catch (e) { setErr(e.message); } finally { setBusy(null); }
  }

  const label = { pending: "Waiting for approval", approved: "Registered", rejected: "Rejected" };

  return (
    <div className="ph-staff" style={{ maxWidth: 980, margin: "0 auto", padding: 24 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">Student portal</h2>
          <p className="aa-subtitle">{user?.name}{user?.student_number ? ` · ${user.student_number}` : ""}</p>
        </div>
        <button className="secondary" type="button" onClick={logout}>Sign out</button>
      </div>
      {err && <div className="form-error">{err}</div>}

      <FaceIdCard />

      <section className="ph-card">
        <div className="ph-card-head"><h3>My timetable{tt.group ? ` (${tt.group})` : ""}</h3></div>
        {tt.lectures.length === 0 ? (
          <p className="ph-small">No lectures yet. Register for your courses below; once an admin approves them, the weekly schedule appears here.</p>
        ) : (
          <table className="aa-data-table">
            <thead><tr><th>Day</th><th>Time</th><th>Course</th><th>Type</th><th>Room</th><th>Lecturer</th></tr></thead>
            <tbody>
              {tt.lectures.map((l, i) => (
                <tr key={i}><td>{l.day}</td><td>{l.start_time}–{l.end_time}</td><td>{l.course_code}</td><td>{l.kind}</td><td>{l.room || "—"}</td><td>{l.instructor || "—"}</td></tr>
              ))}
            </tbody>
          </table>
        )}
      </section>

      <section className="ph-card">
        <div className="ph-card-head"><h3>Course registration</h3></div>
        <p className="ph-small">Courses of your study year{user?.study_year ? ` (Year ${user.study_year})` : ""}. Request the ones you take; an admin approves them. Attendance is only recorded for approved courses.</p>
        <table className="aa-data-table">
          <thead><tr><th>Course</th><th>Classes</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {courses.map((c, i) => (
              <Fragment key={c.course_id}>
                {(i === 0 || courses[i - 1].semester !== c.semester) && (
                  <tr><td colSpan={4} style={{ background: "var(--surface-2, #f3f4f6)", fontWeight: 600 }}>
                    Year {user?.study_year || c.year || "?"} · {typeof c.semester === "number" || /^\d+$/.test(String(c.semester)) ? `Semester ${c.semester}` : (c.semester || "No semester")}
                  </td></tr>
                )}
                <tr>
                  <td><strong>{c.code}</strong><div className="muted">{c.name}</div><div className="muted">{c.department_name}</div></td>
                  <td>
                    {(c.classes || []).length === 0 ? <span className="muted">—</span> : c.classes.map((k, j) => (
                      <div key={j} className="ph-small">{k.day} {k.start_time}–{k.end_time} · {k.kind}{k.room ? ` · ${k.room}` : ""}{k.group ? ` · ${k.group}` : ""}</div>
                    ))}
                  </td>
                  <td>{c.status ? label[c.status] : "—"}</td>
                  <td>
                    {(!c.status || c.status === "rejected") && (
                      <button type="button" className="link-button" disabled={busy === c.course_id}
                              onClick={() => act(c.course_id, () => api.studentRequestCourse(c.course_id))}>Request</button>
                    )}
                    {c.status === "pending" && (
                      <button type="button" className="link-button" disabled={busy === c.course_id}
                              onClick={() => act(c.course_id, () => api.studentCancelEnrollment(c.enrollment_id))}>Cancel request</button>
                    )}
                  </td>
                </tr>
              </Fragment>
            ))}
            {courses.length === 0 && <tr><td colSpan={4} className="muted">No courses are listed for your study year yet. Ask the administration to add them.</td></tr>}
          </tbody>
        </table>
      </section>

      <section className="ph-card">
        <div className="ph-card-head"><h3>My attendance</h3></div>
        {att.summary.length === 0 ? <p className="ph-small">No finished lectures yet.</p> : (
          <>
            <table className="aa-data-table">
              <thead><tr><th>Course</th><th>Present</th><th>Late</th><th>Absent</th><th>Attended</th></tr></thead>
              <tbody>
                {att.summary.map((s) => (
                  <tr key={s.course}><td><strong>{s.course}</strong></td><td>{s.present}</td><td>{s.late}</td><td>{s.absent}</td>
                    <td>{s.attended_percent == null ? "—" : `${s.attended_percent}%`}</td></tr>
                ))}
              </tbody>
            </table>
            <table className="aa-data-table" style={{ marginTop: 12 }}>
              <thead><tr><th>Date</th><th>Course</th><th>Status</th><th>Time</th></tr></thead>
              <tbody>
                {att.records.map((r, i) => (
                  <tr key={i}><td>{r.date}</td><td>{r.course}</td><td>{r.status}</td><td>{r.time || "—"}</td></tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </section>
    </div>
  );
}
