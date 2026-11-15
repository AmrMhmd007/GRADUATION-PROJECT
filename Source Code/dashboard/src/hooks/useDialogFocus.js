import { useEffect, useRef } from "react";
import { createDialogStack } from "./dialogStack";

const stack = createDialogStack();

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

// Focus management for legacy (non-portal) dialogs. Attach the returned ref to
// the element with role="dialog" (also give it tabIndex={-1}). On mount focus
// moves into the dialog; Tab / Shift+Tab wrap inside the topmost dialog; on
// unmount focus returns to whatever opened it.
export default function useDialogFocus() {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el) return undefined;
    const opener = document.activeElement;
    const token = {};
    stack.push(token);
    (el.querySelector("[data-autofocus]") || el.querySelector(FOCUSABLE) || el).focus({ preventScroll: true });
    function onKey(e) {
      if (e.key !== "Tab" || !stack.isTop(token)) return;
      const a = document.activeElement;
      // A portal dialog (shared Modal) opened over this one owns the keyboard.
      if (a && !el.contains(a) && a.closest && a.closest('[role="dialog"]')) return;
      const items = [...el.querySelectorAll(FOCUSABLE)].filter((n) => n.offsetParent !== null);
      if (!items.length) { e.preventDefault(); el.focus(); return; }
      const first = items[0], last = items[items.length - 1];
      if (!el.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
      else if (e.shiftKey && (document.activeElement === first || document.activeElement === el)) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      stack.remove(token);
      if (opener && opener.isConnected && typeof opener.focus === "function") opener.focus({ preventScroll: true });
    };
  }, []);
  return ref;
}
