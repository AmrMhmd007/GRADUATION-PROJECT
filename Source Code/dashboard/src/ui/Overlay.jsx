import { useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import Icon from "./Icon";
import { Button } from "./Button";

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

// Shared behaviour for Modal and SidePanel: Escape closes, Tab is trapped, focus
// moves in on open and returns to the opener on close, page scroll is locked.
function useOverlay(open, onClose, ref) {
  useEffect(() => {
    if (!open) return undefined;
    const opener = document.activeElement;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const el = ref.current;
    (el?.querySelector("[data-autofocus]") || el?.querySelector(FOCUSABLE) || el)?.focus();
    function onKey(e) {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
      if (e.key !== "Tab" || !el) return;
      const items = [...el.querySelectorAll(FOCUSABLE)];
      if (!items.length) { e.preventDefault(); return; }
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
      if (opener && opener.focus) opener.focus();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);
}

function Frame({ open, onClose, title, children, footer, className, kind }) {
  const ref = useRef(null);
  const id = useId();
  useOverlay(open, onClose, ref);
  if (!open) return null;
  return createPortal(
    <div className="ui-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} className={`ui-${kind} ${className || ""}`}>
        <header className="ui-overlay-head">
          <h2 id={id}>{title}</h2>
          <button type="button" className="ui-iconbtn" aria-label="Close" onClick={onClose}><Icon name="close" size={16} /></button>
        </header>
        <div className="ui-overlay-body">{children}</div>
        {footer && <footer className="ui-overlay-foot">{footer}</footer>}
      </div>
    </div>,
    document.body,
  );
}

export function Modal(props) { return <Frame {...props} kind="modal" />; }
export function SidePanel(props) { return <Frame {...props} kind="sidepanel" />; }

// Destructive or irreversible actions: explicit confirm, cancel is the default focus.
export function ConfirmationDialog({ open, title, message, confirmLabel = "Confirm", tone = "danger", onConfirm, onCancel, busy }) {
  return (
    <Modal open={open} onClose={onCancel} title={title} className="ui-modal-sm"
      footer={<><Button variant="secondary" data-autofocus onClick={onCancel}>Cancel</Button><Button variant={tone === "danger" ? "danger" : "primary"} disabled={busy} onClick={onConfirm}>{confirmLabel}</Button></>}>
      <p className="ui-confirm-msg">{message}</p>
    </Modal>
  );
}
