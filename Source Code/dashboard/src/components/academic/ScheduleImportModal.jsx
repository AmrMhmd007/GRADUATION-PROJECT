import { useRef, useState } from "react";
import { api } from "../../api/client";

const TYPE_LABEL = { lab: "Labs", lecture: "Lecture halls", tutorial: "Tutorial rooms", online: "Other rooms" };

// Upload the registrar's timetable (PDF) or the Excel template for ONE college. The system reads the departments,
// courses, labs / lecture halls and weekly classes, shows them organised, and only saves after one confirmation.
// Lecturer names are not read from the file; attach lecturers afterwards from each course's schedule.
export default function ScheduleImportModal({ colleges, onClose, onDone, replaceImport }) {
  const [step, setStep] = useState("pick");          // pick | preview | done
  const [facultyId, setFacultyId] = useState(() => {
    if (replaceImport?.faculty_id) return String(replaceImport.faculty_id);
    const eng = colleges.find((c) => /engineer/i.test(c.name));
    return String((eng || colleges[0])?.faculty_id || "");
  });
  const [depts, setDepts] = useState([]);
  const [pv, setPv] = useState(null);
  const [choice, setChoice] = useState({});          // programme -> {mode:"existing"|"new", id, name}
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
      const [p, list] = await Promise.all([api.previewScheduleImport(file, facultyId), api.listDepartments(facultyId)]);
      setDepts(list);
      setPv(p);
      setChoice(Object.fromEntries(p.programs.map((x) => [x.program, x.department_id
        ? { mode: "existing", id: String(x.department_id), name: "" }
        : { mode: "new", id: "", name: x.new_name || x.program }])));
      setStep("preview");
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  async function apply() {
    const departments = {};
    for (const p of pv.programs) {
      const c = choice[p.program];
      if (c.mode === "existing" && c.id) departments[p.program] = Number(c.id);
      else if (c.mode === "new" && c.name.trim()) departments[p.program] = c.name.trim();
      else { setErr(`Choose or name a department for ${p.program}.`); return; }
    }
    setBusy(true); setErr(null);
    try {
      setResult(await api.applyScheduleImport({ token: pv.token, departments, create_rooms: createRooms, replace_import_id: replaceImport?.import_id }));
      setStep("done");
      onDone?.();
    } catch (e2) { setErr(e2.message); } finally { setBusy(false); }
  }

  const roomsByType = {};
  for (const r of pv?.rooms || []) (roomsByType[r.type] ||= []).push(r);
  const newRooms = (pv?.rooms || []).filter((r) => !r.exists).length;

  return (
    <div className="aa-modal-backdrop" onClick={onClose}>
      <div role="dialog" aria-modal="true" aria-label="Import timetable" className="aa-modal aa-modal-wide"
           style={{ maxHeight: "88vh", overflow: "auto" }} onClick={(e) => e.stopPropagation()}>
        <button type="button" className="aa-modal-close" onClick={onClose} aria-label="Close">×</button>
        <h3>{replaceImport ? `Replace “${replaceImport.filename}”` : "Import timetable"}</h3>
        {err && <div className="form-error">{err}</div>}

        {step === "pick" && (
          <>
            <p className="muted">
              Upload the registrar&apos;s timetable PDF (one page per programme / term / group) or an Excel sheet.
              The system reads the departments, courses, labs and lecture halls and the weekly classes. Nothing is
              saved until you confirm. Lecturer names are not imported.
            </p>
            <label style={{ display: "block", margin: "10px 0" }}>College{" "}
              <select value={facultyId} onChange={(e) => setFacultyId(e.target.value)}>
                {colleges.map((c) => <option key={c.faculty_id} value={c.faculty_id}>{c.name}</option>)}
              </select>
            </label>
            <div style={{ display: "flex", gap: 8 }}>
              <button type="button" disabled={busy || !facultyId} onClick={() => fileRef.current?.click()}>{busy ? "Reading the file…" : "Choose PDF or Excel"}</button>
              <button type="button" className="secondary" onClick={() => api.downloadScheduleTemplate().catch((e) => setErr(e.message))}>Excel template</button>
              <input ref={fileRef} type="file" accept=".pdf,.xlsx" hidden onChange={pick} />
            </div>
          </>
        )}

        {step === "preview" && pv && (
          <>
            <p><strong>{pv.college}</strong>: {pv.rows} classes · {pv.programs.length} departments ·{" "}
              {pv.courses_total} courses ({pv.courses_new} new) · {pv.rooms.length} rooms ({newRooms} new)</p>
            {pv.errors.length > 0 && (
              <div className="form-error">{pv.errors.length} Excel row(s) skipped:
                <ul>{pv.errors.slice(0, 10).map((x, i) => <li key={i}>Row {x.row}: {x.message}</li>)}</ul></div>
            )}

            <h4>Departments and their courses</h4>
            {pv.programs.map((p) => {
              const c = choice[p.program];
              return (
                <details key={p.program} className="aa-course-semester" open={pv.programs.length <= 3}>
                  <summary>
                    <strong>{p.program}</strong> · {p.courses.length} courses · {p.classes} classes
                  </summary>
                  <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "8px 0" }}>
                    <select value={c.mode === "existing" ? c.id : "__new"} onChange={(e) => setChoice({ ...choice, [p.program]:
                      e.target.value === "__new" ? { mode: "new", id: "", name: c.name || p.new_name || p.program } : { mode: "existing", id: e.target.value, name: "" } })}>
                      <option value="__new">+ Create a new department</option>
                      {depts.map((d) => <option key={d.department_id} value={d.department_id}>{d.name}</option>)}
                    </select>
                    {c.mode === "new" && (
                      <input value={c.name} placeholder="Department name" onChange={(e) => setChoice({ ...choice, [p.program]: { ...c, name: e.target.value } })} />
                    )}
                  </div>
                  <table className="aa-data-table">
                    <thead><tr><th>Code</th><th>Course</th><th>Year</th><th>Term</th></tr></thead>
                    <tbody>
                      {p.courses.map((x) => (
                        <tr key={x.code}><td><strong>{x.code}</strong></td><td>{x.name}</td><td>{x.level ?? "—"}</td><td>{x.term ?? "—"}</td></tr>
                      ))}
                    </tbody>
                  </table>
                </details>
              );
            })}

            <h4>Labs and halls</h4>
            {["lab", "lecture", "tutorial", "online"].filter((t) => roomsByType[t]).map((t) => (
              <p key={t}><strong>{TYPE_LABEL[t]} ({roomsByType[t].length}):</strong>{" "}
                {roomsByType[t].map((r) => `${r.room}${r.exists ? "" : " (new)"}`).join(", ")}</p>
            ))}
            <label style={{ display: "block", margin: "12px 0" }}>
              <input type="checkbox" checked={createRooms} onChange={(e) => setCreateRooms(e.target.checked)} />
              {" "}Create the {newRooms} room(s) that don&apos;t exist yet (offline until a door is installed)
            </label>

            <div className="aa-confirm-actions" style={{ marginTop: 14 }}>
              <button type="button" className="secondary" onClick={() => setStep("pick")} disabled={busy}>Back</button>
              <button type="button" onClick={apply} disabled={busy}>{busy ? "Importing…" : `Import ${pv.rows} classes`}</button>
            </div>
          </>
        )}

        {step === "done" && result && (
          <>
            <p>
              {result.departments_created} departments, {result.courses_created} courses and {result.rooms_created} rooms
              created · <strong>{result.slots_created}</strong> classes added ({result.slots_skipped} already existed).
            </p>
            <div className="aa-confirm-actions"><button type="button" onClick={onClose}>Done</button></div>
          </>
        )}
      </div>
    </div>
  );
}
