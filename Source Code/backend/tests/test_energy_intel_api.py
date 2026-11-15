"""Phase 3B - energy intelligence API and DB adapter (read-only, provenance-preserving)."""
import datetime
import json

import pytest
from sqlalchemy import event

from app import models
from app.services import energy_intel_service as intel
from app.services import energy_simulation_service as sim
from tests.conftest import TestingSessionLocal, engine

NOW = datetime.datetime.utcnow().replace(second=0, microsecond=0)


def _h(t):
    return {"Authorization": f"Bearer {t}"}


def _zone(db, name="E Room"):
    z = models.Zone(name=name, zone_type="CLASSROOM", occupancy_state="EMPTY")
    db.add(z)
    db.commit()
    db.refresh(z)
    return z


def _dev(db, z, name="hvac", crit="NON_CRITICAL", auto=True, power=None, src=None, on=True):
    d = models.Device(zone_id=z.zone_id, name=name, type="AC", criticality=crit, automatic_control_enabled=auto,
                      current_power=power, power_source=src, status=on, rated_power=1000.0)
    db.add(d)
    db.commit()
    db.refresh(d)
    return d


def _readings(db, z, d, days, src="SIMULATED", watts=500.0, step_min=15, end=NOW):
    start = end - datetime.timedelta(days=days)
    n = int(days * 24 * 60 / step_min)
    db.bulk_save_objects([models.EnergyReading(timestamp=start + datetime.timedelta(minutes=step_min * k), zone_id=z.zone_id,
                                               device_id=d.device_id, power=watts + (k % 96), source=src) for k in range(n)])
    db.commit()


def test_all_endpoints_require_admin(client, instructor_token):
    for path in ("/api/energy-intel/status", "/api/energy-intel/current", "/api/energy-intel/series", "/api/energy-intel/forecast",
                 "/api/energy-intel/anomalies/1", "/api/energy-intel/recommendations/1", "/api/energy-intel/simulation/scenarios",
                 "/api/energy-intel/simulation/evaluation", "/api/energy-intel/simulation/scenarios/weekend"):
        assert client.get(path).status_code == 401, path
        assert client.get(path, headers=_h(instructor_token)).status_code == 403, path


def test_status_with_no_data_is_unavailable_not_zero(client, admin_token):
    r = client.get("/api/energy-intel/status", headers=_h(admin_token)).json()
    assert r["readings_total"] == 0 and r["provenance"] == "NONE" and r["latest_reading"] is None
    assert r["stale"] is None and r["forecast_ready"] is False and r["limitations"]


def test_current_unknown_power_is_unknown_not_zero(client, admin_token, db_session):
    z = _zone(db_session)
    _dev(db_session, z, "no-meter")
    r = client.get("/api/energy-intel/current", headers=_h(admin_token)).json()
    assert r["known_total_w"] is None and r["devices"][0]["current_power_w"] is None and r["devices"][0]["power_source"] == "NONE"
    assert r["devices_unknown_or_stale"] == 1


def test_current_total_excludes_stale_and_keeps_provenance(client, admin_token, db_session):
    z = _zone(db_session)
    real = _dev(db_session, z, "real", power=100.0, src="REAL")
    sim_ = _dev(db_session, z, "sim", power=50.0, src="SIMULATED")
    old = _dev(db_session, z, "old", power=999.0, src="SIMULATED")
    for d, age in ((real, 30), (sim_, 30), (old, 3600)):
        db_session.add(models.EnergyReading(timestamp=datetime.datetime.utcnow() - datetime.timedelta(seconds=age), zone_id=z.zone_id,
                                            device_id=d.device_id, power=d.current_power, source=d.power_source))
    db_session.commit()
    r = client.get("/api/energy-intel/current", headers=_h(admin_token)).json()
    assert r["known_total_w"] == 150.0 and r["provenance"] == "MIXED" and r["devices_counted"] == 2
    assert [x for x in r["devices"] if x["name"] == "old"][0]["stale"] is True


def test_series_preserves_provenance_and_shows_gaps(client, admin_token, db_session):
    z = _zone(db_session)
    d = _dev(db_session, z)
    _readings(db_session, z, d, 1, "REAL", end=NOW - datetime.timedelta(hours=6))
    r = client.get(f"/api/energy-intel/series?scope=zone&zone_id={z.zone_id}&hours=24", headers=_h(admin_token)).json()
    assert r["kind"] == "MEASURED" and r["provenance"] == "REAL" and r["coverage"] < 1.0
    assert any(h["kwh"] is None for h in r["hours"]) and any(h["kwh"] is not None for h in r["hours"])
    assert all(h["provenance"] in ("REAL", "NONE") for h in r["hours"])
    assert client.get("/api/energy-intel/series?scope=zone", headers=_h(admin_token)).status_code == 422
    assert client.get("/api/energy-intel/series?scope=zone&zone_id=9999", headers=_h(admin_token)).status_code == 404


