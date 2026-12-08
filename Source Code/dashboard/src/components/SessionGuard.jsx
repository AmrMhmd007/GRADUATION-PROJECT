import { useEffect, useState } from "react";
import { api, getToken, setToken } from "../api/client";

// Warns two minutes before the sign-in expires and lets the person extend it with one click, instead of being thrown
// back to the login screen in the middle of work.
const expOf = (token) => { try { return JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/"))).exp * 1000; } catch { return null; } };

export default function SessionGuard() {
  const [left, setLeft] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const tick = () => {
      const t = getToken();
      const exp = t ? expOf(t) : null;
      const ms = exp ? exp - Date.now() : null;
      setLeft(ms != null && ms > 0 && ms < 120000 ? ms : null);
    };
    tick();
    const id = setInterval(tick, 5000);
    return () => clearInterval(id);
  }, []);
  if (left == null) return null;
  async function extend() {
    setBusy(true);
    try { const r = await api.refreshToken(); if (r?.access_token) setToken(r.access_token); setLeft(null); } catch { /* the normal 401 flow takes over */ } finally { setBusy(false); }
  }
  const m = Math.floor(left / 60000), s = Math.floor((left % 60000) / 1000);
  return (
    <div role="alert" style={{ position: "fixed", bottom: 76, left: 12, right: 12, maxWidth: 460, margin: "0 auto", zIndex: 95, background: "var(--bg-surface)", border: "1px solid var(--warn, #d69e2e)", borderRadius: 12, padding: 12, boxShadow: "var(--shadow-card)" }}>
      <strong>Your session ends in {m}:{String(s).padStart(2, "0")}</strong>
      <div style={{ display: "flex", gap: 8, marginTop: 8 }}>
        <button type="button" onClick={extend} disabled={busy} style={{ margin: 0 }}>Stay signed in</button>
      </div>
    </div>
  );
}
