import { Fragment, useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../AuthContext";
import Icon from "../ui/Icon";
import FaceIdCard from "../components/physical/FaceIdCard";
import { useToast, LoadingSkeleton } from "../ui";
import WeeklyGrid from "../components/WeeklyGrid";

// The only screen a student sees, as four ordered steps: 1 Face ID, 2 register for courses (an admin approves),
// 3 the weekly timetable that comes from the approved courses, 4 their own attendance. Students never open doors.
// The first unfinished step is open and highlighted; finished steps collapse to a one-line summary.
function Step({ id, n, title, state, summary, open, onToggle, children }) {
  return (
    <section id={id} className="ph-card" style={{ borderLeft: `4px solid ${state === "done" ? "var(--ok)" : open ? "var(--accent)" : "var(--border)"}` }}>
      <button type="button" onClick={onToggle} aria-expanded={open}
              style={{ all: "unset", cursor: "pointer", display: "flex", alignItems: "center", gap: 12, width: "100%" }}>
        <span aria-hidden style={{ width: 28, height: 28, borderRadius: 14, display: "grid", placeItems: "center", fontWeight: 700,
          background: state === "done" ? "var(--ok)" : "var(--accent)", color: "#fff", opacity: state === "todo" && !open ? 0.45 : 1 }}>
          {state === "done" ? "✓" : n}
        </span>
        <span style={{ flex: 1 }}>
          <strong style={{ fontSize: 16 }}>{title}</strong>
          {summary && <div className="ph-small muted">{summary}</div>}
        </span>
        <span className="ph-small muted">{open ? "Hide" : state === "done" ? "View" : "Open"}</span>
      </button>
      {open && <div style={{ marginTop: 12 }}>{children}</div>}
    </section>
  );
}

export default function StudentPortal() {
  const { user, logout } = useAuth();
  const [courses, setCourses] = useState([]);
  const [tt, setTt] = useState({ lectures: [], enrollments: [] });
  const [att, setAtt] = useState({ summary: [], records: [] });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);
  const toast = useToast();
  const [loaded, setLoaded] = useState(false);
  const [face, setFace] = useState(null);
  const [openStep, setOpenStep] = useState(null);

  const load = useCallback(async () => {
    try {
      const [c, t, a, f] = await Promise.all([api.studentCourses(), api.studentTimetable(), api.studentAttendance(),
        api.faceMe().catch(() => null)]);
      setCourses(c); setTt(t); setAtt(a); setFace(f); setErr(null); setLoaded(true);
    } catch (e) {
      setErr(e.message);
    }
  }, []);
  useEffect(() => { load(); }, [load]);

  async function act(key, fn) {
    setBusy(key);
    try { await fn(); await load(); toast.push("Done", "ok", 2500); } catch (e) { setErr(e.message); toast.push(e.message, "bad"); } finally { setBusy(null); }
  }

  const label = { pending: "Waiting for approval", approved: "Registered", rejected: "Rejected" };

  const faceDone = face?.status === "ENROLLED";
  const requested = courses.filter((c) => c.status === "pending" || c.status === "approved");
  const approved = courses.filter((c) => c.status === "approved");
  const coursesDone = approved.length > 0;
  const ttDone = tt.lectures.length > 0;
  const steps = [
    { key: "face", done: faceDone },
    { key: "courses", done: coursesDone },
    { key: "timetable", done: ttDone },
    { key: "attendance", done: att.summary.length > 0 },
  ];
  const current = (steps.find((x) => !x.done) || steps[3]).key;
  const doneCount = steps.filter((x) => x.done).length;
  const isOpen = (k) => (openStep ? openStep === k : current === k);
  const toggle = (k) => setOpenStep(isOpen(k) ? "__none" : k);
  const nextHint = !faceDone
    ? "Next: set up your Face ID with the camera — it is how the door recognises you for attendance."
    : !coursesDone
      ? (requested.length ? "Your course requests are waiting for an administrator to approve them." : "Next: choose the courses you take this semester and press Request.")
      : "You are all set. Show your face at the lecture-room door and your attendance is recorded.";

  return (
    <div className="ph-staff student-portal" style={{ maxWidth: 980, margin: "0 auto", padding: 24 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">Student portal</h2>
          <p className="aa-subtitle">{user?.name}{user?.student_number ? ` · ${user.student_number}` : ""}{user?.study_year ? ` · Year ${user.study_year}` : ""}</p>
        </div>
        <button className="secondary" type="button" onClick={logout}>Sign out</button>
      </div>
      {err && <div className="form-error">{err}</div>}

      {!loaded && !err && <section className="ph-card"><LoadingSkeleton rows={4} height={16} /></section>}
      <section className="ph-card" style={{ background: "var(--bg-surface)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <strong>Getting started: {doneCount} of 4 steps done</strong>
        </div>
        <div aria-hidden style={{ height: 8, borderRadius: 4, background: "var(--border)", margin: "8px 0" }}>
          <div style={{ width: `${doneCount * 25}%`, height: "100%", borderRadius: 4, background: "var(--ok)", transition: "width .3s" }} />
        </div>
        <p className="ph-small" style={{ margin: 0 }}>{nextHint}</p>
      </section>

      <Step n={1} title="Set up Face ID" state={faceDone ? "done" : "todo"} open={isOpen("face")} onToggle={() => toggle("face")}
            summary={faceDone ? "Face ID is set up." : "Needed once, from a phone or laptop camera."}>
        <FaceIdCard />
      </Step>

      <Step n={2} title="Register for your courses" state={coursesDone ? "done" : "todo"} open={isOpen("courses")} onToggle={() => toggle("courses")}
            summary={coursesDone ? `${approved.length} registered${requested.length > approved.length ? `, ${requested.length - approved.length} waiting for approval` : ""}`
              : requested.length ? `${requested.length} request(s) waiting for approval` : "Pick your courses; an administrator approves them."}>
        <p className="ph-small">Courses of your study year{user?.study_year ? ` (Year ${user.study_year})` : ""}. Request the ones you take; an admin approves them. Attendance is only recorded for approved courses.</p>
        <table className="aa-data-table">
          <thead><tr><th>Course</th><th>Classes</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {courses.map((c, i) => (
              <Fragment key={c.course_id}>
                {(i === 0 || courses[i - 1].semester !== c.semester) && (
                  <tr><td colSpan={4} style={{ background: "var(--bg-surface-2)", fontWeight: 600 }}>
                    Year {user?.study_year || c.year || "?"} · {typeof c.semester === "number" || /^\d+$/.test(String(c.semester)) ? `Semester ${c.semester}` : (c.semester || "No semester")}
                  </td></tr>
                )}
                <tr>
                  <td data-label="Course"><strong>{c.code}</strong><div className="muted">{c.name}</div><div className="muted">{c.department_name}</div></td>
                  <td data-label="Classes">
                    {(c.classes || []).length === 0 ? <span className="muted">—</span> : c.classes.map((k, j) => (
                      <div key={j} className="ph-small">{k.day} {k.start_time}–{k.end_time} · {k.kind}{k.room ? ` · ${k.room}` : ""}{k.group ? ` · ${k.group}` : ""}</div>
                    ))}
                  </td>
                  <td data-label="Status">{c.status ? label[c.status] : "—"}</td>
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
      </Step>

      <Step n={3} title={`My timetable${tt.group ? ` (${tt.group})` : ""}`} state={ttDone ? "done" : "todo"} open={isOpen("timetable")} onToggle={() => toggle("timetable")}
            summary={ttDone ? `${tt.lectures.length} weekly classes` : "Appears here after an administrator approves your courses."}>
        {tt.lectures.length === 0 ? (
          <p className="ph-small">No lectures yet. Register for your courses; once an administrator approves them, your weekly schedule appears here.</p>
        ) : (
          <WeeklyGrid items={tt.lectures.map((l) => ({ ...l, extra: l.instructor || "" }))} />
        )}
      </Step>

      <Step n={4} title="My attendance" state={att.summary.length > 0 ? "done" : "todo"} open={isOpen("attendance")} onToggle={() => toggle("attendance")}
            summary={att.summary.length ? `${att.summary.length} course(s) with recorded lectures` : "Recorded automatically when you show your face at the door."}>
        {att.summary.length === 0 ? <p className="ph-small">No finished lectures yet.</p> : (
          <>
            <table className="aa-data-table">
              <thead><tr><th>Course</th><th>Present</th><th>Late</th><th>Absent</th><th>Attended</th></tr></thead>
              <tbody>
                {att.summary.map((s) => (
                  <tr key={s.course}><td data-label="Course"><strong>{s.course}</strong></td><td data-label="Present">{s.present}</td><td data-label="Late">{s.late}</td><td data-label="Absent">{s.absent}</td>
                    <td data-label="Attended">{s.attended_percent == null ? "—" : `${s.attended_percent}%`}</td></tr>
                ))}
              </tbody>
            </table>
            <table className="aa-data-table" style={{ marginTop: 12 }}>
              <thead><tr><th>Date</th><th>Course</th><th>Status</th><th>Time</th></tr></thead>
              <tbody>
                {att.records.map((r, i) => (
                  <tr key={i}><td data-label="Date">{r.date}</td><td data-label="Course">{r.course}</td><td data-label="Status">{r.status}</td><td data-label="Time">{r.time || "—"}</td></tr>
                ))}
              </tbody>
            </table>
          </>
        )}
      </Step>

      <nav className="bottom-nav" aria-label="Portal sections">
        {[["face", "Face ID", "user"], ["courses", "Courses", "cap"], ["timetable", "Week", "layers"], ["attendance", "Attendance", "check"]].map(([k, label, icon]) => (
          <button key={k} type="button" data-current={current === k} onClick={() => {
            setOpenStep(k);
            setTimeout(() => document.getElementById(`step-${k}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 50);
          }}>
            <Icon name={icon} size={20} /><span>{label}</span>
          </button>
        ))}
      </nav>
    </div>
  );
}
