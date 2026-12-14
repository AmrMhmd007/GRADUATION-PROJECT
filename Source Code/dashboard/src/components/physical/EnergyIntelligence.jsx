import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import { Card, Chip, KV, State, Stat, Tabs } from "./ui";
import { fmtDateTime } from "./util";

// Energy intelligence: measured consumption, forecasts, anomaly signals and advisory optimisation.
// Measured, forecast and simulated values are drawn differently and labelled from the API's provenance.
// Missing readings are gaps in the line, never zero. Nothing here sends a command to any device.

const MODELS = ["seasonal_profile", "exp_smoothing_seasonal", "seasonal_naive_week", "moving_average_24h", "persistence", "exp_smoothing_level", "regression_schedule_occupancy"];
const POLICY_LABEL = { fixed_schedule: "Fixed schedule", existing_rule_based: "Existing rule-based (modelled)", occupancy_adaptive: "Occupancy-aware adaptive" };
const SEV_TONE = { high: "bad", medium: "warn", low: "warn", info: "muted" };
const num = (v, d = 1) => (v == null ? "—" : Number(v).toFixed(d));

function SourceChip({ source }) {
  const tone = source === "REAL" ? "ok" : source === "NONE" || !source ? "muted" : "warn";
  const text = source === "SIMULATED" ? "SIMULATED" : source === "MIXED" ? "MIXED real + simulated" : source === "REAL" ? "REAL" : "No data";
  return <Chip tone={tone} title="Where the readings came from">{text}</Chip>;
}

function Legend({ source }) {
  return (
    <div className="ei-legend" aria-label="Chart legend">
      <span><i data-k={source === "REAL" ? "real" : "sim"} />Measured ({source === "REAL" ? "real" : "simulated"})</span>
      <span><i data-k="fc" />Forecast</span>
      <span><i data-k="band" />80% prediction interval (empirical, when calibrated)</span>
      <span>Gaps = no reading (not zero)</span>
    </div>
  );
}

// points: [{i, y|null}] drawn as a polyline broken at gaps
function path(points, x, y) {
  let d = "";
  let pen = false;
  points.forEach((p) => {
    if (p.y == null) { pen = false; return; }
    d += `${pen ? "L" : "M"}${x(p.i).toFixed(1)},${y(p.y).toFixed(1)}`;
    pen = true;
  });
  return d;
}

function LineChart({ measured, forecast, band, markIndex, source, label }) {
  const w = 760;
  const h = 200;
  const n = Math.max(measured.length, (forecast?.length || 0) + (markIndex ?? 0));
  const ys = [...measured, ...(forecast || []), ...(band || []).flatMap((b) => [b.lo, b.hi])].map((p) => (p && typeof p === "object" ? p.y : p)).filter((v) => v != null);
  const max = Math.max(1, ...ys) * 1.08;
  const x = (i) => 36 + (i / Math.max(n - 1, 1)) * (w - 48);
  const y = (v) => h - 22 - (v / max) * (h - 40);
  const bandPath = band?.length
    ? `M${band.map((b) => `${x(b.i).toFixed(1)},${y(b.hi).toFixed(1)}`).join("L")}L${[...band].reverse().map((b) => `${x(b.i).toFixed(1)},${y(b.lo).toFixed(1)}`).join("L")}Z` : null;
  return (
    <>
      <svg viewBox={`0 0 ${w} ${h}`} className="ei-chart" role="img" aria-label={label}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}><line x1="36" x2={w - 8} y1={y(max * f / 1.08)} y2={y(max * f / 1.08)} className="oi-thresh" />
            <text x="4" y={y(max * f / 1.08) + 3} className="oi-axis">{num(max * f / 1.08, 1)}</text></g>
        ))}
        <text x="4" y="12" className="oi-axis">kWh per hour</text>
        {bandPath && <path d={bandPath} fill="rgba(26,115,200,.18)" stroke="none" />}
        <path d={path(measured.map((v, i) => ({ i, y: v })), x, y)} fill="none" stroke={source === "REAL" ? "var(--accent)" : "var(--sim)"} strokeWidth="1.8" strokeLinejoin="round" />
        {forecast && <path d={path(forecast.map((v, k) => ({ i: (markIndex ?? 0) + k, y: v })), x, y)} fill="none" stroke="var(--cyan)" strokeWidth="1.8" strokeDasharray="5 4" />}
        {markIndex != null && <><line x1={x(markIndex)} x2={x(markIndex)} y1="14" y2={h - 22} stroke="var(--red)" strokeWidth="1.2" />
          <text x={x(markIndex) + 4} y="24" className="oi-axis">forecast origin</text></>}
      </svg>
      <Legend source={source} />
    </>
  );
}

