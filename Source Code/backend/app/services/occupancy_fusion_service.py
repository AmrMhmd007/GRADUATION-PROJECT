"""
Adaptive occupancy fusion (Phase 3A).

Pure, deterministic and database-free: every function takes an explicit `now`
and explicit evidence, so the same input always gives the same decision and the
engine can be tested, simulated and later fed by ESP32 / Raspberry Pi / MQTT
adapters without change.

This is an ADDITIVE, ADVISORY layer. It does not replace
services/automation_engine.sense_zone_occupancy (the live, safety-first
"any fresh OCCUPIED signal wins" verdict that drives automation today) and it
never writes to Zone, Sensor or any device. It answers a different question:
"given everything we know, how likely is the room to be occupied, which
evidence says so, and where do the sources disagree?"

Model (log-odds / naive-Bayes style, all parameters ASSUMED and configurable,
none measured on real hardware):

    logit(P_occupied) = prior_logit + sum_i  f_i * LLR_i * damping

  LLR_i   log-likelihood ratio of one reading, ln(P(reading|occupied) /
          P(reading|vacant)), from an assumed sensitivity / false-positive rate.
  f_i     freshness factor 0.5 ** (age / half_life); beyond a hard stale limit
          the evidence is excluded (never read as "vacant").
  prior   a small, clipped contribution from the timetable and from recent
          history. A timetable is only a prior: it can never create an OCCUPIED
          or VACANT decision without live sensor evidence.
  damping 0.6 on the summed sensor evidence when presence sensors hard-conflict.

Decision: OCCUPIED if P >= occupied_threshold, VACANT if P <= vacant_threshold,
otherwise UNCERTAIN; gates and conflict rules can only make a decision more
conservative (towards UNCERTAIN), never less.
"""
from __future__ import annotations

import datetime
import math
from dataclasses import dataclass, field

ENGINE_VERSION = "occ-fusion-1.0"
KINDS = ("pir", "mmwave", "people_counter", "co2")
PRESENCE_KINDS = ("pir", "mmwave", "people_counter")
SOURCES = ("REAL", "SIMULATED")
STATUSES = ("ok", "degraded", "error")


@dataclass(frozen=True)
class FusionConfig:
    # kind -> (P(pos | occupied), P(pos | vacant)); ASSUMPTIONS, not measurements.
    sensitivity: dict = field(default_factory=lambda: {
        "pir": (0.70, 0.12),            # misses still occupants, some false triggers
        "mmwave": (0.93, 0.04),         # detects stationary people, few false positives
        "people_counter": (0.95, 0.03),  # camera/people-count node
    })
    half_life_s: dict = field(default_factory=lambda: {"pir": 60, "mmwave": 45, "people_counter": 90, "co2": 300})
    stale_after_s: dict = field(default_factory=lambda: {"pir": 180, "mmwave": 120, "people_counter": 180, "co2": 900})
    # a positive presence/motion reading within this window still counts (sensors miss samples);
    # negatives only count when no positive was seen in the window
    hold_s: dict = field(default_factory=lambda: {"pir": 120, "mmwave": 90, "people_counter": 90})
    clock_skew_s: int = 5
    co2_baseline_ppm: float = 450.0
    co2_valid_range: tuple = (250.0, 10000.0)
    co2_window_s: int = 600
    co2_max_llr: float = 1.0
    degraded_weight: float = 0.5
    schedule_in_session_logit: float = 0.4
    schedule_out_of_session_logit: float = -0.2
    history_window_s: int = 1800
    history_half_life_s: int = 600
    history_max_logit: float = 0.6
    prior_clip: float = 1.0
    occupied_threshold: float = 0.75
    vacant_threshold: float = 0.25
    hard_conflict_damping: float = 0.6
    hard_conflict_override_p: float = 0.90   # a hard conflict stays UNCERTAIN unless P is this extreme
    conflict_min_abs_llr: float = 0.7
    use_schedule: bool = True
    use_history: bool = True
    use_co2: bool = True
    # Safety gate: a PIR cannot see still people, so 'no motion' alone may never produce VACANT.
    vacant_requires_stillness_sensor: bool = True
    stillness_kinds: tuple = ("mmwave", "people_counter")
    # Reporting only: independent-sensor evidence is over-confident when errors are correlated, so
    # a probability is never displayed as certain. Decisions use the unclipped value.
    max_reported_confidence: float = 0.99


