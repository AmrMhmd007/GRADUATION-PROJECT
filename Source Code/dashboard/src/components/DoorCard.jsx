import { useState } from "react";

const STATUS_STYLES = {
  offline: { color: "var(--warn-text)", label: "OFFLINE" },
  locked: { color: "var(--ok)", label: "LOCKED - SECURE" },
  unlocked: { color: "var(--accent)", label: "UNLOCKED" },
};

function statusOf(door) {
  if (!door.online) return { ...STATUS_STYLES.offline, label: door.maintenance ? "OFFLINE - BY ADMIN" : "OFFLINE - NO SIGNAL" };
  if (door.pending_command) {
    return { color: "var(--warn-text)", label: door.pending_command === "unlock" ? "UNLOCKING… WAITING FOR THE DOOR" : "LOCKING… WAITING FOR THE DOOR" };
  }
  return door.locked ? STATUS_STYLES.locked : STATUS_STYLES.unlocked;
}

// The result of the last admin Lock/Unlock when the door never confirmed it (the state shown is still the real one).
export function commandProblem(door) {
  const r = door.last_command_result;
  if (!r || r === "confirmed" || door.pending_command) return null;
  const at = door.last_command_at ? Date.parse(door.last_command_at + "Z") : 0;
  if (at && Date.now() - at > 5 * 60 * 1000) return null;
  return { timeout: "The door did not confirm the last command.", node_offline: "The door was offline, so the last command was not applied.",
           rejected: "The door refused the last command." }[r] || null;
}

export default function DoorCard({
  door,
  onOverride,
  onViewLogs,
  onMonitor,
  canOverride,
  canRequestAccess,
  onRequestAccess,
  onSetStatus,
  onDelete,
  onOpenRoom,
}) {
  const [busy, setBusy] = useState(false);
  const [requested, setRequested] = useState(false);
  const status = statusOf(door);
  const isRoom = door.category === "access_service";

  async function handle(action) {
    setBusy(true);
    try {
      await onOverride(door.door_id, action);
    } finally {
      setBusy(false);
    }
  }

  async function handleRequest() {
    setBusy(true);
    try {
      const ok = await onRequestAccess(door.door_id);
      if (ok !== false) {            // a refused request (e.g. "you are allowed now, use the camera") is not shown as sent
        setRequested(true);
        setTimeout(() => setRequested(false), 8000);
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleStatus() {
    setBusy(true);
    try {
      await onSetStatus(door.door_id, !door.online);
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete() {
    if (!window.confirm(`Delete "${door.name}" (${door.code})? This can't be undone.`)) return;
    setBusy(true);
    try {
      await onDelete(door.door_id);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="door-card">
      <h3>{door.name}</h3>
      <div className="door-meta muted">
        {door.building}{door.floor ? ` · Floor ${door.floor}` : ""}
      </div>
      <div className="door-status">
        <span className="dot" style={{ background: status.color }} />
        <span style={{ color: status.color, fontWeight: 600 }}>{status.label}</span>
      </div>
      {commandProblem(door) && <div className="muted" role="status" style={{ color: "var(--warn-text)" }}>{commandProblem(door)}</div>}
      <div className="door-actions">
        {isRoom && onOpenRoom ? (
          // Rooms open a single profile with the door lock, AC, light,
          // plugs, and history together — see RoomProfile.
          <button onClick={() => onOpenRoom(door.door_id)}>View Room</button>
        ) : (
          canOverride && (
            <button
              disabled={busy || !!door.pending_command}
              onClick={() => handle(door.locked ? "unlock" : "lock")}
            >
              {door.locked ? "Unlock" : "Lock"}
            </button>
          )
        )}
        {canRequestAccess && !isRoom && (
          <button disabled={busy || requested} onClick={handleRequest}>
            {requested ? "Requested ✓" : "Request Access"}
          </button>
        )}
      </div>

      {/* Secondary/routine actions converge on the same lightweight
          text-link treatment Academic Administration's cards already use
          for their equivalent actions (Edit / Deactivate / Delete — see
          CollegeGrid.jsx) rather than the heavier filled/outlined button
          chrome this card used for every action before. Delete keeps the
          same real window.confirm() prompt and backend call it already
          had (see handleDelete above) — only its visual weight changes,
          via the same .aa-danger-text color CollegeGrid's own Delete link
          already uses, so it still reads as clearly destructive next to
          the neutral links beside it. */}
      {canOverride && (
        <div className="door-actions-secondary">
          <button type="button" className="link-button" disabled={busy} onClick={handleToggleStatus}>
            {door.online ? "Take offline" : door.maintenance ? "Bring back online" : "Mark online"}
          </button>
          {onMonitor && (
            <button type="button" className="link-button" onClick={() => onMonitor(door)}>
              Live camera
            </button>
          )}
          {!isRoom && (
            <button type="button" className="link-button" onClick={() => onViewLogs(door.door_id)}>
              History
            </button>
          )}
          {!isRoom && onOpenRoom && (
            // Main/critical doors get the same detail view a Room gets
            // (status, history, emergency override, anomaly indicators) —
            // previously only reachable by clicking through from Command
            // Center, never directly from this card.
            <button type="button" className="link-button" onClick={() => onOpenRoom(door.door_id)}>
              View Details
            </button>
          )}
          <button type="button" className="link-button aa-danger-text" disabled={busy} onClick={handleDelete}>
            Delete
          </button>
        </div>
      )}
    </div>
  );
}
