import { useEffect, useState } from "react";
import { api } from "../../api/client";

// The campus time zone the backend uses to read weekly (recurring) access windows (CAMPUS_TIMEZONE).
let cached = "Africa/Cairo";
let pending = null;

export function useCampusTz() {
  const [tz, setTz] = useState(cached);
  useEffect(() => {
    let live = true;
    pending = pending || api.getSystemSettings().then((s) => { if (s?.campus_timezone) cached = s.campus_timezone; return cached; }).catch(() => cached);
    pending.then((z) => { if (live) setTz(z); });
    return () => { live = false; };
  }, []);
  return tz;
}
