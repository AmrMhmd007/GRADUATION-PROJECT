import "./campus.css";

// Small shared primitives for the Campus Intelligence views. Everything here
// is presentational: no data is fetched or invented.

const PATHS = {
  search: "M11 4a7 7 0 1 0 4.2 12.6l4.1 4.1 1.4-1.4-4.1-4.1A7 7 0 0 0 11 4Zm0 2a5 5 0 1 1 0 10 5 5 0 0 1 0-10Z",
  layers: "m12 3 9 5-9 5-9-5 9-5Zm-7.2 8.6L12 15.6l7.2-4M4.8 15.6 12 19.6l7.2-4",
  plus: "M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6V5Z",
  minus: "M5 11h14v2H5v-2Z",
  fit: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5",
  building: "M5 21V4h10v5h4v12H5Zm3-14v2m0 3v2m0 3v2m4-10v2m0 3v2m0 3v2",
  panel: "M4 5h16v14H4V5Zm5 0v14",
  close: "m6 6 12 12M18 6 6 18",
  info: "M12 11v6m0-9.5v.5M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18Z",
  back: "m14 6-6 6 6 6",
  chevron: "m9 6 6 6-6 6",
  pin: "M12 21s6-5.6 6-11a6 6 0 1 0-12 0c0 5.4 6 11 6 11Zm0-8a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  bolt: "M13 3 5 13h6l-1 8 8-10h-6l1-8Z",
  cpu: "M8 8h8v8H8V8Zm-3 3H3m2 2H3m18-2h-2m2 2h-2M11 5V3m2 2V3m-2 18v-2m2 2v-2",
  users: "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6Zm-6 8c0-3 2.7-5 6-5s6 2 6 5m2-8a2.5 2.5 0 1 0 0-5m3 13c0-2-1.2-3.6-3-4.4",
  gear: "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6Zm0-6 1.2 2.4 2.6.6 2-1.7 1.7 1.7-1.7 2 .6 2.6L21 12l-2.4 1.2-.6 2.6 1.7 2-1.7 1.7-2-1.7-2.6.6L12 21l-1.2-2.4-2.6-.6-2 1.7-1.7-1.7 1.7-2-.6-2.6L3 12l2.4-1.2.6-2.6-1.7-2 1.7-1.7 2 1.7 2.6-.6L12 3Z",
  expand: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5M9 4 4 9m11-5 5 5M9 20l-5-5m16 0-5 5",
  map: "m3 6 6-2 6 2 6-2v14l-6 2-6-2-6 2V6Zm6-2v14m6-12v14",
};

export function Icon({ name, size = 16 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      <path d={PATHS[name] || PATHS.info} />
    </svg>
  );
}

// tone: ok | warn | bad | muted | info
export function Chip({ tone = "muted", children, title }) {
  return <span className="ci-chip" data-tone={tone} title={title}>{children}</span>;
}

export function MappingChip({ status, mapped }) {
  if (mapped) return <Chip tone="ok" title="A verified footprint exists">Mapped</Chip>;
  if (status === "APPROXIMATE") return <Chip tone="warn" title="Approximate point only">Approximate</Chip>;
  return <Chip tone="muted" title="No verified geometry; nothing is drawn">Unmapped</Chip>;
}

// kind: loading | empty | error | unavailable
export function State({ kind = "empty", title, children, compact }) {
  const heading = title || { loading: "Loading…", empty: "Nothing to show yet", error: "Could not load", unavailable: "Unavailable" }[kind];
  return (
    <div className="ci-state" data-kind={kind} data-compact={compact ? "true" : undefined} role={kind === "error" ? "alert" : "status"}>
      <strong>{heading}</strong>
      {children && <span>{children}</span>}
    </div>
  );
}

export function Card({ title, icon, actions, children, className = "" }) {
  return (
    <section className={`ci-card ${className}`}>
      {(title || actions) && (
        <header className="ci-card-head">
          <h3>{icon && <Icon name={icon} size={15} />}{title}</h3>
          {actions && <div className="ci-card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

// Metric tile. `value === undefined` renders an explicit Unavailable state
// instead of a number, so a missing reading can never look like zero.
export function Stat({ label, value, sub, tone, unavailableReason }) {
  const missing = value === undefined || value === null;
  return (
    <div className="ci-stat" data-tone={tone}>
      <span className="ci-stat-label">{label}</span>
      {missing
        ? <strong className="ci-stat-na" title={unavailableReason || "No data from the API"}>Unavailable</strong>
        : <strong>{value}</strong>}
      {(missing ? unavailableReason : sub) && <span className="ci-stat-sub">{missing ? unavailableReason : sub}</span>}
    </div>
  );
}

export function KV({ label, children }) {
  return <div className="ci-kv"><span>{label}</span><b>{children}</b></div>;
}

export function Tabs({ tabs, value, onChange, label }) {
  return (
    <div role="tablist" aria-label={label} className="ci-tabs">
      {tabs.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={value === t.key} className="ci-tab"
          data-active={value === t.key} onClick={() => onChange(t.key)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}
