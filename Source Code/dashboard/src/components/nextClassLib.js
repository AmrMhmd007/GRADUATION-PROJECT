// "What is next" card and a calendar (.ics) export for a weekly timetable.
// items: [{ day: "Sunday", start_time: "09:00", end_time: "10:45", course_code, course_name, kind, room }]
const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]; // JS getDay() order
const BYDAY = ["SU", "MO", "TU", "WE", "TH", "FR", "SA"];
const mins = (t) => { const m = String(t || "").match(/(\d{1,2}):(\d{2})/); return m ? Number(m[1]) * 60 + Number(m[2]) : null; };

export function nextClass(items, now = new Date()) {
  let best = null;
  for (const it of items || []) {
    const d = DAYS.indexOf(it.day), s = mins(it.start_time);
    if (d < 0 || s == null) continue;
    let delta = (d - now.getDay()) * 1440 + (s - (now.getHours() * 60 + now.getMinutes()));
    if (delta < 0) delta += 7 * 1440;
    if (!best || delta < best.delta) best = { ...it, delta };
  }
  return best;
}

const two = (n) => String(n).padStart(2, "0");
export function buildIcs(items, now = new Date()) {
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AIU Smart Campus//Timetable//EN", "CALSCALE:GREGORIAN"];
  const stamp = `${now.getUTCFullYear()}${two(now.getUTCMonth() + 1)}${two(now.getUTCDate())}T${two(now.getUTCHours())}${two(now.getUTCMinutes())}00Z`;
  items.forEach((it, i) => {
    const d = DAYS.indexOf(it.day), s = mins(it.start_time), e = mins(it.end_time);
    if (d < 0 || s == null || e == null) return;
    const first = new Date(now); first.setHours(0, 0, 0, 0);
    first.setDate(first.getDate() + ((d - first.getDay() + 7) % 7));
    const fmt = (m) => `${first.getFullYear()}${two(first.getMonth() + 1)}${two(first.getDate())}T${two(Math.floor(m / 60))}${two(m % 60)}00`;
    const esc = (v) => String(v || "").replace(/[\\,;]/g, "\\$&").replace(/\n/g, "\\n");
    lines.push("BEGIN:VEVENT", `UID:aiu-${i}-${it.course_code || "x"}-${it.day}-${it.start_time}@aiu.is`, `DTSTAMP:${stamp}`,
      `DTSTART:${fmt(s)}`, `DTEND:${fmt(e)}`, `RRULE:FREQ=WEEKLY;BYDAY=${BYDAY[d]}`,
      `SUMMARY:${esc(`${it.course_code || "Class"}${it.kind ? ` (${it.kind})` : ""}`)}`,
      `LOCATION:${esc(it.room)}`, `DESCRIPTION:${esc(it.course_name || it.extra)}`, "END:VEVENT");
  });
  lines.push("END:VCALENDAR");
  return lines.join("\r\n");
}

export function downloadIcs(items, name = "timetable.ics") {
  const url = URL.createObjectURL(new Blob([buildIcs(items)], { type: "text/calendar" }));
  const a = document.createElement("a"); a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
}

