// Pure helpers for the weekly timetable editor (no React, unit-tested).
export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];

export function toMinutes(hhmm) {
  const m = /^(\d{1,2}):(\d{2})/.exec(hhmm || "");
  return m ? Number(m[1]) * 60 + Number(m[2]) : null;
}

// "16:00" / "16:00:00" -> "4:00 PM" (the admin and staff read clock times in 12-hour form).
export function fmt12(hhmm) {
  const m = /^(\d{1,2}):(\d{2})/.exec(hhmm || "");
  if (!m) return hhmm || "";
  const h = Number(m[1]), mm = m[2];
  return `${((h + 11) % 12) + 1}:${mm} ${h < 12 ? "AM" : "PM"}`;
}

export function fmt(min) {
  return `${String(Math.floor(min / 60)).padStart(2, "0")}:${String(min % 60).padStart(2, "0")}`;
}

export function emptyRow(over = {}) {
  const row = { key: Math.random().toString(36).slice(2), door_id: "", day_of_week: 0, start_time: "09:00", end_time: "11:00", course_id: "", ...over };
  if (!row.key) row.key = Math.random().toString(36).slice(2);
  return row;
}

export function rowsFromServer(entries) {
  return (entries || []).map((e) => emptyRow({
    door_id: String(e.door_id), day_of_week: e.day_of_week, start_time: e.start_time, end_time: e.end_time,
    course_id: e.course_id ? String(e.course_id) : "",
  }));
}

// Returns an array of error strings (empty = valid). Same rules the backend enforces.
export function validateRows(rows) {
  const errs = [];
  const seen = new Set();
  rows.forEach((r, i) => {
    const n = i + 1;
    const s = toMinutes(r.start_time), e = toMinutes(r.end_time);
    if (!r.door_id) errs.push(`Row ${n}: choose a room/door`);
    if (s === null || e === null) errs.push(`Row ${n}: enter start and end time`);
    else if (e <= s) errs.push(`Row ${n}: end time must be after start time`);
    const k = `${r.door_id}|${r.day_of_week}|${r.start_time}|${r.end_time}`;
    if (seen.has(k)) errs.push(`Row ${n}: duplicate of an earlier row`);
    seen.add(k);
  });
  return errs;
}

export function toPayload(rows, validFrom, validUntil) {
  return {
    entries: rows.map((r) => ({
      door_id: Number(r.door_id), day_of_week: Number(r.day_of_week),
      start_time: r.start_time, end_time: r.end_time, course_id: r.course_id ? Number(r.course_id) : null,
    })),
    valid_from: validFrom || null, valid_until: validUntil || null,
  };
}

// Overlaps in the same day are allowed (different rooms back-to-back/parallel); they are flagged as warnings
// so the admin sees them, and laid out in separate lanes in the timeline.
export function layoutDay(rows, day) {
  const items = rows
    .map((r) => ({ ...r, s: toMinutes(r.start_time), e: toMinutes(r.end_time) }))
    .filter((r) => Number(r.day_of_week) === day && r.s !== null && r.e !== null && r.e > r.s)
    .sort((a, b) => a.s - b.s || a.e - b.e);
  const laneEnds = [];
  for (const it of items) {
    let lane = laneEnds.findIndex((end) => end <= it.s);
    if (lane === -1) { lane = laneEnds.length; laneEnds.push(0); }
    laneEnds[lane] = it.e;
    it.lane = lane;
  }
  return { items, lanes: Math.max(1, laneEnds.length) };
}

export function overlapWarnings(rows) {
  const out = [];
  for (let d = 0; d < 7; d++) {
    const { items } = layoutDay(rows, d);
    for (let i = 0; i < items.length; i++) for (let j = i + 1; j < items.length; j++) {
      if (items[j].s < items[i].e) out.push(`${DAYS[d]}: ${fmt(items[i].s)}-${fmt(items[i].e)} overlaps ${fmt(items[j].s)}-${fmt(items[j].e)}`);
    }
  }
  return out;
}

// Wall-clock weekday (0=Mon) and minutes in an IANA zone, for "active now" labels.
export function zonedNow(tz, date = new Date()) {
  try {
    const parts = new Intl.DateTimeFormat("en-GB", { timeZone: tz, weekday: "short", hour: "2-digit", minute: "2-digit", hour12: false }).formatToParts(date);
    const get = (t) => parts.find((p) => p.type === t)?.value;
    const wd = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].indexOf(get("weekday"));
    return { weekday: wd, hm: (Number(get("hour")) % 24) * 60 + Number(get("minute")) };
  } catch {
    return { weekday: (date.getUTCDay() + 6) % 7, hm: date.getUTCHours() * 60 + date.getUTCMinutes() };
  }
}