function AnomalyFeed({ anomalies }) {
  if (!anomalies?.length) return <State kind="empty" compact title="No anomaly signals">Nothing deviates from the baseline in this window. Missing readings never raise one.</State>;
  return (
    <ul className="ei-feed">
      {anomalies.map((a) => (
        <li key={a.id} data-sev={a.severity}>
          <div><Chip tone={SEV_TONE[a.severity]}>{a.severity}</Chip> <strong>{a.type.replaceAll("_", " ")}</strong>
            <span className="ci-meta"> · zone {a.zone_id}{a.device_id ? ` · device ${a.device_id}` : ""} · {fmtDateTime(a.start)} · {a.duration_min} min · {num(a.excess_kwh, 2)} kWh above baseline</span> <SourceChip source={a.provenance} /></div>
          <div>{a.explanation}</div>
          {a.supporting_readings?.length > 0 && (
            <div className="ci-meta">Supporting readings: {a.supporting_readings.slice(0, 3).map((r) => `${fmtDateTime(r.ts)}: ${r.observed_w} W (expected ${r.expected_w} W)`).join(" · ")}</div>
          )}
          <div className="ci-meta">{a.investigation_note}</div>
        </li>
      ))}
    </ul>
  );
}

function PolicyTable({ opt }) {
  const b = opt.baseline;
  return (
    <div className="oi-scroll">
      <table className="ci-table">
        <thead><tr><th>Policy</th><th>Energy (kWh)</th><th>Est. saving (kWh · %)</th><th>Range over 5 seeds (%)</th><th>Comfort lost (zone·min)</th>
          <th>Unoccupied device runtime (min)</th><th>False shutdowns</th><th>Shutdowns w/o confident vacancy</th></tr></thead>
        <tbody>
          <tr><td>As-is baseline (no policy)</td><td>{num(b.total_kwh)}</td><td>—</td><td>—</td><td>—</td><td>{b.unoccupied_device_runtime_min}</td><td>—</td><td>—</td></tr>
          {Object.entries(opt.policies).map(([k, p]) => {
            const u = opt.uncertainty[k].savings_pct_of_total;
            return (
              <tr key={k}><td>{POLICY_LABEL[k]}</td><td>{num(p.total_kwh)}</td><td>{num(p.savings_kwh)} · {num(p.savings_pct_of_total)}%</td>
                <td>{num(u.min)} to {num(u.max)}</td><td>{p.comfort_lost_zone_min} of {p.occupied_zone_min}</td>
                <td>{p.unoccupied_device_runtime_min}</td><td>{p.false_shutdown_events}{p.false_shutdown_at_arrival_boundary ? ` (${p.false_shutdown_at_arrival_boundary} at arrival)` : ""}</td>
                <td>{p.shutdowns_without_confident_vacancy}</td></tr>
            );
          })}
        </tbody>
      </table>
      <p className="ci-meta">Estimated savings against a simulated baseline. Not measured; never a real-world saving. Critical and manual-only devices are never switched; UNCERTAIN occupancy is never treated as vacant.</p>
    </div>
  );
}

