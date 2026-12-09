import { Fragment, useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useAuth } from "../AuthContext";
import Icon from "../ui/Icon";
import FaceIdCard from "../components/physical/FaceIdCard";
import { useToast, LoadingSkeleton } from "../ui";
import { useT } from "../i18n";
import WeeklyGrid from "../components/WeeklyGrid";
import NextClass from "../components/NextClass";
import { downloadIcs } from "../components/nextClassLib";

// The only screen a student sees, as four ordered steps: 1 Face ID, 2 register for courses (an admin approves),
// 3 the weekly timetable that comes from the approved courses, 4 their own attendance. Students never open doors.
// The first unfinished step is open and highlighted; finished steps collapse to a one-line summary.
function Step({ id, n, title, state, summary, open, onToggle, children }) {
  const { t } = useT();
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
        <span className="ph-small muted">{open ? t("Hide") : state === "done" ? t("View") : t("Open")}</span>
      </button>
      {open && <div style={{ marginTop: 12 }}>{children}</div>}
    </section>
  );
}

export default function StudentPortal() {
  const { user, logout } = useAuth();
  const { t } = useT();
  const [courses, setCourses] = useState([]);
  const [tt, setTt] = useState({ lectures: [], enrollments: [] });
  const [att, setAtt] = useState({ summary: [], records: [] });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);
  const toast = useToast();
  const [loaded, setLoaded] = useState(false);
  const [face, setFace] = useState(null);
  const [openStep, setOpenStep] = useState(null);
  const [yearView, setYearView] = useState("");

  const load = useCallback(async () => {
    try {
      const [c, t, a, f] = await Promise.all([api.studentCourses(yearView), api.studentTimetable(), api.studentAttendance(),
        api.faceMe().catch(() => null)]);
      setCourses(c); setTt(t); setAtt(a); setFace(f); setErr(null); setLoaded(true);
    } catch (e) {
      setErr(e.message);
    }
  }, [yearView]);
  useEffect(() => { load(); }, [load]);

  async function act(key, fn) {
    setBusy(key);
    try { await fn(); await load(); toast.push(t("Done"), "ok", 2500); } catch (e) { setErr(e.message); toast.push(e.message, "bad"); } finally { setBusy(null); }
  }

  const label = { pending: t("Waiting for approval"), approved: t("Registered"), rejected: t("Rejected") };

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
    ? t("Next: set up your Face ID with the camera — it is how the door recognises you for attendance.")
    : !coursesDone
      ? (requested.length ? t("Your course requests are waiting for an administrator to approve them.") : t("Next: choose the courses you take this semester and press Request."))
      : t("You are all set. Show your face at the lecture-room door and your attendance is recorded.");

  return (
    <div className="ph-staff student-portal" style={{ maxWidth: 980, margin: "0 auto", padding: 24 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">{t("Student portal")}</h2>
          <p className="aa-subtitle">{user?.name}{user?.student_number ? ` · ${user.student_number}` : ""}{user?.study_year ? ` · Year ${user.study_year}` : ""}</p>
        </div>
        <button className="secondary" type="button" onClick={logout}>{t("Sign out")}</button>
      </div>
      {err && <div className="form-error">{err}</div>}

      {!loaded && !err && <section className="ph-card"><LoadingSkeleton rows={4} height={16} /></section>}
      <section className="ph-card" style={{ background: "var(--bg-surface)" }}>
        <div style={{ display: "flex", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <strong>{t("Getting started: {n} of 4 steps done", { n: doneCount })}</strong>
        </div>
        <div aria-hidden style={{ height: 8, borderRadius: 4, background: "var(--border)", margin: "8px 0" }}>
          <div style={{ width: `${doneCount * 25}%`, height: "100%", borderRadius: 4, background: "var(--ok)", transition: "width .3s" }} />
        </div>
        <p className="ph-small" style={{ margin: 0 }}>{nextHint}</p>
      </section>

      {ttDone && <NextClass items={tt.lectures} />}

      <Step n={1} title={t("Set up Face ID")} state={faceDone ? "done" : "todo"} open={isOpen("face")} onToggle={() => toggle("face")}
            summary={faceDone ? t("Face ID is set up.") : t("Needed once, from a phone or laptop camera.")}>
        <FaceIdCard />
      </Step>

      <Step n={2} title={t("Register for your courses")} state={coursesDone ? "done" : "todo"} open={isOpen("courses")} onToggle={() => toggle("courses")}
            summary={coursesDone ? `${approved.length} registered${requested.length > approved.length ? `, ${requested.length - approved.length} waiting for approval` : ""}`
              : requested.length ? t("{n} request(s) waiting for approval", { n: requested.length }) : t("Pick your courses; an administrator approves them.")}>
        <p className="ph-small">You choose your courses yourself. Press Register on the ones you take (including a course from another year, e.g. one you failed). It takes effect immediately; attendance is recorded for registered courses only.</p>
        <label className="ph-small">{t("Show courses of")}{" "}
          <select value={yearView} onChange={(e) => setYearView(e.target.value)}>
            <option value="">{t("My year")}{user?.study_year ? ` (${user.study_year})` : ""}</option>
            {[1, 2, 3, 4, 5].map((y) => <option key={y} value={y}>{t("Year")} {y}</option>)}
            <option value="all">{t("All years")}</option>
          </select>
        </label>
        <table className="aa-data-table">
          <thead><tr><th>{t("Course")}</th><th>{t("Classes")}</th><th>{t("Status")}</th><th></th></tr></thead>
          <tbody>
            {courses.map((c, i) => (
              <Fragment key={c.course_id}>
                {(i === 0 || courses[i - 1].semester !== c.semester || courses[i - 1].year !== c.year) && (
                  <tr><td colSpan={4} style={{ background: "var(--bg-surface-2)", fontWeight: 600 }}>
                    {t("Year")} {c.year || user?.study_year || "?"} · {typeof c.semester === "number" || /^\d+$/.test(String(c.semester)) ? `${t("Semester")} ${c.semester}` : (c.semester || "No semester")}
                  </td></tr>
                )}
                <tr>
                  <td data-label="Course"><strong>{c.code}</strong><div className="muted">{c.name}</div><div className="muted">{c.department_name}</div></td>
                  <td data-label="Classes">
                    {(c.classes || []).length === 0 ? <span className="muted">—</span> : c.classes.map((k, j) => (
                      <div key={j} className="ph-small">{k.day} {k.start_time}–{k.end_time} · {k.kind}{k.room ? ` · ${k.room}` : ""}{k.group ? ` · ${k.group}` : ""}</div>
                    ))}
                  </td>
                  <td data-label="Status">{c.status ? label[c.status] : "—"}{c.status === "rejected" && c.note && <div className="ph-small" style={{ color: "var(--bad)" }}>{c.note}</div>}</td>
                  <td>
                    {(!c.status || c.status === "rejected") && (
                      <button type="button" className="link-button" disabled={busy === c.course_id}
                              onClick={() => act(c.course_id, () => api.studentRequestCourse(c.course_id))}>{t("Register")}</button>
                    )}
                    {(c.status === "pending" || c.status === "approved") && (
                      <button type="button" className="link-button" disabled={busy === c.course_id}
                              onClick={() => act(c.course_id, () => api.studentCancelEnrollment(c.enrollment_id))}>{c.status === "approved" ? t("Unregister") : t("Cancel request")}</button>
                    )}
                  </td>
                </tr>
              </Fragment>
            ))}
            {courses.length === 0 && <tr><td colSpan={4} className="muted">{t("No courses are listed for your study year yet. Ask the administration to add them.")}</td></tr>}
          </tbody>
        </table>
      </Step>

      <Step n={3} title={`${t("My timetable")}${tt.group ? ` (${tt.group})` : ""}`} state={ttDone ? "done" : "todo"} open={isOpen("timetable")} onToggle={() => toggle("timetable")}
            summary={ttDone ? t("{n} weekly classes", { n: tt.lectures.length }) : t("Appears here after an administrator approves your courses.")}>
        {tt.lectures.length === 0 ? (
          <p className="ph-small">{t("No lectures yet. Register for your courses; once an administrator approves them, your weekly schedule appears here.")}</p>
        ) : (
          <>
            <WeeklyGrid items={tt.lectures.map((l) => ({ ...l, extra: l.instructor || "" }))} />
            <p><button type="button" className="secondary" onClick={() => downloadIcs(tt.lectures)}>Add to my calendar (.ics)</button></p>
          </>
        )}
      </Step>

      <Step n={4} title={t("My attendance")} state={att.summary.length > 0 ? "done" : "todo"} open={isOpen("attendance")} onToggle={() => toggle("attendance")}
            summary={att.summary.length ? `${att.summary.length} course(s) with recorded lectures` : t("Recorded automatically when you show your face at the door.")}>
        {att.summary.length === 0 ? <p className="ph-small">{t("No finished lectures yet.")}</p> : (
          <>
            <table className="aa-data-table">
              <thead><tr><th>{t("Course")}</th><th>{t("Present")}</th><th>{t("Late")}</th><th>{t("Absent")}</th><th>{t("Attended")}</th></tr></thead>
              <tbody>
                {att.summary.map((s) => (
                  <tr key={s.course}><td data-label="Course"><strong>{s.course}</strong>{s.at_risk && <div style={{ color: "var(--bad)", fontSize: 12 }}>⚠ {t("Attendance below 75% — talk to your lecturer")}</div>}</td><td data-label="Present">{s.present}</td><td data-label="Late">{s.late}</td><td data-label="Absent">{s.absent}</td>
                    <td data-label="Attended">{s.attended_percent == null ? "—" : `${s.attended_percent}%`}</td></tr>
                ))}
              </tbody>
            </table>
            <table className="aa-data-table" style={{ marginTop: 12 }}>
              <thead><tr><th>{t("Date")}</th><th>{t("Course")}</th><th>{t("Status")}</th><th>{t("Time")}</th></tr></thead>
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
        {[["face", t("Face ID"), "user"], ["courses", t("Courses"), "cap"], ["timetable", t("Week"), "layers"], ["attendance", t("Attendance"), "check"]].map(([k, label, icon]) => (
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
