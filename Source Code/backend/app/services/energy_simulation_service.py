"""
Deterministic energy simulator (Phase 3B).

Builds four weeks (28 days, 15-minute steps) of a small invented building with
known ground truth: people present, timetable, which devices the building's
"as-is" operators leave on, the real power each device draws, injected
anomalies, dropped readings and sensor failures.

EVERYTHING GENERATED HERE IS SIMULATED. Every RawReading has source="SIMULATED";
nothing touches the database or the clock; the same code gives the same
records (a digest is pinned in tests). The building, loads, noise and
operator behaviour are invented to exercise the software. They say nothing
about real campus consumption and no saving computed on them is a real saving.

Calendar: day 0 is Monday 2026-01-05. Days 0-13 train, 14-20 validation,
21-27 are the held-out test week; injected events happen only in the test week.
Occupancy sensor evidence (PIR, mmWave) is generated per minute and run through
the real, unchanged occupancy fusion engine (Phase 3A / 3A.1) to give the
optimisation policies the same decisions the live system would produce.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import math
import random
from dataclasses import dataclass, field

from .energy_data_service import RawReading
from .occupancy_fusion_service import Evidence, ScheduleContext, fuse

BASE = datetime.datetime(2026, 1, 5, 0, 0, 0)
STEP_MIN = 15
SPD = 96                      # steps per day
N_DAYS = 28
N_STEPS = N_DAYS * SPD
VAL_DAY, TEST_DAY = 14, 21
TEST_STEP = TEST_DAY * SPD
SOURCE = "SIMULATED"
OPEN_START, OPEN_END = 30, 74  # operator hours 07:30-18:30 (step of day)

ZONES = {
    1: {"name": "Lecture Hall A", "sessions": {d: [(9, 10.5), (11, 12.5), (14, 15.5)] for d in range(5)}, "attendance": 60},
    2: {"name": "Lab B", "sessions": {0: [(10, 13)], 1: [(13, 16)], 2: [(10, 13)], 3: [(13, 16)], 4: [(10, 13)]}, "attendance": 20},
    3: {"name": "Server Room C", "sessions": {}, "attendance": 0},
}
# device_id: (zone, name, kind, rated_w, criticality, controllable, automatic_control_enabled)
DEVICES = {
    11: (1, "Hall A HVAC", "hvac", 4000.0, "NON_CRITICAL", True, True),
    12: (1, "Hall A lighting", "lighting", 600.0, "NON_CRITICAL", True, True),
    13: (1, "Hall A plug loads", "plugs", 600.0, "NON_CRITICAL", True, True),
    21: (2, "Lab B HVAC", "hvac", 3000.0, "NON_CRITICAL", True, True),
    22: (2, "Lab B lighting", "lighting", 500.0, "NON_CRITICAL", True, True),
    23: (2, "Lab B plug loads", "plugs", 600.0, "NON_CRITICAL", True, True),
    24: (2, "Lab B bench equipment", "equipment", 800.0, "NON_CRITICAL", True, False),   # manual-only
    31: (3, "Server", "server", 1500.0, "CRITICAL", False, False),
    32: (3, "Server cooling", "cooling", 1200.0, "CRITICAL", False, False),
}
STANDBY_W = {"hvac": 30.0, "lighting": 0.0, "plugs": 5.0, "equipment": 20.0, "server": 1500.0, "cooling": 700.0}
SWITCHABLE = ("hvac", "lighting", "plugs")


def device_meta(did):
    z, name, kind, rated, crit, ctrl, auto = DEVICES[did]
    return {"device_id": did, "zone_id": z, "name": name, "kind": kind, "rated_w": rated, "criticality": crit,
            "controllable": ctrl, "automatic_control_enabled": auto, "standby_w": STANDBY_W[kind]}


@dataclass(frozen=True)
class EnergyScenario:
    name: str
    description: str
    seed: int
    focus_days: tuple = tuple(range(TEST_DAY, N_DAYS))
    zero_attendance_days: tuple = ()
    extra_people: tuple = ()       # (zone, day, from_h, to_h, n)
    attendance_scale: tuple = ()   # (zone, day, factor)
    left_on: tuple = ()            # (zone, kind, day, from_h, to_h)  to_h may exceed 24
    spikes: tuple = ()             # (zone, device, day, from_h, to_h, extra_w)
    dropouts: tuple = ()           # (zone, day, from_h, to_h)
    random_dropout: float = 0.0
    sensor_fail: tuple = ()        # (zone, ("pir","mmwave"), day, from_h, to_h, "error"|"silent")
    glitches: tuple = ()           # (device, day, hour, factor)
    expected_behaviour: str = ""


SCENARIOS = {s.name: s for s in [
    EnergyScenario("normal_lecture_day", "Ordinary teaching week; one isolated measurement glitch in the training weeks.", 301,
                   glitches=((13, 10, 11, 15.0),),
                   expected_behaviour="No anomaly alerts; the glitch is quarantined by the pipeline, not alerted."),
    EnergyScenario("weekend", "Saturday and Sunday with nobody present and no timetable.", 302, focus_days=(26, 27),
                   expected_behaviour="No anomalies; optimisation has little to save (loads already off)."),
    EnergyScenario("holiday", "A Wednesday that is a public holiday: the timetable still lists sessions but nobody attends.", 303,
                   focus_days=(23,), zero_attendance_days=(23,),
                   expected_behaviour="Timetable-driven policies waste energy; occupancy-aware policy should save, honestly limited by pre-conditioning."),
    EnergyScenario("empty_building", "Exam-break week: timetable present, building empty all week.", 304,
                   zero_attendance_days=tuple(range(21, 28)),
                   expected_behaviour="Large saving potential; every shutdown is correct; no false-shutdown possible."),
    EnergyScenario("unexpected_occupancy", "Weekend use nobody timetabled: lab Saturday afternoon, hall Sunday morning.", 305,
                   focus_days=(26, 27), extra_people=((2, 26, 14, 18, 12), (1, 27, 10, 12, 25)),
                   expected_behaviour="Fixed schedule switches loads off on people (comfort violations); occupancy-aware policy must not."),
    EnergyScenario("hvac_after_hours", "Hall A HVAC left running from Wednesday 18:30 until 06:00 Thursday.", 306,
                   left_on=((1, "hvac", 23, 18.5, 30),),
                   expected_behaviour="Detected as consumption outside scheduled hours in an unoccupied room."),
    EnergyScenario("lighting_left_on", "Lab B lighting left on Thursday from 18:30 to midnight.", 307,
                   left_on=((2, "lighting", 24, 18.5, 24),),
                   expected_behaviour="Detected as a device left on in an unoccupied room."),
    EnergyScenario("missing_energy_readings", "Hall A meters silent Thursday 08:00-15:00 plus 8 % random dropouts in the test week.", 308,
                   dropouts=((1, 24, 8, 15),), random_dropout=0.08,
                   expected_behaviour="No alert from gaps; forecasts/coverage reflect the missing data; missing is never zero."),
    EnergyScenario("sensor_failures", "Hall A occupancy sensors fail Thursday 08:00-23:00 while its lighting is left on 18:30-23:00; Lab B mmWave silent all Friday.", 309,
                   left_on=((1, "lighting", 24, 18.5, 23),),
                   sensor_fail=((1, ("pir", "mmwave"), 24, 8, 23, "error"), (2, ("mmwave",), 25, 0, 24, "silent")),
                   expected_behaviour="Occupancy UNCERTAIN: no shutdown recommended; excess use still flagged but not called 'unoccupied'."),
    EnergyScenario("abnormal_spike", "Lab B plug loads +3.5 kW for 45 minutes on Friday 11:00 during a lab session.", 310,
                   spikes=((2, 23, 25, 11, 11.75, 3500.0),),
                   expected_behaviour="Detected as a consumption spike (not explained by occupancy)."),
    EnergyScenario("high_occupancy_high_demand", "Thursday: Hall A lectures at 1.8x attendance plus an unscheduled 110-person evening event.", 311,
                   attendance_scale=((1, 24, 1.8),), extra_people=((1, 24, 18.5, 21.5, 110),),
                   expected_behaviour="Consumption is high but explained by occupancy: must not be raised as waste."),
]}


def scenario_names() -> list:
    return list(SCENARIOS)


def describe(name: str) -> dict:
    s = SCENARIOS[name]
    return {"name": s.name, "description": s.description, "expected_behaviour": s.expected_behaviour,
            "focus_days": list(s.focus_days), "days": N_DAYS, "step_minutes": STEP_MIN, "source": SOURCE}


def _u(*ints) -> float:
    """Deterministic uniform [0,1) from integers (splitmix-style); order independent."""
    x = 0x9E3779B97F4A7C15
    for i in ints:
        x = (x ^ (int(i) & 0xFFFFFFFFFFFFFFFF)) * 0xBF58476D1CE4E5B9 & 0xFFFFFFFFFFFFFFFF
        x ^= x >> 31
    x = (x ^ (x >> 27)) * 0x94D049BB133111EB & 0xFFFFFFFFFFFFFFFF
    x ^= x >> 29
    return (x & ((1 << 53) - 1)) / float(1 << 53)


def _gauss(*ints) -> float:
    u1, u2 = max(_u(*ints, 1), 1e-12), _u(*ints, 2)
    return math.sqrt(-2.0 * math.log(u1)) * math.cos(2 * math.pi * u2)


def ts_of(i: int) -> datetime.datetime:
    return BASE + datetime.timedelta(minutes=STEP_MIN * i)


def temp_norm(i: int, seed: int) -> float:
    h = (i % SPD) / 4.0
    day = i // SPD
    return min(1.0, max(0.0, 0.5 + 0.4 * math.sin(2 * math.pi * (h - 9) / 24) + 0.1 * _gauss(seed, 77, day)))


def daylight(i: int) -> float:
    h = (i % SPD) / 4.0
    return max(0.0, math.sin(math.pi * (h - 6) / 12)) if 6 <= h <= 18 else 0.0


@dataclass
class EnergyRun:
    scenario: EnergyScenario
    seed_offset: int
    people: dict = field(default_factory=dict)       # zone -> [n per step]
    in_session: dict = field(default_factory=dict)   # zone -> [bool]
    sessions: dict = field(default_factory=dict)     # zone -> [(start_step, end_step)]
    base_on: dict = field(default_factory=dict)      # device -> [bool] as-is operator behaviour
    demand_w: dict = field(default_factory=dict)     # device -> [W if ON]
    true_w: dict = field(default_factory=dict)       # device -> [W actually drawn as-is]
    readings: list = field(default_factory=list)
    truth: list = field(default_factory=list)
    decisions: dict = field(default_factory=dict)    # zone -> {step: dict}
    sensed: dict = field(default_factory=dict)       # zone -> {step: True/False/None} simple "any sensor positive"
    dropped: int = 0

    @property
    def focus_steps(self):
        s = self.scenario
        return [i for d in s.focus_days for i in range(d * SPD, (d + 1) * SPD)]


def _people(s: EnergyScenario, seed: int) -> tuple:
    people = {z: [0] * N_STEPS for z in ZONES}
    sess = {z: [] for z in ZONES}
    insess = {z: [False] * N_STEPS for z in ZONES}
    for z, cfg in ZONES.items():
        for day in range(N_DAYS):
            dow = day % 7
            for k, (a, b) in enumerate(cfg["sessions"].get(dow, [])):
                sa, sb = int(day * SPD + a * 4), int(day * SPD + b * 4)
                sess[z].append((sa, sb))
                for i in range(sa, sb):
                    insess[z][i] = True
                att = round(cfg["attendance"] * (0.7 + 0.4 * _u(seed, z, day, k)))
                for sc in s.attendance_scale:
                    if sc[0] == z and sc[1] == day:
                        att = round(att * sc[2])
                if day in s.zero_attendance_days:
                    att = 0
                # people from 5 minutes before to 5 minutes after (any overlap with the 15-minute step)
                for i in range(max(0, sa - 1), min(N_STEPS, sb + 1)):
                    people[z][i] = max(people[z][i], att)
    for (z, day, fh, th, n) in s.extra_people:
        for i in range(int(day * SPD + fh * 4), int(day * SPD + th * 4)):
            if i < N_STEPS:
                people[z][i] = max(people[z][i], n)
    return people, sess, insess


def _in_windows(i, windows):
    return any(a <= i < b for a, b in windows)


def build(name: str, seed_offset: int = 0, full: bool = True) -> EnergyRun:
    """full=True also generates readings and hourly occupancy decisions for the
    train/validation weeks; full=False builds only what the optimisation window
    needs (cheaper, used for seed-variation runs)."""
    s = SCENARIOS[name]
    seed = s.seed + 1000 * seed_offset
    run = EnergyRun(s, seed_offset)
    run.people, run.sessions, run.in_session = _people(s, seed)
    # left-on windows (as-is operator behaviour overrides)
    left = {}
    for (z, kind, day, fh, th) in s.left_on:
        dev = next(d for d, m in DEVICES.items() if m[0] == z and m[2] == kind)
        left.setdefault(dev, []).append((int(day * SPD + fh * 4), min(N_STEPS, int(day * SPD + th * 4))))
        run.truth.append({"type": "device_left_on_unoccupied", "zone_id": z, "device_id": dev,
                          "start_step": int(day * SPD + fh * 4), "end_step": min(N_STEPS, int(day * SPD + th * 4)),
                          "description": f"{DEVICES[dev][1]} left on after hours"})
    spike_w = {}
    for (z, dev, day, fh, th, w) in s.spikes:
        a, b = int(day * SPD + fh * 4), int(day * SPD + th * 4)
        spike_w.setdefault(dev, []).append((a, b, w))
        run.truth.append({"type": "consumption_spike", "zone_id": z, "device_id": dev, "start_step": a, "end_step": b,
                          "description": f"+{w:.0f} W on {DEVICES[dev][1]}"})
    for dev, (z, nm, kind, rated, crit, ctrl, auto) in DEVICES.items():
        on, dem, tw = [], [], []
        for i in range(N_STEPS):
            dow, sod = (i // SPD) % 7, i % SPD
            p = run.people[z][i]
            tn = temp_norm(i, seed)
            if kind == "hvac":
                d = min(rated, rated * (0.30 + 0.30 * tn) + 12.0 * p)
            elif kind == "lighting":
                d = rated * (1 - 0.3 * daylight(i))
            elif kind == "plugs":
                d = 40.0 + 6.0 * p
            elif kind == "equipment":
                d = 800.0 if (run.in_session[z][i] and p > 0) else 20.0
            elif kind == "server":
                d = 1500.0 * (1 + 0.02 * _gauss(seed, dev, i, 5))
            else:
                d = 700.0 + 500.0 * tn
            if kind in ("hvac", "lighting"):
                is_on = (dow < 5 and OPEN_START <= sod < OPEN_END) or p > 0 or _in_windows(i, left.get(dev, []))
            else:
                is_on = True
            w = d if is_on else STANDBY_W[kind]
            for (a, b, extra) in spike_w.get(dev, []):
                if a <= i < b:
                    w += extra
            on.append(is_on)
            dem.append(d)
            tw.append(w)
        run.base_on[dev], run.demand_w[dev], run.true_w[dev] = on, dem, tw
    if full:
        run.readings, run.dropped = _readings(run, s, seed)
    _decisions(run, s, seed, full)
    return run


def _readings(run, s, seed):
    out, dropped = [], 0
    drop_windows = {}
    for (z, day, fh, th) in s.dropouts:
        drop_windows.setdefault(z, []).append((int(day * SPD + fh * 4), int(day * SPD + th * 4)))
    glitch = {(d, int(day * SPD + hour * 4)): f for (d, day, hour, f) in s.glitches}
    for dev, (z, nm, kind, rated, crit, ctrl, auto) in DEVICES.items():
        for i in range(N_STEPS):
            if _in_windows(i, drop_windows.get(z, [])):
                dropped += 1
                continue
            if s.random_dropout and i >= TEST_STEP and _u(seed, dev, i, 9) < s.random_dropout:
                dropped += 1
                continue
            w = run.true_w[dev][i] * (1 + 0.02 * _gauss(seed, dev, i, 3)) + 2.0 * _gauss(seed, dev, i, 4)
            w = max(0.0, w)
            w *= glitch.get((dev, i), 1.0)
            out.append(RawReading(ts_of(i), z, dev, round(w, 2), "W", SOURCE, "ok", None))
    return out, dropped


def _sensor_ok(s, z, kind, minute_abs):
    """Returns 'ok' | 'error' | 'silent'."""
    for (zz, kinds, day, fh, th, mode) in s.sensor_fail:
        if zz == z and kind in kinds and int(day * 1440 + fh * 60) <= minute_abs < int(day * 1440 + th * 60):
            return mode
    return "ok"


def evidence_for_step(run, z, i):
    """Per-minute PIR and mmWave evidence for the 5 minutes up to step i's start."""
    s, seed = run.scenario, run.scenario.seed + 1000 * run.seed_offset
    now = ts_of(i)
    ev, pos, ok_n = [], False, 0
    for m in range(i * STEP_MIN - 4, i * STEP_MIN + 1):
        if m < 0:
            continue
        step = min(N_STEPS - 1, m // STEP_MIN)
        occupied = run.people[z][step] > 0
        for kind, detect, fp, salt in (("pir", 0.55, 0.03, 1), ("mmwave", 0.92, 0.03, 2)):
            mode = _sensor_ok(s, z, kind, m)
            ts = BASE + datetime.timedelta(minutes=m)
            if mode == "silent":
                continue
            if mode == "error":
                ev.append(Evidence(kind, ts, None, "error", SOURCE, f"sim-{z}-{kind}"))
                continue
            val = _u(seed, z, salt, m) < (detect if occupied else fp)
            ev.append(Evidence(kind, ts, val, "ok", SOURCE, f"sim-{z}-{kind}"))
            ok_n += 1
            pos = pos or val
    return now, ev, (None if ok_n == 0 else pos)


def _decisions(run, s, seed, full):
    for z, cfg in ZONES.items():
        dec, sensed = {}, {}
        has_tt = bool(cfg["sessions"])
        for i in range(N_STEPS):
            if not (i >= TEST_STEP or (full and i % 4 == 0)):
                continue
            now, ev, pos = evidence_for_step(run, z, i)
            d = fuse(z, now, ev, ScheduleContext(has_tt, run.in_session[z][i] if has_tt else None, None),
                     [], expected_kinds=("pir", "mmwave"))
            dec[i] = {"state": d.state, "confidence": d.confidence, "hard": d.conflict["hard"],
                      "soft": d.conflict["soft"], "evidence": len(ev), "data_source": d.data_source}
            sensed[i] = pos
        run.decisions[z], run.sensed[z] = dec, sensed


def truth_labels(run: EnergyRun) -> list:
    return list(run.truth)


def readings_digest(name: str) -> str:
    run = build(name, 0, True)
    h = hashlib.sha256()
    for r in run.readings:
        h.update(f"{r.ts.isoformat()}|{r.zone_id}|{r.device_id}|{r.value}|{r.unit}|{r.source}\n".encode())
    h.update(json.dumps(run.truth, sort_keys=True).encode())
    return h.hexdigest()
