import Icon from "./Icon";

export function SearchInput({ value, onChange, placeholder = "Search", label = "Search", className = "", ...rest }) {
  return (
    <label className={`ui-search ${className}`}>
      <Icon name="search" size={14} />
      <input type="search" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder} aria-label={label} {...rest} />
    </label>
  );
}

// Horizontal bar for search + filters + trailing actions.
export function FilterBar({ children, actions }) {
  return <div className="ui-filterbar" role="search">{children}<div className="ui-filterbar-actions">{actions}</div></div>;
}
