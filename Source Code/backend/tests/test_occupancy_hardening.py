"""Phase 3A.1 - regression tests for defects found while auditing the occupancy fusion engine."""
import datetime
import re
from pathlib import Path

import pytest
from sqlalchemy import event

from app import models
from app.services import occupancy_evaluation_service as evaluation
from app.services import occupancy_fusion_service as fusion
from app.services import occupancy_intel_service as intel
from app.services import occupancy_simulation_service as sim
from app.services.occupancy_fusion_service import Evidence, FusionConfig, HistoryObs, ScheduleContext, fuse

NOW = datetime.datetime(2026, 1, 12, 10, 0, 0)


def ev(kind, value, age=5, status="ok", source="REAL", sid=None):
    return Evidence(kind, NOW - datetime.timedelta(seconds=age), value, status, source, sid or kind)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


# ---- a missing/failed mmWave must not yield a confident VACANT ----------------------------
@pytest.mark.parametrize("sched", [None, ScheduleContext(True, False), ScheduleContext(True, True)])
def test_pir_no_motion_alone_is_never_vacant(sched):
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=m), False, "REAL") for m in (1, 2, 3, 4)]
    d = fuse(1, NOW, [ev("pir", False)], sched, hist)
    assert d.state == "UNCERTAIN" and "vacant_needs_stillness_capable_sensor" in d.reasons


@pytest.mark.parametrize("silent", [[ev("mmwave", True, 300), ev("pir", False)],
                                    [ev("mmwave", False, 5, status="error"), ev("pir", False)]])
def test_expected_but_silent_mmwave_blocks_vacant(silent):
    # a counter that says 0 would otherwise allow VACANT; the silent mmWave must veto it
    d = fuse(1, NOW, silent + [ev("people_counter", 0)], ScheduleContext(True, False), expected_kinds=("pir", "mmwave", "people_counter"))
    assert d.state == "UNCERTAIN" and "expected_sensor_silent" in d.reasons and d.expected_silent == ["mmwave"]


def test_vacant_still_possible_with_a_live_stillness_capable_negative():
    d = fuse(1, NOW, [ev("mmwave", False), ev("pir", False)], ScheduleContext(True, False), expected_kinds=("pir", "mmwave"))
    assert d.state == "VACANT" and d.expected_silent == []


def test_gate_is_configurable_and_off_reproduces_the_old_behaviour():
    d = fuse(1, NOW, [ev("pir", False)], ScheduleContext(True, False), config=FusionConfig(vacant_requires_stillness_sensor=False))
    assert d.state == "VACANT"


def test_mmwave_outage_scenario_never_reads_confident_vacant_while_occupied():
    rows = evaluation.run_scenario("stress_mmwave_outage_still")["rows"]
    assert sum(1 for r in rows if r["truth"] and r["fusion"] == "VACANT") == 0
    off = evaluation.run_scenario("stress_mmwave_outage_still", FusionConfig(vacant_requires_stillness_sensor=False))["rows"]
    assert sum(1 for r in off if r["truth"] and r["fusion"] == "VACANT") > 20   # the defect the gate fixes


def test_correlated_blind_spots_remain_a_documented_limitation():
    """If every presence sensor misses together, VACANT is still possible. This test pins the honest
    limitation so nobody claims it is solved; the existing verification window is the protection."""
    rows = evaluation.run_scenario("stress_mmwave_blind_spots")["rows"]
    assert sum(1 for r in rows if r["truth"] and r["fusion"] == "VACANT") > 0
    assert "KNOWN LIMITATION" in sim.SCENARIOS["stress_mmwave_blind_spots"].expected_behaviour


def test_core_scenario_set_and_digest_are_unchanged_by_the_stress_group():
    assert len(sim.scenario_names()) == 13 and len(sim.scenario_names(None)) == 15
    assert evaluation.evaluate()["overall"]["fusion_fail_safe"]["n"] == 1560


# ---- confidence is never displayed as certain ----------------------------------------------
def test_reported_confidence_is_capped_below_certainty():
    d = fuse(1, NOW, [ev("people_counter", 30), ev("mmwave", True), ev("pir", True)], ScheduleContext(True, True))
    assert d.state == "OCCUPIED" and d.confidence <= 0.99 and d.p_occupied <= 0.99
    d2 = fuse(1, NOW, [ev("people_counter", 0), ev("mmwave", False), ev("pir", False)], ScheduleContext(True, False))
    assert d2.state == "VACANT" and d2.confidence <= 0.99 and d2.p_occupied >= 0.01


# ---- provenance ----------------------------------------------------------------------------
def test_simulated_history_makes_a_real_decision_mixed():
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=m), True, "SIMULATED") for m in (1, 2, 3)]
    d = fuse(1, NOW, [ev("mmwave", True, source="REAL")], None, hist)
    assert d.data_source == "MIXED" and d.priors["history"]["sources"] == ["SIMULATED"]


