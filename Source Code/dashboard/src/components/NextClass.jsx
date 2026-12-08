import { useEffect, useState } from "react";
import { nextClass } from "./nextClassLib";

export default function NextClass({ items }) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const id = setInterval(() => setNow(new Date()), 30000); return () => clearInterval(id); }, []);
  const n = nextClass(items, now);
  if (!n) return null;
  const when = n.delta < 60 ? `in ${n.delta} min` : n.delta < 1440 ? `in ${Math.floor(n.delta / 60)} h ${n.delta % 60} min` : `${n.day} ${n.start_time}`;
  return (
    <section className="ph-card" style={{ borderLeft: "4px solid var(--accent)", marginBottom: 12 }}>
      <div className="ph-small muted">Next class</div>
      <div style={{ fontSize: 18, fontWeight: 700 }}>{n.course_code || "Class"}{n.course_name ? ` — ${n.course_name}` : ""}</div>
      <div className="ph-small">{n.room ? `${n.room} · ` : ""}{n.start_time}–{n.end_time} · {when}</div>
    </section>
  );
}
