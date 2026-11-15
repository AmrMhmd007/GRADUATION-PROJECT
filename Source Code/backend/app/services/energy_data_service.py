"""
Energy data pipeline (Phase 3B). Pure functions, no database writes.

Turns raw timestamped energy readings into validated, provenance-tagged
hourly series at device, zone and building level.

Rules enforced here (each has a test in tests/test_energy_data_quality.py):
  - A missing reading is never zero. A bucket without enough samples has
    value None; consumers must treat None as "unknown".
  - Units are normalised (W/kW -> W for power, Wh/kWh -> kWh for energy).
    Anything else is rejected as invalid_unit and never summed.
  - Raw readings are never modified or dropped: validate() returns every input
    with flags; only the aggregation step ignores flagged readings.
  - Provenance: every bucket says REAL, SIMULATED, MIXED or NONE. A reading
    whose source is not exactly REAL or SIMULATED is invalid (never promoted to
    REAL).
  - Aggregating up (device -> zone -> building) yields a value only when every
    expected child is present; otherwise value is None and the partial sum is
    reported separately as partial_kwh.
  - Isolated single-sample glitches are quarantined as outliers; sustained
    deviations are NOT removed (they are real consumption and are the anomaly
    detector's business).
"""
from __future__ import annotations

import datetime
import math
import statistics
from dataclasses import dataclass, field

POWER_UNITS = {"w": 1.0, "kw": 1000.0}
ENERGY_UNITS = {"wh": 0.001, "kwh": 1.0}
VALID_SOURCES = ("REAL", "SIMULATED")


@dataclass(frozen=True)
class RawReading:
    ts: datetime.datetime
    zone_id: int | None
    device_id: int | None
    value: object
    unit: str
    source: str
    status: str = "ok"
    reading_id: object = None


@dataclass
class PipelineConfig:
    interval_s: int = 900              # expected sampling cadence
    min_bucket_coverage: float = 0.5   # power buckets below this are None
    energy_bucket_coverage: float = 0.9
    max_power_w: float = 100_000.0     # absolute plausibility ceiling per scope
    future_tolerance_s: int = 120
    stale_after_s: int = 3600
    outlier_window: int = 3            # samples either side
    outlier_k: float = 6.0             # robust deviations
    outlier_rel_floor: float = 0.5     # and at least 50 % of the local median
    outlier_abs_floor_w: float = 200.0


DEFAULT_PIPELINE = PipelineConfig()


@dataclass
class Validated:
    reading: RawReading
    quantity: str | None = None        # "power" | "energy" | None
    value: float | None = None         # normalised: W or kWh
    flags: list = field(default_factory=list)

    @property
    def usable(self) -> bool:
        return not self.flags


def _flatten(srcs):
    out = []
    for s in srcs:
        out.extend(VALID_SOURCES if s == "MIXED" else (s,))
    return out


def provenance(sources) -> str:
    s = {x for x in _flatten(sources) if x in VALID_SOURCES}
    if not s:
        return "NONE"
    return s.pop() if len(s) == 1 else "MIXED"


def validate_reading(r: RawReading, now: datetime.datetime | None = None,
                     cfg: PipelineConfig = DEFAULT_PIPELINE) -> Validated:
    v = Validated(r)
    unit = (r.unit or "").strip().lower()
    if unit in POWER_UNITS:
        v.quantity, mult = "power", POWER_UNITS[unit]
    elif unit in ENERGY_UNITS:
        v.quantity, mult = "energy", ENERGY_UNITS[unit]
    else:
        v.flags.append("invalid_unit")
        mult = None
    if r.source not in VALID_SOURCES:
        v.flags.append("unknown_source")
    if r.status not in ("ok", "degraded"):
        v.flags.append("sensor_error")
    if r.ts is None:
        v.flags.append("missing_timestamp")
    elif now is not None and (r.ts - now).total_seconds() > cfg.future_tolerance_s:
        v.flags.append("future_timestamp")
    val = r.value
    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
        v.flags.append("missing_value")
    elif not math.isfinite(val):
        v.flags.append("non_finite")
    elif val < 0:
        v.flags.append("negative")
    elif mult is not None:
        v.value = float(val) * mult
        limit = cfg.max_power_w if v.quantity == "power" else cfg.max_power_w * 24 / 1000.0
        if v.value > limit:
            v.flags.append("implausible")
    return v


def validate_all(readings, now: datetime.datetime | None = None, cfg: PipelineConfig = DEFAULT_PIPELINE) -> list:
    out, seen = [], set()
    for r in readings:
        v = validate_reading(r, now, cfg)
        key = (r.ts, r.zone_id, r.device_id, v.quantity, r.source)
        if key in seen and v.usable:
            v.flags.append("duplicate")
        seen.add(key)
        out.append(v)
    mark_isolated_outliers(out, cfg)
    return out


