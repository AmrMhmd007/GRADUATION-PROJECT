"""Phase 3B - forecasting: chronological splits, leakage, reproducibility, intervals, metrics."""
import datetime
import math

import pytest

from app.services import energy_evaluation_service as ev
from app.services import energy_forecast_service as fc
from app.services import energy_simulation_service as sim

H0 = datetime.datetime(2026, 1, 5)


def _toy(n=24 * 21, fn=None):
    hours = [H0 + datetime.timedelta(hours=k) for k in range(n)]
    fn = fn or (lambda h: 2.0 + (3.0 if (h.weekday() < 5 and 8 <= h.hour < 18) else 0.0))
    return hours, [fn(h) for h in hours]


def test_chronological_split_is_ordered_and_disjoint():
    sp = fc.chronological_split(672, 336, 168, 168)
    assert sp == {"train": (0, 336), "validation": (336, 504), "test": (504, 672)}
    with pytest.raises(ValueError):
        fc.chronological_split(100, 60, 30, 30)
    with pytest.raises(ValueError):
        fc.chronological_split(100, 0, 30, 30)


def test_no_leakage_future_values_do_not_change_any_forecast():
    hours, vals = _toy()
    cut = 24 * 15
    session = {h: 0.0 for h in hours}
    occ = {h: 0.5 for h in hours}
    mutated = vals[:cut] + [999.0 + k for k in range(len(vals) - cut)]
    occ_mut = {h: (0.5 if h <= hours[cut] else 1.0) for h in hours}
    for name, m in fc.MODELS.items():
        s1 = m.fit(hours[:cut], vals[:cut], session, occ)
        s2 = m.fit(hours[:cut], mutated[:cut], session, occ_mut)
        a = m.predict(s1, fc.make_context(hours, vals, cut, session, occ), 24)
        b = m.predict(s2, fc.make_context(hours, mutated, cut, session, occ_mut), 24)
        assert a == b, name


def test_context_contains_only_history_and_occupancy_up_to_origin():
    hours, vals = _toy(100)
    occ = {h: 1.0 for h in hours}
    ctx = fc.make_context(hours, vals, 50, {}, occ)
    assert len(ctx.hours) == 50 and ctx.hours[-1] == hours[49] and ctx.origin == hours[50]
    assert max(ctx.occ) <= ctx.origin


def test_models_are_reproducible():
    hours, vals = _toy()
    session = {h: 0.0 for h in hours}
    for m in fc.MODELS.values():
        a = m.predict(m.fit(hours[:336], vals[:336], session, {}), fc.make_context(hours, vals, 400, session, {}), 24)
        b = m.predict(m.fit(hours[:336], vals[:336], session, {}), fc.make_context(hours, vals, 400, session, {}), 24)
        assert a == b
    assert ev.evaluate_forecasts("normal_lecture_day", "building", ["seasonal_profile"]) == \
        ev.evaluate_forecasts("normal_lecture_day", "building", ["seasonal_profile"])


def test_seasonal_models_recover_a_pure_weekly_pattern_exactly():
    hours, vals = _toy()
    session = {h: 0.0 for h in hours}
    for name in ("seasonal_profile", "seasonal_naive_week", "exp_smoothing_seasonal"):
        m = fc.MODELS[name]
        pred = m.predict(m.fit(hours[:336], vals[:336], session, {}), fc.make_context(hours, vals, 400, session, {}), 24)
        assert all(math.isclose(p, a) for p, a in zip(pred, vals[400:424])), name


def test_missing_history_gives_unavailable_not_zero():
    hours, vals = _toy(48)
    vals = [None] * 48
    session = {h: 0.0 for h in hours}
    for name in ("persistence", "moving_average_24h", "exp_smoothing_level", "seasonal_naive_week"):
        m = fc.MODELS[name]
        pred = m.predict(m.fit(hours, vals, session, {}), fc.make_context(hours, vals, 48, session, {}), 6)
        assert pred == [None] * 6, name


def test_persistence_does_not_carry_a_stale_value_forever():
    hours, vals = _toy(48)
    vals = vals[:30] + [None] * 18
    m = fc.MODELS["persistence"]
    assert m.predict(None, fc.make_context(hours, vals, 48, {}, {}), 3) == [None] * 3


