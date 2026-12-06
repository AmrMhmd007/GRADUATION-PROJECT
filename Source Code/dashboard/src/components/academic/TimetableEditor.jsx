import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import {
  DAYS, emptyRow, fmt, fmt12, layoutDay, overlapWarnings, rowsFromServer, toPayload, validateRows,
} from "./timetableModel";

const START = 7 * 60, END = 21 * 60, SPAN = END - START;
const COLORS = ["#2563eb", "#059669", "#d97706", "#7c3aed", "#db2777", "#0891b2", "#65a30d", "#dc2626"];

export function Timeline({ rows, doors }) {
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
                  <div key={it.key} className="tt-block" title={`${code(it.door_id)} ${fmt12(fmt(it.s))}-${fmt12(fmt(it.e))}`}
                       style={{ left: `${((s - START) / SPAN) * 100}%`, width: `${((e - s) / SPAN) * 100}%`, top: 3 + it.lane * 26, background: color(it.door_id) }}>
                    {code(it.door_id)} {fmt12(fmt(it.s))}-{fmt12(fmt(it.e))}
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
  const [permanent, setPermanent] = useState([]);
  const [allCourses, setAllCourses] = useState([]);
  const assignedIds = useMemo(() => new Set((staff.assigned_courses || []).map((c) => String(c.course_id))), [staff]);
  const assigned = allCourses.filter((c) => assignedIds.has(String(c.course_id)));
  const others = allCourses.filter((c) => !assignedIds.has(String(c.course_id)));

  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const [t, d, cs] = await Promise.all([
          api.getTimetable(staff.user_id), api.listDoors(),
          api.listCourses(staff.department_id ? { departmentId: staff.department_id } : undefined).catch(() => []),
        ]);
        if (!alive) return;
        const doorList = Array.isArray(d) ? d : d.items || [];
        setDoors(doorList);
        setAllCourses(Array.isArray(cs) ? cs : cs.items || []);
        setRows(rowsFromServer(t.entries));
        setTz(t.timezone);
        setPermanent(t.permanent_access || []);
        setValidFrom(t.valid_from ? t.valid_from.slice(0, 10) : "");
        setValidUntil(t.valid_until ? t.valid_until.slice(0, 10) : "");
      } catch (e) {
        if (alive) setErr(e.message || "Could not load the timetable");
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => { alive = false; };
  }, [staff.user_id, staff.department_id]);

  const errors = useMemo(() => validateRows(rows), [rows]);
  const warnings = useMemo(() => overlapWarnings(rows), [rows]);

  const edit = (key, patch) => { setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r))); setDirty(true); setOk(null); };
  const add = () => {
    setRows((rs) => {
      const last = rs[rs.length - 1];
      const base = last ? { day_of_week: last.day_of_week, door_id: last.door_id, course_id: last.course_id }
                        : { door_id: doors.length === 1 ? String(doors[0].door_id) : "" };
      return [...rs, emptyRow(base)];
    });
    setDirty(true); setOk(null);
  };
  const duplicate = (r) => { setRows((rs) => [...rs, emptyRow({ ...r, key: undefined, day_of_week: (Number(r.day_of_week) + 1) % 7 })]); setDirty(true); setOk(null); };
  const remove = (key) => { setRows((rs) => rs.filter((r) => r.key !== key)); setDirty(true); setOk(null); };

  async function removePermanent(a) {
    if (!window.confirm(`Remove permanent access to ${a.door_code}? ${staff.name} will then be able to open it only during the timetable.`)) return;
    try {
      await api.removeDoorAssignment(staff.user_id, a.assignment_id);
      setPermanent((p) => p.filter((x) => x.assignment_id !== a.assignment_id));
    } catch (e) { setErr(e.message || "Could not remove the permanent access"); }
  }

  async function save() {
    if (errors.length) return;
    setBusy(true); setErr(null); setOk(null);
    try {
      // A course picked from "Other courses" gets assigned to this Doctor/TA first (so the course shows their name).
      const toAssign = [...new Set(rows.filter((r) => r.course_id && !assignedIds.has(String(r.course_id))).map((r) => r.course_id))];
      for (const cid of toAssign) await api.assignStaffToCourse(Number(cid), staff.user_id);
      const body = toPayload(rows, validFrom ? `${validFrom}T00:00:00` : null, validUntil ? `${validUntil}T23:59:59` : null);
      const t = await api.saveTimetable(staff.user_id, body);
      setRows(rowsFromServer(t.entries));
      setPermanent(t.permanent_access || []);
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
          {permanent.length > 0 && (
            <div className="tt-warn" role="alert">
              <strong>Permanent access overrides the timetable.</strong> {staff.name} can open these doors at ANY time:
              {permanent.map((a) => (
                <span key={a.assignment_id} className="tt-perm">
                  {a.door_code}
                  <button type="button" className="btn btn-ghost" onClick={() => removePermanent(a)}>Make timetable-only</button>
                </span>
              ))}
            </div>
          )}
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
                <input type="time" step="300" aria-label="From" value={r.start_time} onChange={(e) => edit(r.key, { start_time: e.target.value })} />
                <input type="time" step="300" aria-label="To" value={r.end_time} onChange={(e) => edit(r.key, { end_time: e.target.value })} />
                <select aria-label="Course (optional)" value={r.course_id} onChange={(e) => edit(r.key, { course_id: e.target.value })}>
                  <option value="">Course (optional)</option>
                  {assigned.length > 0 && <optgroup label="Courses of this person">
                    {assigned.map((c) => <option key={c.course_id} value={c.course_id}>{c.code} — {c.name}</option>)}
                  </optgroup>}
                  {others.length > 0 && <optgroup label="Other courses (assigned to them on save)">
                    {others.map((c) => <option key={c.course_id} value={c.course_id}>{c.code} — {c.name}</option>)}
                  </optgroup>}
                </select>
                <button type="button" className="btn btn-ghost" onClick={() => duplicate(r)} title="Copy this slot to the next day">Copy &rarr; next day</button>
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