def mark_isolated_outliers(validated: list, cfg: PipelineConfig = DEFAULT_PIPELINE) -> int:
    """Flag a power sample as isolated_outlier when it deviates strongly from
    the median of its neighbours AND both direct neighbours do not. Two or more
    consecutive deviating samples are a real event and are left unflagged."""
    groups: dict = {}
    for v in validated:
        if v.usable and v.quantity == "power":
            groups.setdefault((v.reading.zone_id, v.reading.device_id), []).append(v)
    n_flagged = 0
    for items in groups.values():
        items.sort(key=lambda v: v.reading.ts)
        vals = [v.value for v in items]
        w = cfg.outlier_window

        def deviates(i, med, mad):
            thr = max(cfg.outlier_k * 1.4826 * mad, cfg.outlier_rel_floor * med, cfg.outlier_abs_floor_w)
            return abs(vals[i] - med) > thr

        stats = []
        for i in range(len(vals)):
            nb = vals[max(0, i - w):i] + vals[i + 1:i + 1 + w]
            if len(nb) < 4:
                stats.append(None)
                continue
            med = statistics.median(nb)
            mad = statistics.median([abs(x - med) for x in nb])
            stats.append((med, mad))
        for i, st in enumerate(stats):
            if st is None or not deviates(i, *st):
                continue
            ok_prev = i == 0 or stats[i - 1] is None or not deviates(i - 1, *stats[i - 1])
            ok_next = i == len(vals) - 1 or stats[i + 1] is None or not deviates(i + 1, *stats[i + 1])
            if ok_prev and ok_next:
                items[i].flags.append("isolated_outlier")
                n_flagged += 1
    return n_flagged


def quality_report(validated: list, start: datetime.datetime, end: datetime.datetime, now: datetime.datetime,
                   cfg: PipelineConfig = DEFAULT_PIPELINE, expected_scopes: int | None = None) -> dict:
    """Counts, coverage, gaps and staleness. Gaps and stale data are reported
    here; they never raise consumption alerts by themselves."""
    flags: dict = {}
    for v in validated:
        for f in v.flags:
            flags[f] = flags.get(f, 0) + 1
    usable = [v for v in validated if v.usable]
    scopes = {(v.reading.zone_id, v.reading.device_id) for v in usable}
    n_scopes = expected_scopes or len(scopes) or 0
    span_s = max(0.0, (end - start).total_seconds())
    expected_n = int(span_s / cfg.interval_s) * n_scopes if n_scopes else 0
    in_window = [v for v in usable if start <= v.reading.ts < end]
    gaps = []
    for sc in sorted(scopes, key=str):
        ts = sorted(v.reading.ts for v in in_window if (v.reading.zone_id, v.reading.device_id) == sc)
        prev = start
        for t in ts + [end]:
            if (t - prev).total_seconds() > 2 * cfg.interval_s:
                gaps.append({"zone_id": sc[0], "device_id": sc[1], "from": prev.isoformat(), "to": t.isoformat(),
                             "minutes": round((t - prev).total_seconds() / 60)})
            prev = t
    latest = max((v.reading.ts for v in usable), default=None)
    age = None if latest is None else max(0.0, (now - latest).total_seconds())
    return {"total_readings": len(validated), "usable_readings": len(usable), "flag_counts": flags,
            "coverage": round(len(in_window) / expected_n, 4) if expected_n else None,
            "gaps": gaps[:50], "gap_count": len(gaps),
            "latest_reading": latest.isoformat() if latest else None,
            "latest_age_s": None if age is None else round(age),
            "stale": None if age is None else age > cfg.stale_after_s,
            "provenance": provenance(v.reading.source for v in usable),
            "note": "Missing readings are reported as gaps; they are never counted as zero consumption."}


def _hour(ts: datetime.datetime) -> datetime.datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def _bucket_scope(items, cfg: PipelineConfig):
    """items: usable validated readings of ONE scope within ONE hour."""
    if not items:
        return {"kwh": None, "coverage": 0.0, "n": 0, "provenance": "NONE", "flags": ["no_data"]}
    expected = max(1, round(3600 / cfg.interval_s))
    power = [v for v in items if v.quantity == "power"]
    energy = [v for v in items if v.quantity == "energy"]
    src = provenance(v.reading.source for v in items)
    if power:
        cov = min(1.0, len(power) / expected)
        kwh = (sum(v.value for v in power) / len(power)) / 1000.0 if cov >= cfg.min_bucket_coverage else None
        return {"kwh": kwh, "coverage": cov, "n": len(power), "provenance": src,
                "flags": [] if kwh is not None else ["low_coverage"]}
    cov = min(1.0, len(energy) / expected)
    kwh = sum(v.value for v in energy) if cov >= cfg.energy_bucket_coverage else None
    return {"kwh": kwh, "coverage": cov, "n": len(energy), "provenance": src,
            "flags": [] if kwh is not None else ["low_coverage"]}


