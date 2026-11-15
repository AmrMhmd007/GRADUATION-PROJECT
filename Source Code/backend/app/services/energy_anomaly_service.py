"""
Energy anomaly detection (Phase 3B). Pure functions, read-only, deterministic.

An anomaly here is an INVESTIGATION SIGNAL: consumption that differs from what
the seasonal baseline expects. It is not proof of equipment failure or waste,
and every anomaly says so.

Method
  1. Baseline: mean power per (day-of-week, quarter-hour) slot from the TRAINING
     window only. Residual scale: median absolute deviation of out-of-sample
     residuals on the VALIDATION window, per (weekend?, hour) class.
  2. A step is "high" when the zone's total power exceeds the baseline by more
     than max(K x scale, MIN_EXCESS_W). Runs of >= 2 consecutive valid high steps
     become candidate events (runs close up across <= 2 valid, non-missing steps).
  3. Classification uses the occupancy fusion decisions and the timetable:
       device_left_on_unoccupied  fusion VACANT (confidence >= 0.85, no conflict)
                                  for >= 80 % of the run, run >= 4 steps, and a
                                  switchable non-critical device explains it
       unscheduled_use            outside the timetable but zone OCCUPIED: info only
       after_hours_consumption    outside the timetable, occupancy not confirmed
       consumption_spike          short (<= 8 steps) run otherwise
       baseline_deviation         longer run otherwise
     A run that coincides with an OCCUPIED zone inside a timetabled session is
     reported as info "explained by occupancy", not as waste.
     "Explained by occupancy" inside a session only applies while the excess stays
     below OCC_EXPLAINS_MAX_W (1 kW, a heuristic): larger excesses are still alerted.
     Events under MIN_ALERT_KWH (0.25 kWh) are info only (weather-level noise).
  4. Daily baseline deviation: a day >= 20 % and >= 3 kWh above expectation that
     contains no other event (days with < 90 % valid steps are skipped).

Missing data never creates an anomaly: a step without a complete set of device
readings is "missing", breaks runs, and is reported separately in data_gaps.
UNCERTAIN occupancy is never described as vacant.
"""
from __future__ import annotations

import datetime
import statistics
from dataclasses import dataclass

from .energy_data_service import provenance

STEP_S = 900
K_SCALE = 5.0
MIN_EXCESS_W = 250.0
SCALE_FLOOR_W = 60.0
MIN_RUN = 2
VACANT_CONF = 0.85
NOTE = "Investigation signal only: not proof of equipment failure or waste."
MIN_ALERT_KWH = 0.25        # below this excess an event is "info" (negligible energy; weather noise level)
OCC_EXPLAINS_MAX_W = 1000.0  # in-session excess above this is not attributed to attendance alone
SEVERITY_ORDER = {"info": 0, "low": 1, "medium": 2, "high": 3}


@dataclass
class Baseline:
    mean: dict         # (weekday, quarter-hour of day) -> W
    scale: dict        # (is_weekend, hour) -> W
    global_scale: float
    n_train: int


