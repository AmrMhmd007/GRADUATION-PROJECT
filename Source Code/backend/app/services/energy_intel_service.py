"""
Database adapter for Phase 3B energy intelligence. READ-ONLY: only SELECTs; no
writes, no MQTT, no device commands, no automation hooks.

Reuses what exists: EnergyReading (written by energy_service / mqtt_service),
Device.rated_power/current_power/power_source/criticality, Schedule (timetable),
occupancy_intel_service (Phase 3A fusion + advisory gate).

Honest limits of the live data in this build (also reported by status()):
  * no real power-metering hardware exists, so live readings are SIMULATED by the
    legacy 20-second simulation loop; REAL appears only if a node reports power;
  * that loop only writes while an AC or plug is on, so silent devices have no
    readings (unknown, not zero);
  * no occupancy-decision history is stored, so the regression model and
    occupancy-aware anomaly classification are not available live.
"""
from __future__ import annotations

import datetime
import statistics

from .. import models
from . import energy_anomaly_service as anom
from . import energy_data_service as data
from . import energy_forecast_service as fc
from . import occupancy_intel_service as occ_intel
from .occupancy_fusion_service import fuse

MIN_HISTORY_DAYS_FORECAST = 14
MIN_HISTORY_DAYS_ANOMALY = 21
LIVE_STALE_S = 600
LIVE_MODELS = ("persistence", "moving_average_24h", "seasonal_naive_week", "seasonal_profile",
               "exp_smoothing_level", "exp_smoothing_seasonal")
DEFAULT_LIVE_MODEL = "seasonal_profile"


def to_raw(rows) -> list:
    out = []
    for r in rows:
        if r.power is not None:
            out.append(data.RawReading(r.timestamp, r.zone_id, r.device_id, r.power, "W", r.source, "ok", r.reading_id))
        elif r.energy_kwh is not None:
            out.append(data.RawReading(r.timestamp, r.zone_id, r.device_id, r.energy_kwh, "kWh", r.source, "ok", r.reading_id))
        else:
            out.append(data.RawReading(r.timestamp, r.zone_id, r.device_id, None, "W", r.source, "ok", r.reading_id))
    return out


def _rows(db, zone_id=None, since=None):
    q = db.query(models.EnergyReading)
    if zone_id is not None:
        q = q.filter(models.EnergyReading.zone_id == zone_id)
    if since is not None:
        q = q.filter(models.EnergyReading.timestamp >= since)
    return q.order_by(models.EnergyReading.timestamp.asc()).all()


def _interval(raw) -> int:
    by = {}
    for r in raw:
        by.setdefault((r.zone_id, r.device_id), []).append(r.ts)
    gaps = []
    for ts in by.values():
        ts.sort()
        gaps += [(b - a).total_seconds() for a, b in zip(ts, ts[1:]) if 0 < (b - a).total_seconds() <= 3600]
    return max(1, round(statistics.median(gaps))) if gaps else 900


def status(db, now=None) -> dict:
    now = now or datetime.datetime.utcnow()
    rows = db.query(models.EnergyReading).all()
    by_src = {"REAL": 0, "SIMULATED": 0}
    for r in rows:
        by_src[r.source] = by_src.get(r.source, 0) + 1
    ts = [r.timestamp for r in rows]
    latest = max(ts) if ts else None
    first = min(ts) if ts else None
    devices = db.query(models.Device).all()
    reporting = {r.device_id for r in rows if r.device_id is not None}
    age = None if latest is None else max(0.0, (now - latest).total_seconds())
    return {
        "readings_total": len(rows), "by_source": by_src,
        "provenance": data.provenance([s for s, n in by_src.items() if n]),
        "first_reading": first.isoformat() if first else None, "latest_reading": latest.isoformat() if latest else None,
        "latest_age_s": None if age is None else round(age), "stale": None if age is None else age > LIVE_STALE_S,
        "history_days": None if not ts else round((latest - first).total_seconds() / 86400, 2),
        "devices_total": len(devices), "devices_with_readings": len(reporting),
        "devices_without_readings": [d.device_id for d in devices if d.device_id not in reporting],
        "forecast_ready": bool(ts) and (latest - first).days >= MIN_HISTORY_DAYS_FORECAST,
        "anomaly_ready": bool(ts) and (latest - first).days >= MIN_HISTORY_DAYS_ANOMALY,
        "limitations": [
            "No real power meters exist in this build: readings are SIMULATED unless a node reports power over MQTT.",
            "The legacy simulation loop writes only while an AC or plug is on; devices without readings have UNKNOWN consumption, never zero.",
            "Occupancy-decision history is not stored, so the regression model and occupancy-aware anomaly classification are unavailable on live data.",
            "Forecasts need >= %d days of history and anomaly baselines >= %d days; otherwise they are reported unavailable." % (MIN_HISTORY_DAYS_FORECAST, MIN_HISTORY_DAYS_ANOMALY),
        ]}