DEFAULT_CONFIG = FusionConfig()


@dataclass(frozen=True)
class Evidence:
    kind: str                     # pir | mmwave | people_counter | co2
    ts: datetime.datetime | None  # when the sensor observed it (naive UTC)
    value: object                 # bool (pir/mmwave), int count (people_counter), float ppm (co2)
    status: str = "ok"
    source: str = "REAL"          # REAL | SIMULATED, always explicit
    sensor_id: str | None = None


@dataclass(frozen=True)
class ScheduleContext:
    has_timetable: bool = False
    in_session: bool | None = None
    label: str | None = None


@dataclass(frozen=True)
class HistoryObs:
    ts: datetime.datetime
    occupied: bool
    source: str = "REAL"


def _safe_reading(v):
    """Echo a reading for explanation without ever emitting NaN/inf (not valid JSON) or arbitrary objects."""
    if v is None or isinstance(v, (bool, int, str)):
        return v if not isinstance(v, str) else v[:40]
    if isinstance(v, float):
        return round(v, 1) if math.isfinite(v) else str(v)
    return f"<{type(v).__name__}>"


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-x))
    e = math.exp(x)
    return e / (1.0 + e)


def _llr(sens: float, fpr: float, positive: bool) -> float:
    return math.log(sens / fpr) if positive else math.log((1 - sens) / (1 - fpr))


def _validate(e: Evidence, now: datetime.datetime, cfg: FusionConfig):
    """Returns (ok, state, reason). state is the contribution state when not ok."""
    if e.kind not in KINDS:
        return False, "invalid", f"unknown evidence kind '{e.kind}'"
    if e.source not in SOURCES:
        return False, "invalid", f"source must be REAL or SIMULATED, got '{e.source}'"
    if e.status not in STATUSES:
        return False, "invalid", f"unknown sensor status '{e.status}'"
    if e.status == "error":
        return False, "error", "sensor reports an error; its value is ignored (never read as vacant)"
    if e.ts is None:
        return False, "invalid", "reading has no timestamp"
    if (e.ts - now).total_seconds() > cfg.clock_skew_s:
        return False, "invalid", "timestamp is in the future (clock skew)"
    v = e.value
    if e.kind in ("pir", "mmwave"):
        if not isinstance(v, bool):
            return False, "invalid", "presence value must be true/false"
    elif e.kind == "people_counter":
        if isinstance(v, bool) or not isinstance(v, int) or v < 0 or v > 10000:
            return False, "invalid", "count must be a non-negative integer"
    elif e.kind == "co2":
        if isinstance(v, bool) or not isinstance(v, (int, float)) or math.isnan(v):
            return False, "invalid", "CO2 must be a number (ppm)"
        lo, hi = cfg.co2_valid_range
        if not lo <= v <= hi:
            return False, "invalid", f"CO2 {v} ppm is outside the physical range {lo:.0f}-{hi:.0f}"
    return True, "ok", ""


def _freshness(kind: str, age_s: float, cfg: FusionConfig):
    if age_s > cfg.stale_after_s[kind]:
        return None
    return 0.5 ** (max(age_s, 0.0) / cfg.half_life_s[kind])


def _co2_slope_ppm_per_min(samples: list, now: datetime.datetime, cfg: FusionConfig):
    pts = [((s.ts - now).total_seconds() / 60.0, float(s.value)) for s in samples
           if 0 <= (now - s.ts).total_seconds() <= cfg.co2_window_s]
    if len(pts) < 3 or (max(p[0] for p in pts) - min(p[0] for p in pts)) < 4.0:
        return None
    n = len(pts)
    mx = sum(p[0] for p in pts) / n
    my = sum(p[1] for p in pts) / n
    den = sum((p[0] - mx) ** 2 for p in pts)
    return sum((p[0] - mx) * (p[1] - my) for p in pts) / den if den else None


