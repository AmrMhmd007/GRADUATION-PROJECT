import { useEffect, useState } from "react";
import { api } from "../../api/client";
import { LoadingSkeleton } from "../../ui";

// One student in one place: details, courses (with the reason if a request was rejected), attendance, and the
// latest recorded actions about the account.
export default function StudentProfile({ id, onClose }) {
  const [p, setP] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { api.studentProfile(id).then(setP).catch((e) => setErr(e.message)); }, [id]);
  useEffect(() => {
    const k = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", k);
    return () => document.removeEventListener("keydown", k);
  }, [onClose]);
  const ago = (iso) => (iso ? new Date(String(iso).endsWith("Z") ? iso : iso + "Z").toLocaleString() : "");
  return (
    <div role="dialog" aria-modal="true" aria-label="Student profile" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
      style={{ position: "fixed", inset: 0, background: "rgba(0,0,0,.45)", display: "grid", placeItems: "center", zIndex: 85 }}>
      <div className="ph-card" style={{ maxWidth: 720, width: "95%", maxHeight: "88vh", overflow: "auto", background: "var(--bg-surface)" }}>
        <div className="ph-card-head"><h3>{p ? p.name : "Student"}</h3><button type="button" className="secondary" style={{ margin: 0 }} onClick={onClose}>Close ✕</button></div>
        {err && <div className="form-error">{err}</div>}
        {!p && !err && <LoadingSkeleton rows={5} height={14} />}
        {p && (
          <>
            <p className="ph-small">{p.email} · ID {p.student_number || "—"} · Year {p.study_year || "—"}{p.student_group ? ` · Group ${p.student_group}` : ""} · {p.department || "no department"}</p>
            <p className="ph-small">Account: <strong>{p.status}</strong> · {p.activated ? "activated" : "not activated yet"}{p.face ? ` · Face ID: ${typeof p.face === "string" ? p.face : p.face.status || ""}` : ""}</p>

            <h4>Courses</h4>
            {p.courses.length === 0 ? <p className="muted">No course requests.</p> : (
              <table className="aa-data-table"><thead><tr><th>Course</th><th>Status</th><th>Note</th></tr></thead>
                <tbody>{p.courses.map((c) => <tr key={c.code}><td><strong>{c.code}</strong><div className="muted">{c.name}</div></td><td>{c.status}</td><td>{c.note || "—"}</td></tr>)}</tbody></table>
            )}

            <h4>Attendance</h4>
            {p.attendance.length === 0 ? <p className="muted">No finished lectures yet.</p> : (
              <table className="aa-data-table"><thead><tr><th>Course</th><th>Present</th><th>Late</th><th>Absent</th><th>Attended</th></tr></thead>
                <tbody>{p.attendance.map((a) => <tr key={a.course}><td><strong>{a.course}</strong></td><td>{a.present}</td><td>{a.late}</td><td>{a.absent}</td><td>{a.attended_percent == null ? "—" : `${a.attended_percent}%`}</td></tr>)}</tbody></table>
            )}

            <h4>Recent activity</h4>
            {p.history.length === 0 ? <p className="muted">Nothing recorded.</p> : (
              <ul className="ph-small" style={{ margin: 0, paddingInlineStart: 18 }}>
                {p.history.map((h, i) => <li key={i}><span className="muted">{ago(h.when)}</span> — {h.who || "system"}: {h.action} {h.what || ""}{h.note ? ` (${h.note})` : ""}</li>)}
              </ul>
            )}
          </>
        )}
      </div>
    </div>
  );
}
