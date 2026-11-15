"""
Database adapter and advisory automation gate for the occupancy fusion engine
(Phase 3A). READ-ONLY: nothing here writes to any table, publishes to MQTT or
commands a device.

It reuses what already exists instead of adding parallel stores:
  - Sensor rows (PIR / MMWAVE) written by the MQTT telemetry handlers
  - OccupancyReading (people-count node) via services/occupancy_service
  - Schedule (door timetable) for the "is a session timetabled now" prior
  - OccupancyEvent for recent history
  - Device.criticality / automatic_control_enabled / controllable
  - the existing automation verdict on Zone.occupancy_state
  - EmergencyOverride via emergency_override_service

Not available in this build, and reported as such rather than invented:
  - CO2 telemetry (no column, table or MQTT handler stores it yet)
  - ESP32 / DOOR_EVENT / RFID_EVENT / OTHER sensor rows: no reliability model
    is defined for them here, so they are listed as "not modelled" and ignored.
"""
from __future__ import annotations

import datetime

from .. import models
from . import emergency_override_service
from .occupancy_fusion_service import Decision, Evidence, HistoryObs, ScheduleContext, fuse

MODELLED_SENSORS = {"PIR": "pir", "MMWAVE": "mmwave"}
ADVICE_MIN_CONFIDENCE = 0.85
ADVICE_MAX_EVIDENCE_AGE_S = 120


def collect(db, zone: models.Zone, now_utc: datetime.datetime | None = None,
            now_local: datetime.datetime | None = None) -> dict:
    now_utc = now_utc or datetime.datetime.utcnow()
    now_local = now_local or datetime.datetime.now()
    evidence: list = []
    notes: list = []

    for s in zone.sensors:
        kind = MODELLED_SENSORS.get(s.sensor_type)
        if kind is None:
            if s.sensor_type != "OTHER":
                notes.append(f"{s.sensor_type} sensor #{s.sensor_id} is not modelled by the fusion engine and is ignored")
            continue
        if s.occupancy_state is None or s.last_seen is None:
            notes.append(f"{s.sensor_type} sensor #{s.sensor_id} has not reported a reading")
            continue
        if s.data_source not in ("REAL", "SIMULATED"):
            notes.append(f"{s.sensor_type} sensor #{s.sensor_id} has no recorded data source and is excluded")
            continue
        evidence.append(Evidence(kind, s.last_seen, bool(s.occupancy_state),
                                 "ok" if s.status == "online" else "error", s.data_source, f"sensor-{s.sensor_id}"))

    reading = (db.query(models.OccupancyReading).filter(models.OccupancyReading.zone_id == zone.zone_id)
               .order_by(models.OccupancyReading.recorded_at.desc(), models.OccupancyReading.reading_id.desc()).first())
    if reading is not None:
        evidence.append(Evidence("people_counter", reading.recorded_at, reading.count,
                                 "error" if reading.sensor_status == "error" or reading.count is None else
                                 ("degraded" if reading.sensor_status == "degraded" else "ok"),
                                 reading.source, f"node-{reading.node_id or reading.sensor_id}"))
    notes.append("CO2: no CO2 telemetry is stored in this build, so CO2 evidence is unavailable")

    schedule = ScheduleContext()
    if zone.door_id:
        rows = db.query(models.Schedule).filter(models.Schedule.door_id == zone.door_id).all()
        if rows:
            today = [r for r in rows if r.day_of_week == now_local.weekday()
                     and r.start_time <= now_local.time() < r.end_time]
            schedule = ScheduleContext(True, bool(today), today[0].course_id if today else None)
    else:
        notes.append("zone has no door, so no timetable is available")

    since = now_utc - datetime.timedelta(minutes=30)
    sensor_src = {s.sensor_id: s.data_source for s in zone.sensors}
    history = [HistoryObs(e.created_at, bool(e.occupancy_state), sensor_src[e.sensor_id])
               for e in db.query(models.OccupancyEvent)
               .filter(models.OccupancyEvent.zone_id == zone.zone_id, models.OccupancyEvent.source == "sensor",
                       models.OccupancyEvent.created_at >= since).all()
               if e.sensor_id in sensor_src and sensor_src[e.sensor_id] in ("REAL", "SIMULATED")]
    expected = {MODELLED_SENSORS[x.sensor_type] for x in zone.sensors if x.sensor_type in MODELLED_SENSORS}
    if reading is not None:
        expected.add("people_counter")
    return {"evidence": evidence, "schedule": schedule, "history": history, "notes": notes,
            "expected_kinds": sorted(expected)}


