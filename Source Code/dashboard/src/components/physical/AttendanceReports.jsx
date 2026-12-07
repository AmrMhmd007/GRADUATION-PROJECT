import { useEffect, useState } from "react";
import { api } from "../../api/client";

// Attendance Excel sheets generated automatically when each of the staff member's lectures ends.
export default function AttendanceReports() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(null);

  useEffect(() => {
    let live = true;
    const load = () => api.listAttendanceReports()
      .then((r) => { if (live) { setRows(r); setErr(null); } })
      .catch((e) => { if (live) setErr(e.message); });
    load();
    const id = setInterval(load, 60000);
    return () => { live = false; clearInterval(id); };
  }, []);

  async function download(r) {
    setBusy(r.report_id);
    try {
      await api.downloadAttendanceReport(r.report_id, `attendance-${r.course}-${r.date}.xlsx`);
    } catch (e) {
      setErr(e.message);
    } finally {
      setBusy(null);
    }
  }

  return (
    <section className="ph-card" aria-labelledby="att-h">
      <div className="ph-card-head"><h3 id="att-h">Attendance reports</h3></div>
      {err && <div className="form-error">{err}</div>}
      {rows === null ? <p className="muted">Loading&hellip;</p> : rows.length === 0 ? (
        <p className="ph-small">After each lecture ends, its attendance sheet (Excel) appears here.</p>
      ) : (
        <table className="aa-data-table">
          <thead><tr><th>Course</th><th>Date</th><th>Time</th><th>Room</th><th>Present</th><th>Late</th><th>Absent</th><th></th></tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.report_id}>
                <td><strong>{r.course}</strong><div className="muted">{r.course_name}</div></td>
                <td>{r.date}</td><td>{r.time}</td><td>{r.room}</td>
                <td>{r.present}</td><td>{r.late}</td><td>{r.absent}</td>
                <td><button type="button" className="link-button" disabled={busy === r.report_id} onClick={() => download(r)}>
                  {busy === r.report_id ? "…" : "Download Excel"}</button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
