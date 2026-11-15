// tone: ok | warn | bad | info | muted. Colour is never the only signal: pass text (children).
export function StatusBadge({ tone = "muted", size = "sm", dot, children, title }) {
  return <span className={`ui-badge ui-badge-${size}`} data-tone={tone} title={title}>{dot && <i aria-hidden="true" />}{children}</span>;
}