function Simulation() {
  const [scenarios, setScenarios] = useState(null);
  const [name, setName] = useState("hvac_after_hours");
  const [model, setModel] = useState("seasonal_profile");
  const [origin, setOrigin] = useState(30);
  const [data, setData] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { let on = true; api.energyIntelScenarios().then((r) => on && setScenarios(r.scenarios)).catch((e) => on && setErr(e.message)); return () => { on = false; }; }, []);
  useEffect(() => {
    let on = true;
    api.energyIntelScenario(name, model, origin).then((r) => { if (on) { setData(r); setErr(null); } }).catch((e) => on && setErr(e.message));
    return () => { on = false; };
  }, [name, model, origin]);
  const sc = scenarios?.find((s) => s.name === name);
  const fresh = data && data.scenario.name === name && data.forecast.model === model;
  const view = useMemo(() => {
    if (!data) return null;
    const b = data.measured_series.building;
    const testStart = b.length - 168;          // the API returns 48 h of validation + the test week
    const at = testStart + origin;
    const fc = data.forecast.hourly.map((r) => r.kwh);
    const band = data.forecast.hourly.map((r, k) => ({ i: at + k, lo: r.lo, hi: r.hi })).filter((r) => r.lo != null && r.hi != null);
    return { measured: b.map((r) => r.kwh), fc, at, band };
  }, [data, origin]);
  const compare = useMemo(() => {
    if (!data) return [];
    return ["building", "zone_1", "zone_2", "zone_3"].map((k) => {
      const rows = data.measured_series[k].slice(-168);
      const known = rows.filter((r) => r.kwh != null);
      return { k, kwh: known.reduce((a, r) => a + r.kwh, 0), missing: rows.length - known.length };
    });
  }, [data]);
  const maxKwh = Math.max(1, ...compare.map((c) => c.kwh));
  return (
    <div className="oi-stack">
      <div className="oi-banner" role="status"><strong>SIMULATED</strong> Invented building, loads and operators with known ground truth. Nothing here is a real measurement or a real saving.</div>
      {err && <State kind="error" title="Could not load the scenario">{err}</State>}
      <Card title="Scenario" icon="bolt" actions={<Chip tone="warn">SIMULATED</Chip>}>
        <label className="oi-field">Scenario
          <select value={name} onChange={(e) => setName(e.target.value)}>
            {(scenarios || []).map((s) => <option key={s.name} value={s.name}>{s.name.replaceAll("_", " ")}</option>)}
          </select>
        </label>
        {sc && <><p className="oi-desc">{sc.description}</p><p className="ci-meta">Expected: {sc.expected_behaviour}</p></>}
        <label className="oi-field">Forecast model
          <select value={model} onChange={(e) => setModel(e.target.value)}>{MODELS.map((m) => <option key={m} value={m}>{m}</option>)}</select>
        </label>
        <label className="oi-field">Forecast origin: test-week hour {origin}
          <input type="range" min="0" max="144" step="6" value={origin} onChange={(e) => setOrigin(Number(e.target.value))} aria-label="Forecast origin hour" />
        </label>
      </Card>
      {!fresh && !err && <State kind="loading" title="Running the scenario…" />}
      {fresh && view && (
        <>
          <Card title="Building consumption: measured and forecast" icon="bolt"
            actions={<><SourceChip source="SIMULATED" /><Chip tone="info">FORECAST {data.forecast.model} v{data.forecast.model_version}</Chip></>}>
            <LineChart measured={view.measured} forecast={view.fc} band={view.band} markIndex={view.at} source="SIMULATED" label="Hourly building energy, measured and forecast" />
            <p className="ci-meta">The measured line continues past the forecast origin only so the forecast can be compared with what happened; the model never saw it.</p>
            <div className="ci-stats">
              {[1, 6, 24].map((H) => {
                const t = data.forecast.total_kwh[H];
                const iv = data.forecast.intervals[H];
                return <Stat key={H} label={`Next ${H} h (forecast)`} value={t == null ? undefined : `${num(t, 2)} kWh`}
                  unavailableReason="Not enough valid history for this model"
                  sub={iv ? `80% interval ${num(iv.lo, 2)} to ${num(iv.hi, 2)} (n=${iv.calibration_n})` : "no calibrated interval"} />;
              })}
            </div>
            <KV label="History used until">{fmtDateTime(data.forecast.history_used_until)} (nothing after the origin is used)</KV>
            <KV label="Input coverage (last 168 h)">{data.forecast.input_coverage_168h == null ? "Unavailable" : `${Math.round(data.forecast.input_coverage_168h * 100)}%`}</KV>
            <KV label="Input provenance"><SourceChip source={data.forecast.input_provenance} /></KV>
          </Card>
          <Card title="Anomaly feed (investigation signals)" icon="cpu" actions={<SourceChip source="SIMULATED" />}>
            <p className="ci-meta">Ground truth: {data.anomaly_score.truth_events} injected event(s); detected {data.anomaly_score.detected_truth}; false alerts {data.anomaly_score.false_alerts}. Data gaps: {data.anomaly_score.data_gap_count} (reported, never alerted).</p>
            <AnomalyFeed anomalies={data.anomalies.anomalies} />
          </Card>
          <Card title="Zone and building comparison (test week, measured kWh)" icon="building" actions={<SourceChip source="SIMULATED" />}>
            <div className="ei-bars">
              {compare.map((c) => (
                <div className="ei-bar" key={c.k}><span>{c.k.replace("_", " ")}</span><span><b style={{ width: `${(c.kwh / maxKwh) * 100}%` }} /></span>
                  <span>{num(c.kwh)} kWh{c.missing ? ` · ${c.missing} h missing` : ""}</span></div>
              ))}
            </div>
            <p className="ci-meta">Hours with no reading are excluded and counted as missing; they are not zero, so totals with missing hours are lower bounds.</p>
          </Card>
          <Card title="Optimisation policies vs baseline (advisory)" icon="gear" actions={<><SourceChip source="SIMULATED" /><Chip tone="warn">ESTIMATE</Chip></>}>
            <PolicyTable opt={data.optimization} />
            {data.optimization.sample_recommendations?.length > 0 && (
              <>
                <h4 className="oi-h">Example recommendations (explainable, never executed)</h4>
                <ul className="oi-list">
                  {data.optimization.sample_recommendations.slice(0, 4).map((r, i) => (
                    <li key={i}>{fmtDateTime(r.ts)} · {r.device}: recommend OFF ({r.occupancy_state} {Math.round((r.confidence || 0) * 100)}%, about {r.estimated_saving_w} W). {r.reason}</li>
                  ))}
                </ul>
              </>
            )}
          </Card>
          <Card title="Data quality" icon="info">
            <KV label="Readings">{data.quality.total_readings} total · {data.quality.usable_readings} usable</KV>
            <KV label="Flags">{Object.keys(data.quality.flag_counts).length ? JSON.stringify(data.quality.flag_counts) : "none"}</KV>
            <KV label="Gaps">{data.quality.gap_count} detected</KV>
            <p className="ci-meta">{data.quality.note}</p>
          </Card>
        </>
      )}
    </div>
  );
}

