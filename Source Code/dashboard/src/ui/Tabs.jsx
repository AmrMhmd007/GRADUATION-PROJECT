import { useRef } from "react";

// Roving-focus tablist: arrow keys, Home/End.
export function Tabs({ tabs, value, onChange, label }) {
  const refs = useRef([]);
  function onKey(e, i) {
    const n = tabs.length;
    let j = null;
    if (e.key === "ArrowRight") j = (i + 1) % n;
    else if (e.key === "ArrowLeft") j = (i - 1 + n) % n;
    else if (e.key === "Home") j = 0;
    else if (e.key === "End") j = n - 1;
    if (j !== null) { e.preventDefault(); onChange(tabs[j].key); refs.current[j]?.focus(); }
  }
  return (
    <div role="tablist" aria-label={label} className="ui-tabs">
      {tabs.map((t, i) => (
        <button key={t.key} ref={(el) => { refs.current[i] = el; }} type="button" role="tab" aria-selected={value === t.key}
          tabIndex={value === t.key ? 0 : -1} className="ui-tab" data-active={value === t.key} onKeyDown={(e) => onKey(e, i)} onClick={() => onChange(t.key)}>
          {t.label}{t.count != null && <span className="ui-tab-count">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}
