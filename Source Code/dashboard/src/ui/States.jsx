import Icon from "./Icon";

export function EmptyState({ title = "Nothing to show yet", children, icon = "info", action }) {
  return (
    <div className="ui-state" role="status">
      <Icon name={icon} size={18} />
      <strong>{title}</strong>
      {children && <span>{children}</span>}
      {action}
    </div>
  );
}

export function ErrorState({ title = "Could not load", children, onRetry }) {
  return (
    <div className="ui-state ui-state-error" role="alert">
      <Icon name="alert" size={18} />
      <strong>{title}</strong>
      {children && <span>{children}</span>}
      {onRetry && <button type="button" className="ui-btn ui-btn-secondary ui-btn-sm" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function LoadingSkeleton({ rows = 3, height = 14 }) {
  return (
    <div className="ui-skeleton" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <span key={i} style={{ height, width: `${100 - (i % 3) * 14}%` }} />)}
    </div>
  );
}
