import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { Card, Chip, KV, State, Stat, Tabs } from "./ui";
import { fmtDateTime } from "./util";

// Adaptive occupancy intelligence: shows the fusion engine's decision, the
// evidence behind it, conflicts and unavailable sensors. Everything shown is
// labelled REAL / SIMULATED / MIXED / NONE from the API; a simulated scenario
// is never presented as live data.

const STATE_TONE = { OCCUPIED: "info", VACANT: "ok", UNCERTAIN: "warn" };
const STATE_FILL = { OCCUPIED: "var(--accent)", VACANT: "var(--ok)", UNCERTAIN: "var(--warn)" };
const REASON_TEXT = {
  no_live_evidence: "no live evidence (everything is missing, stale, invalid or failed)",
  hard_conflict: "presence sensors contradict each other",
  insufficient_margin: "the evidence is not strong enough either way",
  vacant_needs_stillness_capable_sensor: "a PIR alone cannot show a room is empty (it misses still people); no live mmWave or people counter confirms it",
  expected_sensor_silent: "a registered mmWave or people counter is silent",
};
const pct = (x) => (x == null ? "—" : `${Math.round(x * 100)}%`);

function SourceChip({ source }) {
  const tone = source === "REAL" ? "ok" : source === "NONE" ? "muted" : "warn";
  const text = source === "SIMULATED" ? "SIMULATED data" : source === "MIXED" ? "MIXED real + simulated" : source === "REAL" ? "REAL data" : "No data";
  return <Chip tone={tone} title="Where the evidence came from">{text}</Chip>;
}

function Timeline({ timeline, selected, onSelect }) {
  const w = 760;
  const h = 176;
  const n = timeline.length;
  const x = (i) => 8 + (i / Math.max(n - 1, 1)) * (w - 16);
  const bw = Math.max((w - 16) / n, 1);
  const py = (p) => 156 - p * 72;
  const line = timeline.filter((r) => r.p_occupied != null).map((r) => `${x(r.t_min).toFixed(1)},${py(r.p_occupied).toFixed(1)}`).join(" ");
  const pick = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const i = Math.round(((e.clientX - rect.left) / rect.width * w - 8) / (w - 16) * (n - 1));
    onSelect(Math.min(Math.max(i, 0), n - 1));
  };
  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="oi-chart" role="img" onClick={pick}
      aria-label="Timeline: ground truth, fusion state and probability of occupancy by minute">
      <text x="8" y="12" className="oi-axis">Simulated ground truth</text>
      {timeline.map((r) => (
        <rect key={`t${r.t_min}`} x={x(r.t_min)} y="16" width={bw} height="14" fill={r.truth_occupied ? "var(--accent)" : "var(--border)"} />
      ))}
      <text x="8" y="46" className="oi-axis">Fusion state</text>
      {timeline.map((r) => (
        <rect key={`f${r.t_min}`} x={x(r.t_min)} y="50" width={bw} height="14" fill={STATE_FILL[r.state]} />
      ))}
      <text x="8" y="80" className="oi-axis">P(occupied)</text>
      <line x1="8" x2={w - 8} y1={py(0.75)} y2={py(0.75)} className="oi-thresh" />
      <line x1="8" x2={w - 8} y1={py(0.25)} y2={py(0.25)} className="oi-thresh" />
      <text x={w - 8} y={py(0.75) - 3} textAnchor="end" className="oi-axis">occupied ≥ 0.75</text>
      <text x={w - 8} y={py(0.25) + 11} textAnchor="end" className="oi-axis">vacant ≤ 0.25</text>
      {line && <polyline points={line} fill="none" stroke="var(--accent)" strokeWidth="1.6" strokeLinejoin="round" />}
      {timeline.filter((r) => r.hard_conflict).map((r) => (
        <rect key={`c${r.t_min}`} x={x(r.t_min)} y="66" width={bw} height="4" fill="var(--red)"><title>hard sensor conflict at minute {r.t_min}</title></rect>
      ))}
      <line x1={x(selected)} x2={x(selected)} y1="14" y2="164" stroke="var(--red)" strokeWidth="1.5" />
      <text x="8" y={h - 2} className="oi-axis">0 min</text>
      <text x={w - 8} y={h - 2} textAnchor="end" className="oi-axis">{n - 1} min</text>
    </svg>
  );
}

