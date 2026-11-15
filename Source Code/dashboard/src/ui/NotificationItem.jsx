import Icon from "./Icon";
import { StatusBadge } from "./StatusBadge";

// severity: bad | warn | info | ok. `when` is a pre-formatted string (e.g. "3m ago").
export function NotificationItem({ severity = "info", title, detail, when, source, action }) {
  return (
    <div className="ui-notif" data-tone={severity}>
      <span className="ui-notif-icon"><Icon name={severity === "ok" ? "check" : severity === "info" ? "info" : "alert"} size={15} /></span>
      <div className="ui-notif-body">
        <div className="ui-notif-title">{title}{source && <StatusBadge tone={source === "REAL" ? "ok" : "warn"} size="xs">{source}</StatusBadge>}</div>
        {detail && <div className="ui-notif-detail">{detail}</div>}
      </div>
      <div className="ui-notif-side">{when && <time>{when}</time>}{action}</div>
    </div>
  );
}
