import { useMemo } from "react";

// Weekly timetable as a days × hours grid. Blocks are positioned by their real start/end time and coloured by
// type (lecture / tutorial / lab). On narrow screens it falls back to a day-by-day list (CSS), which is easier to
// read on a phone than a tiny grid.
// items: [{ day: "Sunday", start_time: "09:00", end_time: "10:45", course_code, kind, room, extra }]
const ORDER = ["Saturday", "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday"];
const KIND = { lecture: "Lecture", tutorial: "Tutorial", lab: "Lab", online: "Online" };
const mins = (t) => { const m = String(t || "").match(/(\d{1,2}):(\d{2})/); return m ? Number(m[1]) * 60 + Number(m[2]) : 0; };

export default function WeeklyGrid({ items, emptyText = "No classes yet." }) {
  const { days, from, to } = useMemo(() => {
    const used = new Set(items.map((i) => i.day));
    const days = ORDER.filter((d) => used.has(d) || ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday"].includes(d));
    const starts = items.map((i) => mins(i.start_time)), ends = items.map((i) => mins(i.end_time));
    const from = Math.floor(Math.min(8 * 60, ...(starts.length ? starts : [8 * 60])) / 60) * 60;
    const to = Math.ceil(Math.max(17 * 60, ...(ends.length ? ends : [17 * 60])) / 60) * 60;
    return { days, from, to };
  }, [items]);
  if (!items.length) return <p className="ph-small muted">{emptyText}</p>;
  const span = to - from;
  const hours = [];
  for (let t = from; t < to; t += 60) hours.push(t);
  const fmt = (t) => `${String(Math.floor(t / 60)).padStart(2, "0")}:00`;

  return (
    <div className="wg" role="table" aria-label="Weekly timetable">
      <div className="wg-legend" aria-hidden>
        {Object.entries(KIND).filter(([k]) => items.some((i) => i.kind === k)).map(([k, v]) => (
          <span key={k} className="wg-chip" data-kind={k}>{v}</span>
        ))}
      </div>
      <div className="wg-body">
        <div className="wg-times" aria-hidden>
          {hours.map((t) => <div key={t} style={{ top: `${((t - from) / span) * 100}%` }}>{fmt(t)}</div>)}
        </div>
        {days.map((d) => {
          const list = items.filter((i) => i.day === d).sort((a, b) => mins(a.start_time) - mins(b.start_time));
          return (
            <div key={d} className="wg-day" role="row">
              <div className="wg-dayname" role="columnheader">{d.slice(0, 3)}<span className="wg-dayfull"> · {d}</span></div>
              <div className="wg-col">
                {hours.map((t) => <div key={t} className="wg-line" style={{ top: `${((t - from) / span) * 100}%` }} />)}
                {list.length === 0 && <div className="wg-free">—</div>}
                {list.map((i, k) => (
                  <div key={k} className="wg-block" data-kind={i.kind} role="cell"
                       style={{ top: `${((mins(i.start_time) - from) / span) * 100}%`, height: `${((mins(i.end_time) - mins(i.start_time)) / span) * 100}%` }}
                       title={`${i.course_code} · ${KIND[i.kind] || i.kind} · ${i.start_time}–${i.end_time}${i.room ? ` · ${i.room}` : ""}`}>
                    <strong>{i.course_code}</strong>
                    <span>{i.start_time}–{i.end_time}</span>
                    <span>{KIND[i.kind] || i.kind}{i.room ? ` · ${i.room}` : ""}</span>
                    {i.extra && <span className="wg-extra">{i.extra}</span>}
                  </div>
                ))}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
