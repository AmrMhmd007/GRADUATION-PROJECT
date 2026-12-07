import { useRef, useState } from "react";
import { api } from "../../api/client";

// Upload the registrar's timetable (PDF) or the Excel template. The system reads every class, shows what it
// found, and after one confirmation creates the courses, rooms, class slots and the lecturers' door timetables.
export default function ScheduleImportModal({ colleges, staff, onClose, onDone }) {
  const [step, setStep] = useState("pick");          // pick | preview | done
  const [pv, setPv] = useState(null);
  const [depts, setDepts] = useState([]);
  const [deptMap, setDeptMap] = useState({});
  const [lectMap, setLectMap] = useState({});
  const [createRooms, setCreateRooms] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [result, setResult] = useState(null);
  const fileRef = useRef(null);

  async function pick(e) {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setBusy(true); setErr(null);
    try {
      const [p, ...lists] = await Promise.all([api.previewScheduleImport(file), ...colleges.map((c) => api.listDepartments(c.faculty_id))]);
      const all = lists.flat();
      setDepts(all);
      setPv(p);
      setDeptMap(Object.fromEntries(p.programs.map((x) => [x.program, x.suggested_department_id || ""])));
      setLectMap(Object.fromEntries(p.instructors.filter((i) => i.suggested_user_id).map((i) => [i.label, i.suggested_user_id])));
      setStep("preview");
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  async function apply() {
    const missing = pv.programs.filter((p) => !deptMap[p.program]).map((p) => p.program);
    if (missing.length) { setErr(`Choose a department for: ${missing.join(", ")}`); return; }
    setBusy(true); setErr(null);
    try {
      const lecturers = Object.fromEntries(Object.entries(lectMap).filter(([, v]) => v).map(([k, v]) => [k, Number(v)]));
      const departments = Object.fromEntries(Object.entries(deptMap).map(([k, v]) => [k, Number(v)]));
      setResult(await api.applyScheduleImport({ token: pv.token, departments, lecturers, create_rooms: createRooms }));
      setStep("done");
      onDone?.();
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  const unmatched = pv ? pv.instructors.filter((i) => !lectMap[i.label]).length : 0;
  const newRooms = pv ? pv.rooms.filter((r) => !r.exists).length : 0;
  const newCourses = pv ? pv.courses.filter((c) => !c.exists).length : 0;

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Import timetable" className="aa-modal aa-modal-wide"
           style={{ maxHeight: "88vh", overflow: "auto" }} onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>Import timetable</h3>
        {err && <div className="form-error">{err}</div>}

        {step === "pick" && (
          <>
            <p className="muted">
              Upload the registrar&apos;s timetable PDF (one page per programme/term/group) or an Excel sheet from the template.
              The system reads every class, course, room and section; nothing is saved until you confirm.
            </p>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" disabled={busy} onClick={() => fileRef.current?.click()}>{busy ? "Reading the file…" : "Choose PDF or Excel"}</button>
              <button type="button" className="secondary" onClick={() => api.downloadScheduleTemplate().catch((e) => setErr(e.message))}>Excel template</button>
              <input ref={fileRef} type="file" accept=".pdf,.xlsx" hidden onChange={pick} />
            </div>
          </>
        )}

        {step === "preview" && pv && (
          <>
            <p><strong>{pv.rows}</strong> classes found · <strong>{pv.courses.length}</strong> courses ({newCourses} new) ·
              {" "}<strong>{pv.rooms.length}</strong> rooms ({newRooms} new)</p>
            {pv.errors.length > 0 && (
              <div className="form-error">{pv.errors.length} Excel row(s) skipped:
                <ul>{pv.errors.slice(0, 10).map((x, i) => <li key={i}>Row {x.row}: {x.message}</li>)}</ul></div>
            )}

            <h4>1. Which department does each programme belong to?</h4>
            <table className="aa-data-table">
              <thead><tr><th>Programme in the file</th><th>Classes</th><th>Department</th></tr></thead>
              <tbody>
                {pv.programs.map((p) => (
                  <tr key={p.program}>
                    <td><strong>{p.program}</strong></td><td>{p.count}</td>
                    <td>
                      <select value={deptMap[p.program] || ""} onChange={(e) => setDeptMap({ ...deptMap, [p.program]: e.target.value })}>
                        <option value="">— choose —</option>
                        {depts.map((d) => <option key={d.department_id} value={d.department_id}>{d.faculty_name} · {d.name}</option>)}
                      </select>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <label style={{ display: "block", margin: "12px 0" }}>
              <input type="checkbox" checked={createRooms} onChange={(e) => setCreateRooms(e.target.checked)} />
              {" "}Create the {newRooms} room(s) that don&apos;t exist yet (they appear in the rooms list, offline until a door is installed)
            </label>

            <h4>2. Lecturers ({pv.instructors.length} names in the file, {unmatched} not matched)</h4>
            <p className="muted">
              The PDF&apos;s Arabic names lose some letters, so match them to accounts here. Anything left unmatched still
              appears in students&apos; timetables; only matched lecturers get door access and attendance for those classes.
              You can attach lecturers later from each course&apos;s schedule.
            </p>
            <div style={{ maxHeight: 260, overflow: "auto" }}>
              <table className="aa-data-table">
                <thead><tr><th>Name in the file</th><th>Classes</th><th>Account</th></tr></thead>
                <tbody>
                  {pv.instructors.map((i) => (
                    <tr key={i.label}>
                      <td dir="auto">{i.label}</td><td>{i.count}</td>
                      <td>
                        <select value={lectMap[i.label] || ""} onChange={(e) => setLectMap({ ...lectMap, [i.label]: e.target.value })}>
                          <option value="">— not linked —</option>
                          {staff.map((u) => <option key={u.user_id} value={u.user_id}>{u.name}</option>)}
                        </select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="aa-confirm-actions" style={{ marginTop: 14 }}>
              <button type="button" className="secondary" onClick={() => setStep("pick")} disabled={busy}>Back</button>
              <button type="button" onClick={apply} disabled={busy}>{busy ? "Importing…" : `Import ${pv.rows} classes`}</button>
            </div>
          </>
        )}

        {step === "done" && result && (
          <>
            <p><strong>{result.slots_created}</strong> classes added ({result.slots_skipped} already existed) ·
              {" "}{result.courses_created} courses and {result.rooms_created} rooms created ·
              {" "}{result.windows_created} lecturer door timetable entries.</p>
            {result.unmatched_lecturers > 0 && <p className="muted">{result.unmatched_lecturers} lecturer name(s) were not linked to an account.</p>}
            <div className="aa-confirm-actions"><button type="button" onClick={onClose}>Done</button></div>
          </>
        )}
      </div>
    </div>
  );
}