def test_history_alone_does_not_create_a_data_source():
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=1), True, "SIMULATED")]
    assert fuse(1, NOW, [], None, hist).data_source == "NONE"


def test_advice_is_blocked_for_real_sensors_with_simulated_history(db_session):
    z = models.Zone(name="Prov", zone_type="CLASSROOM", occupancy_state="EMPTY")
    db_session.add(z)
    db_session.commit()
    ts = NOW - datetime.timedelta(seconds=2)
    hist = [HistoryObs(NOW - datetime.timedelta(minutes=m), False, "SIMULATED") for m in (1, 2, 3)]
    d = fuse(z.zone_id, NOW, [Evidence("mmwave", ts, False, "ok", "REAL", "a"), Evidence("pir", ts, False, "ok", "REAL", "b")],
             ScheduleContext(True, False), hist, expected_kinds=("mmwave", "pir"))
    assert d.state == "VACANT" and d.data_source == "MIXED"
    adv = intel.automation_advice(db_session, z, d, NOW)
    assert adv["zone_eligible"] is False and any("only REAL" in b for b in adv["blockers"])


def test_missing_co2_is_not_a_reading_and_not_zero():
    d = fuse(1, NOW, [ev("mmwave", True)])
    assert "co2" in d.missing_kinds and not [c for c in d.contributions if c["kind"] == "co2"]


def test_nonfinite_and_structured_values_are_echoed_safely():
    d = fuse(1, NOW, [ev("co2", float("nan")), ev("co2", float("inf"), sid="b"), ev("pir", {"a": [1, 2]}, sid="c")])
    import json
    json.dumps(d.to_dict(), allow_nan=False)             # strict JSON: no NaN / Infinity anywhere
    assert {c["state"] for c in d.contributions} == {"invalid"}


def test_api_survives_nan_and_infinity_payloads(client, admin_token):
    now = datetime.datetime.utcnow().isoformat()
    for tok in ("NaN", "Infinity", "-Infinity", '{"x": 1}', '"text"'):
        body = '{"evidence":[{"kind":"co2","observed_at":"%s","value":%s,"source":"SIMULATED"}]}' % (now, tok)
        r = client.post("/api/occupancy-intel/evaluate", headers={**_h(admin_token), "Content-Type": "application/json"}, content=body)
        assert r.status_code == 200, (tok, r.status_code)
        assert r.json()["decision"]["state"] == "UNCERTAIN"


def test_live_timeline_events_carry_their_source(client, admin_token, db_session):
    z = models.Zone(name="Tl", zone_type="CLASSROOM", occupancy_state="UNKNOWN")
    db_session.add(z)
    db_session.commit()
    s1 = models.Sensor(zone_id=z.zone_id, sensor_type="PIR", status="online", occupancy_state=True,
                       last_seen=datetime.datetime.utcnow(), data_source="SIMULATED")
    s2 = models.Sensor(zone_id=z.zone_id, sensor_type="MMWAVE", status="online", occupancy_state=True,
                       last_seen=datetime.datetime.utcnow(), data_source=None)
    db_session.add_all([s1, s2])
    db_session.commit()
    db_session.add_all([models.OccupancyEvent(zone_id=z.zone_id, sensor_id=s1.sensor_id, occupancy_state=True, source="sensor"),
                        models.OccupancyEvent(zone_id=z.zone_id, sensor_id=s2.sensor_id, occupancy_state=True, source="sensor")])
    db_session.commit()
    t = client.get(f"/api/occupancy-intel/zones/{z.zone_id}", headers=_h(admin_token)).json()["timeline"]
    assert sorted(e["source"] for e in t) == ["SIMULATED", "UNKNOWN"]


def test_unknown_data_source_sensor_never_counts_as_real(db_session):
    z = models.Zone(name="Unk", zone_type="CLASSROOM", occupancy_state="UNKNOWN")
    db_session.add(z)
    db_session.commit()
    db_session.add(models.Sensor(zone_id=z.zone_id, sensor_type="MMWAVE", status="online", occupancy_state=True,
                                 last_seen=datetime.datetime.utcnow(), data_source=None))
    db_session.commit()
    c = intel.collect(db_session, z)
    assert c["evidence"] == [] and c["expected_kinds"] == ["mmwave"]
    d = fuse(z.zone_id, NOW, c["evidence"], expected_kinds=c["expected_kinds"])
    assert d.data_source == "NONE" and d.state == "UNCERTAIN"