def test_mixed_sources_in_one_zone_are_labelled_mixed(client, admin_token, db_session):
    z = _zone(db_session)
    a, b = _dev(db_session, z, "a"), _dev(db_session, z, "b")
    _readings(db_session, z, a, 1, "REAL")
    _readings(db_session, z, b, 1, "SIMULATED")
    r = client.get(f"/api/energy-intel/series?scope=zone&zone_id={z.zone_id}&hours=12", headers=_h(admin_token)).json()
    assert r["provenance"] == "MIXED"


def test_forecast_unavailable_without_enough_history(client, admin_token, db_session):
    z = _zone(db_session)
    d = _dev(db_session, z)
    _readings(db_session, z, d, 3)
    r = client.get(f"/api/energy-intel/forecast?zone_id={z.zone_id}", headers=_h(admin_token)).json()
    assert r["available"] is False and "14 days" in r["reason"] and r["kind"] == "FORECAST"
    assert "total_kwh" not in r
    assert client.get("/api/energy-intel/forecast?zone_id=9999", headers=_h(admin_token)).status_code == 404


def test_forecast_available_with_history_is_labelled_and_has_no_uncalibrated_interval(client, admin_token, db_session):
    z = _zone(db_session)
    d = _dev(db_session, z)
    _readings(db_session, z, d, 16)
    r = client.get(f"/api/energy-intel/forecast?zone_id={z.zone_id}&horizon=6", headers=_h(admin_token)).json()
    assert r["available"] is True and r["kind"] == "FORECAST" and r["model"] == "seasonal_profile" and r["horizon_h"] == 6
    assert r["data_source"] == "SIMULATED" and r["input_provenance"] == "SIMULATED" and r["interval"] is None
    assert any("unmeasured" in x for x in r["limitations"]) and len(r["hourly"]) == 6
    bad = client.get(f"/api/energy-intel/forecast?zone_id={z.zone_id}&model=regression_schedule_occupancy", headers=_h(admin_token)).json()
    assert bad["available"] is False and "not available on live data" in bad["reason"]


def test_anomalies_unavailable_without_baseline_history(client, admin_token, db_session):
    z = _zone(db_session)
    _dev(db_session, z)
    r = client.get(f"/api/energy-intel/anomalies/{z.zone_id}", headers=_h(admin_token)).json()
    assert r["available"] is False and r["anomalies"] == []


def test_recommendations_never_include_critical_manual_or_uncertain(client, admin_token, db_session):
    z = _zone(db_session)
    _dev(db_session, z, "server", crit="CRITICAL", power=900.0, src="REAL")
    _dev(db_session, z, "bench", auto=False, power=300.0, src="REAL")
    _dev(db_session, z, "lights", power=200.0, src="REAL")
    r = client.get(f"/api/energy-intel/recommendations/{z.zone_id}", headers=_h(admin_token)).json()
    assert r["advisory_only"] is True and r["commands_issued"] == 0
    assert r["occupancy"]["state"] == "UNCERTAIN" and r["zone_eligible"] is False        # no sensors: never treated as vacant
    assert all(x["recommendation"] == "NO_ACTION" and x["estimated_saving_w"] is None for x in r["devices"])


def test_recommendation_for_confirmed_vacant_real_zone_excludes_protected_devices(client, admin_token, db_session):
    z = _zone(db_session)
    z.occupancy_state = "EMPTY"
    for kind in ("MMWAVE", "PIR"):
        db_session.add(models.Sensor(zone_id=z.zone_id, sensor_type=kind, status="online", occupancy_state=False,
                                     last_seen=datetime.datetime.utcnow(), data_source="REAL"))
    db_session.commit()
    _dev(db_session, z, "server", crit="CRITICAL", power=900.0, src="REAL")
    _dev(db_session, z, "bench", auto=False, power=300.0, src="REAL")
    _dev(db_session, z, "lights", power=200.0, src="REAL")
    _dev(db_session, z, "unmetered")
    r = client.get(f"/api/energy-intel/recommendations/{z.zone_id}", headers=_h(admin_token)).json()
    by = {x["name"]: x for x in r["devices"]}
    assert r["commands_issued"] == 0 and r["occupancy"]["state"] == "VACANT" and r["zone_eligible"] is True
    assert by["lights"]["recommendation"] == "RECOMMEND_OFF" and by["lights"]["estimated_saving_w"] == 200.0
    assert by["server"]["recommendation"] == "NO_ACTION" and by["bench"]["recommendation"] == "NO_ACTION"
    assert by["unmetered"]["recommendation"] == "RECOMMEND_OFF" and by["unmetered"]["estimated_saving_w"] is None
    assert "power unknown" in by["unmetered"]["estimate_basis"]


