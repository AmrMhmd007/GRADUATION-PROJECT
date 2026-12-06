import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import {
  DAYS, emptyRow, fmt, layoutDay, overlapWarnings, rowsFromServer, toPayload, validateRows,
} from "./timetableModel";

const START = 7 * 60, END = 21 * 60, SPAN = END - START;
const COLORS = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#dc2626"];

function Timeline({ rows, doors }) {
  const color = (doorId) => COLORS[Math.abs(Number(doorId) || 0) % COLORS.length];
  const code = (id) => doors.find((d) => String(d.door_id) === String(id))?.code || "?";
  const hours = [];
  for (let h = START / 60; h <= END / 60; h += 2) hours.push(h);
  return (
    <div className="tt-timeline" role="img" aria-label="Weekly timeline of access times">
      <div className="tt-axis">
        {hours.map((h) => <span key={h} style={{ left: `${((h * 60 - START) / SPAN) * 100}%` }}>{String(h).padStart(2, "0")}:00</span>)}
      </div>
      {DAYS.map((name, d) => {
        const { items, lanes } = layoutDay(rows, d);
        return (
          <div className="tt-day" key={name}>
            <div className="tt-day-label">{name.slice(0, 3)}</div>
            <div className="tt-track" style={{ height: lanes * 26 + 6 }}>
              {items.map((it) => {
                const s = Math.max(it.s, START), e = Math.min(it.e, END);
                if (e <= s) return null;
                return (
                  <div key={it.key} className="tt-block" title={`${code(it.door_id)} ${fmt(it.s)}-${fmt(it.e)}`}
                       style={{ left: `${((s - START) / SPAN) * 100}%`, width: `${((e - s) / SPAN) * 100}%`, top: 3 + it.lane * 26, background: color(it.door_id) }}>
                    {code(it.door_id)} {fmt(it.s)}-{fmt(it.e)}
                  </div>
                );
              })}
            </div>
          </div>
        );
      })}
    </div>
  );
}

export default function TimetableEditor({ staff }) {
  const [doors, setDoors] = useState([]);
  const [rows, setRows] = useState([]);
  const [tz, setTz] = useState("");
  const [validFrom, setValidFrom] = useState("");
  const [validUntil, setValidUntil] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [ok, setOk] = useState(null);
  const [dirty, setDirty] = useState(false);
  const courses = staff.assigned_courses || [];

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [t, d] = await Promise.all([api.getTimetable(staff.user_id), api.listDoors()]);
        if (!alive) return;
        setDoors(Array.isArray(d) ? d : d.items || []);
        setRows(rowsFromServer(t.entries));
        setTz(t.timezone);
        setValidFrom(t.valid_from ? t.valid_from.slice(0, 10) : "");
        setValidUntil(t.valid_until ? t.valid_until.slice(0, 10) : "");
      } catch (e) {
        if (alive) setErr(e.message || "Could not load the timetable");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [staff.user_id]);

  const errors = useMemo(() => validateRows(rows), [rows]);
  const warnings = useMemo(() => overlapWarnings(rows), [rows]);

  const edit = (key, patch) => { setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r))); setDirty(true); setOk(null); };
  const add = () => { setRows((rs) => [...rs, emptyRow(rs.length ? { day_of_week: rs[rs.length - 1].day_of_week, door_id: rs[rs.length - 1].door_id } : {})]); setDirty(true); setOk(null); };
  const remove = (key) => { setRows((rs) => rs.filter((r) => r.key !== key)); setDirty(true); setOk(null); };

  async function save() {
    if (errors.length) return;
    setBusy(true); setErr(null); setOk(null);
    try {
      const body = toPayload(rows, validFrom ? `${validFrom}T00:00:00` : null, validUntil ? `${validUntil}T23:59:59` : null);
      const t = await api.saveTimetable(staff.user_id, body);
      setRows(rowsFromServer(t.entries));
      setDirty(false);
      setOk(`Saved ${t.entries.length} slot(s). The doctor can now open these rooms only during these times (${t.timezone}).`);
    } catch (e) {
      setErr(e.message || "Save failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="aa-profile-section tt-section">
      <h3>Weekly Timetable &rarr; Door Access</h3>
      <p className="muted">Add every lecture/lab with its room. Saving gives access to each room only during its time{tz ? ` (${tz} time)` : ""}.</p>
      {loading && <p className="muted">Loading&hellip;</p>}
      {err && <div className="form-error">{err}</div>}
      {!loading && (
        <>
          <Timeline rows={rows} doors={doors} />
          <div className="tt-rows">
            {rows.length === 0 && <p className="muted">No slots yet. Click &ldquo;Add slot&rdquo;.</p>}
            {rows.map((r, i) => (
              <div className="tt-row" key={r.key}>
                <span className="tt-n">{i + 1}</span>
                <select aria-label="Day" value={r.day_of_week} onChange={(e) => edit(r.key, { day_of_week: Number(e.target.value) })}>
                  {DAYS.map((d, k) => <option key={d} value={k}>{d}</option>)}
                </select>
                <select aria-label="Room / door" value={r.door_id} onChange={(e) => edit(r.key, { door_id: e.target.value })}>
                  <option value="">Room / door&hellip;</option>
                  {doors.map((d) => <option key={d.door_id} value={d.door_id}>{d.code} &mdash; {d.name}</option>)}
                </select>
                <input type="time" aria-label="From" value={r.start_time} onChange={(e) => edit(r.key, { start_time: e.target.value })} />
                <input type="time" aria-label="To" value={r.end_time} onChange={(e) => edit(r.key, { end_time: e.target.value })} />
                <select aria-label="Course (optional)" value={r.course_id} onChange={(e) => edit(r.key, { course_id: e.target.value })}>
                  <option value="">Course (optional)</option>
                  {courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.code}</option>)}
                </select>
                <button type="button" className="btn btn-ghost" onClick={() => remove(r.key)} aria-label={`Remove slot ${i + 1}`}>Remove</button>
              </div>
            ))}
          </div>
          <div className="tt-range">
            <label>Valid from <input type="date" value={validFrom} onChange={(e) => { setValidFrom(e.target.value); setDirty(true); }} /></label>
            <label>until <input type="date" value={validUntil} onChange={(e) => { setValidUntil(e.target.value); setDirty(true); }} /></label>
            <span className="muted">(optional, e.g. semester dates)</span>
          </div>
          {errors.length > 0 && <div className="form-error">{errors.map((m) => <div key={m}>{m}</div>)}</div>}
          {warnings.length > 0 && <div className="muted">Note, overlapping slots: {warnings.join("; ")}</div>}
          {ok && <div className="tt-ok">{ok}</div>}
          <div className="tt-actions">
            <button type="button" className="btn" onClick={add}>Add slot</button>
            <button type="button" className="btn btn-primary" disabled={busy || !dirty || errors.length > 0} onClick={save}>
              {busy ? "Saving…" : "Save timetable"}
            </button>
          </div>
        </>
      )}
    </section>
  );
}
