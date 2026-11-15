"""
Deterministic occupancy simulator (Phase 3A).

Generates reproducible PIR / mmWave / CO2 evidence plus ground truth for a set
of named scenarios. Every generated record carries source="SIMULATED"; nothing
here ever produces a REAL reading, touches the database or reads the clock.

Determinism: a fixed start time, fixed per-scenario seeds, and one
random.Random stream per sensor seeded from a string. Same code -> same
records (values are rounded before they are exported or hashed).

The simulator's noise parameters are deliberately NOT the same numbers the
fusion engine assumes (see FusionConfig), so an evaluation is not circular by
construction. They are still invented, not measured: results say how the
engine behaves on this simulator, not how it would behave in a real room.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import random
from dataclasses import dataclass, field

from .occupancy_fusion_service import Evidence, ScheduleContext

BASE_TIME = datetime.datetime(2026, 1, 12, 9, 0, 0)   # a fixed Monday, 09:00 UTC
STEP_S = 60
SOURCE = "SIMULATED"

# Simulator-side physics (different from the engine's assumptions on purpose).
CO2_OUTDOOR = 430.0
CO2_PER_PERSON = 20.0       # ppm of steady-state rise per occupant
CO2_TAU_STEPS = 15.0        # first-order response, in 1-minute steps
CO2_NOISE_SD = 7.0
PIR_EMPTY_FP = 0.03
MMWAVE_EMPTY_FP = 0.03
MMWAVE_DETECT = 0.90


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    seed: int
    minutes: int
    # (start_min, end_min, people, activity 0..1); outside any segment the room is empty
    segments: tuple = ()
    sessions: tuple = ()               # (start_min, end_min) timetabled sessions
    has_timetable: bool = True
    sensors: tuple = ("pir", "mmwave", "co2")
    # (sensor, from_min, to_min, mode)
    faults: tuple = ()
    expected_behaviour: str = ""
    group: str = "core"   # "core" = the 13-scenario headline set; "stress" = harsher sensor-failure cases


def _s(*a):
    return tuple(a)


SCENARIOS: dict = {s.name: s for s in [
    Scenario("empty_room", "Empty room all period, no session timetabled.", 101, 120,
             has_timetable=True, expected_behaviour="VACANT with high confidence; CO2 stays at baseline."),
    Scenario("normal_lecture", "30 students arrive, sit through a timetabled lecture, then leave.", 102, 120,
             segments=_s((10, 14, 8, 0.9), (14, 22, 22, 0.9), (22, 28, 30, 0.6), (28, 82, 30, 0.15),
                         (82, 90, 12, 0.9), (90, 94, 2, 0.8)),
             sessions=_s((10, 90)),
             expected_behaviour="OCCUPIED during the lecture even when PIR goes quiet (mmWave + CO2); VACANT after."),
    Scenario("students_enter_leave", "Open study room, small groups come and go, no timetable entry.", 103, 120,
             segments=_s((5, 20, 3, 0.6), (20, 40, 8, 0.7), (40, 60, 2, 0.5), (80, 90, 1, 0.4)),
             has_timetable=False,
             expected_behaviour="Follows arrivals and departures without a timetable."),
    Scenario("pir_false_positives", "Empty room; the PIR fires in bursts (e.g. HVAC airflow, sunlight).", 104, 120,
             faults=_s(("pir", 20, 30, "false_positive_burst"), ("pir", 60, 66, "false_positive_burst")),
             expected_behaviour="Not OCCUPIED: mmWave and CO2 disagree with the PIR bursts."),
    Scenario("mmwave_stationary", "Two students studying almost motionless; the PIR rarely fires.", 105, 120,
             segments=_s((10, 110, 2, 0.02)),
             has_timetable=False,
             expected_behaviour="OCCUPIED via mmWave although the PIR is mostly silent."),
    Scenario("co2_after_departure", "Lecture ends at minute 60; CO2 stays high for a while afterwards.", 106, 120,
             segments=_s((10, 18, 20, 0.9), (18, 60, 25, 0.2)),
             sessions=_s((10, 60)),
             expected_behaviour="Flips to VACANT after departure although CO2 is still elevated (CO2 lags)."),
    Scenario("sensor_failure", "Lecture in progress while mmWave reports errors, the PIR drops out and CO2 sends 0 ppm.", 107, 120,
             segments=_s((10, 20, 20, 0.9), (20, 100, 20, 0.15)),
             sessions=_s((10, 100)),
             faults=_s(("mmwave", 40, 80, "error"), ("pir", 60, 90, "offline"), ("co2", 70, 90, "invalid_value")),
             expected_behaviour="Failed sensors are excluded, never read as vacant; UNCERTAIN when nothing live remains."),
    Scenario("stale_telemetry", "All telemetry stops (one sensor keeps resending an old timestamp) while people stay.", 108, 120,
             segments=_s((10, 80, 15, 0.2)),
             sessions=_s((10, 90)),
             faults=_s(("pir", 50, 120, "stale_freeze"), ("mmwave", 50, 120, "offline"), ("co2", 50, 120, "offline")),
             expected_behaviour="UNCERTAIN once evidence ages out; never VACANT because data stopped."),
    Scenario("conflicting_sensors", "PIR says motion, mmWave says nothing (blind spot, then a stuck PIR in an empty room).", 109, 120,
             segments=_s((10, 60, 5, 0.6)),
             faults=_s(("mmwave", 25, 45, "false_negative"), ("pir", 80, 110, "stuck_true")),
             expected_behaviour="Hard conflict is flagged and the decision falls back to UNCERTAIN, not a confident guess."),
    Scenario("schedule_mismatch_empty", "A lecture is timetabled but nobody comes.", 110, 120,
             sessions=_s((10, 80)),
             expected_behaviour="VACANT: a timetable alone is never evidence of presence."),
    Scenario("unscheduled_occupancy", "Twelve people use the room with no session timetabled.", 111, 120,
             segments=_s((20, 90, 12, 0.3)),
             sessions=_s((100, 118)),
             expected_behaviour="OCCUPIED although the timetable says the room should be empty."),
    Scenario("pir_only_zone", "A zone that has only a PIR (no mmWave, no CO2); lecture timetabled.", 112, 120,
             segments=_s((10, 20, 25, 0.9), (20, 80, 25, 0.15), (80, 88, 10, 0.9)),
             sessions=_s((10, 88)), sensors=("pir",),
             expected_behaviour="Works with one sensor type; stays cautious when the PIR goes quiet."),
    Scenario("stress_mmwave_outage_still", "Three motionless people; the mmWave goes offline for 70 minutes; PIR stays quiet; no session timetabled.", 114, 120,
             segments=_s((10, 110, 3, 0.03)),
             faults=_s(("mmwave", 30, 100, "offline")), group="stress",
             expected_behaviour="Never a confident VACANT while the expected mmWave is silent: UNCERTAIN."),
    Scenario("stress_mmwave_blind_spots", "Four nearly motionless people; the mmWave misses them in 8-minute bursts (correlated misses) while the PIR is quiet.", 115, 120,
             segments=_s((10, 110, 4, 0.05)),
             faults=_s(("mmwave", 20, 28, "false_negative"), ("mmwave", 40, 48, "false_negative"),
                       ("mmwave", 60, 68, "false_negative"), ("mmwave", 80, 88, "false_negative")), group="stress",
             expected_behaviour="KNOWN LIMITATION: when every presence sensor misses together the engine reports VACANT; only the existing verification window protects equipment."),
    Scenario("co2_only_zone", "A zone that has only a CO2 sensor; lecture timetabled.", 113, 120,
             segments=_s((10, 20, 25, 0.9), (20, 80, 25, 0.15), (80, 88, 10, 0.9)),
             sessions=_s((10, 88)), sensors=("co2",),
             expected_behaviour="CO2 alone is weak: mostly UNCERTAIN, never a confident claim from a lagging signal."),
]}


@dataclass
class SimStep:
    t: int
    now: datetime.datetime
    people: int
    occupied: bool
    schedule: ScheduleContext
    visible: list = field(default_factory=list)   # Evidence the engine can see at this instant


@dataclass
class SimRun:
    scenario: Scenario
    steps: list
    records: list     # every generated record, JSON-friendly, always source=SIMULATED


def _segment(sc: Scenario, t: int):
    for a, b, n, act in sc.segments:
        if a <= t < b:
            return n, act
    return 0, 0.0


def _fault(sc: Scenario, sensor: str, t: int):
    for s, a, b, mode in sc.faults:
        if s == sensor and a <= t < b:
            return mode
    return None


def generate(name: str) -> SimRun:
    sc = SCENARIOS[name]
    rng = {k: random.Random(f"{sc.seed}:{k}") for k in ("pir", "mmwave", "co2")}
    co2 = CO2_OUTDOOR + 10.0
    last_good: dict = {}
    latest: dict = {}      # sensor -> Evidence (what the engine sees)
    bufs: dict = {"pir": [], "mmwave": []}   # recent samples of the presence sensors
    co2_buf: list = []
    steps: list = []
    records: list = []

    def rec(t, now, e: Evidence):
        v = e.value
        records.append({"scenario": sc.name, "t_min": t, "delivered_at": now.isoformat(),
                        "observed_at": e.ts.isoformat() if e.ts else None, "sensor": e.kind,
                        "value": round(v, 1) if isinstance(v, float) else v, "status": e.status, "source": SOURCE})

    for t in range(sc.minutes):
        now = BASE_TIME + datetime.timedelta(seconds=t * STEP_S)
        people, act = _segment(sc, t)
        co2 += (CO2_OUTDOOR + CO2_PER_PERSON * people - co2) / CO2_TAU_STEPS
        in_session = any(a <= t < b for a, b in sc.sessions)
        sched = ScheduleContext(has_timetable=sc.has_timetable, in_session=in_session if sc.has_timetable else None,
                                label="timetabled session" if in_session else None)

        for kind in sc.sensors:
            mode = _fault(sc, kind, t)
            r = rng[kind]
            if kind == "pir":
                p = 0.08 + 0.85 * act if people > 0 else PIR_EMPTY_FP
                val = r.random() < p
                if mode == "false_positive_burst":
                    val = r.random() < 0.8
                elif mode == "stuck_true":
                    val = True
            elif kind == "mmwave":
                p = (MMWAVE_DETECT if people > 1 else 0.85) if people > 0 else MMWAVE_EMPTY_FP
                val = r.random() < p
                if mode == "false_negative":
                    val = r.random() < 0.02
            else:
                val = round(co2 + r.gauss(0, CO2_NOISE_SD), 1)
            if mode == "offline":
                continue
            if mode == "stale_freeze":
                if kind in last_good:
                    ev = last_good[kind]
                    latest[kind] = ev
                    rec(t, now, ev)
                    if kind in bufs:
                        bufs[kind].append(ev)
                continue
            if mode == "error":
                ev = Evidence(kind, now, False if kind != "co2" else 0.0, "error", SOURCE, kind)
            elif mode == "invalid_value":
                ev = Evidence(kind, now, 0.0, "ok", SOURCE, kind)
            else:
                ev = Evidence(kind, now, val, "ok", SOURCE, kind)
                last_good[kind] = ev
            latest[kind] = ev
            rec(t, now, ev)
            if kind in bufs:
                bufs[kind].append(ev)
            if kind == "co2":
                co2_buf.append(ev)

        # Recent samples of each presence sensor, plus its latest reading however old (like the database's
        # last_seen row), so a silent sensor shows up as STALE evidence instead of vanishing.
        visible = []
        for k in ("pir", "mmwave"):
            recent = [e for e in bufs[k] if e.ts is not None and (now - e.ts).total_seconds() <= 180]
            visible += recent
            if k in latest and latest[k] not in recent:
                visible.append(latest[k])
        visible += [e for e in co2_buf if (now - e.ts).total_seconds() <= 660]
        steps.append(SimStep(t=t, now=now, people=people, occupied=people > 0, schedule=sched, visible=visible))
    return SimRun(sc, steps, records)


def scenario_names(group: str | None = "core") -> list:
    """Core scenarios by default (the 13 behind the headline evaluation); group=None returns all."""
    return [n for n, s in SCENARIOS.items() if group is None or s.group == group]


def describe(name: str) -> dict:
    sc = SCENARIOS[name]
    return {"name": sc.name, "description": sc.description, "seed": sc.seed, "minutes": sc.minutes,
            "sensors": list(sc.sensors), "has_timetable": sc.has_timetable,
            "sessions_min": [list(x) for x in sc.sessions], "faults": [list(f) for f in sc.faults],
            "segments": [list(x) for x in sc.segments], "expected_behaviour": sc.expected_behaviour,
            "source": SOURCE, "step_seconds": STEP_S, "group": sc.group}


def records_digest(name: str) -> str:
    """SHA-256 of the exported records: pins reproducibility in tests."""
    run = generate(name)
    return hashlib.sha256(json.dumps(run.records, sort_keys=True).encode()).hexdigest()
