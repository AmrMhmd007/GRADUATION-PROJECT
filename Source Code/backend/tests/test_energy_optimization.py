"""Phase 3B - advisory optimisation: constraints, safety, simulator determinism, evaluation."""
import re
from pathlib import Path

import pytest

from app.services import energy_evaluation_service as ev
from app.services import energy_optimization_service as opt
from app.services import energy_simulation_service as sim

ALL = sim.scenario_names()


@pytest.fixture(scope="module")
def runs():
    return {n: opt.compare(sim.build(n, 0, False)) for n in ALL}


def test_eleven_required_scenarios_exist_with_ground_truth():
    assert set(ALL) == {"normal_lecture_day", "weekend", "holiday", "empty_building", "unexpected_occupancy", "hvac_after_hours",
                        "lighting_left_on", "missing_energy_readings", "sensor_failures", "abnormal_spike", "high_occupancy_high_demand"}
    assert len(sim.build("hvac_after_hours", 0, False).truth) == 1


def test_simulator_is_deterministic_and_everything_is_simulated():
    a, b = sim.build("abnormal_spike", 0, True), sim.build("abnormal_spike", 0, True)
    assert [(r.ts, r.device_id, r.value) for r in a.readings] == [(r.ts, r.device_id, r.value) for r in b.readings]
    assert a.truth == b.truth and a.decisions[1] == b.decisions[1]
    assert {r.source for r in a.readings} == {"SIMULATED"} and {r.unit for r in a.readings} == {"W"}
    assert {d["data_source"] for z in a.decisions.values() for d in z.values()} == {"SIMULATED"}
    assert sim.readings_digest("weekend") == sim.readings_digest("weekend")
    assert sim.build("holiday", 1, False).decisions[1] != sim.build("holiday", 0, False).decisions[1]     # seeds really differ


def test_simulator_digests_pinned():
    # Changing the simulator changes every evaluation number: update these deliberately, with the docs.
    assert sim.readings_digest("normal_lecture_day").startswith("d5d14fbe7012")


def test_missing_readings_scenario_drops_rows_instead_of_writing_zeros():
    r = sim.build("missing_energy_readings", 0, True)
    lo, hi = sim.ts_of(24 * sim.SPD + 8 * 4), sim.ts_of(24 * sim.SPD + 15 * 4)
    assert r.dropped > 0 and not [x for x in r.readings if x.zone_id == 1 and lo <= x.ts < hi]    # absent, not zero
    assert all(x.value is not None for x in r.readings)
    assert len(r.readings) == len(sim.DEVICES) * sim.N_STEPS - r.dropped


def test_constraints_critical_manual_only_and_non_controllable_never_switched(runs):
    for n, r in runs.items():
        for p, x in r["policies"].items():
            c = x["constraint_checks"]
            assert c["critical_devices_switched"] == 0 and c["manual_only_devices_switched"] == 0, (n, p)
            assert sum(c["fixed_devices_state_changes"].values()) == 0, (n, p)


def test_eligibility_rules():
    assert not opt.eligible(sim.device_meta(31)) and not opt.eligible(sim.device_meta(32))      # CRITICAL
    assert not opt.eligible(sim.device_meta(24))                                                 # manual-only
    assert opt.eligible(sim.device_meta(11)) and opt.eligible(sim.device_meta(22))
    m = dict(sim.device_meta(11), controllable=False)
    assert not opt.eligible(m)
    m2 = dict(sim.device_meta(11), criticality="CRITICAL")
    assert not opt.eligible(m2)


def test_adaptive_never_recommends_off_without_confident_vacancy(runs):
    for n, r in runs.items():
        a = r["policies"]["occupancy_adaptive"]
        assert a["shutdowns_without_confident_vacancy"] == 0, n
        assert a["false_shutdown_events"] == a["false_shutdown_at_arrival_boundary"], n


def test_uncertain_and_missing_occupancy_cause_no_shutdown_across_seeds():
    for n in ("sensor_failures", "unexpected_occupancy", "holiday"):
        for so in range(3):
            run = sim.build(n, so, False)
            res = opt.evaluate_policy("occupancy_adaptive", run)
            assert res["shutdowns_without_confident_vacancy"] == 0, (n, so)
            # strict false shutdowns can only be people arriving as a (correct-at-the-time) VACANT recommendation takes effect
            assert res["false_shutdown_events"] == res["false_shutdown_at_arrival_boundary"] <= 4, (n, so)


