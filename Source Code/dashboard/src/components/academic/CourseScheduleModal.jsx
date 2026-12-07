import { useEffect, useState } from "react";
import { api } from "../../api/client";

const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const WEEK_ORDER = [5, 6, 0, 1, 2, 3, 4];   // Saturday first

// When and where a course meets, and who teaches it. Each slot is a recurring timetable entry for the lecturer.
export default function CourseScheduleModal({ course, staffOptions, onClose }) {
  const [slots, setSlots] = useState([]);
  const [doors, setDoors] = useState([]);
  const [form, setForm] = useState({ user_id: "", door_id: "", day_of_week: "6", start_time: "09:00", end_time: "10:30", kind: "lecture", group: "" });
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  async function load() {
    try { setSlots(await api.courseSchedule(course.course_id)); setErr(null); } catch (e) { setErr(e.message); }
  }
  useEffect(() => {
    load();
    api.listDoors().then(setDoors).catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [course.course_id]);

  async function add(e) {
    e.preventDefault();
    if (!form.user_id || !form.door_id) { setErr("Choose a lecturer and a room."); return; }
    setBusy(true);
    try {
      setSlots(await api.addCourseSlot(course.course_id, {
        user_id: Number(form.user_id), door_id: Number(form.door_id), day_of_week: Number(form.day_of_week),
        start_time: form.start_time, end_time: form.end_time, kind: form.kind, group: form.group.trim() || null,
      }));
      setErr(null);
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  async function remove(id) {
    try { await api.deleteCourseSlot(id); await load(); } catch (e) { setErr(e.message); }
  }

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Course schedule" className="aa-modal aa-modal-wide" onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>{course.code} — schedule</h3>
        <p className="muted">{course.name}</p>
        {err && <div className="form-error">{err}</div>}

        <form className="aa-inline-form aa-inline-form-wide" onSubmit={add} style={{ flexWrap: "wrap" }}>
          <select value={form.user_id} onChange={(e) => setForm({ ...form, user_id: e.target.value })}>
            <option value="">— Lecturer —</option>
            {staffOptions.map((s) => <option key={s.user_id} value={s.user_id}>{s.name}</option>)}
          </select>
          <select value={form.door_id} onChange={(e) => setForm({ ...form, door_id: e.target.value })}>
            <option value="">— Room —</option>
            {doors.map((d) => <option key={d.door_id} value={d.door_id}>{d.name} ({d.code})</option>)}
          </select>
          <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
            <option value="lecture">Lecture</option><option value="tutorial">Tutorial</option><option value="lab">Lab</option><option value="online">Online</option>
          </select>
          <input placeholder="Group (e.g. G1)" value={form.group} style={{ maxWidth: 110 }} onChange={(e) => setForm({ ...form, group: e.target.value })} />
          <select value={form.day_of_week} onChange={(e) => setForm({ ...form, day_of_week: e.target.value })}>
            {WEEK_ORDER.map((d) => <option key={d} value={d}>{DAYS[d]}</option>)}
          </select>
          <input type="time" value={form.start_time} onChange={(e) => setForm({ ...form, start_time: e.target.value })} />
          <input type="time" value={form.end_time} onChange={(e) => setForm({ ...form, end_time: e.target.value })} />
          <button type="submit" disabled={busy}>{busy ? "Adding…" : "Add slot"}</button>
        </form>

        {slots.length === 0 ? <p className="muted">No lectures scheduled yet.</p> : (
          <table className="aa-data-table">
            <thead><tr><th>Day</th><th>Time</th><th>Type</th><th>Group</th><th>Room</th><th>Lecturer</th><th></th></tr></thead>
            <tbody>
              {slots.map((s) => (
                <tr key={s.slot_id}>
                  <td>{s.day}</td><td>{s.start_time}–{s.end_time}</td><td>{s.kind}</td><td>{s.group || "all"}</td><td>{s.room}</td>
                  <td>{s.lecturer || "—"}{!s.matched && s.lecturer ? " (not linked to an account)" : ""}</td>
                  <td><button type="button" className="link-button aa-danger-text" onClick={() => remove(s.slot_id)}>Remove</button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
