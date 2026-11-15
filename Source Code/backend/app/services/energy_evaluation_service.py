"""
Evaluation harness for Phase 3B (SIMULATED data only). Nothing here reads the
database or the clock.

Forecasting: chronological split of the 28-day series into train (days 0-13),
validation (14-20) and test (21-27). Models are fitted on train; interval
calibration and model selection use validation only; for the test week models
are refitted on train+validation (never the test week) and forecast
rolling origins every 3 hours with history strictly before each origin.
"""
from __future__ import annotations

import datetime
import functools

from . import energy_data_service as data
from . import energy_forecast_service as fc
from . import energy_simulation_service as sim

SCOPES = {"building": None, "zone_1": 1, "zone_2": 2}
TRAIN_H, VAL_H, TEST_H = 14 * 24, 7 * 24, 7 * 24


@functools.lru_cache(maxsize=32)
def _run(name: str, so: int = 0):
    return sim.build(name, so, True)


@functools.lru_cache(maxsize=32)
def prepare(name: str, so: int = 0) -> dict:
    run = _run(name, so)
    start, end = sim.BASE, sim.BASE + datetime.timedelta(days=sim.N_DAYS)
    cfg = data.PipelineConfig(interval_s=900)
    val = data.validate_all(run.readings, None, cfg)
    exp_dev = {z: [d for d, m in sim.DEVICES.items() if m[0] == z] for z in sim.ZONES}
    zones = list(sim.ZONES)
    series = {"building": data.hourly_series(val, start, end, "building", None, exp_dev, zones, cfg)}
    for z in zones:
        series[f"zone_{z}"] = data.hourly_series(val, start, end, "zone", z, exp_dev, None, cfg)
    hours = [b["hour"] for b in series["building"]]

    def sess_frac(z):
        return {h: sum(run.in_session[z][i] for i in range(k * 4, k * 4 + 4)) / 4.0 for k, h in enumerate(hours)}

    session = {"building": {h: sum(sess_frac(z)[h] for z in zones) for h in hours}}
    for z in zones:
        session[f"zone_{z}"] = sess_frac(z)
    occ = {}
    for z in zones:
        occ[f"zone_{z}"] = {sim.ts_of(i): (1.0 if d["state"] == "OCCUPIED" else 0.0) for i, d in run.decisions[z].items() if i % 4 == 0}
    occ["building"] = {h: sum(occ[f"zone_{z}"][h] for z in zones) / len(zones) for h in occ["zone_1"]}
    return {"run": run, "series": series, "session": session, "occ": occ, "hours": hours, "validation": val}


def evaluate_forecasts(name: str, scope: str = "building", models=None, step: int = 3, so: int = 0) -> dict:
    p = prepare(name, so)
    s = p["series"][scope]
    hours = [b["hour"] for b in s]
    values = [b["kwh"] for b in s]
    sp = fc.chronological_split(len(s), TRAIN_H, VAL_H, TEST_H)
    session, occ = p["session"][scope], p["occ"][scope]
    res = {}
    for mname in (models or fc.MODELS):
        m = fc.MODELS[mname]
        st_val = m.fit(hours[:sp["train"][1]], values[:sp["train"][1]], session, occ)
        vrec = fc.rolling_forecasts(m, st_val, hours, values, session, occ, sp["validation"][0], sp["validation"][1], step)
        calib = fc.calibrate_intervals(vrec)
        st_test = m.fit(hours[:sp["test"][0]], values[:sp["test"][0]], session, occ)
        trec = fc.rolling_forecasts(m, st_test, hours, values, session, occ, sp["test"][0], sp["test"][1], step)
        res[mname] = {"version": m.version,
                      "validation": {str(H): fc.horizon_metrics(vrec, H) for H in fc.HORIZONS},
                      "test": {str(H): fc.horizon_metrics(trec, H, calib) for H in fc.HORIZONS}}
    best = {str(H): min((n for n in res if res[n]["validation"][str(H)]["mae"] is not None),
                        key=lambda n: res[n]["validation"][str(H)]["mae"], default=None) for H in fc.HORIZONS}
    return {"source": "SIMULATED", "scenario": name, "scope": scope,
            "split_hours": {k: list(v) for k, v in sp.items()},
            "input_provenance": data.series_provenance(s), "input_coverage": data.series_coverage(s),
            "models": res, "selected_by_validation_mae": best,
            "note": "Selection uses validation MAE only; test numbers are held-out. Simulated data, not real accuracy."}


# ------------------------------------------------------------- anomalies ----
from . import energy_anomaly_service as anom  # noqa: E402


def detect_anomalies(name: str, so: int = 0) -> dict:
    """Run the anomaly detector over the test week of one scenario. The baseline
    is fitted on days 0-13 and its residual scale on days 14-20 only."""
    p = prepare(name, so)
    run, val = p["run"], p["validation"]
    t0, t1, t2, t3 = sim.BASE, sim.ts_of(sim.VAL_DAY * sim.SPD), sim.ts_of(sim.TEST_STEP), sim.BASE + datetime.timedelta(days=sim.N_DAYS)
    out, all_events, gaps = {}, [], []
    for z in sim.ZONES:
        devs = [d for d, m in sim.DEVICES.items() if m[0] == z]
        train = anom.zone_points(val, z, devs, t0, t1)
        vpts = anom.zone_points(val, z, devs, t1, t2)
        test = anom.zone_points(val, z, devs, t2, t3)
        b = anom.fit_baseline(train, vpts)
        meta = {d: sim.device_meta(d) for d in devs}
        dbase = {d: anom.device_baseline(train, d) for d in devs}
        decisions = {sim.ts_of(i): d for i, d in run.decisions[z].items() if i >= sim.TEST_STEP}
        has_tt = bool(sim.ZONES[z]["sessions"])
        insess = {sim.ts_of(i): (run.in_session[z][i] if has_tt else None) for i in range(sim.TEST_STEP, sim.N_STEPS)}
        r = anom.detect(z, test, b, meta, dbase, decisions, insess)
        all_events += r["anomalies"]
        gaps += [dict(g, zone_id=z) for g in r["data_gaps"]]
    return {"source": "SIMULATED", "scenario": name, "anomalies": all_events, "data_gaps": gaps}


