"""Phase 3B - energy data pipeline: missing/stale/invalid/outlier handling and provenance."""
import datetime
import math

from app.services import energy_data_service as D
from app.services.energy_data_service import RawReading

T0 = datetime.datetime(2026, 1, 5, 0, 0)
CFG = D.PipelineConfig(interval_s=900)


def rr(i, w, dev=1, zone=1, unit="W", src="SIMULATED", status="ok"):
    return RawReading(T0 + datetime.timedelta(minutes=15 * i), zone, dev, w, unit, src, status)


def hourly(readings, start=0, hours=4, level="device", scope=1, **kw):
    v = D.validate_all(readings, None, CFG)
    return D.hourly_series(v, T0 + datetime.timedelta(hours=start), T0 + datetime.timedelta(hours=start + hours), level, scope, cfg=CFG, **kw)


def test_missing_reading_is_never_zero():
    s = hourly([rr(i, 1000.0) for i in range(4)], hours=3)   # only hour 0 has data
    assert s[0]["kwh"] == 1.0
    assert s[1]["kwh"] is None and s[2]["kwh"] is None and "no_data" in s[1]["flags"]


def test_low_coverage_bucket_is_unknown_not_a_small_number():
    s = hourly([rr(0, 1000.0)], hours=1)       # 1 of 4 samples
    assert s[0]["kwh"] is None and s[0]["coverage"] == 0.25 and "low_coverage" in s[0]["flags"]


def test_units_are_normalised_and_invalid_units_rejected():
    s = hourly([rr(i, 1.0, unit="kW") for i in range(4)], hours=1)
    assert math.isclose(s[0]["kwh"], 1.0)
    v = D.validate_reading(rr(0, 5.0, unit="BTU/h"))
    assert "invalid_unit" in v.flags and not v.usable
    assert D.validate_reading(rr(0, 230.0, unit="V")).flags == ["invalid_unit"]
    assert D.validate_reading(rr(0, 5.0, unit="A")).flags == ["invalid_unit"]


def test_incompatible_units_are_never_summed():
    mixed = [rr(i, 1000.0) for i in range(4)] + [rr(i, 9999.0, unit="V") for i in range(4)]
    s = hourly(mixed, hours=1)
    assert math.isclose(s[0]["kwh"], 1.0)


def test_energy_quantity_needs_near_full_coverage():
    full = [rr(i, 0.25, unit="kWh") for i in range(4)]
    assert math.isclose(hourly(full, hours=1)[0]["kwh"], 1.0)
    assert hourly(full[:3], hours=1)[0]["kwh"] is None      # never scaled up to fill the gap


def test_invalid_values_flagged_and_raw_kept():
    raws = [rr(0, -5.0), rr(1, float("nan")), rr(2, float("inf")), rr(3, None), rr(4, "12"), rr(5, True), rr(6, 1e9)]
    v = D.validate_all(raws, None, CFG)
    assert [x.flags for x in v] == [["negative"], ["non_finite"], ["non_finite"], ["missing_value"], ["missing_value"], ["missing_value"], ["implausible"]]
    assert len(v) == len(raws) and all(x.reading is r for x, r in zip(v, raws))     # nothing dropped or rewritten


def test_unknown_source_is_never_promoted_to_real():
    v = D.validate_reading(rr(0, 100.0, src="TRUST_ME"))
    assert "unknown_source" in v.flags
    s = hourly([rr(i, 100.0, src="") for i in range(4)], hours=1)
    assert s[0]["kwh"] is None and s[0]["provenance"] == "NONE"


def test_future_timestamp_flagged():
    now = T0
    v = D.validate_reading(rr(40, 10.0), now=now)
    assert "future_timestamp" in v.flags


def test_duplicates_flagged_not_double_counted():
    v = D.validate_all([rr(0, 100.0), rr(0, 100.0)], None, CFG)
    assert v[0].usable and "duplicate" in v[1].flags


def test_isolated_spike_is_quarantined_but_sustained_one_is_not():
    base = [rr(i, 500.0) for i in range(20)]
    glitch = list(base)
    glitch[10] = rr(10, 9000.0)
    v = D.validate_all(glitch, None, CFG)
    assert "isolated_outlier" in v[10].flags and sum("isolated_outlier" in x.flags for x in v) == 1
    sustained = list(base)
    for i in (10, 11, 12):
        sustained[i] = rr(i, 3500.0)
    v2 = D.validate_all(sustained, None, CFG)
    assert not any("isolated_outlier" in x.flags for x in v2)       # a real event stays visible for the anomaly detector