def evaluate_zone(db, zone: models.Zone, now_utc=None, now_local=None) -> dict:
    now_utc = now_utc or datetime.datetime.utcnow()
    c = collect(db, zone, now_utc, now_local)
    d = fuse(zone.zone_id, now_utc, c["evidence"], c["schedule"], c["history"], expected_kinds=c["expected_kinds"])
    return {"zone_id": zone.zone_id, "room": zone.name, "decision": d.to_dict(), "notes": c["notes"],
            "existing_automation_state": zone.occupancy_state, "mode": "LIVE_DATABASE"}


def automation_advice(db, zone: models.Zone, decision: Decision, now_utc=None) -> dict:
    """What the fusion decision WOULD allow for energy-saving actions. Advisory
    only: it issues no command and the existing automation engine is unchanged.
    The existing engine's verdict is the authority; fusion can only veto, never
    relax it."""
    now_utc = now_utc or datetime.datetime.utcnow()
    blockers: list = []
    if decision.state != "VACANT":
        blockers.append(f"fusion state is {decision.state}; only VACANT can ever support an energy-saving action")
    if decision.confidence < ADVICE_MIN_CONFIDENCE:
        blockers.append(f"confidence {decision.confidence:.2f} is below {ADVICE_MIN_CONFIDENCE:.2f}")
    if decision.conflict["hard"] or decision.conflict["soft"]:
        blockers.append("sensors conflict; conflicting evidence never authorises an action")
    if decision.data_source != "REAL":
        blockers.append(f"evidence source is {decision.data_source}; only REAL evidence may authorise real-device actions")
    if decision.evidence_age_s is None or decision.evidence_age_s > ADVICE_MAX_EVIDENCE_AGE_S:
        blockers.append("newest evidence is missing or older than the freshness limit")
    if zone.occupancy_state == "OCCUPIED":
        blockers.append("the existing automation engine currently reads this zone as OCCUPIED (it keeps authority)")
    if zone.door_id and emergency_override_service.active_override_for_door(db, zone.door_id, now_utc) is not None:
        blockers.append("an emergency override is active on this zone's door")

    devices = []
    for dev in zone.devices:
        why = None
        if dev.criticality == "CRITICAL":
            why = "CRITICAL device: always excluded from energy-saving actions"
        elif not dev.automatic_control_enabled:
            why = "marked manual-only: the manual override is respected"
        elif not dev.controllable:
            why = "device is not controllable"
        devices.append({"device_id": dev.device_id, "name": dev.name, "criticality": dev.criticality,
                        "eligible": why is None and not blockers,
                        "reason": why or ("blocked by the zone-level conditions above" if blockers
                                          else "would be eligible; advisory only, no command is issued")})
    return {"zone_id": zone.zone_id, "advisory_only": True, "commands_issued": 0,
            "zone_eligible": not blockers, "blockers": blockers, "devices": devices,
            "thresholds": {"min_confidence": ADVICE_MIN_CONFIDENCE, "max_evidence_age_s": ADVICE_MAX_EVIDENCE_AGE_S},
            "note": "Shadow output. Wiring this into the automation engine needs a verification phase (see AI_OCCUPANCY_ENGINE.md)."}
