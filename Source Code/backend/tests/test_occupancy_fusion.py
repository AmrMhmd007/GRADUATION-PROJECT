"""Phase 3A - occupancy fusion engine: validation, staleness, conflicts, priors, explanation."""
import datetime

import pytest

from app.services.occupancy_fusion_service import (DEFAULT_CONFIG, Evidence, FusionConfig, HistoryObs,
                                                   ScheduleContext, fuse)

NOW = datetime.datetime(2026, 1, 12, 10, 0, 0)


def ev(kind, value, age=5, status="ok", source="SIMULATED", sid=None):
    return Evidence(kind, NOW - datetime.timedelta(seconds=age), value, status, source, sid or kind)


def co2_series(start_ppm, slope_per_min, minutes=8, source="SIMULATED"):
    return [Evidence("co2", NOW - datetime.timedelta(minutes=minutes - i), start_ppm + slope_per_min * i, "ok", source, "co2")
            for i in range(minutes + 1)]


def contrib(d, kind):
    return [c for c in d.contributions if c["kind"] == kind]


# ---- missing data -----------------------------------------------------------------
def test_no_evidence_is_uncertain_not_vacant():
    d = fuse(1, NOW, [])
    assert d.state == "UNCERTAIN" and d.confidence == 0.0 and d.p_occupied is None
    assert d.reasons == ["no_live_evidence"] and d.data_source == "NONE"
    assert set(d.missing_kinds) == {"pir", "mmwave", "people_counter", "co2"}


def test_timetable_alone_never_decides_presence():
    d = fuse(1, NOW, [], ScheduleContext(True, True, "CS101"))
    assert d.state == "UNCERTAIN"
    d2 = fuse(1, NOW, [], ScheduleContext(True, False))
    assert d2.state == "UNCERTAIN"


def test_history_alone_never_decides_presence():
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=m), True, "SIMULATED") for m in (1, 2, 3, 4)]
    assert fuse(1, NOW, [], None, hist).state == "UNCERTAIN"


def test_zone_with_only_a_pir_still_works():
    d = fuse(1, NOW, [ev("pir", True)])
    assert d.state == "OCCUPIED"
    assert "mmwave" in d.missing_kinds and "co2" in d.missing_kinds


# ---- staleness --------------------------------------------------------------------
def test_stale_evidence_is_excluded_and_never_read_as_vacant():
    d = fuse(1, NOW, [ev("pir", False, age=600), ev("mmwave", False, age=600)])
    assert d.state == "UNCERTAIN" and d.reasons == ["no_live_evidence"]
    assert {c["state"] for c in d.contributions} == {"stale"}
    assert d.last_evidence_at is None and d.last_reading_at is not None


def test_freshness_decays_but_keeps_sign():
    fresh = fuse(1, NOW, [ev("mmwave", True, age=1)]).contributions[0]["llr"]
    older = fuse(1, NOW, [ev("mmwave", True, age=60)]).contributions[0]["llr"]
    assert 0 < older < fresh


def test_last_evidence_timestamp_is_tracked():
    d = fuse(1, NOW, [ev("pir", True, age=30), ev("mmwave", True, age=10)])
    assert d.last_evidence_at == NOW - datetime.timedelta(seconds=10)
    assert d.evidence_age_s == 10.0


# ---- validation / sensor failure --------------------------------------------------
def test_error_status_is_ignored_not_vacant():
    d = fuse(1, NOW, [ev("mmwave", False, status="error")])
    assert d.state == "UNCERTAIN"
    assert d.contributions[0]["state"] == "error"


@pytest.mark.parametrize("bad", [ev("co2", 0.0), ev("co2", 99999.0), ev("co2", float("nan")),
                                 ev("pir", "yes"), ev("people_counter", -3), ev("people_counter", True),
                                 Evidence("pir", None, True, "ok", "SIMULATED"),
                                 Evidence("pir", NOW + datetime.timedelta(hours=1), True, "ok", "SIMULATED"),
                                 Evidence("pir", NOW, True, "ok", "MAYBE"),
                                 Evidence("lidar", NOW, True, "ok", "SIMULATED")])
def test_invalid_evidence_never_contributes(bad):
    d = fuse(1, NOW, [bad])
    assert d.state == "UNCERTAIN" and d.contributions[0]["state"] in ("invalid",)


def test_failed_sensor_does_not_hide_a_working_one():
    d = fuse(1, NOW, [ev("mmwave", False, status="error"), ev("pir", True)])
    assert d.state == "OCCUPIED"


def test_degraded_sensor_counts_for_half():
    ok = fuse(1, NOW, [ev("mmwave", True)]).contributions[0]["llr"]
    deg = fuse(1, NOW, [ev("mmwave", True, status="degraded")]).contributions[0]["llr"]
    assert deg == pytest.approx(ok / 2, abs=0.01)


# ---- conflicts --------------------------------------------------------------------
def test_pir_motion_with_mmwave_empty_is_a_hard_conflict_and_uncertain():
    d = fuse(1, NOW, [ev("pir", True), ev("mmwave", False)])
    assert d.conflict["hard"] is True and d.state == "UNCERTAIN" and "hard_conflict" in d.reasons
    assert d.conflict["details"]