function Live() {
  const [st, setSt] = useState(null);
  const [cur, setCur] = useState(null);
  const [ser, setSer] = useState(null);
  const [fc, setFc] = useState(null);
  const [zones, setZones] = useState([]);
  const [zoneId, setZoneId] = useState("");
  const [an, setAn] = useState(null);
  const [rec, setRec] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => {
    let on = true;
    const load = (p, set) => p.then((r) => on && set(r)).catch((e) => on && setErr(e.message));
    load(api.energyIntelStatus(), setSt);
    load(api.energyIntelCurrent(), setCur);
    load(api.energyIntelSeries(null, 168), setSer);
    load(api.energyIntelForecast(null, 24), setFc);
    api.listZones().then((z) => { if (on) { setZones(z); if (z.length) setZoneId(String(z[0].zone_id)); } }).catch(() => {});
    return () => { on = false; };
  }, []);
  useEffect(() => {
    if (!zoneId) return undefined;
    let on = true;
    api.energyIntelAnomalies(zoneId).then((r) => on && setAn(r)).catch((e) => on && setErr(e.message));
    api.energyIntelRecommendations(zoneId).then((r) => on && setRec(r)).catch((e) => on && setErr(e.message));
    return () => { on = false; };
  }, [zoneId]);
  return (
    <div className="oi-stack">
      {err && <State kind="error" title="Part of the live view could not load">{err}</State>}
      <Card title="Data status" icon="info" actions={st && <SourceChip source={st.provenance} />}>
        {!st ? <State kind="loading" compact /> : (
          <>
            <div className="ci-stats">
              <Stat label="Readings stored" value={st.readings_total || undefined} unavailableReason="No energy readings yet" />
              <Stat label="Latest reading" value={st.latest_reading ? fmtDateTime(st.latest_reading) : undefined} unavailableReason="None received"
                sub={st.stale ? "STALE" : st.latest_age_s != null ? `${st.latest_age_s} s old` : undefined} tone={st.stale ? "warn" : undefined} />
              <Stat label="History" value={st.history_days == null ? undefined : `${st.history_days} days`} unavailableReason="No history" />
              <Stat label="Devices reporting" value={`${st.devices_with_readings} of ${st.devices_total}`} />
            </div>
            <ul className="oi-list">{st.limitations.map((t, i) => <li key={i}>{t}</li>)}</ul>
          </>
        )}
      </Card>
      <Card title="Current measured consumption" icon="bolt" actions={cur && <SourceChip source={cur.provenance} />}>
        {!cur ? <State kind="loading" compact /> : (
          <>
            <div className="ci-stats">
              <Stat label="Known total power" value={cur.known_total_w == null ? undefined : `${num(cur.known_total_w, 0)} W`} unavailableReason="No fresh sourced reading"
                sub={`${cur.devices_counted} device(s) counted · ${cur.devices_unknown_or_stale} unknown or stale`} />
            </div>
            <div className="oi-scroll"><table className="ci-table">
              <thead><tr><th>Device</th><th>Power</th><th>Source</th><th>Last reading</th></tr></thead>
              <tbody>{cur.devices.map((d) => (
                <tr key={d.device_id} data-muted={d.stale || d.current_power_w == null ? "true" : undefined}><td>{d.name}<br /><span className="ci-meta">{d.criticality}</span></td>
                  <td>{d.current_power_w == null ? <em className="ci-meta">Unavailable</em> : `${num(d.current_power_w, 0)} W`}</td>
                  <td><SourceChip source={d.power_source} /></td>
                  <td>{d.last_reading ? fmtDateTime(d.last_reading) : "None"}{d.stale ? <Chip tone="warn">stale</Chip> : null}</td></tr>))}</tbody>
            </table></div>
            <p className="ci-meta">{cur.note}</p>
          </>
        )}
      </Card>
      <Card title="Historical consumption and forecast (building)" icon="bolt" actions={ser && <SourceChip source={ser.provenance} />}>
        {!ser ? <State kind="loading" compact /> : (
          <>
            <LineChart measured={ser.hours.map((h) => h.kwh)} forecast={fc?.available ? fc.hourly.map((h) => h.kwh) : null} markIndex={fc?.available ? ser.hours.length : null}
              source={ser.provenance === "REAL" ? "REAL" : "SIMULATED"} label="Hourly building energy, last 7 days, with forecast" />
            <KV label="Coverage">{ser.coverage == null ? "Unavailable" : `${Math.round(ser.coverage * 100)}% of hours have enough readings`}</KV>
            <KV label="Gaps">{ser.quality.gap_count} detected{ser.quality.stale ? " · data is stale" : ""}</KV>
            {fc && !fc.available && <State kind="unavailable" compact title="Forecast unavailable">{fc.reason}</State>}
            {fc?.available && <KV label="Forecast">{fc.model} v{fc.model_version}: {num(fc.total_kwh, 2)} kWh over the next {fc.horizon_h} h (accuracy on live data is unmeasured; {fc.interval_note})</KV>}
          </>
        )}
      </Card>
      <Card title="Zone" icon="building">
        <label className="oi-field">Zone
          <select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>{zones.map((z) => <option key={z.zone_id} value={z.zone_id}>{z.name}</option>)}</select>
        </label>
        <h4 className="oi-h">Anomaly signals</h4>
        {!an || String(an.zone_id) !== zoneId ? <State kind="loading" compact /> : an.available === false
          ? <State kind="unavailable" compact title="Anomaly detection unavailable">{an.reason}</State>
          : <><AnomalyFeed anomalies={an.anomalies} /><p className="ci-meta">{an.note}</p></>}
        <h4 className="oi-h">Advisory recommendations (no command is ever sent)</h4>
        {!rec || String(rec.zone_id) !== zoneId ? <State kind="loading" compact /> : (
          <>
            <KV label="Occupancy decision">{rec.occupancy.state} · <SourceChip source={rec.occupancy.data_source} /></KV>
            {rec.blockers.length > 0 && <ul className="oi-list">{rec.blockers.map((b, i) => <li key={i}>{b}</li>)}</ul>}
            <div className="oi-scroll"><table className="ci-table">
              <thead><tr><th>Device</th><th>Recommendation</th><th>Estimated saving</th><th>Why</th></tr></thead>
              <tbody>{rec.devices.map((d) => (
                <tr key={d.device_id}><td>{d.name}<br /><span className="ci-meta">{d.criticality}</span></td>
                  <td><Chip tone={d.recommendation === "RECOMMEND_OFF" ? "warn" : "muted"}>{d.recommendation === "RECOMMEND_OFF" ? "Would recommend off" : "No action"}</Chip></td>
                  <td>{d.estimated_saving_w == null ? <em className="ci-meta">Unavailable</em> : `${d.estimated_saving_w} W`}<div className="ci-meta">{d.estimate_basis}</div></td>
                  <td>{d.explanation}</td></tr>))}</tbody>
            </table></div>
            <p className="ci-meta">{rec.note}</p>
          </>
        )}
      </Card>
    </div>
  );
}

