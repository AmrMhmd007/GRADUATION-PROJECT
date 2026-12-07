import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Card, MetricCard, LoadingSkeleton } from "../ui";

// The admin's "where do I start / what is next" card + live campus numbers. The checklist is computed on the server
// from real data, so a step turns green only when its result exists (e.g. timetable uploaded, accounts activated).
export default function SetupChecklist({ onGo }) {
  const [o, setO] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let live = true;
    const load = () => api.adminOverview().then((d) => { if (live) { setO(d); setErr(null); } }).catch((e) => { if (live) setErr(e.message); });
    load();
    const id = setInterval(load, 30000);
    return () => { live = false; clearInterval(id); };
  }, []);
  if (err) return <div className="form-error" style={{ marginBottom: 12 }}>{err}</div>;
  if (!o) return <div style={{ marginBottom: 14 }}><LoadingSkeleton rows={4} height={16} /></div>;
  const done = o.steps.filter((s) => s.done).length;
  const next = o.steps.find((s) => !s.done);
  return (
    <div style={{ marginBottom: 16 }}>
      <div className="home-kpis">
        <MetricCard icon="users" label="Students" value={o.students} sub={`${o.doctors} doctors · ${o.tas} TAs`} onClick={() => onGo("academic:students")} />
        <MetricCard icon="cap" label="Courses" value={o.courses} sub={`${o.classes} weekly classes · ${o.departments} departments`} onClick={() => onGo("academic:courses")} />
        <MetricCard icon="building" label="Buildings / doors" value={`${o.buildings} / ${o.doors}`} onClick={() => onGo("security")} />
        <MetricCard icon="check" label="Attendance (7 days)" value={o.attendance_rate_week == null ? null : `${o.attendance_rate_week}%`}
          unavailableReason="No finished lectures yet" sub={`${o.sessions_week} lecture(s)`} tone={o.attendance_rate_week == null ? undefined : o.attendance_rate_week >= 75 ? "ok" : "warn"} />
      </div>
      {!o.setup_done && (
        <Card title={`Getting the system ready — ${done} of ${o.steps.length} done`} icon="check" dense>
          <div aria-hidden style={{ height: 6, borderRadius: 3, background: "var(--border)", margin: "2px 0 10px" }}>
            <div style={{ width: `${(done / o.steps.length) * 100}%`, height: "100%", borderRadius: 3, background: "var(--ok)", transition: "width .3s" }} />
          </div>
          <ol style={{ listStyle: "none", margin: 0, padding: 0 }}>
            {o.steps.map((s, i) => (
              <li key={s.key} style={{ display: "flex", alignItems: "center", gap: 10, padding: "6px 0", opacity: s.done || s === next ? 1 : 0.6 }}>
                <span aria-hidden style={{ width: 24, height: 24, borderRadius: 12, display: "grid", placeItems: "center", fontWeight: 700, fontSize: 12,
                  background: s.done ? "var(--ok)" : s === next ? "var(--accent)" : "var(--bg-sunken)", color: s.done || s === next ? "var(--text-inverse)" : "var(--muted)" }}>{s.done ? "✓" : i + 1}</span>
                <span style={{ flex: 1 }}><strong>{s.title}</strong><div className="ph-small muted">{s.detail}</div></span>
                {!s.done && <button type="button" className={s === next ? "" : "secondary"} onClick={() => onGo(s.go)}>{s === next ? "Do this next" : "Open"}</button>}
              </li>
            ))}
          </ol>
        </Card>
      )}
    </div>
  );
}