# ---- the advisory service and endpoints are read-only -------------------------------------------
def test_occupancy_intel_endpoints_execute_only_select_statements(client, admin_token, db_session):
    from tests.conftest import engine
    z = models.Zone(name="RO", zone_type="CLASSROOM", occupancy_state="EMPTY")
    db_session.add(z)
    db_session.commit()
    db_session.add(models.Device(zone_id=z.zone_id, name="light", type="LIGHT"))
    db_session.add(models.Sensor(zone_id=z.zone_id, sensor_type="MMWAVE", status="online", occupancy_state=False,
                                 last_seen=datetime.datetime.utcnow(), data_source="REAL"))
    db_session.commit()
    stmts = []

    def grab(conn, cursor, statement, parameters, context, executemany):
        stmts.append(statement.strip().split()[0].upper())

    event.listen(engine, "before_cursor_execute", grab)
    try:
        for path in (f"/api/occupancy-intel/zones/{z.zone_id}", f"/api/occupancy-intel/zones/{z.zone_id}/advice",
                     "/api/occupancy-intel/simulation/scenarios", "/api/occupancy-intel/simulation/scenarios/normal_lecture",
                     "/api/occupancy-intel/simulation/scenarios/normal_lecture/decision?t=30",
                     "/api/occupancy-intel/simulation/evaluation"):
            assert client.get(path, headers=_h(admin_token)).status_code == 200, path
        client.post("/api/occupancy-intel/evaluate", headers=_h(admin_token), json={"evidence": []})
    finally:
        event.remove(engine, "before_cursor_execute", grab)
    writes = [s for s in stmts if s not in ("SELECT", "PRAGMA", "BEGIN", "WITH")]
    assert stmts and writes == [], writes


def test_advisory_modules_have_no_path_to_device_control():
    root = Path(fusion.__file__).parent
    forbidden = re.compile(r"mqtt_service|automation_engine|hardware|publish_|relay|\.commit\(|\.flush\(|\bdb\.(add|add_all|delete|execute|merge)\(|setattr\(")
    for name in ("occupancy_fusion_service.py", "occupancy_intel_service.py", "occupancy_simulation_service.py",
                 "occupancy_evaluation_service.py", "../routers/occupancy_intel.py"):
        text = (root / name).read_text(encoding="utf-8")
        code = "\n".join(l for l in text.splitlines() if not l.strip().startswith("#"))
        code = re.sub(r'""".*?"""', "", code, flags=re.S)   # docstrings may describe what the module does not do
        assert not forbidden.search(code), (name, forbidden.search(code).group(0))


def test_advice_never_lists_a_critical_or_manual_only_device_as_eligible(db_session):
    z = models.Zone(name="Safe", zone_type="CLASSROOM", occupancy_state="EMPTY")
    db_session.add(z)
    db_session.commit()
    for n, crit, auto in (("server", "CRITICAL", True), ("critical-manual", "CRITICAL", False), ("bench", "NON_CRITICAL", False)):
        db_session.add(models.Device(zone_id=z.zone_id, name=n, type="OTHER", criticality=crit, automatic_control_enabled=auto))
    db_session.commit()
    ts = NOW - datetime.timedelta(seconds=2)
    d = fuse(z.zone_id, NOW, [Evidence("mmwave", ts, False, "ok", "REAL", "a"), Evidence("pir", ts, False, "ok", "REAL", "b")],
             ScheduleContext(True, False), expected_kinds=("mmwave", "pir"))
    assert d.state == "VACANT"
    adv = intel.automation_advice(db_session, z, d, NOW)
    assert adv["zone_eligible"] is True and not any(x["eligible"] for x in adv["devices"])


@pytest.mark.parametrize("name", sim.scenario_names(None))
def test_uncertain_never_makes_the_zone_eligible_in_any_scenario(name, db_session):
    z = models.Zone(name=f"Z-{name}", zone_type="CLASSROOM", occupancy_state="EMPTY")
    db_session.add(z)
    db_session.commit()
    for d in evaluation.run_scenario(name, keep_decisions=True)["decisions"][::7]:
        adv = intel.automation_advice(db_session, z, d, d.evaluated_at)
        if d.state != "VACANT":
            assert adv["zone_eligible"] is False                       # UNCERTAIN and OCCUPIED never qualify
        assert d.data_source != "REAL"                                 # the simulator never produces REAL
        assert adv["zone_eligible"] is False                           # so simulated runs can never qualify at all


def test_summary_text_never_claims_100_percent():
    d = fuse(1, NOW, [ev("people_counter", 30), ev("mmwave", True), ev("pir", True)], ScheduleContext(True, True))
    assert "100%" not in d.summary and f"{round(d.confidence * 100)}%" in d.summary


def test_old_sample_is_superseded_not_stale_when_the_sensor_has_a_newer_reading():
    d = fuse(1, NOW, [ev("mmwave", False, 300), ev("mmwave", False, 5)])
    states = sorted(c["state"] for c in d.contributions)
    assert states == ["superseded", "used"]


def test_sensor_with_only_old_readings_is_still_reported_stale():
    d = fuse(1, NOW, [ev("mmwave", False, 300), ev("mmwave", False, 400)])
    assert {c["state"] for c in d.contributions} == {"stale"}