def current(db, zone_id=None, now=None) -> dict:
    now = now or datetime.datetime.utcnow()
    q = db.query(models.Device)
    if zone_id is not None:
        q = q.filter(models.Device.zone_id == zone_id)
    devices = []
    for d in q.all():
        last = (db.query(models.EnergyReading).filter(models.EnergyReading.device_id == d.device_id)
                .order_by(models.EnergyReading.timestamp.desc()).first())
        age = None if last is None else max(0.0, (now - last.timestamp).total_seconds())
        devices.append({"device_id": d.device_id, "zone_id": d.zone_id, "name": d.name, "criticality": d.criticality,
                        "current_power_w": d.current_power if d.power_source in ("REAL", "SIMULATED") else None,
                        "power_source": d.power_source or "NONE", "rated_power_w": d.rated_power,
                        "last_reading": last.timestamp.isoformat() if last else None,
                        "age_s": None if age is None else round(age), "stale": None if age is None else age > LIVE_STALE_S})
    known = [x for x in devices if x["current_power_w"] is not None and x["stale"] is False]   # unknown age is not fresh
    return {"devices": devices, "known_total_w": round(sum(x["current_power_w"] for x in known), 1) if known else None,
            "devices_counted": len(known), "devices_unknown_or_stale": len(devices) - len(known),
            "provenance": data.provenance(x["power_source"] for x in known),
            "note": "Total covers only devices with a fresh, sourced reading (age known and within 10 min). Unknown-age, stale or unmetered devices are excluded, not counted as zero."}


def series(db, scope: str, scope_id=None, hours: int = 24 * 7, now=None) -> dict:
    now = now or datetime.datetime.utcnow()
    end = now.replace(minute=0, second=0, microsecond=0) + datetime.timedelta(hours=1)
    start = end - datetime.timedelta(hours=hours)
    raw = to_raw(_rows(db, scope_id if scope == "zone" else None, start))
    cfg = data.PipelineConfig(interval_s=_interval(raw))
    val = data.validate_all(raw, now, cfg)
    s = data.hourly_series(val, start, end, scope if scope in ("zone", "building") else "building", scope_id, None, None, cfg)
    return {"scope": scope, "scope_id": scope_id, "interval_s": cfg.interval_s, "series": s, "validated": val,
            "quality": data.quality_report(val, start, end, now, cfg),
            "coverage": data.series_coverage(s), "provenance": data.series_provenance(s)}


def series_public(res: dict) -> dict:
    out = {k: v for k, v in res.items() if k not in ("series", "validated")}
    out["hours"] = [{"hour": b["hour"].isoformat(), "kwh": None if b["kwh"] is None else round(b["kwh"], 4),
                     "partial_kwh": b.get("partial_kwh"), "coverage": round(b["coverage"], 3), "provenance": b["provenance"],
                     "flags": b["flags"]} for b in res["series"]]
    out["kind"] = "MEASURED"
    return out


def _session_map(db, zone: models.Zone | None, hours: list) -> dict:
    sess = {h: 0.0 for h in hours}
    if zone is None or not zone.door_id:
        return sess
    rows = db.query(models.Schedule).filter(models.Schedule.door_id == zone.door_id).all()
    for h in hours:
        a = h
        for r in rows:
            if r.day_of_week != h.weekday():
                continue
            s0 = datetime.datetime.combine(h.date(), r.start_time)
            s1 = datetime.datetime.combine(h.date(), r.end_time)
            ov = (min(h + datetime.timedelta(hours=1), s1) - max(a, s0)).total_seconds()
            sess[h] += max(0.0, ov) / 3600.0
    return sess


def live_forecast(db, zone_id=None, model: str = DEFAULT_LIVE_MODEL, horizon: int = 24, now=None) -> dict:
    if model not in LIVE_MODELS:
        return {"available": False, "reason": f"model {model!r} is not available on live data (allowed: {', '.join(LIVE_MODELS)})"}
    st = status(db, now)
    if not st["forecast_ready"]:
        return {"available": False, "kind": "FORECAST", "reason": f"needs >= {MIN_HISTORY_DAYS_FORECAST} days of readings; "
                f"history is {st['history_days']} days", "model": model, "history_days": st["history_days"]}
    s = series(db, "zone" if zone_id else "building", zone_id, 24 * 28, now)
    zone = db.get(models.Zone, zone_id) if zone_id else None
    ser = s["series"]
    # the last bucket is the current, incomplete hour: not history
    ser = [b for b in ser if b["hour"] < (now or datetime.datetime.utcnow()).replace(minute=0, second=0, microsecond=0)]
    hours = [b["hour"] for b in ser]
    sess = _session_map(db, zone, hours + [hours[-1] + datetime.timedelta(hours=k) for k in range(1, 25)]) if hours else {}
    if not ser or data.series_coverage(ser[-168:] if len(ser) > 168 else ser) in (None, 0.0):
        return {"available": False, "reason": "no valid hourly history", "model": model}
    out = fc.forecast(ser, model, horizon, sess)
    out.update({"available": out["total_kwh"] is not None, "scope": "zone" if zone_id else "building", "zone_id": zone_id,
                "data_source": s["provenance"],
                "limitations": ["Live intervals are not calibrated (no validation split on live data); none is shown.",
                                "Accuracy on live data is unmeasured. Simulated-scenario accuracy does not transfer."]})
    return out