def hourly_series(validated: list, start: datetime.datetime, end: datetime.datetime,
                  level: str = "zone", scope_id: int | None = None, expected_devices: dict | None = None,
                  expected_zones: list | None = None, cfg: PipelineConfig = DEFAULT_PIPELINE) -> list:
    """Hourly kWh buckets for one device ('device', scope_id=device_id), one zone
    ('zone', scope_id=zone_id) or the whole building ('building').

    `expected_devices` maps zone_id -> list of device ids that must all report
    for a zone bucket to be complete; `expected_zones` lists the zone ids that
    must all be complete for a building bucket. If omitted they are inferred
    from the data (which cannot detect a device that never reported)."""
    usable = [v for v in validated if v.usable and start <= v.reading.ts < end]
    by_dev: dict = {}
    for v in usable:
        by_dev.setdefault((v.reading.zone_id, v.reading.device_id), {}).setdefault(_hour(v.reading.ts), []).append(v)
    zones = sorted({z for (z, d) in by_dev if z is not None})
    devs_of = {z: sorted({d for (zz, d) in by_dev if zz == z and d is not None}) for z in zones}
    if expected_devices:
        for z, ds in expected_devices.items():
            devs_of[z] = list(ds)
            if z not in zones:
                zones.append(z)
    hours = []
    h = _hour(start)
    while h < end:
        hours.append(h)
        h += datetime.timedelta(hours=1)

    def device_bucket(z, d, hr):
        return _bucket_scope(by_dev.get((z, d), {}).get(hr, []), cfg)

    def zone_bucket(z, hr):
        zone_level = by_dev.get((z, None), {}).get(hr)
        devs = devs_of.get(z, [])
        if not devs and zone_level:
            return _bucket_scope(zone_level, cfg)
        parts = [device_bucket(z, d, hr) for d in devs]
        got = [p for p in parts if p["kwh"] is not None]
        missing = [d for d, p in zip(devs, parts) if p["kwh"] is None]
        partial = sum(p["kwh"] for p in got)
        srcs = [p["provenance"] for p in parts if p["provenance"] != "NONE"]
        cov = min((p["coverage"] for p in parts), default=0.0)
        if not devs:
            return {"kwh": None, "coverage": 0.0, "n": 0, "provenance": "NONE", "flags": ["no_data"]}
        if missing:
            return {"kwh": None, "partial_kwh": round(partial, 6) if got else None, "devices_missing": missing,
                    "coverage": cov, "n": sum(p["n"] for p in parts), "provenance": provenance(srcs), "flags": ["partial_devices"]}
        return {"kwh": partial, "coverage": cov, "n": sum(p["n"] for p in parts),
                "provenance": provenance(srcs), "flags": []}

    out = []
    for hr in hours:
        if level == "device":
            z = next((zz for (zz, d) in by_dev if d == scope_id), None)
            b = device_bucket(z, scope_id, hr)
        elif level == "zone":
            b = zone_bucket(scope_id, hr)
        elif level == "building":
            zs = expected_zones or zones
            parts = [zone_bucket(z, hr) for z in zs]
            got = [p for p in parts if p["kwh"] is not None]
            missing = [z for z, p in zip(zs, parts) if p["kwh"] is None]
            srcs = _flatten([p["provenance"] for p in parts if p["provenance"] != "NONE"])
            if not zs or missing:
                b = {"kwh": None, "partial_kwh": round(sum(p["kwh"] for p in got), 6) if got else None,
                     "zones_missing": missing, "coverage": min((p["coverage"] for p in parts), default=0.0),
                     "n": sum(p["n"] for p in parts), "provenance": provenance(srcs), "flags": ["partial_zones"]}
            else:
                b = {"kwh": sum(p["kwh"] for p in got), "coverage": min(p["coverage"] for p in parts),
                     "n": sum(p["n"] for p in parts), "provenance": provenance(srcs), "flags": []}
        else:
            raise ValueError("level must be device, zone or building")
        b = dict(b)
        b["hour"] = hr
        out.append(b)
    return out


def series_values(series: list) -> list:
    return [b["kwh"] for b in series]


def series_provenance(series: list) -> str:
    return provenance(b["provenance"] for b in series if b.get("kwh") is not None)


def series_coverage(series: list) -> float | None:
    return round(sum(1 for b in series if b["kwh"] is not None) / len(series), 4) if series else None
