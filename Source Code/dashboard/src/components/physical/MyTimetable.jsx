import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { Timeline } from "../academic/TimetableEditor";
import { DAYS, emptyRow, rowsFromServer, toPayload, validateRows, overlapWarnings } from "../academic/timetableModel";

const STATUS = { pending: "Waiting for admin approval", approved: "Approved", rejected: "Rejected", cancelled: "Replaced" };

// A Doctor/TA builds their own weekly timetable (day, room, from-to, course) and sends it to an admin.
// Nothing opens a door until an admin approves; the approved timetable is what the door uses.
export default function MyTimetable() {
  const [data, setData] = useState(null);
  const [rows, setRows] = useState([]);
  const [note, setNote] = useState("");
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [ok, setOk] = useState(null);

  async function load() {
    try {
      const d = await api.myTimetableRequests();
      setData(d);
      setRows(rowsFromServer(d.approved.entries));
      setErr(null);
    } catch (e) { setErr(e.message || "Could not load your timetable"); }
  }
  useEffect(() => {
    let live = true;
    api.myTimetableRequests().then((d) => { if (live) { setData(d); setRows(rowsFromServer(d.approved.entries)); } })
      .catch((e) => { if (live) setErr(e.message || "Could not load your timetable"); });
    return () => { live = false; };
  }, []);

  const errors = useMemo(() => validateRows(rows), [rows]);
  const warnings = useMemo(() => overlapWarnings(rows), [rows]);
  const pending = data?.requests.find((r) => r.status === "pending");
  const last = data?.requests.find((r) => r.status !== "pending" && r.status !== "cancelled");
  const edit = (key, patch) => { setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r))); setOk(null); };
  const add = () => setRows((rs) => {
    const l = rs[rs.length - 1];
    return [...rs, emptyRow(l ? { day_of_week: l.day_of_week, door_id: l.door_id, course_id: l.course_id }
                              : { door_id: data?.rooms.length === 1 ? String(data.rooms[0].door_id) : "" })];
  });

  async function send() {
    setBusy(true); setErr(null); setOk(null);
    try {
      await api.submitTimetableRequest({ ...toPayload(rows), note: note || null });
      setOk("Sent. An admin will review it; you will see the result here.");
      setOpen(false);
      await load();
    } catch (e) { setErr(e.message || "Could not send"); } finally { setBusy(false); }
  }
  async function cancel() {
    try { await api.cancelTimetableRequest(pending.request_id); await load(); } catch (e) { setErr(e.message); }
  }

  if (!data) return err ? <div className="form-error">{err}</div> : null;
  const approved = data.approved.entries;
  return (
    <section className="ph-card tt-section" aria-labelledby="mytt-h">
      <div className="ph-card-head">
        <h3 id="mytt-h">My timetable &amp; room access</h3>
        {pending && <span className="ph-pill" data-state="WARNING">{STATUS.pending}</span>}
      </div>
      <p className="ph-small muted">
        Add your lectures with their rooms and times, then send them to an admin. After approval your face opens each room
        only during its time ({data.approved.timezone}).
      </p>
      {err && <div className="form-error">{err}</div>}
      {ok && <div className="tt-ok">{ok}</div>}
      {last && last.status === "rejected" && (
        <div className="form-error">Your last request was rejected{last.decision_note ? `: ${last.decision_note}` : "."}</div>
      )}
      <Timeline rows={rowsFromServer(approved)} doors={data.rooms} />
      {approved.length === 0 && <p className="muted">No approved timetable yet.</p>}
      {!open && (
        <div className="tt-actions">
          <button type="button" className="btn btn-primary" onClick={() => setOpen(true)}>
            {approved.length ? "Propose changes" : "Add my timetable"}
          </button>
          {pending && <button type="button" className="btn btn-ghost" onClick={cancel}>Cancel pending request</button>}
        </div>
      )}
      {open && (
        <>
          <div className="tt-rows">
            {rows.length === 0 && <p className="muted">No slots yet. Click &ldquo;Add slot&rdquo;.</p>}
            {rows.map((r, i) => (
              <div className="tt-row" key={r.key}>
                <span className="tt-n">{i + 1}</span>
                <select aria-label="Day" value={r.day_of_week} onChange={(e) => edit(r.key, { day_of_week: Number(e.target.value) })}>
                  {DAYS.map((d, k) => <option key={d} value={k}>{d}</option>)}
                </select>
                <select aria-label="Room" value={r.door_id} onChange={(e) => edit(r.key, { door_id: e.target.value })}>
                  <option value="">Room&hellip;</option>
                  {data.rooms.map((d) => <option key={d.door_id} value={d.door_id}>{d.code} &mdash; {d.name}</option>)}
                </select>
                <input type="time" step="300" aria-label="From" value={r.start_time} onChange={(e) => edit(r.key, { start_time: e.target.value })} />
                <input type="time" step="300" aria-label="To" value={r.end_time} onChange={(e) => edit(r.key, { end_time: e.target.value })} />
                <select aria-label="Course (optional)" value={r.course_id} onChange={(e) => edit(r.key, { course_id: e.target.value })}>
                  <option value="">Course (optional)</option>
                  {data.courses.map((c) => <option key={c.course_id} value={c.course_id}>{c.code} — {c.name}</option>)}
                </select>
                <button type="button" className="btn btn-ghost" onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}>Remove</button>
              </div>
            ))}
          </div>
          <input className="tt-note" placeholder="Note for the admin (optional)" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
          {errors.length > 0 && <div className="form-error">{errors.map((m) => <div key={m}>{m}</div>)}</div>}
          {warnings.length > 0 && <div className="muted">Note, overlapping slots: {warnings.join("; ")}</div>}
          <div className="tt-actions">
            <button type="button" className="btn" onClick={add}>Add slot</button>
            <button type="button" className="btn btn-primary" disabled={busy || errors.length > 0 || rows.length === 0} onClick={send}>
              {busy ? "Sending…" : "Send for approval"}
            </button>
            <button type="button" className="btn btn-ghost" onClick={() => { setOpen(false); load(); }}>Cancel</button>
          </div>
        </>
      )}
    </section>
  );
}
