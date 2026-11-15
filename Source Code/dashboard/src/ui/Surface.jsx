import Icon from "./Icon";
import { StatusBadge } from "./StatusBadge";

export function Card({ title, icon, actions, children, className = "", dense, as: Tag = "section", ...rest }) {
  return (
    <Tag className={`ui-card ${dense ? "ui-card-dense" : ""} ${className}`} {...rest}>
      {(title || actions) && (
        <header className="ui-card-head">
          <h3>{icon && <Icon name={icon} size={14} />}{title}</h3>
          {actions && <div className="ui-card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </Tag>
  );
}

// value === undefined/null renders an explicit "Unavailable" (never a made-up number).
export function MetricCard({ label, value, unit, sub, tone, unavailableReason, source, icon, onClick, className = "" }) {
  const missing = value === undefined || value === null;
  const body = (
    <>
      <span className="ui-metric-label">{icon && <Icon name={icon} size={13} />}{label}{source && <StatusBadge tone={source === "REAL" ? "ok" : "warn"} size="xs">{source}</StatusBadge>}</span>
      {missing ? <strong className="ui-metric-na" title={unavailableReason || "No data from the API"}>Unavailable</strong>
        : <strong className="ui-metric-value">{value}{unit && <small>{unit}</small>}</strong>}
      {(missing ? unavailableReason : sub) && <span className="ui-metric-sub">{missing ? unavailableReason : sub}</span>}
    </>
  );
  return onClick
    ? <button type="button" className={`ui-metric ui-metric-btn ${className}`} data-tone={tone} onClick={onClick}>{body}</button>
    : <div className={`ui-metric ${className}`} data-tone={tone}>{body}</div>;
}

export function PageHeader({ title, subtitle, breadcrumbs, actions, meta }) {
  return (
    <div className="ui-pageheader">
      {breadcrumbs?.length > 0 && (
        <nav className="ui-crumbs" aria-label="Breadcrumb">
          {breadcrumbs.map((c, i) => (
            <span key={i}>
              {i > 0 && <Icon name="chevron" size={11} />}
              {c.onClick ? <button type="button" className="ui-crumb-link" onClick={c.onClick}>{c.label}</button>
                : <span aria-current={i === breadcrumbs.length - 1 ? "page" : undefined}>{c.label}</span>}
            </span>
          ))}
        </nav>
      )}
      <div className="ui-pageheader-row">
        <div>
          <h1>{title}</h1>
          {subtitle && <p>{subtitle}</p>}
        </div>
        {(meta || actions) && <div className="ui-pageheader-side">{meta}{actions}</div>}
      </div>
    </div>
  );
}

export function SectionHeader({ title, subtitle, actions }) {
  return (
    <div className="ui-sectionheader">
      <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
      {actions && <div className="ui-card-actions">{actions}</div>}
    </div>
  );
}