def test_intervals_need_enough_validation_errors():
    few = [{"origin": 0, "pred": [1.0] * 24, "actual": [1.5] * 24} for _ in range(5)]
    c = fc.calibrate_intervals(few)
    assert c["total"][24]["lo"] is None and c["total"][24]["n"] == 5
    many = [{"origin": k, "pred": [1.0] * 24, "actual": [1.0 + 0.01 * (k % 7)] * 24} for k in range(60)]
    c2 = fc.calibrate_intervals(many)
    assert c2["total"][24]["lo"] is not None and c2["total"][24]["n"] == 60
    hours, vals = _toy()
    series = [{"hour": h, "kwh": v, "provenance": "SIMULATED", "coverage": 1.0} for h, v in zip(hours, vals)]
    out = fc.forecast(series, "seasonal_profile", 6, {h: 0.0 for h in hours})
    assert out["interval"] is None and "No interval" in out["interval_note"]        # nothing calibrated -> nothing claimed
    assert out["kind"] == "FORECAST" and out["model"] == "seasonal_profile" and out["model_version"] == "1.0"
    assert out["input_provenance"] == "SIMULATED" and out["input_coverage_168h"] == 1.0 and out["horizon_h"] == 6


def test_mape_only_when_mathematically_appropriate():
    zero = [{"origin": 0, "pred": [0.5] * 24, "actual": [0.0] * 24}, {"origin": 3, "pred": [0.5] * 24, "actual": [1.0] * 24}]
    m = fc.horizon_metrics(zero, 1)
    assert m["mape"] is None and m["mae"] is not None
    ok = [{"origin": 0, "pred": [1.0] * 24, "actual": [2.0] * 24}]
    assert fc.horizon_metrics(ok, 1)["mape"] == 0.5


def test_metrics_exclude_unavailable_forecasts_and_report_coverage():
    recs = [{"origin": 0, "pred": [1.0] * 24, "actual": [1.0] * 24}, {"origin": 3, "pred": [None] * 24, "actual": [1.0] * 24},
            {"origin": 6, "pred": [1.0] * 24, "actual": [None] * 24}]
    m = fc.horizon_metrics(recs, 6)
    assert m["n"] == 1 and m["forecast_coverage"] == round(2 / 3, 4) and m["mae"] == 0.0


def test_forecast_unknown_model_and_horizon_rejected():
    hours, vals = _toy(48)
    series = [{"hour": h, "kwh": v, "provenance": "REAL", "coverage": 1.0} for h, v in zip(hours, vals)]
    with pytest.raises(ValueError):
        fc.forecast(series, "magic", 6, {})
    with pytest.raises(ValueError):
        fc.forecast(series, "persistence", 48, {})


def test_scenario_forecasts_use_held_out_test_week_and_label_simulated():
    r = ev.evaluate_forecasts("normal_lecture_day", "building", ["persistence", "seasonal_profile"])
    assert r["source"] == "SIMULATED" and r["input_provenance"] == "SIMULATED"
    assert r["split_hours"] == {"train": [0, 336], "validation": [336, 504], "test": [504, 672]}
    sp = r["models"]["seasonal_profile"]["test"]["24"]
    base = r["models"]["persistence"]["test"]["24"]
    assert sp["mae"] < base["mae"]                 # the seasonal model beats the naive baseline on held-out data
    assert sp["forecast_coverage"] == 1.0 and sp["interval_coverage"] is not None
    assert 0.55 <= sp["interval_coverage"] <= 0.95  # nominal 80 %: measured, not assumed (wide band: only ~48 test origins)


def test_missing_readings_scenario_reduces_input_coverage_and_never_zero_fills():
    r = ev.evaluate_forecasts("missing_energy_readings", "building", ["seasonal_profile"])
    assert r["input_coverage"] < 1.0
    series = ev.prepare("missing_energy_readings")["series"]["zone_1"]
    gap = [b for b in series if sim.ts_of(24 * 4 * 24 + 8 * 4) <= b["hour"] < sim.ts_of(24 * 4 * 24 + 14 * 4)]
    assert gap and all(b["kwh"] is None for b in gap)       # hall A meters silent -> unknown, not 0