def test_outlier_excluded_from_aggregates_but_raw_retained():
    r = [rr(i, 500.0) for i in range(20)]
    r[10] = rr(10, 9000.0)
    v = D.validate_all(r, None, CFG)
    s = D.hourly_series(v, T0 + datetime.timedelta(hours=2), T0 + datetime.timedelta(hours=3), "device", 1, cfg=CFG)
    assert math.isclose(s[0]["kwh"], 0.5) and s[0]["coverage"] == 0.75     # the 9 kW glitch does not inflate the hour
    assert v[10].reading.value == 9000.0 and v[10].flags == ["isolated_outlier"]   # raw reading retained and visible


def test_zone_total_requires_every_device_else_partial():
    r = [rr(i, 1000.0, dev=1) for i in range(4)] + [rr(i, 500.0, dev=2) for i in range(2)]   # device 2 only half an hour
    v = D.validate_all(r, None, CFG)
    s = D.hourly_series(v, T0, T0 + datetime.timedelta(hours=1), "zone", 1, expected_devices={1: [1, 2]}, cfg=CFG)
    assert s[0]["kwh"] is not None                      # 2 of 4 samples = exactly 0.5 coverage -> present
    r2 = [rr(i, 1000.0, dev=1) for i in range(4)]
    s2 = D.hourly_series(D.validate_all(r2, None, CFG), T0, T0 + datetime.timedelta(hours=1), "zone", 1, expected_devices={1: [1, 2]}, cfg=CFG)
    assert s2[0]["kwh"] is None and s2[0]["devices_missing"] == [2] and math.isclose(s2[0]["partial_kwh"], 1.0)


def test_building_total_requires_every_zone():
    r = [rr(i, 1000.0, dev=1, zone=1) for i in range(4)]
    s = D.hourly_series(D.validate_all(r, None, CFG), T0, T0 + datetime.timedelta(hours=1), "building", None,
                        expected_devices={1: [1], 2: [5]}, expected_zones=[1, 2], cfg=CFG)
    assert s[0]["kwh"] is None and s[0]["zones_missing"] == [2] and s[0]["partial_kwh"] is not None


def test_provenance_real_simulated_mixed_none():
    real = [rr(i, 100.0, src="REAL") for i in range(4)]
    sim_ = [rr(i, 100.0, dev=2, src="SIMULATED") for i in range(4)]
    assert hourly(real, hours=1)[0]["provenance"] == "REAL"
    assert hourly(sim_, hours=1, scope=2)[0]["provenance"] == "SIMULATED"
    z = D.hourly_series(D.validate_all(real + sim_, None, CFG), T0, T0 + datetime.timedelta(hours=1), "zone", 1, cfg=CFG)
    assert z[0]["provenance"] == "MIXED"
    b = D.hourly_series(D.validate_all(real + sim_, None, CFG), T0, T0 + datetime.timedelta(hours=2), "building", None, cfg=CFG)
    assert b[0]["provenance"] == "MIXED" and D.series_provenance(b) == "MIXED"
    assert D.provenance([]) == "NONE" and D.provenance(["REAL", "bogus"]) == "REAL"


def test_quality_report_stale_and_gaps_never_zero():
    r = [rr(i, 100.0) for i in range(8)] + [rr(i, 100.0) for i in range(20, 24)]
    v = D.validate_all(r, None, CFG)
    now = T0 + datetime.timedelta(hours=10)
    q = D.quality_report(v, T0, T0 + datetime.timedelta(hours=6), now, CFG)
    assert q["gap_count"] >= 1 and q["stale"] is True and q["latest_age_s"] > 3600
    assert "never counted as zero" in q["note"] and q["provenance"] == "SIMULATED"
    fresh = D.quality_report(v, T0, T0 + datetime.timedelta(hours=6), T0 + datetime.timedelta(hours=5, minutes=30), CFG)
    assert fresh["stale"] is False


def test_empty_input_is_unavailable_not_zero():
    s = hourly([], hours=2)
    assert [b["kwh"] for b in s] == [None, None] and D.series_coverage(s) == 0.0 and D.series_provenance(s) == "NONE"
