import { describeAlert } from "./alertText";
import { parseUtc } from "./physical/util";

const DOOR_REQUESTS = new Set(["access_requested", "unknown_face_request"]);

// onCamera/onLetIn/onReject are only passed for admins; a door request then gets Live camera / Let in / Reject.
export default function AlertBanner({ alerts, onResolve, canResolve, onCamera, onLetIn, onReject }) {
  if (!alerts.length) return null;
  return (
    <div className="alert-banner">
      <strong>{alerts.length} active alert{alerts.length > 1 ? "s" : ""}</strong>
      <ul>
        {alerts.map((a) => {
          const request = DOOR_REQUESTS.has(a.type) && a.door_id != null && onLetIn;
          return (
            <li key={a.alert_id}>
              {describeAlert(a)} ({parseUtc(a.alert_time).toLocaleTimeString()})
              {request && (
                <>
                  <button className="link-button" onClick={() => onCamera(a.door_id)}>Live camera</button>
                  <button className="link-button" onClick={() => onLetIn(a.door_id)}>Let in</button>
                  <button className="link-button" onClick={() => onReject(a.door_id)}>Reject</button>
                </>
              )}
              {canResolve && !request && (
                <button className="link-button" onClick={() => onResolve(a.alert_id)}>
                  Resolve
                </button>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
