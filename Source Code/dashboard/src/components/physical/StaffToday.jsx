import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import FaceIdCard from "./FaceIdCard";
import AttendanceReports from "./AttendanceReports";
import LiveAttendance from "./LiveAttendance";
import MyTimetable from "./MyTimetable";
import WeeklyGrid from "../WeeklyGrid";
import { fmt12 } from "../academic/timetableModel";
import { HealthPill, Sparkline, SourceBadge } from "./Badges";
import { useT } from "../../i18n";
import { fmtTime, parseUtc } from "./util";

function ClassCard({ c }) {
  const [hist, setHist] = useState([]);
  useEffect(() => {
    if (!c.in_progress || c.zone_id == null) return undefined;
    let live = true;
    const load = () => api.occupancyZone(c.zone_id, 3).then((r) => live && setHist(r.history)).catch(() => {});
    load();
    const id = setInterval(load, 30000);
    return () => { live = false; clearInterval(id); };
  }, [c.zone_id, c.in_progress]);

  const occ = c.occupancy;
  const unavailable = c.in_progress && (!occ || occ.state === "UNAVAILABLE");
  return (
    <article className="ph-card ph-class" data-active={c.in_progress}>
      <div className="ph-card-head">
        <h3>{c.course_code || "Class"}{c.course_name ? ` — ${c.course_name}` : ""}</h3>
        {c.in_progress && <span className="ph-pill" data-state="HEALTHY">CLASS IN PROGRESS</span>}
      </div>
      <p className="ph-small">{c.room || "Room not linked"} · {fmt12(c.start)}–{fmt12(c.end)}</p>
      {c.in_progress && (
        <>
          {unavailable ? (
            <p className="ph-count-unavailable" role="status">Occupancy unavailable{occ?.reason ? ` — ${occ.reason}` : ""}</p>
          ) : (
            <p className="ph-count" aria-live="polite">
              <strong>{occ.count}</strong>
              {occ.capacity != null && <span> / {occ.capacity}</span>} people
            </p>
          )}
          <p className="ph-small muted">
            Last updated {occ?.last_updated ? fmtTime(occ.last_updated) : "—"} · Sensor {c.sensor_health || "UNKNOWN"}
            {occ?.source && <> · <SourceBadge source={occ.source} /></>}
          </p>
          <Sparkline
            label="People count over the last 3 hours"
            points={hist.map((h) => ({ t: parseUtc(h.recorded_at).getTime(), v: h.count }))}
          />
        </>
      )}
    </article>
  );
}

function FaultRow({ f, onChange }) {
  const [busy, setBusy] = useState(false);
  async function act(action) {
    setBusy(true);
    try { await api.deviceFaultAction(f.fault_id, action); } finally { setBusy(false); onChange(); }
  }
  return (
    <li className="ph-fault" data-severity={f.severity}>
      <div>
        <strong>{f.room}</strong> — {f.device} issue
        <div className="ph-small">{f.reason}{f.reported_issue ? " · Reported" : ""}</div>
      </div>
      <div className="ph-actions">
        <button type="button" className="secondary" disabled={busy} onClick={() => act("retry-check")}>Retry Check</button>
        <button type="button" className="secondary" disabled={busy || f.reported_issue} onClick={() => act("report")}>
          {f.reported_issue ? "Reported" : "Report Issue"}
        </button>
      </div>
    </li>
  );
}

const toMin = (hhmm) => { const m = String(hhmm || "").match(/(\d{1,2}):(\d{2})/); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };

function Tile({ label, value, sub, tone }) {
  return (
    <div className="ph-card" style={{ flex: "1 1 180px", borderTop: `3px solid ${tone === "live" ? "var(--ok)" : "var(--accent)"}` }}>
      <div className="ph-small muted">{label}</div>
      <div style={{ fontSize: 22, fontWeight: 700, margin: "2px 0" }}>{value}</div>
      {sub && <div className="ph-small">{sub}</div>}
    </div>
  );
}

