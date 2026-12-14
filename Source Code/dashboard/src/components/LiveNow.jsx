import { useEffect, useState } from "react";
import { api } from "../api/client";
import { Card, StatusBadge } from "../ui";
import { parseUtc } from "./physical/util";

const hhmm = (iso) => (iso ? parseUtc(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "");

// "Live now": lectures that are open this minute, with attendance so far, and which rooms have people in them.
export default function LiveNow() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let alive = true;
    const tick = () => api.adminLive().then((r) => { if (alive) { setD(r); setErr(null); } }).catch((e) => alive && setErr(e.message));
    tick();
    const t = setInterval(tick, 10000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  return (
    <Card title="Live now" style={{ marginBottom: 12 }}>
      {err && <div className="form-error">{err}</div>}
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
                {r.name}: {!r.online ? "offline" : r.occupied ? "occupied" : "empty"}{r.locked ? "" : ", open"}
              </StatusBadge>
            ))}
          </div>
        </>
      )}
    </Card>
  );
}