def _co2_llr(ppm: float, slope, cfg: FusionConfig):
    """Assumed CO2 rule; CO2 lags occupancy, so it is weak and capped."""
    excess = ppm - cfg.co2_baseline_ppm
    m = cfg.co2_max_llr
    if slope is None:  # level only: half weight
        if excess >= 250:
            return 0.5 * m, f"{ppm:.0f} ppm is {excess:.0f} above baseline (no trend available)"
        if excess < 40:
            return -0.4 * m, f"{ppm:.0f} ppm is near baseline (no trend available)"
        return 0.0, f"{ppm:.0f} ppm is mildly elevated (no trend available)"
    if slope >= 2.0 and excess >= 60:
        return m, f"{ppm:.0f} ppm and rising {slope:+.1f} ppm/min"
    if excess >= 250 and slope > -1.0:
        return m, f"{ppm:.0f} ppm, {excess:.0f} above baseline and not falling"
    if slope <= -2.0 and excess >= 60:
        return -0.4 * m if excess < 400 else 0.0, f"{ppm:.0f} ppm and falling {slope:+.1f} ppm/min (room likely emptied or ventilated)"
    if excess < 40 and abs(slope) < 1.5:
        return -0.8 * m, f"{ppm:.0f} ppm at baseline and flat"
    return 0.0, f"{ppm:.0f} ppm with trend {slope:+.1f} ppm/min is not informative"


def _history_logit(history: list, now: datetime.datetime, cfg: FusionConfig):
    num = den = 0.0
    n = 0
    used_sources: set = set()
    for h in history:
        age = (now - h.ts).total_seconds()
        if age < 0 or age > cfg.history_window_s:
            continue
        used_sources.add(h.source)
        w = 0.5 ** (age / cfg.history_half_life_s)
        num += w * (1.0 if h.occupied else 0.0)
        den += w
        n += 1
    if n == 0:
        return 0.0, None, 0, used_sources
    frac = num / den
    return cfg.history_max_logit * (2 * frac - 1) * min(1.0, n / 3.0), frac, n, used_sources


@dataclass
class Decision:
    zone_id: int | None
    state: str                      # OCCUPIED | VACANT | UNCERTAIN
    confidence: float               # P(state) for decided states; leading-hypothesis P for UNCERTAIN; 0.0 if no evidence
    p_occupied: float | None
    leaning: str | None             # for UNCERTAIN: which way the evidence leans
    reasons: list                   # why UNCERTAIN (codes), or [] for decided states
    conflict: dict                  # {"hard": bool, "soft": bool, "details": [...]}
    data_source: str                # REAL | SIMULATED | MIXED | NONE
    evaluated_at: datetime.datetime
    last_evidence_at: datetime.datetime | None   # newest reading actually used in this decision
    last_reading_at: datetime.datetime | None    # newest reading received at all (even stale/invalid)
    evidence_age_s: float | None
    contributions: list             # explanation, one item per evidence / prior
    priors: dict
    missing_kinds: list
    expected_silent: list           # expected stillness-capable sensors with no live evidence
    summary: str
    engine_version: str = ENGINE_VERSION

    def to_dict(self) -> dict:
        d = dict(self.__dict__)
        d["evaluated_at"] = self.evaluated_at.isoformat()
        d["last_evidence_at"] = self.last_evidence_at.isoformat() if self.last_evidence_at else None
        d["last_reading_at"] = self.last_reading_at.isoformat() if self.last_reading_at else None
        return d


