import { useCallback, useMemo, useRef, useState } from "react";
import { ToastContext } from "./toastContext";
import Icon from "./Icon";

const ICON = { ok: "check", bad: "alert", warn: "alert", info: "info" };

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const n = useRef(0);
  const dismiss = useCallback((id) => setItems((xs) => xs.filter((x) => x.id !== id)), []);
  const push = useCallback((message, tone = "info", ms = 5000) => {
    const id = ++n.current;
    setItems((xs) => [...xs.slice(-3), { id, message, tone }]);
    if (ms) setTimeout(() => dismiss(id), ms);
    return id;
  }, [dismiss]);
  const value = useMemo(() => ({ push, dismiss }), [push, dismiss]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="ui-toasts" aria-live="polite" aria-atomic="false">
        {items.map((t) => (
          <div key={t.id} className="ui-toast" data-tone={t.tone} role={t.tone === "bad" ? "alert" : "status"}>
            <Icon name={ICON[t.tone] || "info"} size={15} />
            <span>{t.message}</span>
            <button type="button" className="ui-iconbtn" aria-label="Dismiss notification" onClick={() => dismiss(t.id)}><Icon name="close" size={13} /></button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}
