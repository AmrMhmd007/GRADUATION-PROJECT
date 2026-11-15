import { cloneElement, useEffect, useId, useRef, useState } from "react";

// Tooltip: shows on hover and keyboard focus; the text is also exposed via aria-describedby.
export function Tooltip({ text, children }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <span className="ui-tip" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}>
      {cloneElement(children, { "aria-describedby": open ? id : undefined })}
      {open && <span role="tooltip" id={id} className="ui-tip-bubble">{text}</span>}
    </span>
  );
}

// Dropdown menu: trigger(open, props) renders the button; items: [{ label, onSelect, icon?, danger?, disabled? }].
export function Dropdown({ trigger, items, align = "right", label = "Menu" }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  const menu = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    function out(e) { if (ref.current && !ref.current.contains(e.target)) setOpen(false); }
    function key(e) {
      if (e.key === "Escape") { setOpen(false); ref.current?.querySelector("button")?.focus(); }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const els = [...menu.current.querySelectorAll('[role="menuitem"]:not([disabled])')];
        const i = els.indexOf(document.activeElement);
        els[(i + (e.key === "ArrowDown" ? 1 : -1) + els.length) % els.length]?.focus();
      }
    }
    document.addEventListener("mousedown", out);
    document.addEventListener("keydown", key);
    menu.current?.querySelector('[role="menuitem"]:not([disabled])')?.focus();
    return () => { document.removeEventListener("mousedown", out); document.removeEventListener("keydown", key); };
  }, [open]);
  return (
    <div className="ui-dropdown" ref={ref}>
      {trigger(open, { onClick: () => setOpen((o) => !o), "aria-haspopup": "menu", "aria-expanded": open })}
      {open && (
        <div role="menu" aria-label={label} ref={menu} className={`ui-menu ui-menu-${align}`}>
          {items.map((it, i) => it.separator
            ? <hr key={i} />
            : <button key={i} type="button" role="menuitem" disabled={it.disabled} className={it.danger ? "is-danger" : undefined}
                onClick={() => { setOpen(false); it.onSelect?.(); }}>{it.label}</button>)}
        </div>
      )}
    </div>
  );
}