def live_anomalies(db, zone_id: int, now=None) -> dict:
    now = now or datetime.datetime.utcnow()
    zone = db.get(models.Zone, zone_id)
    st = status(db, now)
    if not st["anomaly_ready"]:
        return {"available": False, "reason": f"baseline needs >= {MIN_HISTORY_DAYS_ANOMALY} days of readings; history is {st['history_days']} days",
                "anomalies": [], "kind": "ANOMALY_SIGNALS", "zone_id": zone_id}
    raw = to_raw(_rows(db, zone_id))
    cfg = data.PipelineConfig(interval_s=900)
    # the stored cadence is far finer than the 15-minute detection grid: average onto it
    grid = {}
    for r in raw:
        if r.value is None or r.unit.lower() != "w":
            continue
        k = (r.zone_id, r.device_id, r.ts.replace(minute=r.ts.minute // 15 * 15, second=0, microsecond=0))
        grid.setdefault(k, []).append(r)
    reg = [data.RawReading(k[2], k[0], k[1], sum(x.value for x in v) / len(v), "W", data.provenance(x.source for x in v), "ok")
           for k, v in grid.items()]
    val = data.validate_all(reg, now, cfg)
    t_end = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    t0 = min(r.ts for r in reg)
    t_val, t_test = t_end - datetime.timedelta(days=14), t_end - datetime.timedelta(days=7)
    devs = sorted({r.device_id for r in reg if r.device_id is not None})
    train, vpts = anom.zone_points(val, zone_id, devs, t0, t_val), anom.zone_points(val, zone_id, devs, t_val, t_test)
    test = anom.zone_points(val, zone_id, devs, t_test, t_end)
    b = anom.fit_baseline(train, vpts)
    dm = {d.device_id: {"name": d.name, "kind": (d.type or "").lower(), "criticality": d.criticality} for d in db.query(models.Device).filter(models.Device.zone_id == zone_id)}
    dbase = {d: anom.device_baseline(train, d) for d in devs}
    res = anom.detect(zone_id, test, b, dm, dbase, {}, {})
    res.update({"available": True, "kind": "ANOMALY_SIGNALS", "zone": zone.name if zone else None,
                "note": "No occupancy-decision history is stored, so events are never classified as 'unoccupied'."})
    return res


def live_recommendations(db, zone_id: int, now=None) -> dict:
    """Advisory only. Combines the Phase 3A gate with an estimate of the power each eligible device draws."""
    now = now or datetime.datetime.utcnow()
    zone = db.get(models.Zone, zone_id)
    c = occ_intel.collect(db, zone, now)
    d = fuse(zone.zone_id, now, c["evidence"], c["schedule"], c["history"], expected_kinds=c["expected_kinds"])
    adv = occ_intel.automation_advice(db, zone, d, now)
    devs = {x.device_id: x for x in zone.devices}
    rows = []
    for dv in adv["devices"]:
        dev = devs[dv["device_id"]]
        known = dev.current_power is not None and dev.power_source in ("REAL", "SIMULATED")
        rows.append({**dv, "recommendation": "RECOMMEND_OFF" if dv["eligible"] else "NO_ACTION",
                     "estimated_saving_w": round(dev.current_power, 1) if (dv["eligible"] and known and dev.status) else None,
                     "estimate_basis": f"current_power ({dev.power_source}), not a measured saving" if known else "power unknown: no estimate",
                     "explanation": dv["reason"]})
    return {"zone_id": zone_id, "advisory_only": True, "commands_issued": 0, "occupancy": {
                "state": d.state, "confidence": d.confidence, "data_source": d.data_source, "reasons": d.reasons},
            "zone_eligible": adv["zone_eligible"], "blockers": adv["blockers"], "devices": rows,
            "note": "Shadow output. UNCERTAIN is never treated as vacant; CRITICAL and manual-only devices are never recommended."}
