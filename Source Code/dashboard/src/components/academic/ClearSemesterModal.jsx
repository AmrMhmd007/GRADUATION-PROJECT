import { useState } from "react";
import { api } from "../../api/client";
import { useToast } from "../../ui";
import { useAuth } from "../../AuthContext";
import ReauthFields from "./ReauthFields";

const SCOPES = [
  { id: "schedule", title: "Weekly classes only", text: "Removes every class time. Keeps courses, rooms and departments, so you can upload the new timetable onto them." },
  { id: "courses", title: "Classes + courses + rooms", text: "Back to an almost empty screen. Courses and rooms that students, attendance or other data still use are kept and listed." },
  { id: "courses_all", title: "Everything, including courses still in use", text: "Also deletes the registrations, lectures and attendance records attached to the college's courses, so no course is left behind. Cannot be undone.", danger: true },
  { id: "enrollments", title: "Students' registrations", text: "Removes registration requests and approvals for a new term. Attendance history is kept." },
];

function KeptList({ items }) {
  if (!items?.length) return null;
  return (
    <ul className="muted" style={{ margin: "6px 0 10px 18px" }}>
      {items.map((c) => <li key={c.code}><strong>{c.code}</strong> {c.name} – kept: {(c.why || []).join(", ")}</li>)}
    </ul>
  );
}

// Start-of-term reset for one college. Shows exactly what will be removed before anything happens and asks for the
// college name as confirmation. Staff, students and past attendance are never touched.
export default function ClearSemesterModal({ colleges, onClose, onDone }) {
  const [facultyId, setFacultyId] = useState(String(colleges[0]?.faculty_id || ""));
  const [scope, setScope] = useState("schedule");
  const [preview, setPreview] = useState(null);
  const { user } = useAuth();
  const toast = useToast();
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [done, setDone] = useState(null);
  const college = colleges.find((c) => String(c.faculty_id) === facultyId);
  const body = (dry) => ({ faculty_id: Number(facultyId), scope, email: user?.email || "", password: dry ? "" : password, dry_run: dry });

  async function look() {
    setBusy(true); setErr(null);
    try { setPreview(await api.clearSemester(body(true))); } catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  async function run() {
    setBusy(true); setErr(null);
    try { const r = await api.clearSemester(body(false)); setDone(r); onDone?.(); toast.push("Semester data cleared", "ok"); }
    catch (e) { setErr(e.message); } finally { setBusy(false); }
  }
  const all = scope === "courses" || scope === "courses_all";
  const line = (r) => [`${r.classes} classes`, all && `${r.courses} courses`, all && `${r.rooms} rooms`,
    (scope === "enrollments" || scope === "courses_all") && `${r.registrations ?? 0} registrations`,
    scope === "courses_all" && `${r.lectures ?? 0} lectures`].filter(Boolean).join(" · ");

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Clear semester data" className="aa-modal aa-modal-wide"
           style={{ maxHeight: "88vh", overflow: "auto" }} onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>Clear semester data</h3>
        {err && <div className="form-error">{err}</div>}
        {done ? (
          <>
            <p><strong>Done.</strong> Removed {line(done)}{done.kept ? ` · ${done.kept} kept because they are still in use` : ""}.</p>
            <KeptList items={done.kept_courses} />
            <button type="button" onClick={onClose}>Close</button>
          </>
        ) : (
          <>
            <label style={{ display: "block", margin: "8px 0" }}>College{" "}
              <select value={facultyId} onChange={(e) => { setFacultyId(e.target.value); setPreview(null); setPassword(""); }}>
                {colleges.map((c) => <option key={c.faculty_id} value={c.faculty_id}>{c.name}</option>)}
              </select>
            </label>
            {SCOPES.map((o) => (
              <label key={o.id} style={{ display: "block", margin: "6px 0" }}>
                <input type="radio" name="scope" checked={scope === o.id} onChange={() => { setScope(o.id); setPreview(null); setPassword(""); }} />{" "}
                <strong style={o.danger ? { color: "var(--danger, #b42318)" } : undefined}>{o.title}</strong><div className="muted" style={{ marginLeft: 22 }}>{o.text}</div>
              </label>
            ))}
            <p className="muted">Doctors and students are never touched.{scope !== "courses_all" && " Past attendance is kept."}</p>
            {!preview ? (
              <button type="button" disabled={busy || !college} onClick={look}>{busy ? "Checking…" : "Review what will be removed"}</button>
            ) : (
              <>
                <p><strong>This will remove:</strong> {line(preview)}{preview.kept ? ` · ${preview.kept} will be kept (still in use)` : ""}.</p>
                <KeptList items={preview.kept_courses} />
                <ReauthFields password={password} onPassword={setPassword} onEnter={() => password && run()} />
                <button type="button" disabled={busy || !password} onClick={run}>{busy ? "Clearing…" : "Clear now"}</button>
              </>
            )}
          </>
        )}
      </div>
    </div>
  );
}
