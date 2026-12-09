import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { DataTable, LoadingSkeleton } from "../../ui";
import StudentProfile from "./StudentProfile";
import ActivationCodeModal from "./ActivationCodeModal";

const ROLE = { doctor: "Doctor", instructor: "TA", student: "Student" };

// One place to find any doctor, TA or student; click a row for the profile.
export default function PeopleDirectory() {
  const [q, setQ] = useState("");
  const [role, setRole] = useState("");
  const [act, setAct] = useState("");
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [studentId, setStudentId] = useState(null);
  const [staff, setStaff] = useState(null);
  const [codeFor, setCodeFor] = useState(null);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => {
      api.searchPeople(q.trim(), role, act).then((d) => { setData(d); setErr(null); }).catch((e) => setErr(e.message));
    }, 250);
    return () => clearTimeout(t);
  }, [q, role, act, tick]);

  async function open(p) {
    if (p.role === "student") { setStudentId(p.user_id); return; }
    try { setStaff(await api.staffProfile(p.user_id)); } catch (e) { setErr(e.message); }
  }

  return (
    <section className="aa-section">
      <h2>People</h2>
      <div className="aa-toolbar" style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
        <input autoFocus placeholder="Search name, e-mail or ID…" value={q} onChange={(e) => setQ(e.target.value)} style={{ minWidth: 240 }} />
        <select value={role} onChange={(e) => setRole(e.target.value)}>
          <option value="">Everyone</option><option value="doctor">Doctors</option><option value="instructor">TAs</option><option value="student">Students</option>
        </select>
        <select value={act} onChange={(e) => setAct(e.target.value)}>
          <option value="">Any activation</option><option value="true">Activated</option><option value="false">Not activated</option>
        </select>
      </div>
      {err && <p className="aa-error">{err}</p>}
      {!data ? <LoadingSkeleton /> : (<>
        <p className="muted">{data.total} found{data.total > data.people.length ? ` (showing ${data.people.length} — refine the search)` : ""}</p>
        <DataTable exportName="people" rowKey={(r) => r.user_id} rows={data.people} columns={[
          { key: "name", header: "Name", sortValue: (r) => r.name, render: (r) => <><button type="button" className="link-button" onClick={() => open(r)}><strong>{r.name}</strong></button><div className="muted">{r.email}</div></> },
          { key: "role", header: "Role", render: (r) => ROLE[r.role] || r.role },
          { key: "id", header: "ID", render: (r) => r.student_number || r.staff_id || "—" },
          { key: "department", header: "Department", render: (r) => r.department || "—" },
          { key: "activated", header: "Account", render: (r) => (r.activated ? "Activated" : "Not activated") },
          { key: "code", header: "", sortable: false, render: (r) => <button type="button" className="link-button" onClick={() => setCodeFor(r)}>Activation code</button> },
        ]} />
      </>)}
      {codeFor && <ActivationCodeModal person={codeFor} onClose={() => setCodeFor(null)} onDone={() => setTick((n) => n + 1)} />}
      {studentId != null && <StudentProfile id={studentId} onClose={() => setStudentId(null)} />}
      {staff && (
        <div className="aa-modal-backdrop" role="dialog" aria-modal="true" onClick={() => setStaff(null)}>
          <div className="aa-modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 520 }}>
            <h3>{staff.title ? `${staff.title} ` : ""}{staff.name}</h3>
            <p className="muted">{ROLE[staff.role]} · {staff.email}{staff.phone ? ` · ${staff.phone}` : ""}</p>
            <p>{staff.department || "—"}{staff.specialization ? ` · ${staff.specialization}` : ""} · {staff.activated ? "Activated" : "Not activated"}</p>
            <p><strong>Courses:</strong> {staff.courses.length ? staff.courses.map((c) => c.code).join(", ") : "none"}</p>
            <p><strong>Doors allowed:</strong> {staff.doors_allowed} · <strong>Face ID:</strong> {staff.face?.status || "—"}</p>
            {staff.history.length > 0 && (<><h4>Recent activity</h4><ul>{staff.history.slice(0, 8).map((h, i) => <li key={i}>{String(h.when).slice(0, 16).replace("T", " ")} — {h.action} {h.what || ""}</li>)}</ul></>)}
            <button type="button" onClick={() => setStaff(null)}>Close</button>
          </div>
        </div>
      )}
    </section>
  );
}
