"""Phase 3B - anomaly detection on deterministic ground truth."""
import datetime

import pytest

from app.services import energy_anomaly_service as A
from app.services import energy_evaluation_service as ev
from app.services import energy_simulation_service as sim

ALL = sim.scenario_names()


def _alerts(res):
    return A.alertable([e for e in res["anomalies"] if not e["explained_by_occupancy"]], "low")


@pytest.mark.parametrize("name,typ", [("hvac_after_hours", "device_left_on_unoccupied"), ("lighting_left_on", "device_left_on_unoccupied"),
                                      ("abnormal_spike", "consumption_spike")])
def test_injected_anomalies_are_detected_with_the_right_type(name, typ):
    s = ev.score_anomalies(name)
    assert s["truth_events"] == 1 and s["detected_truth"] == 1 and s["false_alerts"] == 0
    assert typ in s["alert_types"]


def test_no_false_alerts_on_non_anomalous_scenarios():
    for n in ("normal_lecture_day", "weekend", "holiday", "empty_building", "unexpected_occupancy", "missing_energy_readings",
              "high_occupancy_high_demand"):
        s = ev.score_anomalies(n)
        assert s["alerts"] == 0, (n, s)


def test_missing_readings_never_create_an_anomaly():
    r = ev.detect_anomalies("missing_energy_readings")
    assert r["anomalies"] == [] and len(r["data_gaps"]) >= 1
    assert all(g["minutes"] >= 60 for g in r["data_gaps"])


def test_isolated_glitch_is_not_an_alert():
    assert ev.score_anomalies("normal_lecture_day")["alerts"] == 0


def test_occupied_evening_event_is_info_not_waste():
    r = ev.detect_anomalies("high_occupancy_high_demand")
    assert r["anomalies"] and all(e["severity"] == "info" and e["explained_by_occupancy"] for e in r["anomalies"])
    r2 = ev.detect_anomalies("unexpected_occupancy")
    assert r2["anomalies"] and all(e["severity"] == "info" for e in r2["anomalies"])


def test_uncertain_occupancy_is_never_called_unoccupied():
    r = ev.detect_anomalies("sensor_failures")
    ev_ = [e for e in r["anomalies"] if e["zone_id"] == 1 and e["severity"] != "info"]
    assert ev_ and all(e["type"] != "device_left_on_unoccupied" for e in ev_)
    assert all("NOT claimed" in e["explanation"] for e in ev_ if e["type"] == "after_hours_consumption")


def test_every_anomaly_has_severity_explanation_readings_provenance_and_the_caveat():
    for n in ("hvac_after_hours", "abnormal_spike", "lighting_left_on"):
        for e in ev.detect_anomalies(n)["anomalies"]:
            assert e["severity"] in A.SEVERITY_ORDER and e["explanation"] and e["supporting_readings"]
            assert e["provenance"] == "SIMULATED" and "not proof" in e["investigation_note"]
            assert {"ts", "observed_w", "expected_w"} <= set(e["supporting_readings"][0])


def test_provenance_follows_readings_real_vs_simulated_mixed():
    from app.services.energy_data_service import RawReading, validate_all, PipelineConfig
    t0 = datetime.datetime(2026, 1, 5)
    cfg = PipelineConfig(900)
    raw = [RawReading(t0 + datetime.timedelta(minutes=15 * i), 1, 1, 100.0, "W", "REAL" if i % 2 else "SIMULATED") for i in range(8)]
    pts = A.zone_points(validate_all(raw, None, cfg), 1, [1], t0, t0 + datetime.timedelta(hours=2))
    assert {p["src"] for p in pts.values()} == {"REAL", "SIMULATED"}
    assert A.provenance(p["src"] for p in pts.values()) == "MIXED"


def test_critical_devices_are_never_blamed_for_a_left_on_event():
    meta = {1: {"name": "Server", "kind": "server", "criticality": "CRITICAL"}}
    t0 = datetime.datetime(2026, 1, 5)
    train = {t0 + datetime.timedelta(minutes=15 * i): {"w": 100.0, "dev": {1: 100.0}, "src": "SIMULATED"} for i in range(96 * 14)}
    test = {t0 + datetime.timedelta(days=14, minutes=15 * i): {"w": 100.0 if i < 20 else 2000.0, "dev": {1: 100.0 if i < 20 else 2000.0}, "src": "SIMULATED"} for i in range(40)}
    b = A.fit_baseline(train, train)
    dec = {ts: {"state": "VACANT", "confidence": 0.95, "hard": False, "soft": False, "data_source": "SIMULATED"} for ts in test}
    r = A.detect(1, test, b, meta, {1: A.device_baseline(train, 1)}, dec, {ts: False for ts in test})
    assert r["anomalies"] and all(e["type"] != "device_left_on_unoccupied" for e in r["anomalies"])


def test_held_out_noise_realisations_keep_recall_and_bounded_false_alerts():
    truth = det = fa = 0
    for so in (1, 2):
        for n in ALL:
            s = ev.score_anomalies(n, so)
            truth, det, fa = truth + s["truth_events"], det + s["detected_truth"], fa + s["false_alerts"]
        ev._run.cache_clear(); ev.prepare.cache_clear()
    assert det == truth and fa <= 3      # documented: the high-occupancy scenario can produce false alerts on other noise draws