function Evaluation() {
  const [r, setR] = useState(null);
  const [err, setErr] = useState(null);
  useEffect(() => { let on = true; api.energyIntelEvaluation().then((x) => on && setR(x)).catch((e) => on && setErr(e.message)); return () => { on = false; }; }, []);
  if (err) return <State kind="error" title="Could not load the evaluation">{err}</State>;
  if (!r) return <State kind="loading" title="Loading evaluation…" />;
  if (!r.available) return <State kind="unavailable" title="Evaluation results not generated">{r.reason}</State>;
  const f = r.forecast.normal_lecture_day.building;
  const heldA = r.anomaly.heldout_seeds;
  const sum = (arr, k) => arr.reduce((a, x) => a + x[k], 0);
  const held = Object.values(heldA).flat();
  return (
    <div className="oi-stack">
      <div className="oi-banner" role="status"><strong>SIMULATED</strong> Held-out test week, chronological split (train 14 d, validation 7 d, test 7 d). Not real-world accuracy.
        {r.stale && <> <Chip tone="bad">STALE: the simulator changed since these results were generated</Chip></>}</div>
      <Card title="Forecast accuracy: normal lecture week, building level (test week)" icon="cpu" actions={<SourceChip source="SIMULATED" />}>
        <div className="oi-scroll"><table className="ci-table">
          <thead><tr><th>Model</th>{["1", "6", "24"].map((H) => <th key={H}>{H} h: MAE · RMSE · MAPE</th>)}<th>24 h interval coverage</th></tr></thead>
          <tbody>{Object.entries(f.models).map(([m, v]) => (
            <tr key={m}><td>{m} <span className="ci-meta">v{v.version}</span>{["persistence", "moving_average_24h", "seasonal_naive_week"].includes(m) ? <span className="ci-meta"> · baseline</span> : null}
              {f.selected_by_validation_mae["24"] === m ? <Chip tone="ok">selected (validation)</Chip> : null}</td>
              {["1", "6", "24"].map((H) => <td key={H}>{num(v.test[H].mae, 3)} · {num(v.test[H].rmse, 3)} · {v.test[H].mape == null ? "n/a" : `${(v.test[H].mape * 100).toFixed(1)}%`}</td>)}
              <td>{v.test["24"].interval_coverage == null ? "n/a" : `${Math.round(v.test["24"].interval_coverage * 100)}% (nominal 80%)`}</td></tr>))}</tbody>
        </table></div>
        <p className="ci-meta">MAE/RMSE in kWh over the horizon total. MAPE shown only when every actual is large enough. {f.note}</p>
      </Card>
      <Card title="Anomaly detection against injected ground truth" icon="cpu" actions={<SourceChip source="SIMULATED" />}>
        <p className="ci-meta">Seed 0 (tuned on): {sum(r.anomaly.seed_0, "detected_truth")} of {sum(r.anomaly.seed_0, "truth_events")} injected events detected, {sum(r.anomaly.seed_0, "false_alerts")} false alerts over {r.anomaly.seed_0.length} scenarios.
          Held-out noise seeds 1-4: {sum(held, "detected_truth")} of {sum(held, "truth_events")} detected, {sum(held, "false_alerts")} false alerts over {held.length} scenario runs.</p>
      </Card>
      <Card title="Optimisation policies, summed over all scenarios (estimates)" icon="gear" actions={<><SourceChip source="SIMULATED" /><Chip tone="warn">ESTIMATE</Chip></>}>
        <div className="oi-scroll"><table className="ci-table">
          <thead><tr><th>Scenario</th><th>Baseline kWh</th>{Object.values(POLICY_LABEL).map((l) => <th key={l}>{l}: saving %</th>)}<th>Adaptive comfort lost (min)</th></tr></thead>
          <tbody>{Object.entries(r.optimization).map(([n, o]) => (
            <tr key={n}><td>{n.replaceAll("_", " ")}</td><td>{num(o.baseline.total_kwh)}</td>
              {Object.keys(POLICY_LABEL).map((p) => <td key={p}>{num(o.policies[p].savings_pct_of_total)}%</td>)}
              <td>{o.policies.occupancy_adaptive.comfort_lost_zone_min}</td></tr>))}</tbody>
        </table></div>
      </Card>
    </div>
  );
}

const MODES = [
  { key: "live", label: "Live readings", hint: "What the meters report now, with a forecast and the unusual behaviour found. Real data only; a missing reading is a gap, never zero." },
  { key: "sim", label: "What-if simulation", hint: "A simulated week you can play with to see how the forecast and the saving policies behave. Everything here is simulated and labelled so." },
  { key: "eval", label: "Model accuracy", hint: "How good the forecasts and anomaly detection are on a held-out test week. Simulated data: not real-world accuracy." },
];

export default function EnergyIntelligence() {
  const [mode, setMode] = useState("live");
  const cur = MODES.find((m) => m.key === mode);
  return (
    <div className="ci-root oi-root">
      <div className="oi-head">
        <h2>Energy</h2>
        <p className="ci-meta">Nothing here controls a device: forecasts and anomalies are signals to investigate, and savings are estimates.</p>
      </div>
      <Tabs label="Energy views" value={mode} onChange={setMode} tabs={MODES.map(({ key, label }) => ({ key, label }))} />
      <p className="ci-meta" style={{ margin: "8px 0 12px" }}>{cur.hint}</p>
      <div className="oi-body">{mode === "live" ? <Live /> : mode === "sim" ? <Simulation /> : <Evaluation />}</div>
    </div>
  );
}
