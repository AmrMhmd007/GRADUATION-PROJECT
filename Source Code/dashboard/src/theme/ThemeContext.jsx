import { useCallback, useEffect, useMemo, useState } from "react";
import { ThemeContext } from "./themeStore";

// Theme engine. The pre-paint script in index.html sets <html data-theme> from
// localStorage ("aiu-theme") or the system preference; this provider reads that
// attribute as its initial state, persists changes, and follows the system
// setting only until the user makes an explicit choice.
const KEY = "aiu-theme";

function readInitial() {
  const attr = typeof document !== "undefined" ? document.documentElement.getAttribute("data-theme") : null;
  return attr === "dark" ? "dark" : "light";
}
function stored() {
  try { const t = localStorage.getItem(KEY); return t === "light" || t === "dark" ? t : null; } catch { return null; }
}

export function ThemeProvider({ children }) {
  const [theme, setThemeState] = useState(readInitial);

  useEffect(() => { document.documentElement.setAttribute("data-theme", theme); }, [theme]);

  const setTheme = useCallback((t) => {
    setThemeState(t);
    try { localStorage.setItem(KEY, t); } catch { /* private mode: keep in memory only */ }
  }, []);
  const toggleTheme = useCallback(() => setTheme(theme === "dark" ? "light" : "dark"), [theme, setTheme]);

  useEffect(() => {
    if (!window.matchMedia) return undefined;
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const on = (e) => { if (!stored()) setThemeState(e.matches ? "dark" : "light"); };
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);

  const value = useMemo(() => ({ theme, setTheme, toggleTheme }), [theme, setTheme, toggleTheme]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}
