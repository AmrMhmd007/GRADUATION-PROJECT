import { useEffect, useRef } from "react";
import { api } from "../api/client";
import { useAuth } from "../AuthContext";
import { useToast } from "../ui";
import { beep } from "./notifySound";

const POLL_MS = 8000;

// Tells an admin what just happened (entry requests, alarms, registrations, door openings...) in a toast at the
// top right, with an optional sound, so nobody has to open Accounts / Inbox to find out. Only for admins.
export default function LiveNotifier() {
  const { user } = useAuth();
  const toast = useToast();
  const ids = useRef(null);
  const isAdmin = user?.role === "admin";

  useEffect(() => {
    if (!isAdmin) return undefined;
    let alive = true;
    const tick = async () => {
      try {
        const cur = ids.current;
        const r = await api.adminNotifications(cur?.alert, cur?.log);
        if (!alive) return;
        ids.current = { alert: r.latest_alert_id, log: r.latest_log_id };
        if (!cur) return;                                   // first call only learns where "now" is
        const items = r.items || [];
        items.slice(-4).forEach((n) => toast.push(n.message, n.tone === "info" ? "info" : n.tone, n.tone === "bad" ? 12000 : 7000));
        if (items.length > 4) toast.push(`${items.length - 4} more updates: see the Inbox and Activity`, "info", 7000);
        if (items.length) beep(items.some((n) => n.tone === "bad") ? "bad" : items.some((n) => n.tone === "warn") ? "warn" : "info");
      } catch { /* offline or session expired: SessionGuard handles that; try again next tick */ }
    };
    tick();
    const id = setInterval(tick, POLL_MS);
    return () => { alive = false; clearInterval(id); };
  }, [isAdmin, toast]);

  return null;
}