def _overlap(ev, tr) -> bool:
    a0, a1 = datetime.datetime.fromisoformat(ev["start"]), datetime.datetime.fromisoformat(ev["end"])
    b0, b1 = sim.ts_of(tr["start_step"]), sim.ts_of(tr["end_step"])
    return ev["zone_id"] == tr["zone_id"] and a0 < b1 and b0 < a1


def score_anomalies(name: str, so: int = 0) -> dict:
    res = detect_anomalies(name, so)
    truth = sim.truth_labels(_run(name, so))
    alerts = anom.alertable([e for e in res["anomalies"] if not e["explained_by_occupancy"]], "low")
    matched_truth = [t for t in truth if any(_overlap(a, t) for a in alerts)]
    matched_alerts = [a for a in alerts if any(_overlap(a, t) for t in truth)]
    delays = []
    for t in matched_truth:
        first = min((a for a in alerts if _overlap(a, t)), key=lambda a: a["start"])
        delays.append(round((datetime.datetime.fromisoformat(first["start"]) - sim.ts_of(t["start_step"])).total_seconds() / 60))
    return {"scenario": name, "seed_offset": so, "truth_events": len(truth), "alerts": len(alerts), "true_alerts": len(matched_alerts),
            "false_alerts": len(alerts) - len(matched_alerts), "detected_truth": len(matched_truth),
            "missed_truth": [t["description"] for t in truth if t not in matched_truth],
            "start_offset_min": delays, "info_events": len([e for e in res["anomalies"] if e not in alerts]),
            "alert_types": sorted({a["type"] for a in alerts}), "data_gap_count": len(res["data_gaps"])}


# ---------------------------------------------------------- optimisation ----
from . import energy_optimization_service as opt  # noqa: E402

SEEDS = (0, 1, 2, 3, 4)


def _stats(xs):
    return {"mean": round(sum(xs) / len(xs), 3), "min": round(min(xs), 3), "max": round(max(xs), 3), "n_seeds": len(xs)}


def evaluate_optimization(name: str, seeds=SEEDS) -> dict:
    """Policy comparison over the scenario's focus days. Seed 0 is the headline run;
    the other seeds re-draw the simulator noise (attendance, sensor misses) and give a
    range, which is the only uncertainty estimate available on simulated data."""
    runs = [opt.compare(sim.build(name, so, False)) for so in seeds]
    head = runs[0]
    out = {"source": "SIMULATED", "scenario": name, "focus_days": list(sim.SCENARIOS[name].focus_days),
           "baseline": {k: v for k, v in head["baseline"].items() if k != "recommendations"}, "policies": {}, "uncertainty": {}}
    for p in opt.POLICIES:
        r = dict(head["policies"][p])
        recs = r.pop("recommendations")
        out["policies"][p] = r
        if p == "occupancy_adaptive":
            out["sample_recommendations"] = recs[:12]
        out["uncertainty"][p] = {
            "savings_kwh": _stats([x["policies"][p]["savings_kwh"] for x in runs]),
            "savings_pct_of_total": _stats([x["policies"][p]["savings_pct_of_total"] for x in runs]),
            "comfort_lost_zone_min": _stats([x["policies"][p]["comfort_lost_zone_min"] for x in runs]),
            "false_shutdown_events_total": sum(x["policies"][p]["false_shutdown_events"] for x in runs),
            "shutdowns_without_confident_vacancy_total": sum(x["policies"][p]["shutdowns_without_confident_vacancy"] for x in runs),
            "critical_or_manual_switched_total": sum(x["policies"][p]["constraint_checks"]["critical_devices_switched"]
                                                     + x["policies"][p]["constraint_checks"]["manual_only_devices_switched"] for x in runs)}
    return out


def evaluate_all(full: bool = True) -> dict:
    names = sim.scenario_names()
    res = {"source": "SIMULATED", "generated_by": "scripts/evaluate_energy_intelligence.py", "scenarios": names,
           "simulator_digests": {n: sim.readings_digest(n) for n in names},
           "forecast_models": {m: fc.MODELS[m].version for m in fc.MODELS}, "forecast": {}, "anomaly": {}, "optimization": {}}
    for n in names:
        res["forecast"][n] = {"building": evaluate_forecasts(n, "building")}
    for sc in ("zone_1", "zone_2"):
        res["forecast"]["normal_lecture_day"][sc] = evaluate_forecasts("normal_lecture_day", sc)
    heldout = {}
    for so in (1, 2):
        heldout[str(so)] = evaluate_forecasts("normal_lecture_day", "building", so=so)
    res["forecast_heldout_seeds"] = heldout
    res["anomaly"]["seed_0"] = [score_anomalies(n, 0) for n in names]
    res["anomaly"]["heldout_seeds"] = {}
    for so in (1, 2, 3, 4):
        res["anomaly"]["heldout_seeds"][str(so)] = [score_anomalies(n, so) for n in names]
        _run.cache_clear(); prepare.cache_clear()
    for n in names:
        res["optimization"][n] = evaluate_optimization(n)
    return res