def test_pir_silent_but_mmwave_present_is_only_a_soft_conflict():
    d = fuse(1, NOW, [ev("pir", False), ev("mmwave", True)])
    assert d.conflict["hard"] is False and d.conflict["soft"] is True
    assert d.state == "OCCUPIED"  # stationary occupants are exactly what mmWave is for


def test_extreme_agreement_overrides_a_hard_conflict_only_when_overwhelming():
    d = fuse(1, NOW, [ev("people_counter", 12), ev("mmwave", True, sid="m1"), ev("pir", True),
                      ev("mmwave", False, sid="m2", age=2)])
    assert d.state in ("OCCUPIED", "UNCERTAIN")  # never VACANT with this much presence evidence
    assert d.state != "VACANT"


def test_same_kind_sensors_disagreeing_is_flagged():
    d = fuse(1, NOW, [ev("pir", True, sid="a"), ev("pir", False, sid="b")])
    assert d.conflict["soft"] is True


# ---- schedule mismatch ------------------------------------------------------------
def test_scheduled_but_sensors_say_empty_is_vacant():
    d = fuse(1, NOW, [ev("mmwave", False), ev("pir", False)], ScheduleContext(True, True, "CS101"))
    assert d.state == "VACANT"
    assert d.priors["schedule"]["in_session"] is True


def test_unscheduled_but_sensors_say_present_is_occupied():
    d = fuse(1, NOW, [ev("mmwave", True), ev("pir", True)], ScheduleContext(True, False))
    assert d.state == "OCCUPIED"


def test_schedule_shifts_confidence_only_slightly():
    base = fuse(1, NOW, [ev("mmwave", True)])
    boosted = fuse(1, NOW, [ev("mmwave", True)], ScheduleContext(True, True))
    assert boosted.p_occupied > base.p_occupied
    assert boosted.p_occupied - base.p_occupied < 0.1
    assert boosted.priors["schedule"]["note"].count("prior only") == 1


def test_schedule_prior_cannot_flip_a_negative_reading_in_session():
    d = fuse(1, NOW, [ev("mmwave", False)], ScheduleContext(True, True))
    assert d.state != "OCCUPIED"


# ---- CO2 --------------------------------------------------------------------------
def test_rising_co2_supports_occupied_but_cannot_decide_alone():
    d = fuse(1, NOW, co2_series(500, 25, 8))
    assert d.state != "VACANT"
    used = [c for c in d.contributions if c["kind"] == "co2" and c["state"] == "used"]
    assert used and used[0]["llr"] > 0 and "rising" in used[0]["note"]


def test_baseline_flat_co2_is_weakly_negative():
    d = fuse(1, NOW, co2_series(455, 0.1, 8))
    used = [c for c in d.contributions if c["state"] == "used"][0]
    assert used["llr"] < 0 and abs(used["llr"]) <= DEFAULT_CONFIG.co2_max_llr


def test_elevated_but_falling_co2_does_not_claim_occupancy():
    d = fuse(1, NOW, co2_series(1100, -20, 8) , ScheduleContext(True, False))
    assert d.state != "OCCUPIED"


def test_co2_can_be_disabled():
    d = fuse(1, NOW, co2_series(900, 30, 8), config=FusionConfig(use_co2=False))
    assert d.state == "UNCERTAIN" and {c["state"] for c in d.contributions} == {"ignored"}


# ---- source labelling -------------------------------------------------------------
def test_simulated_evidence_is_labelled_simulated():
    d = fuse(1, NOW, [ev("mmwave", True, source="SIMULATED")])
    assert d.data_source == "SIMULATED" and d.to_dict()["data_source"] == "SIMULATED"


def test_real_and_simulated_mix_is_labelled_mixed():
    d = fuse(1, NOW, [ev("mmwave", True, source="REAL"), ev("pir", True, source="SIMULATED")])
    assert d.data_source == "MIXED"


def test_only_real_evidence_is_labelled_real():
    assert fuse(1, NOW, [ev("mmwave", True, source="REAL")]).data_source == "REAL"


# ---- explanation + determinism ----------------------------------------------------
def test_decision_explains_its_evidence():
    d = fuse(1, NOW, [ev("mmwave", True), ev("pir", False)], ScheduleContext(True, True, "CS101"))
    assert d.summary and "mmwave" in d.summary
    kinds = {c["kind"] for c in d.contributions}
    assert kinds == {"mmwave", "pir"}
    for c in d.contributions:
        assert {"state", "llr", "age_s", "note", "source"} <= set(c)
    assert "schedule" in d.priors and "history" in d.priors


def test_fusion_is_deterministic():
    inputs = [ev("pir", True), ev("mmwave", False), *co2_series(600, 5, 8)]
    a = fuse(1, NOW, inputs, ScheduleContext(True, True)).to_dict()
    b = fuse(1, NOW, inputs, ScheduleContext(True, True)).to_dict()
    assert a == b


def test_people_counter_zero_is_a_real_negative_observation():
    d = fuse(1, NOW, [ev("people_counter", 0)])
    assert d.state == "VACANT" and d.contributions[0]["llr"] < 0


def test_recent_history_nudges_but_does_not_override_sensors():
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=m), True, "SIMULATED") for m in (1, 2, 3, 4)]
    d = fuse(1, NOW, [ev("mmwave", False), ev("pir", False)], None, hist)
    assert d.state == "VACANT" or d.state == "UNCERTAIN"
    assert d.state != "OCCUPIED"
