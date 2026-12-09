import { useEffect, useState } from "react";
import { DataTable } from "../../ui/DataTable";
import { StatusBadge } from "../../ui/StatusBadge";
import { api } from "../../api/client";
import ConfirmDialog from "./ConfirmDialog";
import StudentProfile from "./StudentProfile";
import EnrollmentRequests from "./EnrollmentRequests";
import BulkImportPanel from "./BulkImportPanel";

const YEARS = [1, 2, 3, 4, 5, 6, 7];
const EMPTY = { name: "", email: "", student_number: "", student_group: "", password: "", faculty_id: "", department_id: "", study_year: "" };

// Students: a Face ID identity (no dashboard login) grouped by college,
// department and study year (batch). Same admin-scope rules as staff.
export default function StudentsManagement({ colleges, departments, onChanged }) {
  const [rows, setRows] = useState([]);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState(null);

  const [collegeFilter, setCollegeFilter] = useState("");
  const [deptFilter, setDeptFilter] = useState("");
  const [yearFilter, setYearFilter] = useState("");
  const [search, setSearch] = useState("");

  const [showAdd, setShowAdd] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [form, setForm] = useState(EMPTY);
  const [formErr, setFormErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editingId, setEditingId] = useState(null);

  const [confirmDelete, setConfirmDelete] = useState(null);
  const [sel, setSel] = useState(() => new Set());
  const [profileId, setProfileId] = useState(null);
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [codeFor, setCodeFor] = useState(null);

  async function issueCode(s) {
    try {
      const r = await api.issueActivationCodes([s.user_id], 7);
      const c = r.issued && r.issued[0];
      setCodeFor(c ? { name: s.name, email: s.email, code: c.code } : { name: s.name, none: true });
    } catch (e) { setErr(e.message || "Could not generate the code"); }
  }

  async function load() {
    setLoading(true);
    setErr(null);
    try {
      setRows(await api.listStudents({
        facultyId: collegeFilter || undefined, departmentId: deptFilter || undefined,
        studyYear: yearFilter || undefined, q: search.trim() || undefined,
      }));
    } catch (e) {
      setErr(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const t = setTimeout(load, search ? 250 : 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [collegeFilter, deptFilter, yearFilter, search]);

  const deptsFor = (facultyId) => departments.filter((d) => String(d.faculty_id) === String(facultyId));

  function startAdd() {
    setEditingId(null);
    setForm({ ...EMPTY, faculty_id: collegeFilter, department_id: deptFilter, study_year: yearFilter });
    setFormErr(null);
    setShowAdd(true);
  }

  function startEdit(s) {
    setEditingId(s.user_id);
    setForm({
      name: s.name, email: s.email, student_number: s.student_number || "",
      faculty_id: String(s.faculty_id || ""), department_id: String(s.department_id || ""),
      study_year: String(s.study_year || ""), student_group: s.student_group || "",
    });
    setFormErr(null);
    setShowAdd(true);
  }

  async function submit(e) {
    e.preventDefault();
    setFormErr(null);
    if (!form.name.trim() || !form.email.trim() || !form.student_number.trim()) {
      setFormErr("Name, email and student ID are required."); return;
    }
    if (!form.faculty_id || !form.department_id || !form.study_year) {
      setFormErr("Choose college, department and study year."); return;
    }
    if (!editingId && form.password.length < 8) { setFormErr("Initial password must be at least 8 characters."); return; }
    const body = {
      ...(editingId ? {} : { password: form.password }),
      name: form.name.trim(), email: form.email.trim(), student_number: form.student_number.trim(),
      faculty_id: Number(form.faculty_id), department_id: Number(form.department_id),
      study_year: Number(form.study_year), student_group: form.student_group.trim() || null,
    };
    setBusy(true);
    try {
      if (editingId) await api.updateStudent(editingId, body);
      else await api.createStudent(body);
      setShowAdd(false);
      setEditingId(null);
      setForm(EMPTY);
      await load();
      onChanged?.();
    } catch (e2) {
      setFormErr(e2.message);
    } finally {
      setBusy(false);
    }
  }

  async function bulkStatus(status) {
    if (!window.confirm(`${status === "active" ? "Activate" : "Deactivate"} ${sel.size} student(s)?`)) return;
    try { await api.bulkStudentStatus([...sel], status); setSel(new Set()); await load(); } catch (e) { setErr(e.message); }
  }
  async function toggleStatus(s) {
    try {
      await api.updateStudent(s.user_id, { status: s.status === "active" ? "inactive" : "active" });
      await load();
    } catch (e) {
      setErr(e.message);
    }
  }

  async function handleDelete(s) {
    setDeleteBusy(true);
    try {
      await api.deleteStudent(s.user_id);
      setConfirmDelete(null);
      await load();
      onChanged?.();
    } catch (e) {
      setErr(e.message);
      setConfirmDelete(null);
    } finally {
      setDeleteBusy(false);
    }
  }

  return (
    <div>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">Students</h2>
          <p className="aa-subtitle">
            Students by college, department and study year. They set up their own Face ID and register for
            courses from the student portal; you approve the registrations.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="secondary" type="button" onClick={() => setShowImport(true)}>Import from Excel</button>
          <button className="secondary" type="button" onClick={() => (showAdd ? setShowAdd(false) : startAdd())}>
            {showAdd ? "Cancel" : "+ Add Student"}
          </button>
        </div>
      </div>

      <EnrollmentRequests />

      {showImport && (
        <BulkImportPanel title="Import students from Excel" templatePath="/api/students/import/template"
          templateName="students-import-template.xlsx" upload={(f) => api.importStudents(f)}
          onDone={() => { load(); onChanged?.(); }} onClose={() => setShowImport(false)} />
      )}

      {showAdd && (
        <form className="aa-inline-form aa-inline-form-wide" onSubmit={submit} style={{ flexWrap: "wrap" }}>
          <input placeholder="Full name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <input placeholder="Email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
          <input placeholder="Student ID" value={form.student_number} style={{ maxWidth: 160 }}
                 onChange={(e) => setForm({ ...form, student_number: e.target.value })} />
          {!editingId && (
            <input placeholder="Initial password (min 8)" type="text" autoComplete="off" value={form.password} style={{ maxWidth: 200 }}
                   onChange={(e) => setForm({ ...form, password: e.target.value })} />
          )}
          <select value={form.faculty_id} onChange={(e) => setForm({ ...form, faculty_id: e.target.value, department_id: "" })}>
            <option value="">— College —</option>
            {colleges.map((c) => <option key={c.faculty_id} value={c.faculty_id}>{c.name}</option>)}
          </select>
          <select value={form.department_id} disabled={!form.faculty_id} onChange={(e) => setForm({ ...form, department_id: e.target.value })}>
            <option value="">— Department —</option>
            {deptsFor(form.faculty_id).map((d) => <option key={d.department_id} value={d.department_id}>{d.name}</option>)}
          </select>
          <select value={form.study_year} onChange={(e) => setForm({ ...form, study_year: e.target.value })}>
            <option value="">— Year —</option>
            {YEARS.map((y) => <option key={y} value={y}>Year {y}</option>)}
          </select>
          <input placeholder="Group (e.g. G3)" value={form.student_group} style={{ maxWidth: 120 }}
                 onChange={(e) => setForm({ ...form, student_group: e.target.value })} />
          <button type="submit" disabled={busy}>{busy ? "Saving…" : editingId ? "Save changes" : "Add student"}</button>
          {formErr && <div className="form-error" style={{ width: "100%" }}>{formErr}</div>}
        </form>
      )}

      <div className="aa-toolbar">
        <input className="aa-search" placeholder="Search by name, student ID or email…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <select value={collegeFilter} onChange={(e) => { setCollegeFilter(e.target.value); setDeptFilter(""); }}>
          <option value="">All colleges</option>
          {colleges.map((c) => <option key={c.faculty_id} value={c.faculty_id}>{c.name}</option>)}
        </select>
        <select value={deptFilter} onChange={(e) => setDeptFilter(e.target.value)} disabled={!collegeFilter}>
          <option value="">All departments</option>
          {deptsFor(collegeFilter).map((d) => <option key={d.department_id} value={d.department_id}>{d.name}</option>)}
        </select>
        <select value={yearFilter} onChange={(e) => setYearFilter(e.target.value)}>
          <option value="">All years</option>
          {YEARS.map((y) => <option key={y} value={y}>Year {y}</option>)}
        </select>
      </div>

      {err && <div className="form-error">{err}</div>}

      {loading ? (
        <p className="muted">Loading&hellip;</p>
      ) : rows.length === 0 ? (
        <p className="muted">No students match your search/filter.</p>
      ) : (
        <>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap", margin: "0 0 8px" }}>
          <span className="ph-small muted">{sel.size ? `${sel.size} selected` : "Tick students to act on several at once"}</span>
          <button type="button" className="secondary" disabled={!sel.size} onClick={() => bulkStatus("active")}>Activate selected</button>
          <button type="button" className="secondary" disabled={!sel.size} onClick={() => bulkStatus("inactive")}>Deactivate selected</button>
          {sel.size > 0 && <button type="button" className="link-button" onClick={() => setSel(new Set())}>Clear</button>}
        </div>
        <DataTable pageSize={25} exportName="students" rowKey={(s) => s.user_id}
          columns={[
            { key: "pick", header: <input type="checkbox" aria-label="Select all listed" checked={rows.length > 0 && rows.every((r) => sel.has(r.user_id))} onChange={(e) => setSel(e.target.checked ? new Set(rows.map((r) => r.user_id)) : new Set())} />, sortable: false, width: 36,
              render: (s) => <input type="checkbox" aria-label={`Select ${s.name}`} checked={sel.has(s.user_id)} onChange={() => setSel((o) => { const n = new Set(o); if (n.has(s.user_id)) n.delete(s.user_id); else n.add(s.user_id); return n; })} /> },
            { key: "name", header: "Student", sortValue: (s) => s.name, render: (s) => <><strong>{s.name}</strong><div className="muted">{s.email}</div></> },
            { key: "student_number", header: "ID", render: (s) => s.student_number || "—" },
            { key: "faculty_name", header: "College", render: (s) => s.faculty_name || "—" },
            { key: "department_name", header: "Department", render: (s) => s.department_name || "—" },
            { key: "study_year", header: "Year", sortValue: (s) => s.study_year ?? null, render: (s) => (s.study_year ? `Year ${s.study_year}` : "—") },
            { key: "student_group", header: "Group", render: (s) => s.student_group || "—" },
            { key: "status", header: "Status", render: (s) => <StatusBadge tone={s.status === "inactive" ? "bad" : "ok"}>{s.status === "inactive" ? "Inactive" : "Active"}</StatusBadge> },
            { key: "act", header: "", sortable: false, render: (s) => (
              <span className="aa-card-footer-actions">
                <button type="button" className="link-button" onClick={() => setProfileId(s.user_id)}>Profile</button>
                <button type="button" className="link-button" onClick={() => startEdit(s)}>Edit</button>
                {s.activated === false && <button type="button" className="link-button" onClick={() => issueCode(s)}>Activation code</button>}
                <button type="button" className="link-button" onClick={() => toggleStatus(s)}>{s.status === "active" ? "Deactivate" : "Activate"}</button>
                <button type="button" className="link-button aa-danger-text" onClick={() => setConfirmDelete(s)}>Delete</button>
              </span>) },
          ]}
          rows={rows} />
        </>
      )}

      {codeFor && (
        <div className="aa-modal-backdrop" role="dialog" aria-modal="true" onClick={() => setCodeFor(null)}>
          <div className="aa-modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 420 }}>
            <h3>Activation code</h3>
            {codeFor.none ? <p>{codeFor.name} is already activated (or outside your scope).</p> : (<>
              <p><strong>{codeFor.name}</strong><br /><span className="muted">{codeFor.email}</span></p>
              <p style={{ fontSize: 28, letterSpacing: 4, fontFamily: "monospace", margin: "12px 0" }}>{codeFor.code}</p>
              <p className="muted">Valid 7 days. The student opens the app → "Activate your account", enters the e-mail + this code, then chooses a password. Shown once.</p>
            </>)}
            <button type="button" onClick={() => setCodeFor(null)}>Close</button>
          </div>
        </div>
      )}
      {profileId != null && <StudentProfile id={profileId} onClose={() => setProfileId(null)} />}

      {confirmDelete && (
        <ConfirmDialog
          title={`Delete ${confirmDelete.name}?`}
          message="This removes the student and their Face ID data. Past door events are kept but no longer linked to them."
          confirmLabel="Delete"
          busy={deleteBusy}
          onConfirm={() => handleDelete(confirmDelete)}
          onCancel={() => setConfirmDelete(null)}
        />
      )}
    </div>
  );
}
