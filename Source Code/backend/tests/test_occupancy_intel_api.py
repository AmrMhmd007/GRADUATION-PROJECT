"""Phase 3A - occupancy intelligence API, DB adapter and advisory automation gate (read-only)."""
import datetime

from app import models
from app.services import occupancy_fusion_service as fusion
from app.services import occupancy_intel_service as intel


def _h(token):
    return {"Authorization": f"Bearer {token}"}


def _zone(db, name="Intel Room", door=None):
    z = models.Zone(name=name, zone_type="CLASSROOM", occupancy_state="UNKNOWN", door_id=door)
    db.add(z)
    db.commit()
    db.refresh(z)
    return z


def _sensor(db, zone, kind, state, source="REAL", age=5, status="online"):
    s = models.Sensor(zone_id=zone.zone_id, sensor_type=kind, status=status, occupancy_state=state,
                      last_seen=datetime.datetime.utcnow() - datetime.timedelta(seconds=age), data_source=source)
    db.add(s)
    db.commit()
    return s


def test_requires_admin(client, instructor_token):
    assert client.get("/api/occupancy-intel/simulation/scenarios").status_code == 401
    assert client.get("/api/occupancy-intel/simulation/scenarios", headers=_h(instructor_token)).status_code == 403


def test_scenario_list_and_run(client, admin_token):
    r = client.get("/api/occupancy-intel/simulation/scenarios", headers=_h(admin_token)).json()
    assert r["source"] == "SIMULATED" and len(r["scenarios"]) == 15
    groups = [x["group"] for x in r["scenarios"]]
    assert groups.count("core") == 13 and groups.count("stress") == 2
    run = client.get("/api/occupancy-intel/simulation/scenarios/normal_lecture", headers=_h(admin_token)).json()
    assert run["source"] == "SIMULATED" and len(run["timeline"]) == 120
    assert {"t_min", "truth_occupied", "state", "p_occupied", "confidence"} <= set(run["timeline"][0])
    assert client.get("/api/occupancy-intel/simulation/scenarios/nope", headers=_h(admin_token)).status_code == 404


def test_scenario_decision_explains_a_step(client, admin_token):
    r = client.get("/api/occupancy-intel/simulation/scenarios/normal_lecture/decision?t=40", headers=_h(admin_token)).json()
    assert r["source"] == "SIMULATED" and r["decision"]["data_source"] == "SIMULATED"
    assert r["decision"]["contributions"] and r["decision"]["summary"]
    assert client.get("/api/occupancy-intel/simulation/scenarios/normal_lecture/decision?t=9999",
                      headers=_h(admin_token)).status_code == 422


def test_evaluation_endpoint(client, admin_token):
    r = client.get("/api/occupancy-intel/simulation/evaluation", headers=_h(admin_token)).json()
    assert r["source"] == "SIMULATED" and "warning" in r and "fusion_fail_safe" in r["overall"]


def test_stateless_evaluate_requires_explicit_source_and_validates(client, admin_token):
    now = datetime.datetime.utcnow().isoformat()
    ok = client.post("/api/occupancy-intel/evaluate", headers=_h(admin_token), json={
        "evidence": [{"kind": "mmwave", "observed_at": now, "value": True, "source": "SIMULATED"}]}).json()
    assert ok["decision"]["state"] == "OCCUPIED" and ok["decision"]["data_source"] == "SIMULATED"
    bad = client.post("/api/occupancy-intel/evaluate", headers=_h(admin_token), json={
        "evidence": [{"kind": "mmwave", "observed_at": now, "value": True, "source": "TRUST_ME"}]}).json()
    assert bad["decision"]["state"] == "UNCERTAIN" and bad["decision"]["contributions"][0]["state"] == "invalid"
    assert client.post("/api/occupancy-intel/evaluate", headers=_h(admin_token), json={"evidence": [{"kind": "pir"}]}).status_code == 422


def test_zone_decision_from_database_marks_real_and_unavailable_co2(client, admin_token, db_session):
    z = _zone(db_session)
    _sensor(db_session, z, "MMWAVE", True)
    r = client.get(f"/api/occupancy-intel/zones/{z.zone_id}", headers=_h(admin_token)).json()
    assert r["mode"] == "LIVE_DATABASE" and r["decision"]["state"] == "OCCUPIED"
    assert r["decision"]["data_source"] == "REAL"
    assert any("CO2" in n for n in r["notes"])
    assert client.get("/api/occupancy-intel/zones/9999", headers=_h(admin_token)).status_code == 404


def test_zone_without_any_sensor_is_uncertain(client, admin_token, db_session):
    z = _zone(db_session, "Silent")
    r = client.get(f"/api/occupancy-intel/zones/{z.zone_id}", headers=_h(admin_token)).json()
    assert r["decision"]["state"] == "UNCERTAIN" and r["decision"]["reasons"] == ["no_live_evidence"]


def test_sensor_without_data_source_and_unmodelled_types_are_excluded(db_session):
    z = _zone(db_session)
    _sensor(db_session, z, "PIR", True, source=None)
    _sensor(db_session, z, "ESP32", True)
    c = intel.collect(db_session, z)
    assert c["evidence"] == []
    assert any("no recorded data source" in n for n in c["notes"]) and any("not modelled" in n for n in c["notes"])