def _slot(ts):
    return (ts.weekday(), ts.hour * 4 + ts.minute // 15)


def zone_points(validated, zone_id, device_ids, start, end, step_s=STEP_S) -> dict:
    """ts -> {"w": total W or None, "src": provenance, "dev": {id: W|None}}.
    A step's total is None unless EVERY expected device has a usable power reading."""
    by = {}
    for v in validated:
        r = v.reading
        if not v.usable or v.quantity != "power" or r.zone_id != zone_id or not (start <= r.ts < end):
            continue
        by.setdefault(r.ts, {})[r.device_id] = (v.value, r.source)
    pts, t = {}, start
    while t < end:
        row = by.get(t, {})
        dev = {d: (row[d][0] if d in row else None) for d in device_ids}
        miss = any(x is None for x in dev.values())
        pts[t] = {"w": None if miss else sum(dev.values()), "dev": dev,
                  "src": provenance(row[d][1] for d in row) if row else "NONE"}
        t += datetime.timedelta(seconds=step_s)
    return pts


def fit_baseline(train: dict, val: dict) -> Baseline:
    slots = {}
    for ts, p in train.items():
        if p["w"] is not None:
            slots.setdefault(_slot(ts), []).append(p["w"])
    mean = {k: sum(v) / len(v) for k, v in slots.items()}
    res = {}
    for ts, p in val.items():
        e = mean.get(_slot(ts))
        if p["w"] is not None and e is not None:
            res.setdefault((ts.weekday() >= 5, ts.hour), []).append(p["w"] - e)
    scale = {}
    for k, r in res.items():
        med = statistics.median(r)
        scale[k] = max(SCALE_FLOOR_W, 1.4826 * statistics.median([abs(x - med) for x in r]))
    allr = [x for r in res.values() for x in r]
    g = max(SCALE_FLOOR_W, 1.4826 * statistics.median([abs(x) for x in allr])) if allr else SCALE_FLOOR_W
    return Baseline(mean, scale, g, sum(len(v) for v in slots.values()))


def device_baseline(train: dict, dev_id) -> dict:
    s = {}
    for ts, p in train.items():
        w = p["dev"].get(dev_id)
        if w is not None:
            s.setdefault(_slot(ts), []).append(w)
    return {k: sum(v) / len(v) for k, v in s.items()}


def _threshold(b: Baseline, ts) -> float:
    return max(K_SCALE * b.scale.get((ts.weekday() >= 5, ts.hour), b.global_scale), MIN_EXCESS_W)


def _runs(test: dict, b: Baseline):
    ts_sorted = sorted(test)
    hi = []
    for ts in ts_sorted:
        w = test[ts]["w"]
        e = b.mean.get(_slot(ts))
        if w is None or e is None:
            hi.append(None)         # missing: neither high nor normal
        else:
            hi.append((w - e) > _threshold(b, ts))
    runs, i, n = [], 0, len(ts_sorted)
    while i < n:
        if hi[i]:
            j = i
            while j + 1 < n and hi[j + 1]:
                j += 1
            runs.append([i, j])
            i = j + 1
        else:
            i += 1
    merged = []
    for r in runs:
        if merged and r[0] - merged[-1][1] - 1 <= 2 and all(hi[k] is False for k in range(merged[-1][1] + 1, r[0])):
            merged[-1][1] = r[1]
        else:
            merged.append(r)
    return ts_sorted, [r for r in merged if r[1] - r[0] + 1 >= MIN_RUN]


def _severity(excess_kwh: float, explained: bool) -> str:
    if explained:
        return "info"
    return "high" if excess_kwh >= 6.0 else "medium" if excess_kwh >= 1.5 else "low" if excess_kwh >= MIN_ALERT_KWH else "info"


def detect(zone_id: int, test: dict, baseline: Baseline, device_meta: dict, device_base: dict,
           decisions: dict, in_session: dict, train_for_devices: dict | None = None) -> dict:
    """test: ts -> point (see zone_points). decisions: ts -> {state, confidence, hard, soft, data_source}
    or missing key. in_session: ts -> True/False/None (None = no timetable).
    device_meta: id -> {name, kind, criticality}. device_base: id -> slot means."""
    ts_sorted, runs = _runs(test, baseline)
    step_h = STEP_S / 3600.0
    events = []
    for a, b in runs:
        seg = ts_sorted[a:b + 1]
        pts = [test[t] for t in seg]
        exp = [baseline.mean[_slot(t)] for t in seg]
        obs = [p["w"] for p in pts]
        excess = [o - e for o, e in zip(obs, exp)]
        excess_kwh = sum(excess) * step_h / 1000.0
        dec = [decisions.get(t) for t in seg]
        have = [d for d in dec if d is not None]
        vac = sum(1 for d in have if d["state"] == "VACANT" and d["confidence"] >= VACANT_CONF and not d["hard"] and not d["soft"])
        occ = sum(1 for d in have if d["state"] == "OCCUPIED")
        unc = sum(1 for d in have if d["state"] == "UNCERTAIN")
        n = len(seg)
        sess = [in_session.get(t) for t in seg]
        sess_frac = sum(1 for s in sess if s) / n
        # device attribution
        contrib = {}
        for d in device_meta:
            ex = [(p["dev"].get(d) or 0.0) - device_base.get(d, {}).get(_slot(t), 0.0) for p, t in zip(pts, seg) if p["dev"].get(d) is not None]
            if ex:
                contrib[d] = sum(ex) / len(ex)
        top = max(contrib, key=contrib.get) if contrib else None
        top_meta = device_meta.get(top, {}) if top is not None else {}
        switchable = top is not None and top_meta.get("criticality") != "CRITICAL" and top_meta.get("kind") in ("hvac", "lighting", "plugs")
        occ_frac, vac_frac = occ / n, vac / n
        explained = False
        if vac_frac >= 0.8 and n >= 4 and switchable:
            typ = "device_left_on_unoccupied"
            expl = (f"{top_meta.get('name', 'A device')} drew about {sum(obs)/n - sum(exp)/n:,.0f} W above its usual level for {n * STEP_S // 60} minutes "
                    f"while occupancy fusion reported the zone VACANT with confidence >= {VACANT_CONF:.2f}.")
        elif sess_frac < 0.2 and n >= 4:
            if occ_frac >= 0.5:
                typ, explained = "unscheduled_use", True
                expl = "Consumption is above baseline outside the timetable, but the zone is occupied: consistent with unscheduled use."
            else:
                typ = "after_hours_consumption"
                why = ("occupancy could not be confirmed (UNCERTAIN or sensors unavailable), so vacancy is NOT claimed" if vac_frac < 0.8
                       else "occupancy fusion reports vacant but no single switchable device explains it")
                expl = f"Consumption stayed above baseline for {n * STEP_S // 60} minutes outside timetabled hours; {why}."
        else:
            if sess_frac >= 0.5 and occ_frac >= 0.8 and max(excess) <= OCC_EXPLAINS_MAX_W:
                explained = True
                typ = "consumption_spike" if n <= 8 else "baseline_deviation"
                expl = "Consumption is above baseline during a timetabled session and the zone is occupied: consistent with higher attendance/demand."
            else:
                typ = "consumption_spike" if n <= 8 else "baseline_deviation"
                expl = (f"Power exceeded the seasonal baseline by up to {max(excess):,.0f} W for {n * STEP_S // 60} minutes"
                        f"{' during a timetabled session' if sess_frac >= 0.5 else ''} without an occupancy explanation.")
        support = [{"ts": seg[k].isoformat(), "observed_w": round(obs[k], 1), "expected_w": round(exp[k], 1)}
                   for k in sorted({int(i * (n - 1) / max(1, min(n, 12) - 1)) for i in range(min(n, 12))})]
        srcs = [p["src"] for p in pts] + [d["data_source"] for d in have if d.get("data_source")]
        events.append({
            "id": f"{typ}:{zone_id}:{seg[0].isoformat()}", "type": typ, "severity": _severity(excess_kwh, explained),
            "zone_id": zone_id, "device_id": top if typ == "device_left_on_unoccupied" else None,
            "device_candidates": [{"device_id": d, "mean_excess_w": round(v, 1)} for d, v in sorted(contrib.items(), key=lambda x: -x[1])[:3] if v > 20],
            "start": seg[0].isoformat(), "end": (seg[-1] + datetime.timedelta(seconds=STEP_S)).isoformat(),
            "start_ts": seg[0], "end_ts": seg[-1] + datetime.timedelta(seconds=STEP_S),
            "duration_min": n * STEP_S // 60, "excess_kwh": round(excess_kwh, 3), "peak_excess_w": round(max(excess), 1),
            "explained_by_occupancy": explained,
            "occupancy": {"vacant_confident_fraction": round(vac_frac, 2), "occupied_fraction": round(occ_frac, 2),
                          "uncertain_fraction": round(unc / n, 2), "no_decision_fraction": round(1 - len(have) / n, 2),
                          "timetabled_fraction": round(sess_frac, 2)},
            "explanation": expl, "supporting_readings": support,
            "provenance": provenance(srcs), "investigation_note": NOTE})
    # daily deviation (only on days with no event and good coverage)
    days = {}
    for t in ts_sorted:
        days.setdefault(t.date(), []).append(t)
    for day, ts_list in days.items():
        valid = [t for t in ts_list if test[t]["w"] is not None and baseline.mean.get(_slot(t)) is not None]
        if len(valid) < 0.9 * len(ts_list) or any(e["start_ts"].date() <= day <= e["end_ts"].date() and e["zone_id"] == zone_id for e in events):
            continue
        ex = sum(test[t]["w"] - baseline.mean[_slot(t)] for t in valid) * step_h / 1000.0
        exp_kwh = sum(baseline.mean[_slot(t)] for t in valid) * step_h / 1000.0
        if ex >= 3.0 and exp_kwh > 0 and ex / exp_kwh >= 0.20:
            events.append({"id": f"baseline_deviation:{zone_id}:{day.isoformat()}", "type": "baseline_deviation", "severity": "low",
                           "zone_id": zone_id, "device_id": None, "device_candidates": [], "start": ts_list[0].isoformat(),
                           "end": (ts_list[-1] + datetime.timedelta(seconds=STEP_S)).isoformat(), "start_ts": ts_list[0],
                           "end_ts": ts_list[-1] + datetime.timedelta(seconds=STEP_S), "duration_min": 1440,
                           "excess_kwh": round(ex, 3), "peak_excess_w": None, "explained_by_occupancy": False, "occupancy": {},
                           "explanation": f"The day's consumption is {ex / exp_kwh:.0%} above the seasonal expectation ({exp_kwh:.1f} kWh).",
                           "supporting_readings": [], "provenance": provenance(test[t]["src"] for t in valid), "investigation_note": NOTE})
    gaps, i = [], 0
    while i < len(ts_sorted):
        if test[ts_sorted[i]]["w"] is None:
            j = i
            while j + 1 < len(ts_sorted) and test[ts_sorted[j + 1]]["w"] is None:
                j += 1
            if j - i + 1 >= 4:
                gaps.append({"from": ts_sorted[i].isoformat(), "to": (ts_sorted[j] + datetime.timedelta(seconds=STEP_S)).isoformat(),
                             "minutes": (j - i + 1) * STEP_S // 60})
            i = j + 1
        else:
            i += 1
    for e in events:
        e.pop("start_ts"), e.pop("end_ts")
    events.sort(key=lambda e: e["start"])
    return {"zone_id": zone_id, "anomalies": events, "data_gaps": gaps,
            "gap_note": "Data gaps are data-quality findings. They never raise an anomaly by themselves."}


def alertable(events: list, min_severity: str = "low") -> list:
    return [e for e in events if SEVERITY_ORDER[e["severity"]] >= SEVERITY_ORDER[min_severity]]
