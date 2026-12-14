import { useEffect, useState, useCallback } from "react";
import { api } from "../../api/client";
import { useToast } from "../../ui";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

// One step to give a lecturer a class: room + course + day + time. The course is created if it is new, and the
// lecturer's door access, the students' timetable and attendance all follow from the same entry.
export default function ClassesSection({ staff, department }) {
  const toast = useToast();
  const [rows, setRows] = useState(null);
  const [doors, setDoors] = useState([]);
  const [courses, setCourses] = useState([]);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const blank = { door_id: "", course_id: "", course_code: "", course_name: "", year: "", day_of_week: 0, start_time: "09:00", end_time: "11:00", kind: "lecture" };
  const [f, setF] = useState(blank);
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e.target.value }));

  const load = useCallback(async () => {
    try { setRows(await api.staffClasses(staff.user_id)); setErr(null); } catch (e) { setErr(e.message); setRows([]); }
  }, [staff.user_id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    api.listDoors().then(setDoors).catch(() => setDoors([]));
    api.listCourses(department?.department_id).then(setCourses).catch(() => setCourses([]));
  }, [department?.department_id]);

  const newCourse = f.course_id === "new";
  async function save(e) {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      const body = {
        user_id: staff.user_id, door_id: Number(f.door_id), day_of_week: Number(f.day_of_week),
        start_time: `${f.start_time}:00`, end_time: `${f.end_time}:00`, kind: f.kind,
        ...(newCourse ? { course_code: f.course_code, course_name: f.course_name, year: f.year || null } : { course_id: Number(f.course_id) }),
      };
      setRows(await api.quickAddClass(staff.user_id, body));
      toast.push("Class added", "ok");
      setF(blank); setOpen(false);
    } catch (ex) { setErr(ex.message); } finally { setBusy(false); }
  }
  async function remove(id) {
    if (!window.confirm("Remove this class? The lecturer will lose this class time and the students' timetable entry.")) return;
    try { await api.deleteCourseSlot(id); await load(); } catch (ex) { setErr(ex.message); }
  }
  const ok = f.door_id && (newCourse ? f.course_code.trim() : f.course_id) && f.start_time < f.end_time;

  return (
    <section className="aa-profile-section">
      <h3>Classes (course, room and time)</h3>
      {err && <div className="form-error">{err}</div>}
      {rows === null ? <p className="muted">Loading&hellip;</p> : rows.length === 0 ? (
        <p className="muted">No classes yet. Add one: the room access and the students' timetable are set up automatically.</p>
      ) : (
        <ul className="aa-course-list">
          {rows.map((r) => (
            <li key={r.slot_id}>
              <strong>{r.course_code}</strong> {r.course_name} &middot; {r.day} {r.start_time}-{r.end_time} &middot; {r.room}{" "}
              <button type="button" className="link-button aa-danger-text" onClick={() => remove(r.slot_id)}>Remove</button>
            </li>
          ))}
        </ul>
      )}
      {!open ? (
        <button type="button" onClick={() => setOpen(true)}>+ Add class</button>
      ) : (
        <form onSubmit={save} style={{ display: "grid", gap: 8, maxWidth: 520, marginTop: 8 }}>
          <label>Room
            <select value={f.door_id} onChange={set("door_id")} required>
              <option value="">Choose a room…</option>
              {doors.map((d) => <option key={d.door_id} value={d.door_id}>{d.name} ({d.code})</option>)}
            </select>
          </label>
          <label>Course
            <select value={f.course_id} onChange={set("course_id")} required>
              <option value="">Choose a course…</option>
              {courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.code} - {c.name}</option>)}
              <option value="new">+ New course…</option>
            </select>
          </label>
          {newCourse && (
            <div style={{ display: "grid", gridTemplateColumns: "1fr 2fr 1fr", gap: 8 }}>
              <input placeholder="Code (e.g. ECE301)" value={f.course_code} onChange={set("course_code")} maxLength={40} />
              <input placeholder="Course name" value={f.course_name} onChange={set("course_name")} maxLength={160} />
              <input placeholder="Year" value={f.year} onChange={set("year")} maxLength={20} />
            </div>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "2fr 1fr 1fr 1fr", gap: 8 }}>
            <label>Day
              <select value={f.day_of_week} onChange={set("day_of_week")}>
                {DAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}
              </select>
            </label>
            <label>From<input type="time" value={f.start_time} onChange={set("start_time")} /></label>
            <label>To<input type="time" value={f.end_time} onChange={set("end_time")} /></label>
            <label>Type
              <select value={f.kind} onChange={set("kind")}>
                <option value="lecture">Lecture</option><option value="tutorial">Tutorial</option><option value="lab">Lab</option>
              </select>
            </label>
          </div>
          <div>
            <button type="submit" disabled={busy || !ok}>{busy ? "Saving…" : "Save class"}</button>{" "}
            <button type="button" className="link-button" onClick={() => { setOpen(false); setF(blank); }}>Cancel</button>
          </div>
        </form>
      )}
    </section>
  );
}