def fuse(zone_id, now: datetime.datetime, evidence: list, schedule: ScheduleContext | None = None,
         history: list | None = None, config: FusionConfig = DEFAULT_CONFIG,
         expected_kinds=None) -> Decision:
    cfg = config
    schedule = schedule or ScheduleContext()
    history = history or []
    contribs: list = []
    present_kinds: set = set()

    # ---- validate, age, weight -------------------------------------------------
    usable: dict = {}  # kind -> list of dict(item)
    for e in evidence:
        item = {"kind": e.kind, "sensor_id": e.sensor_id, "source": e.source, "status": e.status,
                "reading": _safe_reading(e.value),
                "observed_at": e.ts.isoformat() if e.ts else None, "age_s": None, "freshness": None,
                "llr": 0.0, "state": None, "note": ""}
        if e.kind in KINDS:
            present_kinds.add(e.kind)
        if e.kind == "co2" and not cfg.use_co2:
            item.update(state="ignored", note="CO2 disabled by configuration")
            contribs.append(item)
            continue
        ok, st, why = _validate(e, now, cfg)
        if not ok:
            item.update(state=st, note=why)
            contribs.append(item)
            continue
        age = (now - e.ts).total_seconds()
        item["age_s"] = round(age, 1)
        f = _freshness(e.kind, age, cfg)
        if f is None:
            item.update(state="stale", note=f"older than the {cfg.stale_after_s[e.kind]}s limit; excluded, not treated as vacant")
            contribs.append(item)
            continue
        item["freshness"] = round(f, 3)
        item["_ev"] = e
        usable.setdefault(e.kind, []).append(item)

    # an old sample beyond the stale limit is only "stale" if the sensor has nothing newer; otherwise it is superseded
    live_sensors = {(k, it["sensor_id"]) for k, lst in usable.items() for it in lst}
    for it in contribs:
        if it["state"] == "stale" and (it["kind"], it["sensor_id"]) in live_sensors:
            it["state"] = "superseded"
            it["note"] = "older sample, superseded by a newer reading from the same sensor"

    # ---- presence-class sensors ------------------------------------------------
    chosen: dict = {}
    for kind in PRESENCE_KINDS:
        items = usable.get(kind, [])
        by_sensor: dict = {}
        for it in items:
            by_sensor.setdefault(it["sensor_id"], []).append(it)
        per_sensor = []
        for sid, group in by_sensor.items():
            scored = []
            for it in group:
                e = it.pop("_ev")
                positive = bool(e.value) if kind != "people_counter" else e.value > 0
                sens, fpr = cfg.sensitivity[kind]
                w = it["freshness"] * (cfg.degraded_weight if e.status == "degraded" else 1.0)
                it["llr"] = round(_llr(sens, fpr, positive) * w, 3)
                it["positive"] = positive
                reading = ("motion" if positive else "no motion") if kind == "pir" else \
                          ("presence" if positive else "no presence") if kind == "mmwave" else f"count {e.value}"
                it["note"] = f"{kind} {reading}" + (" (degraded sensor, half weight)" if e.status == "degraded" else "")
                it["_ts"] = e.ts
                scored.append(it)
            hold = [x for x in scored if x["positive"] and x["age_s"] <= cfg.hold_s[kind]]
            pick = max(hold, key=lambda x: x["llr"]) if hold else max(scored, key=lambda x: x["_ts"])
            later_neg = bool(hold) and any((not x["positive"]) and x["_ts"] > pick["_ts"] for x in scored)
            for it in scored:
                if it is pick:
                    it["state"] = "used"
                    if later_neg:
                        it["note"] += f"; kept over later negative readings (hold {cfg.hold_s[kind]}s)"
                else:
                    it["state"] = "trend_sample"
                    it["note"] += "; earlier sample of the same sensor, not used on its own"
                it.pop("_ts", None)
            per_sensor.append(pick)
            contribs.extend(scored)
        if per_sensor:
            best = max(per_sensor, key=lambda x: abs(x["llr"]))
            for it in per_sensor:
                if it is not best:
                    it["state"] = "redundant"
                    it["llr"] = 0.0
                    it["note"] += "; redundant, the strongest same-kind sensor is used"
            if len({s["positive"] for s in per_sensor}) > 1:
                best["note"] += "; same-kind sensors disagree"
            chosen[kind] = best

    # ---- CO2 ---------------------------------------------------------------------
    co2_items = usable.get("co2", [])
    if co2_items:
        samples = [it.pop("_ev") for it in co2_items]
        latest = max(samples, key=lambda s: s.ts)
        li = next(it for it in co2_items if it["observed_at"] == latest.ts.isoformat())
        slope = _co2_slope_ppm_per_min(samples, now, cfg)
        raw, note = _co2_llr(float(latest.value), slope, cfg)
        w = li["freshness"] * (cfg.degraded_weight if latest.status == "degraded" else 1.0)
        li.update(llr=round(raw * w, 3), state="used", note="CO2: " + note + "; CO2 lags occupancy, weak evidence")
        for it in co2_items:
            if it is not li:
                it.update(state="trend_sample", note="used for the CO2 trend only")
        contribs.extend(co2_items)
        chosen["co2"] = li

    # ---- conflict detection ----------------------------------------------------
    details: list = []
    hard = soft = False
    pos = {k for k, v in chosen.items() if k in PRESENCE_KINDS and v["llr"] >= cfg.conflict_min_abs_llr}
    neg = {k for k, v in chosen.items() if k in PRESENCE_KINDS and v["llr"] <= -cfg.conflict_min_abs_llr}
    for p in sorted(pos):
        for n in sorted(neg):
            if n == "pir":
                soft = True
                details.append(f"{p} sees presence but PIR sees no motion: usually still occupants (PIR is blind to stationary people); soft conflict")
            else:
                hard = True
                details.append(f"{p} reports presence but {n} reports none: one of them is wrong (false positive or blind spot); hard conflict")
    if "co2" in chosen:
        c = chosen["co2"]["llr"]
        if c >= cfg.conflict_min_abs_llr and neg and not pos:
            soft = True
            details.append("CO2 is elevated/rising but presence sensors see nobody: possible recent departure (CO2 lags) or a blind spot")
        if c <= -cfg.conflict_min_abs_llr and pos:
            soft = True
            details.append("presence sensors fire but CO2 is at baseline: possible false positive, or occupancy just started (CO2 lags)")
    same_kind = [c for c in contribs if "same-kind sensors disagree" in c.get("note", "")]
    if same_kind:
        soft = True
        details.append("sensors of the same kind disagree")

    # ---- priors (schedule, history): never evidence of presence ---------------
    prior_items = {}
    sched_logit = 0.0
    if cfg.use_schedule and schedule.has_timetable:
        sched_logit = cfg.schedule_in_session_logit if schedule.in_session else cfg.schedule_out_of_session_logit
        prior_items["schedule"] = {"logit": sched_logit, "in_session": bool(schedule.in_session), "label": schedule.label,
                                   "note": ("a session is timetabled now" if schedule.in_session else
                                            "no session is timetabled now") + "; a timetable is a prior only, not proof of presence"}
    else:
        prior_items["schedule"] = {"logit": 0.0, "note": "no timetable used (none configured or disabled)"}
    hist_logit, hist_frac, hist_n, hist_sources = (0.0, None, 0, set())
    if cfg.use_history:
        hist_logit, hist_frac, hist_n, hist_sources = _history_logit(history, now, cfg)
    prior_items["history"] = {"logit": round(hist_logit, 3), "occupied_fraction": None if hist_frac is None else round(hist_frac, 3),
                              "observations": hist_n, "sources": sorted(hist_sources),
                              "note": "recent observations (decayed); a prior only" if hist_n else "no recent history"}
    prior_logit = max(-cfg.prior_clip, min(cfg.prior_clip, sched_logit + hist_logit))

    # ---- combine -----------------------------------------------------------------
    live = [v for v in chosen.values()]
    # Provenance covers the priors too: REAL sensors with SIMULATED history is MIXED, never REAL.
    sources_used = {c["source"] for c in live} | (hist_sources if hist_n else set())
    data_source = "NONE" if not live else ("MIXED" if len(sources_used) > 1 else next(iter(sources_used)))
    ts_list = [datetime.datetime.fromisoformat(c["observed_at"]) for c in live]
    last_at = max(ts_list) if ts_list else None
    any_ts = [e.ts for e in evidence if e.ts is not None and e.ts <= now + datetime.timedelta(seconds=cfg.clock_skew_s)]
    missing = [k for k in KINDS if k not in present_kinds and (k != "co2" or cfg.use_co2)]
    expected_silent = sorted(k for k in (expected_kinds or ()) if k in cfg.stillness_kinds and k not in chosen)
    conflict = {"hard": hard, "soft": soft, "details": details}

    def build(state, conf, p, leaning, reasons, summary):
        cap = cfg.max_reported_confidence
        conf = min(conf, cap)
        return Decision(zone_id=zone_id, state=state, confidence=round(conf, 3),
                        p_occupied=None if p is None else round(min(max(p, 1 - cap), cap), 3), leaning=leaning, reasons=reasons,
                        conflict=conflict, data_source=data_source, evaluated_at=now, last_evidence_at=last_at,
                        last_reading_at=max(any_ts) if any_ts else None,
                        evidence_age_s=None if last_at is None else round((now - last_at).total_seconds(), 1),
                        contributions=contribs, priors={"logit_total": round(prior_logit, 3), **prior_items},
                        missing_kinds=missing, expected_silent=expected_silent, summary=summary)

    if not live:
        why = "no live evidence: " + ("all readings are stale, invalid or failed" if evidence else "no sensor has reported")
        return build("UNCERTAIN", 0.0, None, None, ["no_live_evidence"],
                     why + "; schedule and history alone never decide occupancy")

    sensor_sum = sum(c["llr"] for c in live)
    damp = cfg.hard_conflict_damping if hard else 1.0
    logit = prior_logit + sensor_sum * damp
    p = _sigmoid(logit)
    live_pos = sum(c["llr"] for c in live if c["llr"] > 0)
    live_neg = sum(c["llr"] for c in live if c["llr"] < 0)
    reasons: list = []

    state = "UNCERTAIN"
    if p >= cfg.occupied_threshold and live_pos > 0:
        state = "OCCUPIED"
    elif p <= cfg.vacant_threshold and live_neg < 0:
        state = "VACANT"
    if hard and state != "UNCERTAIN":
        extreme = p >= cfg.hard_conflict_override_p if state == "OCCUPIED" else p <= 1 - cfg.hard_conflict_override_p
        if not extreme:
            state = "UNCERTAIN"
            reasons.append("hard_conflict")
    if state == "UNCERTAIN" and not reasons:
        reasons.append("hard_conflict" if hard else "insufficient_margin")
    if state == "UNCERTAIN" and hard and "hard_conflict" not in reasons:
        reasons.append("hard_conflict")

    if state == "VACANT" and cfg.vacant_requires_stillness_sensor:
        if not any(k in chosen and chosen[k]["llr"] < 0 for k in cfg.stillness_kinds):
            state = "UNCERTAIN"
            reasons.append("vacant_needs_stillness_capable_sensor")
        elif expected_silent:
            state = "UNCERTAIN"
            reasons.append("expected_sensor_silent")
    leaning = None
    if state == "UNCERTAIN":
        leaning = "OCCUPIED" if p > 0.5 else "VACANT" if p < 0.5 else None
        conf = max(p, 1 - p)
    else:
        conf = p if state == "OCCUPIED" else 1 - p
    top = sorted((c for c in live), key=lambda c: -abs(c["llr"]))[:3]
    bits = ", ".join(f"{c['kind']} ({c['llr']:+.2f})" for c in top)
    summary = (f"{state}" + (f" (leaning {leaning})" if leaning else "") + f" at {min(conf, cfg.max_reported_confidence) * 100:.0f}% from {bits}"
               + ("; hard conflict between presence sensors" if hard else "")
               + ("; timetable and history were only priors" if (sched_logit or hist_logit) else ""))
    return build(state, conf, p, leaning, reasons, summary)
