import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useToast, LoadingSkeleton, DataTable } from "../../ui";
import { useT } from "../../i18n";

// Everything that is waiting for an administrator, in one place: course-registration requests (approve / reject in
// one click), students waiting at a door for a lecturer, password-reset requests, and accounts that were created or
// imported but not activated yet.
function Section({ title, count, hint, children }) {
  const { t } = useT();
  return (
    <section className="ph-card" style={{ marginBottom: 14 }}>
      <div className="ph-card-head">
        <h3>{t(title)}</h3>
        <span className="ph-pill" data-state={count ? "WARNING" : "HEALTHY"}>{count ? t("{n} waiting", { n: count }) : t("All clear")}</span>
      </div>
      {hint && <p className="ph-small muted" style={{ margin: "4px 0 8px" }}>{t(hint)}</p>}
      {count ? children : null}
    </section>
  );
}

const ago = (iso) => {
  if (!iso) return "";
  const m = Math.max(0, Math.round((Date.now() - new Date(String(iso).endsWith("Z") ? iso : iso + "Z").getTime()) / 60000));
  return m < 1 ? "just now" : m < 60 ? `${m} min ago` : m < 1440 ? `${Math.round(m / 60)} h ago` : `${Math.round(m / 1440)} d ago`;
};

export default function AdminInbox({ onOpenStudents, onOpenStaff, onChanged }) {
  const toast = useToast();
  const { t } = useT();
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);

  const load = useCallback(async () => {
    try { const d = await api.adminInbox(); setData(d); setErr(null); onChanged?.(d.total); } catch (e) { setErr(e.message); }
  }, [onChanged]);
  useEffect(() => { load(); const id = setInterval(load, 20000); return () => clearInterval(id); }, [load]);

  async function run(key, fn, okMsg) {
    setBusy(key);
    try { await fn(); await load(); if (okMsg) toast.push(okMsg, "ok"); } catch (e) { setErr(e.message); } finally { setBusy(null); }
  }

  if (!data) return <div className="aa-section"><h2 className="aa-title">{t("Inbox")}</h2>{err ? <div className="form-error">{err}</div> : <LoadingSkeleton rows={5} height={16} />}</div>;
  const c = data.counts;
  return (
    <div className="aa-section" style={{ maxWidth: 980 }}>
      <div className="aa-section-header">
        <div>
          <h2 className="aa-title">{t("Inbox")}</h2>
          <p className="aa-subtitle">{data.total ? t("{n} item(s) need your attention.", { n: data.total }) : t("Nothing is waiting for you.")}</p>
        </div>
      </div>
      {err && <div className="form-error">{err}</div>}

      <Section title="Course registration requests" count={c.enrollments} hint="Students asking to register. Approving puts the course in their timetable and starts recording attendance.">
        <DataTable searchable pageSize={15} rowKey={(r) => r.student_id}
          columns={[
            { key: "name", header: t("Student"), sortValue: (r) => r.name, render: (r) => <><strong>{r.name}</strong><div className="muted">{r.student_number || "no ID"}</div></> },
            { key: "study_year", header: t("Year"), sortValue: (r) => r.study_year ?? 0, render: (r) => r.study_year ?? "—" },
            { key: "courses", header: t("Courses"), sortValue: (r) => r.courses.join(", "), render: (r) => r.courses.join(", ") },
            { key: "requested_at", header: t("Asked"), sortValue: (r) => r.requested_at || "", render: (r) => ago(r.requested_at) },
            { key: "act", header: "", sortable: false, render: (s) => (
              <span style={{ whiteSpace: "nowrap" }}>
                <button type="button" disabled={busy === s.student_id} onClick={() => run(s.student_id, () => api.bulkDecideEnrollments(s.enrollment_ids, "approved"), `Approved ${s.courses.length} course(s) for ${s.name}`)}>{t("Approve all")}</button>{" "}
                <button type="button" className="secondary" disabled={busy === s.student_id} onClick={() => run(s.student_id, () => api.bulkDecideEnrollments(s.enrollment_ids, "rejected"), `Rejected the requests of ${s.name}`)}>{t("Reject all")}</button>
              </span>) },
          ]}
          rows={data.enrollments} />
      </Section>

      <Section title="Students waiting at a door" count={c.waiting} hint="A student showed their face but the lecturer has not opened the room yet.">
        <ul style={{ listStyle: "none", padding: 0, margin: 0 }}>
          {data.waiting_students.map((w) => (
            <li key={w.alert_id} style={{ display: "flex", gap: 8, alignItems: "center", padding: "4px 0" }}>
              <span style={{ flex: 1 }}><strong>{w.student}</strong> at {w.door} <span className="muted">· {ago(w.alert_time)}</span></span>
              <button type="button" className="secondary" disabled={busy === `w${w.alert_id}`} onClick={() => run(`w${w.alert_id}`, () => api.resolveAlert(w.alert_id), t("Dismissed"))}>{t("Dismiss")}</button>
            </li>
          ))}
        </ul>
      </Section>

      <Section title="Password reset requests" count={c.password_resets} hint="Review them from the account menu (top right) → Password requests.">
        <ul style={{ margin: 0 }}>{data.password_resets.map((r) => <li key={r.request_id}>{r.name} <span className="muted">{r.email} · {ago(r.requested_at)}</span></li>)}</ul>
      </Section>

      <Section title="Accounts not activated yet" count={c.not_activated} hint="Created or imported, but the person has not used “Activate your account” yet. Send them their e-mail and activation code.">
        <DataTable searchable pageSize={15} rowKey={(r) => r.user_id}
          columns={[
            { key: "name", header: t("Name") },
            { key: "email", header: t("E-mail") },
            { key: "role", header: t("Role"), sortValue: (u) => u.role, render: (u) => (u.role === "student" ? t("Student") : u.role === "doctor" ? t("Doctor") : t("TA")) },
            { key: "created_at", header: t("Created"), sortValue: (u) => u.created_at || "", render: (u) => ago(u.created_at) },
          ]}
          rows={data.not_activated} />
        {c.not_activated > data.not_activated.length && <p className="ph-small muted">Showing the newest {data.not_activated.length} of {c.not_activated}.</p>}
      </Section>
    </div>
  );
}