// A doctor's / TA's landing screen: what is happening TODAY first (next class, rooms, live headcount), then the
// attendance sheets of finished lectures, then the weekly timetable and Face ID (collapsed once set up).
export default function StaffToday() {
  const { t, lang } = useT();
  const [classes, setClasses] = useState(null);
  const [faults, setFaults] = useState([]);
  const [face, setFace] = useState(null);
  const [reports, setReports] = useState(null);
  const [weekly, setWeekly] = useState([]);
  const [err, setErr] = useState(null);

  const [tick, setTick] = useState(0);
  const load = useCallback(() => setTick((n) => n + 1), []);
  useEffect(() => {
    let live = true;
    Promise.all([api.occupancyMyClasses(), api.deviceFaults(), api.faceMe().catch(() => null), api.listAttendanceReports().catch(() => null), api.myWeeklyClasses().catch(() => [])])
      .then(([c, f, fm, rep, wk]) => { if (live) { setClasses(c); setFaults(f); setFace(fm); setReports(rep); setWeekly(wk); setErr(null); } })
      .catch((e) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [tick]);
  useEffect(() => {
    const id = setInterval(() => setTick((n) => n + 1), 30000);
    return () => clearInterval(id);
  }, []);

  const now = new Date();
  const nowMin = now.getHours() * 60 + now.getMinutes();
  const list = classes || [];
  const live = list.find((c) => c.in_progress);
  const next = list.filter((c) => !c.in_progress && (toMin(c.start) ?? -1) > nowMin).sort((a, b) => toMin(a.start) - toMin(b.start))[0];
  const faceOk = face?.status === "ENROLLED";
  const todayStr = now.toLocaleDateString(lang === "ar" ? "ar-EG" : undefined, { weekday: "long", day: "numeric", month: "long" });
  const untilNext = next ? toMin(next.start) - nowMin : null;
  const todayReports = (reports || []).filter((r) => String(r.date || "").slice(0, 10) === `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`);

  return (
    <div className="ph-staff">
      {err && <div className="form-error">{err}</div>}
      <h2 className="aa-title" style={{ marginBottom: 2 }}>{t("Today")}</h2>
      <p className="aa-subtitle" style={{ marginTop: 0 }}>{todayStr}</p>

      {next && untilNext != null && untilNext <= 10 && (
        <div className="alert-banner" role="status" style={{ background: "var(--accent-soft)", borderColor: "var(--accent)", color: "var(--text)" }}>
          <strong>{t("Next class")} {untilNext <= 0 ? "now" : `in ${untilNext} min`}:</strong> {next.course_code || "Class"} · {next.room || "Room"} · {fmt12(next.start)}
        </div>
      )}

      {!faceOk && face && (
        <div className="alert-banner" role="status">
          <strong>{t("Set up your Face ID")}</strong> — {t("you need it to open your lecture rooms. It takes a minute (scroll to “Face ID” below).")}
        </div>
      )}

      <div style={{ display: "flex", gap: 12, flexWrap: "wrap", margin: "8px 0 14px" }}>
        <Tile label={t("Classes today")} value={list.length} sub={list.length ? `${list.filter((c) => !c.in_progress && (toMin(c.end) ?? 0) <= nowMin).length} ${t("finished")}` : t("None scheduled")} />
        {live
          ? <Tile tone="live" label={t("In progress now")} value={live.course_code || "Class"} sub={`${live.room || "Room"} · ends ${fmt12(live.end)}`} />
          : <Tile label={t("Next class")} value={next ? (next.course_code || "Class") : "—"}
                  sub={next ? `${next.room || "Room"} · ${fmt12(next.start)}${untilNext != null ? ` (in ${untilNext >= 60 ? `${Math.floor(untilNext / 60)} h ${untilNext % 60} min` : `${untilNext} min`})` : ""}` : t("Nothing more today")} />}
        <Tile label={t("Attendance sheets")} value={reports ? reports.length : "—"} sub={todayReports.length ? `${todayReports.length} ${t("from today")}` : t("Ready after each lecture")} />
      </div>

      <h3 className="ph-section-title">{t("Your classes today")}</h3>
      {classes && classes.length === 0 && <p className="muted">{t("No classes scheduled for you today.")}</p>}
      <div className="ph-grid">
        {list.map((c, i) => <ClassCard key={`${c.door_code}-${c.start}-${i}`} c={c} />)}
      </div>

      {faults.length > 0 && (
        <section className="ph-card" aria-labelledby="ph-faults-h" style={{ marginTop: 14 }}>
          <div className="ph-card-head"><h3 id="ph-faults-h">Room alerts</h3><HealthPill state="WARNING" /></div>
          <ul className="ph-fault-list">
            {faults.map((f) => <FaultRow key={f.fault_id} f={f} onChange={load} />)}
          </ul>
        </section>
      )}

      <LiveAttendance />

      <div style={{ marginTop: 14 }}><AttendanceReports /></div>

      {weekly.length > 0 && (
        <section className="ph-card" style={{ marginTop: 14 }}>
          <div className="ph-card-head"><h3>{t("My week")}</h3></div>
          <WeeklyGrid items={weekly.map((w) => ({ ...w, extra: w.group || "" }))} />
        </section>
      )}

      <details className="ph-card" style={{ marginTop: 14 }}>
        <summary><strong>{t("Room access request (timetable for the door)")}</strong></summary>
        <div style={{ marginTop: 10 }}><MyTimetable /></div>
      </details>

      <details className="ph-card" style={{ marginTop: 14 }} open={!faceOk}>
        <summary><strong>{t("Face ID")}</strong> <span className="ph-small muted">{faceOk ? t("set up") : t("not set up yet")}</span></summary>
        <div style={{ marginTop: 10 }}><FaceIdCard /></div>
      </details>
    </div>
  );
}
