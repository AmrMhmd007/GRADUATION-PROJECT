"""Phase 3A - deterministic simulator and evaluation harness."""
import json

import pytest

from app.services import occupancy_evaluation_service as evaluation
from app.services import occupancy_simulation_service as sim

# Pins the exact simulated records of every scenario (rounded values): a change to the simulator
# or its seeds must be a deliberate edit of this digest, not an accident.
PINNED_DIGEST = "00bdbf7a61ba374350bdf0215cab9bd5bcd87f6ec67b32df977ce9da9b201e82"


def _all_digest():
    import hashlib
    return hashlib.sha256(json.dumps({n: sim.records_digest(n) for n in sim.scenario_names()},
                                     sort_keys=True).encode()).hexdigest()


def test_simulation_is_reproducible_and_pinned():
    assert sim.generate("normal_lecture").records == sim.generate("normal_lecture").records
    assert _all_digest() == PINNED_DIGEST


def test_every_scenario_exists_and_is_described():
    expected = {"empty_room", "normal_lecture", "students_enter_leave", "pir_false_positives", "mmwave_stationary",
                "co2_after_departure", "sensor_failure", "stale_telemetry", "conflicting_sensors",
                "schedule_mismatch_empty", "unscheduled_occupancy", "pir_only_zone", "co2_only_zone"}
    assert set(sim.scenario_names()) == expected
    for n in expected:
        d = sim.describe(n)
        assert d["expected_behaviour"] and d["source"] == "SIMULATED"


@pytest.mark.parametrize("name", sim.scenario_names())
def test_every_generated_record_is_marked_simulated(name):
    run = sim.generate(name)
    assert run.records, "scenario produced no records"
    assert all(r["source"] == "SIMULATED" for r in run.records)
    for st in run.steps:
        assert all(e.source == "SIMULATED" for e in st.visible)


def test_empty_room_has_no_people_and_baseline_co2():
    run = sim.generate("empty_room")
    assert all(not s.occupied for s in run.steps)
    co2 = [r["value"] for r in run.records if r["sensor"] == "co2"]
    assert max(co2) < 500


def test_co2_rises_after_occupancy_and_decays_after_departure():
    run = sim.generate("co2_after_departure")
    co2 = {r["t_min"]: r["value"] for r in run.records if r["sensor"] == "co2"}
    assert co2[59] > co2[5] + 150          # elevated while occupied
    assert co2[75] < co2[59]               # decaying after everyone left
    assert co2[75] > co2[5] + 20           # but still above baseline: the lag the engine must tolerate


def test_zones_without_a_sensor_type_do_not_emit_it():
    assert {r["sensor"] for r in sim.generate("pir_only_zone").records} == {"pir"}
    assert {r["sensor"] for r in sim.generate("co2_only_zone").records} == {"co2"}


def test_failures_are_visible_in_the_records():
    recs = sim.generate("sensor_failure").records
    assert any(r["sensor"] == "mmwave" and r["status"] == "error" for r in recs)
    assert not any(r["sensor"] == "pir" and 60 <= r["t_min"] < 90 for r in recs)       # offline = silent
    assert any(r["sensor"] == "co2" and r["value"] == 0.0 for r in recs)               # impossible value
    stale = sim.generate("stale_telemetry").records
    frozen = [r for r in stale if r["sensor"] == "pir" and r["t_min"] >= 60]
    assert frozen and len({r["observed_at"] for r in frozen}) == 1                     # same old timestamp resent


# ---- behaviour of the engine on the scenarios -----------------------------------------
def _rows(name):
    return evaluation.run_scenario(name)["rows"]


def test_schedule_mismatch_is_not_treated_as_presence():
    rows = _rows("schedule_mismatch_empty")
    in_session = [r for r in rows if 15 <= r["t"] < 75]
    assert sum(1 for r in in_session if r["fusion"] == "OCCUPIED") <= 2
    assert sum(1 for r in in_session if r["fusion"] == "VACANT") >= 0.8 * len(in_session)


def test_stale_telemetry_ends_uncertain_and_never_vacant_while_people_remain():
    rows = _rows("stale_telemetry")
    # CO2 is slow, so its last sample keeps (decaying) weight for ~10 minutes; after that nothing is live.
    during = [r for r in rows if 66 <= r["t"] < 80]
    assert all(r["fusion"] == "UNCERTAIN" and "no_live_evidence" in r["reasons"] for r in during)
    assert not any(r["fusion"] == "VACANT" for r in rows if 50 <= r["t"] < 80)


def test_sensor_failure_never_reads_vacant_while_people_present():
    rows = _rows("sensor_failure")
    assert sum(1 for r in rows if r["truth"] and r["fusion"] == "VACANT") <= 2


def test_pir_false_positives_do_not_produce_confident_occupied():
    rows = _rows("pir_false_positives")
    assert sum(1 for r in rows if r["fusion"] == "OCCUPIED") <= 4


def test_stationary_students_are_found_by_mmwave_where_pir_only_fails():
    s = evaluation.summarise(_rows("mmwave_stationary"))
    assert s["fusion_fail_safe"]["recall"] > s["pir_only"]["recall"]


def test_conflicting_sensors_are_flagged():
    rows = _rows("conflicting_sensors")
    assert any(r["hard_conflict"] for r in rows)


# ---- evaluation ----------------------------------------------------------------------
def test_evaluation_is_deterministic_and_labelled_simulated():
    a, b = evaluation.evaluate(), evaluation.evaluate()
    assert a == b
    assert a["source"] == "SIMULATED" and "Not a real-world accuracy" in a["warning"]


def test_metrics_are_arithmetically_consistent():
    m = evaluation._binary_metrics([(True, True), (True, False), (False, True), (False, False), (False, False)])
    assert (m["tp"], m["fn"], m["fp"], m["tn"]) == (1, 1, 1, 2)
    assert m["accuracy"] == 0.6 and m["precision"] == 0.5 and m["recall"] == 0.5 and m["f1"] == 0.5
    assert m["false_positive_rate"] == round(1 / 3, 4) and m["false_negative_rate"] == 0.5


def test_overall_has_all_requested_metrics_for_all_three_predictors():
    o = evaluation.evaluate()["overall"]
    for k in ("pir_only", "schedule_only", "fusion_fail_safe", "fusion_decided_only"):
        for metric in ("accuracy", "precision", "recall", "f1", "false_positive_rate", "false_negative_rate"):
            assert metric in o[k]
    assert o["fusion_calibration"]["brier"] is not None and o["fusion_calibration"]["bins"]
    assert 0 < o["fusion_decided_only"]["coverage"] <= 1


def test_fail_safe_fusion_misses_far_fewer_occupied_steps_than_pir_only():
    o = evaluation.evaluate()["overall"]
    assert o["fusion_fail_safe"]["false_negative_rate"] < o["pir_only"]["false_negative_rate"]