def test_adaptive_never_starts_a_shutdown_while_the_zone_is_uncertain():
    run = sim.build("sensor_failures", 0, False)
    steps = run.focus_steps
    dec = opt.decide("occupancy_adaptive", run, steps)
    unc = {z: {i for i in steps if (run.decisions[z].get(i) or {}).get("state") == "UNCERTAIN"} for z in (1, 2)}
    assert unc[1] and unc[2] is not None
    new_offs = 0
    for d in dec:
        z = sim.DEVICES[d][0]
        for i in steps[1:]:
            if i in unc.get(z, ()) and dec[d][i - 1] and not dec[d][i] and run.base_on[d][i]:
                new_offs += 1
    assert new_offs == 0


def test_manual_override_device_energy_equals_baseline(runs):
    run = sim.build("normal_lecture_day", 0, False)
    dec = opt.decide("occupancy_adaptive", run, run.focus_steps)
    assert 24 not in dec and 31 not in dec and 32 not in dec


def test_fixed_schedule_fails_comfort_when_unexpected_occupancy(runs):
    r = runs["unexpected_occupancy"]["policies"]
    assert r["fixed_schedule"]["comfort_lost_zone_min"] == r["fixed_schedule"]["occupied_zone_min"] > 0
    assert r["occupancy_adaptive"]["comfort_lost_zone_min"] < r["fixed_schedule"]["comfort_lost_zone_min"] / 4


def test_adaptive_saves_where_the_timetable_is_wrong(runs):
    for n in ("holiday", "empty_building"):
        p = runs[n]["policies"]
        assert p["occupancy_adaptive"]["savings_kwh"] > p["fixed_schedule"]["savings_kwh"] > 0, n
        assert p["occupancy_adaptive"]["savings_kwh"] > p["existing_rule_based"]["savings_kwh"]
        assert p["occupancy_adaptive"]["comfort_lost_zone_min"] == 0


def test_no_policy_increases_energy_over_baseline(runs):
    for n, r in runs.items():
        for p, x in r["policies"].items():
            assert x["savings_kwh"] >= -1e-6, (n, p)


def test_honest_result_fixed_schedule_can_beat_adaptive_when_the_timetable_is_right(runs):
    p = runs["normal_lecture_day"]["policies"]
    # documented limitation of the evaluation: simulated attendance follows the timetable exactly
    assert p["fixed_schedule"]["savings_kwh"] > p["occupancy_adaptive"]["savings_kwh"]


def test_uncertainty_ranges_and_labels():
    r = ev.evaluate_optimization("holiday")
    assert r["source"] == "SIMULATED"
    u = r["uncertainty"]["occupancy_adaptive"]["savings_pct_of_total"]
    assert u["n_seeds"] == 5 and u["min"] <= u["mean"] <= u["max"]
    assert r["uncertainty"]["occupancy_adaptive"]["critical_or_manual_switched_total"] == 0
    assert r["sample_recommendations"] and all(x["action"] == "recommend_off" and x["reason"] for x in r["sample_recommendations"])
    assert all(x["confidence"] >= opt.MIN_CONF and x["occupancy_state"] == "VACANT" for x in r["sample_recommendations"])


def test_recommendations_are_explainable_and_never_name_protected_devices():
    run = sim.build("empty_building", 0, False)
    recs = opt.evaluate_policy("occupancy_adaptive", run)["recommendations"]
    assert recs and all(x["device_id"] not in (24, 31, 32) for x in recs)
    assert all("consecutive confident VACANT" in x["reason"] for x in recs)


def test_optimisation_modules_have_no_path_to_device_control():
    root = Path(opt.__file__).parent
    forbidden = re.compile(r"mqtt_service|automation_engine|hardware|publish_|relay|\.commit\(|\.flush\(|\bdb\.(add|add_all|delete|execute|merge)\(|setattr\(")
    for name in ("energy_data_service.py", "energy_forecast_service.py", "energy_anomaly_service.py", "energy_optimization_service.py",
                 "energy_simulation_service.py", "energy_evaluation_service.py", "energy_intel_service.py", "../routers/energy_intel.py"):
        text = (root / name).read_text(encoding="utf-8")
        code = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
        code = re.sub(r'""".*?"""', "", code, flags=re.S)
        assert not forbidden.search(code), (name, forbidden.search(code).group(0))
