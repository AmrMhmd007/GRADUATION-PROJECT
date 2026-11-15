import { useEffect, useRef } from "react";
import { createDialogStack } from "./dialogStack";

const stack = createDialogStack();

// Escape closes the modal. Stack-aware: with nested dialogs only the topmost
// one closes. (Previously every open modal's window listener fired at once.)
export default function useEscapeKey(onClose, active = true) {
  const cb = useRef(onClose);
  useEffect(() => { cb.current = onClose; });
  useEffect(() => {
    if (!active) return undefined;
    const token = {};
    stack.push(token);
    function handleKeyDown(e) {
      if (e.key === "Escape" && stack.isTop(token) && cb.current) cb.current();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => { window.removeEventListener("keydown", handleKeyDown); stack.remove(token); };
  }, [active]);
}
