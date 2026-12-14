import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Card, StatusBadge } from "../ui";
import { parseUtc } from "./physical/util";

const hhmm = (iso) => (iso ? parseUtc(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

// "Live now": lectures that are open this minute, with attendance so far, and which rooms have people in them.
export default function LiveNow() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  const [okAt, setOkAt] = useState(null);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    let alive = true;
    const tick = () => api.adminLive().then((r) => { if (alive) { setD(r); setErr(null); setOkAt(Date.now()); } }).catch((e) => alive && setErr(e.message));
    tick();
    const t = setInterval(() => { tick(); setNow(Date.now()); }, 10000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  return (
    <Card title="Live now" style={{ marginBottom: 12 }}
      actions={okAt && (
        <StatusBadge tone={now - okAt > 30000 ? "warn" : "muted"}>
          {now - okAt > 30000 ? `Stale: last update ${hhmm(new Date(okAt).toISOString())}` : `Updated ${new Date(okAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" })}`}
        </StatusBadge>
      )}>
      {err && <div className="form-error">Live data could not be refreshed: {err}. What is shown below may be out of date.</div>}
      {!d ? <p className="muted">Loading&hellip;</p> : (
        <>
          {d.sessions.length === 0 ? <p className="muted">No lecture is open right now.</p> : (
            <ul className="aa-course-list">
              {d.sessions.map((s) => (
                <li key={s.session_id}>
                  <strong>{s.room}</strong> &middot; {s.course_code} {s.course_name} &middot; {s.lecturer} &middot; since {hhmm(s.started_at)} &middot; {s.present + s.late} attending
                  {s.late ? ` (${s.late} late)` : ""}{" "}
                  <StatusBadge tone={s.room_occupied ? "ok" : "muted"}>{s.room_occupied ? "someone inside" : "looks empty"}</StatusBadge>
                </li>
              ))}
            </ul>
          )}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
            {d.rooms.map((r) => (
              <StatusBadge key={r.door_id} tone={!r.online ? "bad" : r.occupied ? "ok" : "muted"} dot>
                {r.name}: {!r.online ? "offline" : r.occupied ? "occupied" : "empty"}{r.locked ? "" : ", open"}{r.pending_command ? `, ${r.pending_command === "unlock" ? "unlocking" : "locking"}… (waiting for the door)` : ""}
              </StatusBadge>
            ))}
          </div>
        </>
      )}
    </Card>
  );
}