def test_offline_sensor_is_not_read_as_vacant(db_session):
    z = _zone(db_session)
    _sensor(db_session, z, "MMWAVE", False, status="offline")
    d = fusion.fuse(z.zone_id, datetime.datetime.utcnow(), intel.collect(db_session, z)["evidence"])
    assert d.state == "UNCERTAIN"


def test_timetable_from_the_existing_schedule_table_is_only_a_prior(db_session):
    door = models.Door(code="T1", name="T1", building="B", fail_mode="secure", online=True, locked=True)
    db_session.add(door)
    db_session.commit()
    z = _zone(db_session, "Timetabled", door=door.door_id)
    now_local = datetime.datetime(2026, 1, 12, 10, 0)
    db_session.add(models.Schedule(door_id=door.door_id, day_of_week=now_local.weekday(),
                                   start_time=datetime.time(9, 0), end_time=datetime.time(11, 0), course_id="CS101"))
    db_session.commit()
    c = intel.collect(db_session, z, now_local=now_local)
    assert c["schedule"].in_session is True and c["schedule"].label == "CS101"
    assert fusion.fuse(z.zone_id, datetime.datetime.utcnow(), c["evidence"], c["schedule"]).state == "UNCERTAIN"


# ---- advisory automation gate ----------------------------------------------------------
def _device(db, zone, name, criticality="NON_CRITICAL", auto=True, controllable=True):
    d = models.Device(zone_id=zone.zone_id, name=name, type="LIGHT", criticality=criticality,
                      automatic_control_enabled=auto, controllable=controllable)
    db.add(d)
    db.commit()
    return d


def _vacant_real(db, zone):
    _sensor(db, zone, "MMWAVE", False, age=2)
    _sensor(db, zone, "PIR", False, age=2)
    return intel.collect(db, zone)


def test_advice_allows_only_noncritical_auto_devices_when_vacant_and_real(db_session):
    z = _zone(db_session)
    _device(db_session, z, "light")
    _device(db_session, z, "server", criticality="CRITICAL")
    _device(db_session, z, "bench", auto=False)
    _device(db_session, z, "fixed", controllable=False)
    c = _vacant_real(db_session, z)
    d = fusion.fuse(z.zone_id, datetime.datetime.utcnow(), c["evidence"], c["schedule"])
    assert d.state == "VACANT" and d.data_source == "REAL"
    a = intel.automation_advice(db_session, z, d)
    assert a["advisory_only"] is True and a["commands_issued"] == 0 and a["zone_eligible"] is True
    by = {x["name"]: x for x in a["devices"]}
    assert by["light"]["eligible"] is True
    assert by["server"]["eligible"] is False and "CRITICAL" in by["server"]["reason"]
    assert by["bench"]["eligible"] is False and "manual" in by["bench"]["reason"]
    assert by["fixed"]["eligible"] is False


def test_advice_blocked_when_uncertain_simulated_conflicting_or_overridden(db_session):
    z = _zone(db_session)
    _device(db_session, z, "light")
    now = datetime.datetime.utcnow()
    ts = now - datetime.timedelta(seconds=2)
    uncertain = fusion.fuse(z.zone_id, now, [])
    assert intel.automation_advice(db_session, z, uncertain)["zone_eligible"] is False
    sim_vacant = fusion.fuse(z.zone_id, now, [fusion.Evidence("mmwave", ts, False, "ok", "SIMULATED", "a"),
                                              fusion.Evidence("pir", ts, False, "ok", "SIMULATED", "b")])
    assert sim_vacant.state == "VACANT"
    adv = intel.automation_advice(db_session, z, sim_vacant)
    assert adv["zone_eligible"] is False and any("only REAL" in b for b in adv["blockers"])
    conflict = fusion.fuse(z.zone_id, now, [fusion.Evidence("pir", ts, True, "ok", "REAL", "a"),
                                            fusion.Evidence("mmwave", ts, False, "ok", "REAL", "b")])
    assert intel.automation_advice(db_session, z, conflict)["zone_eligible"] is False
    z.occupancy_state = "OCCUPIED"
    real_vacant = fusion.fuse(z.zone_id, now, [fusion.Evidence("mmwave", ts, False, "ok", "REAL", "a"),
                                               fusion.Evidence("pir", ts, False, "ok", "REAL", "b")])
    assert any("existing automation engine" in b for b in intel.automation_advice(db_session, z, real_vacant)["blockers"])


def test_advice_endpoint_writes_nothing(client, admin_token, db_session):
    z = _zone(db_session)
    _device(db_session, z, "light")
    _vacant_real(db_session, z)
    before = (db_session.query(models.AutomationLog).count(), db_session.get(models.Zone, z.zone_id).occupancy_state)
    r = client.get(f"/api/occupancy-intel/zones/{z.zone_id}/advice", headers=_h(admin_token)).json()
    assert r["advice"]["commands_issued"] == 0 and r["advice"]["advisory_only"] is True
    db_session.expire_all()
    after = (db_session.query(models.AutomationLog).count(), db_session.get(models.Zone, z.zone_id).occupancy_state)
    assert before == after
