import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import { Button, Modal } from "../ui";

const KIND_LABEL = {
  face_detected: "Face detected", access_request: "Entry request", admin_unlock: "Admin approved", attempt: "Attempt", granted: "Access granted", denied: "Denied",
  camera_error: "Camera error", node_started: "Door node started", room_state: "Room", room_occupancy: "Occupancy",
  armed: "Camera armed (timetable slot)", idle: "Camera idle (no active slot)",
};

// Live view of one door's face node. The camera is requested only while this dialog is open and the
// admin asked for it (Live camera) or turned Auto on; closing the dialog stops it. Frames are never stored.
export default function DoorMonitorModal({ door, onClose }) {
  const [state, setState] = useState(null);
  const [events, setEvents] = useState([]);
  const [auto, setAuto] = useState(true);
  const [live, setLive] = useState(false);
  const [frameUrl, setFrameUrl] = useState(null);
  const [err, setErr] = useState(null);
  const sinceRef = useRef(0);
  const urlRef = useRef(null);
  const autoRef = useRef(auto);
  const liveRef = useRef(live);
  useEffect(() => { autoRef.current = auto; }, [auto]);
  useEffect(() => { liveRef.current = live; }, [live]);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const s = await api.monitorState(door.door_id, sinceRef.current, autoRef.current);
        if (!alive) return;
        setState(s); setErr(null);
        if (s.events.length) {
          sinceRef.current = s.seq;
          setEvents((e) => [...s.events.slice().reverse(), ...e].slice(0, 30));
        }
        if (s.watching && !liveRef.current) setLive(true);   // auto mode opened the camera
        if (!s.watching && liveRef.current && !autoRef.current) setLive(false);
      } catch (e) { if (alive) setErr(e.message || "Monitor unavailable"); }
    };
    tick();
    const id = setInterval(tick, 1000);
    return () => { alive = false; clearInterval(id); };
  }, [door.door_id]);

  // While "live": renew the watch and pull frames.
  useEffect(() => {
    if (!live) return undefined;
    let alive = true;
    const renew = () => api.monitorWatch(door.door_id).catch((e) => alive && setErr(e.message));
    renew();
    const r = setInterval(renew, 10000);
    const f = setInterval(async () => {
      try {
        const blob = await api.monitorFrame(door.door_id);
        if (!alive || !blob) return;
        const url = URL.createObjectURL(blob);
        if (urlRef.current) URL.revokeObjectURL(urlRef.current);
        urlRef.current = url;
        setFrameUrl(url);
      } catch { /* next tick */ }
    }, 500);
    return () => { alive = false; clearInterval(r); clearInterval(f); };
  }, [live, door.door_id]);

  useEffect(() => () => {
    api.monitorStop(door.door_id).catch(() => {});
    if (urlRef.current) URL.revokeObjectURL(urlRef.current);
  }, [door.door_id]);

  const online = state?.node_online;
  return (
    <Modal open onClose={onClose} title={`Door monitor — ${door.name} (${door.code})`}>
      <div className="dm-body">
        {err && <div className="form-error">{err}</div>}
        {state && !state.enabled && <div className="form-error">Live door view is disabled on this server.</div>}
        <p className="muted">
          Door node: <strong>{online ? "online" : "offline"}</strong>
          {state?.node_last_seen_seconds != null && ` (seen ${Math.round(state.node_last_seen_seconds)}s ago)`}.
          {" "}The camera sends images only while you watch; nothing is recorded.
        </p>
        <div className="dm-view">
          {live && frameUrl && state?.has_frame ? <img src={frameUrl} alt="Live door camera" /> : (
            <div className="dm-placeholder">{live ? "Waiting for the door camera…" : "Camera is off"}</div>
          )}
        </div>
        <div className="dm-actions">
          <Button onClick={() => { if (live) { api.monitorStop(door.door_id).catch(() => {}); setLive(false); setFrameUrl(null); } else setLive(true); }}>
            {live ? "Stop camera" : "Open live camera"}
          </Button>
          <Button variant="secondary" onClick={() => api.monitorLetIn(door.door_id).then(() => setErr(null)).catch((e) => setErr(e.message))}>
            Let in (once)
          </Button>
          <Button variant="secondary" onClick={() => api.monitorReject(door.door_id).catch((e) => setErr(e.message))}>Reject</Button>
          <label className="dm-auto">
            <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} />
            Open the camera automatically when a face is detected
          </label>
        </div>
        <h4>Door events</h4>
        <ul className="dm-events">
          {events.length === 0 && <li className="muted">No events yet. Stand in front of the door camera.</li>}
          {events.map((e) => (
            <li key={e.seq}><span className="muted">{new Date(e.at * 1000).toLocaleTimeString()}</span>{" "}
              <strong>{KIND_LABEL[e.kind] || e.kind}</strong>{e.text && e.kind !== "face_detected" ? ` — ${e.text}` : ""}</li>
          ))}
        </ul>
      </div>
    </Modal>
  );
}