function EvidenceTable({ contributions }) {
  if (!contributions?.length) return <State kind="unavailable" compact title="No evidence">No sensor has reported anything for this evaluation.</State>;
  return (
    <div className="oi-scroll">
      <table className="ci-table">
        <thead><tr><th>Evidence</th><th>Reading</th><th>Age</th><th>Contribution</th><th>Status</th></tr></thead>
        <tbody>
          {contributions.map((c, i) => (
            <tr key={i} data-muted={c.state !== "used" ? "true" : undefined}>
              <td><strong>{c.kind}</strong>{c.sensor_id ? <span className="ci-meta"> · {c.sensor_id}</span> : null}<br /><span className="ci-meta">{c.source}</span></td>
              <td>{String(c.reading)}</td>
              <td>{c.age_s == null ? "—" : `${Math.round(c.age_s)} s`}</td>
              <td className="oi-num">{c.state === "used" ? (c.llr > 0 ? "+" : "") + c.llr.toFixed(2) : "—"}</td>
              <td><Chip tone={c.state === "used" ? "ok" : ["redundant", "trend_sample", "superseded", "ignored"].includes(c.state) ? "muted" : "warn"}>{c.state}</Chip>
                <div className="ci-meta">{c.note}</div></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function DecisionPanel({ decision, extraNotes }) {
  const d = decision;
  return (
    <div className="oi-decision">
      <div className="ci-stats">
        <Stat label="State" value={d.state} sub={d.leaning ? `leaning ${d.leaning.toLowerCase()}` : undefined} tone={STATE_TONE[d.state]} />
        <Stat label={d.state === "UNCERTAIN" ? "Leaning probability" : "Confidence"} value={d.reasons?.includes("no_live_evidence") ? undefined : pct(d.confidence)}
          unavailableReason="No live evidence" sub={d.p_occupied != null ? `P(occupied) ${d.p_occupied.toFixed(2)}` : undefined} />
        <Stat label="Last evidence" value={d.last_evidence_at ? fmtDateTime(d.last_evidence_at) : undefined}
          unavailableReason={d.last_reading_at ? `Newest reading ${fmtDateTime(d.last_reading_at)} is stale or invalid` : "None received"}
          sub={d.evidence_age_s != null ? `${Math.round(d.evidence_age_s)} s old` : undefined} />
      </div>
      <p className="oi-summary" role="status">{d.summary}</p>
      {d.reasons?.length > 0 && <p className="ci-meta">Why uncertain: {d.reasons.map((r) => REASON_TEXT[r] || r.replaceAll("_", " ")).join("; ")}</p>}
      {d.expected_silent?.length > 0 && (
        <div className="ci-state" data-kind="unavailable">
          <strong>Expected sensor not reporting</strong>
          <span>{d.expected_silent.join(", ")} is registered for this zone but has no live reading, so a vacant verdict is withheld.</span>
        </div>
      )}
      {(d.conflict.hard || d.conflict.soft) && (
        <div className="ci-state" data-kind={d.conflict.hard ? "error" : "unavailable"}>
          <strong>{d.conflict.hard ? "Hard sensor conflict" : "Soft sensor conflict"}</strong>
          <ul className="oi-list">{d.conflict.details.map((t, i) => <li key={i}>{t}</li>)}</ul>
        </div>
      )}
      <h4 className="oi-h">Evidence behind this decision</h4>
      <EvidenceTable contributions={d.contributions} />
      <h4 className="oi-h">Priors (never proof of presence)</h4>
      <KV label="Timetable">{d.priors.schedule.note}</KV>
      <KV label="Recent history">{d.priors.history.note}{d.priors.history.observations ? ` (${d.priors.history.observations} obs.)` : ""}</KV>
      <KV label="Sensor types not reporting">{d.missing_kinds.length ? d.missing_kinds.join(", ") : "none"}</KV>
      {extraNotes?.map((n, i) => <p key={i} className="ci-meta">{n}</p>)}
    </div>
  );
}

function MetricsTable({ overall }) {
  const rows = [["PIR only", overall.pir_only], ["Timetable only", overall.schedule_only],
    ["Fusion (uncertain → treated as occupied)", overall.fusion_fail_safe], ["Fusion (decided steps only)", overall.fusion_decided_only]];
  const f = (v) => (v == null ? "—" : v.toFixed(3));
  return (
    <div className="oi-scroll">
      <table className="ci-table">
        <thead><tr><th>Predictor</th><th>Accuracy</th><th>Precision</th><th>Recall</th><th>F1</th><th>False pos. rate</th><th>False neg. rate</th></tr></thead>
        <tbody>
          {rows.map(([n, m]) => (
            <tr key={n}><td>{n}{m.coverage != null ? <span className="ci-meta"> · coverage {pct(m.coverage)}</span> : null}</td>
              <td>{f(m.accuracy)}</td><td>{f(m.precision)}</td><td>{f(m.recall)}</td><td>{f(m.f1)}</td>
              <td>{f(m.false_positive_rate)}</td><td>{f(m.false_negative_rate)}</td></tr>
          ))}
        </tbody>
      </table>
      <p className="ci-meta">{overall.fusion_uncertain_steps} uncertain steps · {overall.fusion_confident_errors} confident errors
        · Brier {overall.fusion_calibration.brier ?? "—"} · calibration error {overall.fusion_calibration.ece ?? "—"}</p>
    </div>
  );
}

function EvaluationTable({ evaluation }) {
  return (
    <Card title="Evaluation on simulated scenarios" icon="cpu" actions={<Chip tone="warn">SIMULATED · not real-world accuracy</Chip>}>
      <h4 className="oi-h">Core scenarios ({evaluation.overall.fusion_fail_safe.n} steps)</h4>
      <MetricsTable overall={evaluation.overall} />
      {evaluation.stress && (
        <>
          <h4 className="oi-h">Stress scenarios: sensor outage and correlated misses ({evaluation.stress.overall.fusion_fail_safe.n} steps)</h4>
          <MetricsTable overall={evaluation.stress.overall} />
        </>
      )}
      <p className="ci-meta">{evaluation.warning}</p>
    </Card>
  );
}

function Simulation() {
  const [scenarios, setScenarios] = useState(null);
  const [name, setName] = useState("normal_lecture");
  const [run, setRun] = useState(null);
  const [t, setT] = useState(40);
  const [dec, setDec] = useState(null);
  const [decErr, setDecErr] = useState(null);
  const [evalr, setEvalr] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    let live = true;
    api.occIntelScenarios().then((r) => live && setScenarios(r.scenarios)).catch((e) => live && setErr(e.message));
    api.occIntelEvaluation().then((r) => live && setEvalr(r)).catch(() => {});
    return () => { live = false; };
  }, []);
  useEffect(() => {
    let live = true;
    api.occIntelScenario(name).then((r) => { if (live) { setRun(r); setT((x) => Math.min(x, r.timeline.length - 1)); } }).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, [name]);
  useEffect(() => {
    let live = true;
    api.occIntelScenarioDecision(name, t).then((r) => live && (setDec(r), setDecErr(null))).catch((e) => live && setDecErr(e.message));
    return () => { live = false; };
  }, [name, t]);

  const sc = useMemo(() => scenarios?.find((s) => s.name === name), [scenarios, name]);
  if (err) return <State kind="error" title="Could not load the simulation">{err}</State>;
  if (!scenarios) return <State kind="loading" title="Loading scenarios…" />;
  const current = run && run.scenario.name === name ? run : null; // ignore a result that belongs to the previously selected scenario
  const row = current?.timeline[t];
  return (
    <div className="oi-stack">
      <div className="oi-banner" role="note">
        <Chip tone="warn">SIMULATED</Chip>
        <span>Every record on this tab is generated by a deterministic simulator. Nothing here is a live sensor reading.</span>
      </div>
      <Card title="Scenario" icon="layers" actions={<SourceChip source="SIMULATED" />}>
        <label className="oi-field">Scenario
          <select value={name} onChange={(e) => setName(e.target.value)} aria-label="Simulation scenario">
            {scenarios.map((s) => <option key={s.name} value={s.name}>{s.name.replaceAll("_", " ")}{s.group === "stress" ? " (stress)" : ""}</option>)}
          </select>
        </label>
        {sc && (
          <>
            <p className="oi-desc">{sc.description}</p>
            <p className="ci-meta">Sensors: {sc.sensors.join(", ")} · timetable {sc.has_timetable ? "present" : "absent"} · expected: {sc.expected_behaviour}</p>
          </>
        )}
        {current ? (
          <>
            <Timeline timeline={current.timeline} selected={t} onSelect={setT} />
            <div className="oi-legend" aria-hidden="true">
              <span><i style={{ background: STATE_FILL.OCCUPIED }} />Occupied</span>
              <span><i style={{ background: STATE_FILL.VACANT }} />Vacant</span>
              <span><i style={{ background: STATE_FILL.UNCERTAIN }} />Uncertain</span>
              <span><i style={{ background: "var(--red)" }} />Hard conflict</span>
            </div>
            <label className="oi-field">Minute {t}
              <input type="range" min="0" max={current.timeline.length - 1} value={t} onChange={(e) => setT(Number(e.target.value))} aria-label="Scenario minute" />
            </label>
            {row && <p className="ci-meta">At minute {t}: ground truth {row.truth_occupied ? `occupied (${row.people} people)` : "empty"} · fusion {row.state}
              {row.in_session ? " · session timetabled" : ""}</p>}
          </>
        ) : <State kind="loading" title="Running scenario…" />}
      </Card>
      {decErr && <State kind="error" title="Could not load this decision">{decErr}</State>}
      {dec && !decErr && (
        <Card title={`Decision at minute ${t}`} icon="cpu" actions={<SourceChip source={dec.decision.data_source} />}>
          <DecisionPanel decision={dec.decision} />
        </Card>
      )}
      {evalr && <EvaluationTable evaluation={evalr} />}
    </div>
  );
}

function LiveZone() {
  const [zones, setZones] = useState(null);
  const [zoneId, setZoneId] = useState("");
  const [res, setRes] = useState(null);
  const [adv, setAdv] = useState(null);
  const [err, setErr] = useState(null);

  useEffect(() => {
    let live = true;
    api.listZones().then((z) => { if (live) { setZones(z); if (z.length) setZoneId(String(z[0].zone_id)); } }).catch((e) => live && setErr(e.message));
    return () => { live = false; };
  }, []);
  useEffect(() => {
    if (!zoneId) return undefined;
    let live = true;
    const load = () => api.occIntelZone(zoneId).then((r) => live && (setRes(r), setErr(null))).catch((e) => live && setErr(e.message));
    load();
    const id = setInterval(load, 15000);
    return () => { live = false; clearInterval(id); };
  }, [zoneId]);

  if (err) return <State kind="error" title="Could not load live occupancy">{err}</State>;
  if (!zones) return <State kind="loading" title="Loading zones…" />;
  if (!zones.length) return <State kind="empty" title="No zones configured">Create a zone with sensors to see live fusion here.</State>;
  const cur = res && String(res.zone_id) === String(zoneId) ? res : null; // ignore a result for a previously selected zone
  const curAdv = adv && String(adv.decision.zone_id) === String(zoneId) ? adv : null;
  const d = cur?.decision;
  return (
    <div className="oi-stack">
      <Card title="Live zone" icon="pin" actions={d ? <SourceChip source={d.data_source} /> : null}>
        <label className="oi-field">Zone
          <select value={zoneId} onChange={(e) => setZoneId(e.target.value)} aria-label="Zone">
            {zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}
          </select>
        </label>
        {cur && <p className="ci-meta">Existing automation engine verdict: <strong>{cur.existing_automation_state}</strong> (unchanged and still the authority). Fusion is advisory.</p>}
      </Card>
      {!cur ? <State kind="loading" title="Evaluating…" /> : (
        <>
          <Card title="Current decision" icon="cpu">
            <DecisionPanel decision={d} extraNotes={cur.notes} />
          </Card>
          <Card title="Recent sensor events (last 3 hours)" icon="info">
            {cur.timeline.length ? (
              <ul className="oi-list">{cur.timeline.slice(-12).reverse().map((e, i) => <li key={i}>{fmtDateTime(e.t)} — {e.occupied ? "presence" : "clear"} <Chip tone={e.source === "REAL" ? "ok" : "warn"}>{e.source}</Chip></li>)}</ul>
            ) : <State kind="empty" compact title="No sensor events">Nothing was recorded for this zone in the last 3 hours.</State>}
          </Card>
          <Card title="Automation advice (read-only)" icon="gear"
            actions={<button type="button" className="ci-btn ghost" onClick={() => api.occIntelAdvice(zoneId).then(setAdv).catch((e) => setErr(e.message))}>Check advice</button>}>
            <p className="ci-meta">Shows what the decision would allow for energy-saving actions. It issues no command and changes no rule.</p>
            {curAdv && (
              <>
                <Chip tone={curAdv.advice.zone_eligible ? "ok" : "warn"}>{curAdv.advice.zone_eligible ? "Zone conditions met (advisory)" : "Blocked"}</Chip>
                <ul className="oi-list">{curAdv.advice.blockers.map((b, i) => <li key={i}>{b}</li>)}</ul>
                <div className="oi-scroll"><table className="ci-table"><thead><tr><th>Device</th><th>Class</th><th>Eligible</th><th>Reason</th></tr></thead>
                  <tbody>{curAdv.advice.devices.map((x) => <tr key={x.device_id}><td>{x.name}</td><td>{x.criticality}</td><td>{x.eligible ? "yes (advisory)" : "no"}</td><td>{x.reason}</td></tr>)}</tbody></table></div>
              </>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

export default function OccupancyIntelligence() {
  const [mode, setMode] = useState("sim");
  return (
    <div className="ci-root oi-root">
      <div className="oi-head">
        <div>
          <h2>Occupancy intelligence</h2>
          <p className="ci-meta">Fuses PIR, mmWave, CO₂, the timetable and recent history into occupied / vacant / uncertain with the evidence shown. Advisory only.</p>
        </div>
      </div>
      <Tabs label="Occupancy intelligence mode" value={mode} onChange={setMode}
        tabs={[{ key: "sim", label: "Simulation" }, { key: "live", label: "Live zone" }]} />
      <div className="oi-body">{mode === "sim" ? <Simulation /> : <LiveZone />}</div>
    </div>
  );
}
