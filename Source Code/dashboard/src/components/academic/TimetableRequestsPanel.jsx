import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { DAYS } from "./timetableModel";

// Pending timetables proposed by Doctors/TAs. Approving turns them into their door access.
export default function TimetableRequestsPanel() {
  const [items, setItems] = useState([]);
  const [notes, setNotes] = useState({});
  const [busy, setBusy] = useState(null);
  const [err, setErr] = useState(null);

  const load = useCallback(async () => {
    try { setItems(await api.listTimetableRequests("pending")); setErr(null); } catch (e) { setErr(e.message); }
  }, []);
  useEffect(() => {
    let live = true;
    const pull = () => api.listTimetableRequests("pending").then((r) => { if (live) { setItems(r); setErr(null); } })
      .catch((e) => { if (live) setErr(e.message); });
    pull();
    const id = setInterval(pull, 20000);
    return () => { live = false; clearInterval(id); };
  }, []);

  async function decide(r, approve) {
    setBusy(r.request_id); setErr(null);
    try {
      await (approve ? api.approveTimetableRequest(r.request_id, notes[r.request_id]) : api.rejectTimetableRequest(r.request_id, notes[r.request_id]));
      await load();
    } catch (e) { setErr(e.message || "Failed"); } finally { setBusy(null); }
  }

  if (items.length === 0 && !err) return null;
  return (
    <section className="aa-profile-section tt-requests" aria-label="Timetable requests">
      <h3>Timetable requests ({items.length})</h3>
      {err && <div className="form-error">{err}</div>}
      {items.map((r) => (
        <div className="tt-req" key={r.request_id}>
          <div><strong>{r.user_name}</strong> <span className="muted">{r.user_email}</span></div>
          {r.note && <div className="muted">&ldquo;{r.note}&rdquo;</div>}
          <ul className="tt-req-list">
            {r.entries.slice().sort((a, b) => a.day_of_week - b.day_of_week || a.start_time.localeCompare(b.start_time)).map((e, i) => (
              <li key={i}>{DAYS[e.day_of_week]} {e.start_time.slice(0, 5)}&ndash;{e.end_time.slice(0, 5)} &middot; {e.door_code} ({e.door_name}){e.course_code ? ` · ${e.course_code}` : ""}</li>
            ))}
          </ul>
          <input placeholder="Note (optional)" maxLength={300} value={notes[r.request_id] || ""}
                 onChange={(e) => setNotes((n) => ({ ...n, [r.request_id]: e.target.value }))} />
          <div className="tt-actions">
            <button type="button" className="btn btn-primary" disabled={busy === r.request_id} onClick={() => decide(r, true)}>Approve &amp; give access</button>
            <button type="button" className="btn btn-ghost" disabled={busy === r.request_id} onClick={() => decide(r, false)}>Reject</button>
          </div>
        </div>
      ))}
    </section>
  );
}