def test_simulated_sensors_never_unlock_a_recommendation(client, admin_token, db_session):
    z = _zone(db_session)
    for kind in ("MMWAVE", "PIR"):
        db_session.add(models.Sensor(zone_id=z.zone_id, sensor_type=kind, status="online", occupancy_state=False,
                                     last_seen=datetime.datetime.utcnow(), data_source="SIMULATED"))
    db_session.commit()
    _dev(db_session, z, "lights", power=200.0, src="SIMULATED")
    r = client.get(f"/api/energy-intel/recommendations/{z.zone_id}", headers=_h(admin_token)).json()
    assert r["zone_eligible"] is False and all(x["recommendation"] == "NO_ACTION" for x in r["devices"])


def test_endpoints_only_execute_select_sql(client, admin_token, db_session):
    z = _zone(db_session)
    d = _dev(db_session, z, power=100.0, src="SIMULATED")
    _readings(db_session, z, d, 2)
    stmts = []

    def grab(conn, cursor, statement, parameters, context, executemany):
        stmts.append(statement.strip().split()[0].upper())

    event.listen(engine, "before_cursor_execute", grab)
    try:
        for path in ("/api/energy-intel/status", "/api/energy-intel/current", f"/api/energy-intel/series?scope=zone&zone_id={z.zone_id}",
                     f"/api/energy-intel/forecast?zone_id={z.zone_id}", f"/api/energy-intel/anomalies/{z.zone_id}",
                     f"/api/energy-intel/recommendations/{z.zone_id}", "/api/energy-intel/simulation/scenarios",
                     "/api/energy-intel/simulation/scenarios/weekend", "/api/energy-intel/simulation/evaluation"):
            assert client.get(path, headers=_h(admin_token)).status_code == 200, path
    finally:
        event.remove(engine, "before_cursor_execute", grab)
    writes = [s for s in stmts if s not in ("SELECT", "PRAGMA", "BEGIN", "WITH")]
    assert stmts and writes == [], writes


def test_scenario_list_and_detail(client, admin_token):
    lst = client.get("/api/energy-intel/simulation/scenarios", headers=_h(admin_token)).json()
    assert lst["source"] == "SIMULATED" and len(lst["scenarios"]) == 11
    r = client.get("/api/energy-intel/simulation/scenarios/hvac_after_hours?origin_hour=30", headers=_h(admin_token)).json()
    assert r["source"] == "SIMULATED" and r["forecast"]["kind"] == "FORECAST"
    assert r["forecast"]["history_used_until"] < r["forecast"]["origin"]
    assert {"building", "zone_1", "zone_2", "zone_3"} == set(r["measured_series"])
    assert r["anomaly_score"]["detected_truth"] == 1 and r["optimization"]["source"] == "SIMULATED"
    assert r["forecast"]["input_provenance"] == "SIMULATED"
    assert client.get("/api/energy-intel/simulation/scenarios/nope", headers=_h(admin_token)).status_code == 404
    assert client.get("/api/energy-intel/simulation/scenarios/weekend?model=magic", headers=_h(admin_token)).status_code == 422
    assert client.get("/api/energy-intel/simulation/scenarios/weekend?origin_hour=9999", headers=_h(admin_token)).status_code == 422


def test_forecast_origin_excludes_later_actuals_from_inputs(client, admin_token):
    a = client.get("/api/energy-intel/simulation/scenarios/weekend?origin_hour=10", headers=_h(admin_token)).json()["forecast"]
    assert a["history_used_until"] == (datetime.datetime.fromisoformat(a["origin"]) - datetime.timedelta(hours=1)).isoformat()


def test_evaluation_results_are_fresh_labelled_and_complete(client, admin_token):
    r = client.get("/api/energy-intel/simulation/evaluation", headers=_h(admin_token)).json()
    assert r["available"] is True and r["source"] == "SIMULATED" and r["stale"] is False
    assert set(r["scenarios"]) == set(sim.scenario_names()) and set(r["optimization"]) == set(r["scenarios"])
    f = r["forecast"]["normal_lecture_day"]["building"]["models"]["seasonal_profile"]["test"]["24"]
    assert f["mae"] is not None and f["forecast_coverage"] == 1.0
    for o in r["optimization"].values():
        assert o["source"] == "SIMULATED" and o["uncertainty"]["occupancy_adaptive"]["critical_or_manual_switched_total"] == 0


def test_current_power_without_any_stored_reading_is_not_treated_as_fresh(client, admin_token, db_session):
    z = _zone(db_session)
    _dev(db_session, z, "orphan", power=748.0, src="SIMULATED")      # Device.current_power set, no EnergyReading row
    r = client.get("/api/energy-intel/current", headers=_h(admin_token)).json()
    assert r["known_total_w"] is None and r["devices_counted"] == 0
    assert r["devices"][0]["stale"] is None and r["devices"][0]["last_reading"] is None
