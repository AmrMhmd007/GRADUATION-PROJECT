import Icon from "./Icon";

// variant: primary | secondary | ghost | danger. size: sm | md.
export function Button({ variant = "primary", size = "md", icon, children, className = "", type = "button", ...rest }) {
  return (
    <button type={type} className={`ui-btn ui-btn-${variant} ui-btn-${size} ${className}`} {...rest}>
      {icon && <Icon name={icon} size={14} />}
      {children}
    </button>
  );
}

// Icon-only button: label is required (it is the accessible name and the tooltip).
export function IconButton({ icon, label, active, className = "", type = "button", ...rest }) {
  return (
    <button type={type} className={`ui-iconbtn ${active ? "is-active" : ""} ${className}`} aria-label={label} title={label} {...rest}>
      <Icon name={icon} size={16} />
    </button>
  );
}
