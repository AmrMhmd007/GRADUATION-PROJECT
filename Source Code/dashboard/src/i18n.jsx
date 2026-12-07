import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import AR from "./i18nAr";

// Lightweight English/Arabic switch. English text is the key; a missing Arabic entry falls back to the English
// text, so partially translated screens never show blanks. Choice is remembered; <html dir> flips to RTL for Arabic.
const Ctx = createContext({ lang: "en", setLang: () => {}, t: (s) => s });
const KEY = "aiu-lang";

export function I18nProvider({ children }) {
  const [lang, setLang] = useState(() => { try { return localStorage.getItem(KEY) === "ar" ? "ar" : "en"; } catch { return "en"; } });
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === "ar" ? "rtl" : "ltr";
    try { localStorage.setItem(KEY, lang); } catch { /* ignore */ }
  }, [lang]);
  const t = useCallback((s, vars) => {
    let out = lang === "ar" && AR[s] ? AR[s] : s;
    if (vars) for (const [k, v] of Object.entries(vars)) out = out.split(`{${k}}`).join(String(v ?? ""));
    return out;
  }, [lang]);
  const value = useMemo(() => ({ lang, setLang, t }), [lang, t]);
  return (
    <Ctx.Provider value={value}>
      {children}
      <button type="button" className="lang-toggle" onClick={() => setLang(lang === "ar" ? "en" : "ar")}
        aria-label={lang === "ar" ? "Switch to English" : "التبديل إلى العربية"}>
        {lang === "ar" ? "EN" : "عربي"}
      </button>
    </Ctx.Provider>
  );
}
// eslint-disable-next-line react-refresh/only-export-components
export const useT = () => useContext(Ctx);
