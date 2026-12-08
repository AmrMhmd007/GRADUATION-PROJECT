import { useRef, useState } from "react";
import { api } from "../../api/client";
import { useToast, DataTable } from "../../ui";
import { invitations } from "./BulkImportPanel";

const TYPE_LABEL = { lab: "Labs", lecture: "Lecture halls", tutorial: "Tutorial rooms", online: "Other rooms" };

// Upload the registrar's timetable (PDF) or the Excel template for ONE college. The system reads the departments,
// courses, labs / lecture halls and weekly classes, shows them organised, and only saves after one confirmation.
// Doctors / TAs are read from the PDF's Arabic text (English spelling) and can be created in the same step.
export default function ScheduleImportModal({ colleges, onClose, onDone, replaceImport }) {
  const toast = useToast();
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
  const [createStaff, setCreateStaff] = useState(true);
  const [mergeOn, setMergeOn] = useState({});          // "keep|alias" -> true when the admin merges them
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
      setMergeOn(Object.fromEntries((p.duplicates || []).flatMap((d) => d.merge.map((m) => [`${d.keep}|${m}`, d.score >= 0.99]))));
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
      const res = await api.applyScheduleImport({ token: pv.token, departments, create_rooms: createRooms, create_staff: createStaff, merges: Object.fromEntries(Object.entries(mergeOn).filter(([, on]) => on).map(([k]) => { const [keep, alias] = k.split("|"); return [alias, keep]; })), replace_import_id: replaceImport?.import_id });
      setResult(res);
      toast.push(`Timetable imported: ${res.slots_created} classes, ${res.courses_created} courses${res.staff_created ? `, ${res.staff_created} staff accounts` : ""}`, "ok");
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
              saved until you confirm. Doctors and teaching assistants in the file are read too (أ.د / أ.م.د / د = Doctor, م = TA, م.م = Asst. TA).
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
            <div className="ph-card" style={{ margin: "8px 0" }}>
              <strong>What will change</strong>
              <table className="aa-data-table" style={{ marginTop: 6 }}>
                <thead><tr><th></th><th>New</th><th>Already in the system</th></tr></thead>
                <tbody>
                  <tr><td>Courses</td><td><strong>{pv.courses_new}</strong></td><td>{pv.courses_total - pv.courses_new}</td></tr>
                  <tr><td>Rooms</td><td><strong>{newRooms}</strong></td><td>{pv.rooms.length - newRooms}</td></tr>
                  <tr><td>Buildings</td><td><strong>{(pv.buildings || []).filter((b) => !b.exists).length}</strong></td><td>{(pv.buildings || []).filter((b) => b.exists).length}</td></tr>
                  <tr><td>Doctors / TAs</td><td><strong>{(pv.lecturers || []).filter((l) => !l.exists).length}</strong></td><td>{(pv.lecturers || []).filter((l) => l.exists).length}</td></tr>
                  <tr><td>Classes in the file</td><td colSpan={2}><strong>{pv.rows}</strong> (classes already imported before are skipped, not duplicated)</td></tr>
                </tbody>
              </table>
            </div>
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

            {(pv.lecturers || []).length > 0 && (
              <>
                <h4>Doctors and teaching assistants ({pv.lecturers.length})</h4>
                <details className="aa-course-semester" open={pv.lecturers.length <= 8}>
                  <summary>Names are read from the Arabic text and spelled in English — please skim them</summary>
                  <DataTable searchable pageSize={15} dense exportName="lecturers" rowKey={(l) => l.en}
                    columns={[
                      { key: "en", header: "Name", sortValue: (l) => l.en, render: (l) => <><strong>{l.en}</strong>{l.approx ? " ⚠" : ""}<div className="muted" dir="rtl">{l.ar}</div></> },
                      { key: "title", header: "Title", sortValue: (l) => l.title || "", render: (l) => <>{l.title || "—"} <span className="muted">({l.role === "doctor" ? "Doctor" : "TA"})</span>{l.exists ? <div className="muted">already exists</div> : null}</> },
                      { key: "programs", header: "Departments", sortValue: (l) => l.programs.join(", "), render: (l) => l.programs.join(", ") },
                      { key: "courses", header: "Courses", sortValue: (l) => l.courses.join(", "), render: (l) => l.courses.join(", ") },
                      { key: "rooms", header: "Rooms", sortValue: (l) => l.rooms.join(", "), render: (l) => l.rooms.join(", ") || "—" },
                      { key: "classes", header: "Classes", sortValue: (l) => l.classes },
                    ]}
                    rows={pv.lecturers} />
                </details>
                {(pv.duplicates || []).length > 0 && (
                  <div className="ph-card" style={{ margin: "8px 0" }}>
                    <strong>Same person written twice?</strong>
                    <p className="ph-small muted" style={{ margin: "2px 0 6px" }}>Tick the pairs that are one person — they become one account with all their classes.</p>
                    {pv.duplicates.flatMap((d) => d.merge.map((m) => (
                      <label key={`${d.keep}|${m}`} style={{ display: "block" }}>
                        <input type="checkbox" checked={!!mergeOn[`${d.keep}|${m}`]}
                               onChange={(e) => setMergeOn({ ...mergeOn, [`${d.keep}|${m}`]: e.target.checked })} />
                        {" "}Merge <strong>{m}</strong> into <strong>{d.keep}</strong>{d.score < 0.99 ? " (similar spelling — check)" : ""}
                      </label>
                    )))}
                  </div>
                )}
                <label style={{ display: "block", margin: "8px 0" }}>
                  <input type="checkbox" checked={createStaff} onChange={(e) => setCreateStaff(e.target.checked)} />
                  {" "}Create an account for each one that doesn&apos;t exist, and give them their classes, rooms and door access
                </label>
              </>
            )}

            {(pv.buildings || []).length > 0 && (
              <>
                <h4>Buildings ({pv.buildings.length})</h4>
                <table className="aa-data-table">
                  <thead><tr><th>Building</th><th>Floors</th><th>Labs</th><th>Lecture halls</th><th>Tutorial rooms</th><th>Total rooms</th></tr></thead>
                  <tbody>
                    {pv.buildings.map((b) => (
                      <tr key={b.building}>
                        <td><strong>{b.building}</strong>{b.exists ? "" : " (new)"}</td>
                        <td>{b.floors.join(", ") || "—"}</td><td>{b.lab}</td><td>{b.lecture}</td><td>{b.tutorial}</td><td>{b.rooms}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}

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
              {result.departments_created} departments, {result.courses_created} courses, {result.buildings_created || 0} buildings and {result.rooms_created} rooms
              created · <strong>{result.slots_created}</strong> classes added ({result.slots_skipped} already existed).
            </p>
            {(result.staff_created > 0 || result.staff_matched > 0) && (
              <p>{result.staff_created} doctor / TA accounts created, {result.staff_matched} matched to existing ones ·{" "}
                {result.access_windows} door access windows set.</p>
            )}
            {(result.staff_accounts || []).length > 0 && (
              <>
                <p className="muted">Save these now — the codes are not shown again. Each person opens the app, chooses “First time here? Activate your account”, enters their e-mail and code, then picks their own password.</p>
                <table className="aa-data-table">
                  <thead><tr><th>Name</th><th>E-mail</th><th>Activation code</th><th>Role</th></tr></thead>
                  <tbody>{result.staff_accounts.map((a) => <tr key={a.email}><td>{a.name}</td><td>{a.email}</td><td>{a.password}</td><td>{a.role === "doctor" ? "Doctor" : "Teaching assistant"}</td></tr>)}</tbody>
                </table>
                <button type="button" className="secondary" style={{ marginTop: 8 }} onClick={() => {
                  const lines = ["name,email,password,role", ...result.staff_accounts.map((a) => [a.name, a.email, a.password, a.role].map((v) => `"${v}"`).join(","))];
                  const url = URL.createObjectURL(new Blob([lines.join("\n")], { type: "text/csv" }));
                  const el = document.createElement("a"); el.href = url; el.download = "new-staff-accounts.csv";
                  document.body.appendChild(el); el.click(); el.remove(); URL.revokeObjectURL(url);
                }}>Download as CSV</button>
                {" "}<button type="button" className="secondary" style={{ marginTop: 8 }} onClick={() => navigator.clipboard?.writeText(invitations(result.staff_accounts))}>Copy invitation messages</button>
              </>
            )}
            <div className="aa-confirm-actions"><button type="button" onClick={onClose}>Done</button></div>
          </>
        )}
      </div>
    </div>
  );
}
