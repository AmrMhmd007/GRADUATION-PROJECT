"""
Advisory energy optimisation (Phase 3B). Evaluation harness only: it replays
SIMULATED days under three policies and measures them. It never switches a
device, never publishes to MQTT, never writes to the database and is not
connected to the automation engine.

Policies compared with the as-is baseline (what the simulated building's
operators did):
  fixed_schedule     loads on only inside timetabled sessions (+ short lead/lag);
                     ignores who is actually in the room
  existing_rule_based a MODEL of what automation_engine.py does today: nothing
                     while the building is open (07:30-18:30 weekdays); after
                     closing, non-critical loads go off once sensors report the
                     room empty; an unknown reading changes nothing.
                     (Approximation from reading the code, not a replay of it.)
  occupancy_adaptive  uses the Phase 3A fusion decisions: a load is recommended
                     off only after >= 2 consecutive confident VACANT decisions
                     (30 min), never on UNCERTAIN / OCCUPIED / conflict / no
                     data; HVAC keeps pre-conditioning ahead of a timetabled
                     session; OCCUPIED switches loads back on.

Hard constraints (checked, not assumed - see metrics.constraint_checks):
  * CRITICAL devices, manual-only devices (automatic_control_enabled False) and
    non-controllable devices always keep their as-is state.
  * UNCERTAIN occupancy is never treated as vacancy.
Savings are estimates against a simulated baseline. They are not measurements
and must never be quoted as real-world savings.
"""
from __future__ import annotations

from . import energy_simulation_service as sim

HOLD_STEPS = 2
MIN_CONF = 0.85
PRECOND_STEPS = 2            # HVAC pre-conditioning lead (30 min)
STEP_H = sim.STEP_MIN / 60.0
POLICIES = ("fixed_schedule", "existing_rule_based", "occupancy_adaptive")


def eligible(meta: dict) -> bool:
    """A device a policy may ever switch."""
    return (meta["criticality"] != "CRITICAL" and meta["controllable"] and meta["automatic_control_enabled"]
            and meta["kind"] in sim.SWITCHABLE)


def _confident_vacant(d) -> bool:
    return d is not None and d["state"] == "VACANT" and d["confidence"] >= MIN_CONF and not d["hard"] and not d["soft"]


def _session_starts_soon(run, z, i, steps) -> bool:
    return any(0 <= sa - i <= steps for sa, _ in run.sessions[z])


def decide(policy: str, run, steps: list) -> dict:
    """device_id -> {step: bool on} for every eligible device, only for `steps` (ascending)."""
    out = {d: {} for d, m in sim.DEVICES.items() if eligible(sim.device_meta(d))}
    for z in sim.ZONES:
        devs = [d for d in out if sim.DEVICES[d][0] == z]
        if not devs:
            continue
        vac_run = 0
        held = {d: False for d in devs}     # True = the policy is currently recommending OFF for this device
        for i in steps:
            dec = run.decisions[z].get(i)
            sod, dow = i % sim.SPD, (i // sim.SPD) % 7
            kind_of = {d: sim.DEVICES[d][2] for d in devs}
            if policy == "occupancy_adaptive":
                # The policy can only WITHHOLD power (recommend off) or RELEASE that hold. It never
                # switches anything on that the as-is operators would not have had on.
                has_tt = bool(sim.ZONES[z]["sessions"])
                vac_run = vac_run + 1 if _confident_vacant(dec) else 0
                for d in devs:
                    if dec is None:
                        pass                                                   # no evidence: hold the current state
                    elif dec["state"] == "OCCUPIED":
                        held[d] = False
                    elif vac_run >= HOLD_STEPS:
                        held[d] = not (kind_of[d] == "hvac" and _session_starts_soon(run, z, i, PRECOND_STEPS))
                    elif dec["state"] == "UNCERTAIN" and has_tt and run.in_session[z][i]:
                        held[d] = False                                        # timetabled use, presence unknown
                    out[d][i] = run.base_on[d][i] and not held[d]
            else:
                for d in devs:
                    k = kind_of[d]
                    if policy == "fixed_schedule":
                        pre = PRECOND_STEPS if k == "hvac" else 1
                        on = any(sa - pre <= i < sb + 1 for sa, sb in run.sessions[z])
                    elif policy == "existing_rule_based":
                        if dow < 5 and sim.OPEN_START <= sod < sim.OPEN_END:
                            on = run.base_on[d][i]
                        else:
                            s = run.sensed[z].get(i)
                            on = run.base_on[d][i] and (s is None or bool(s))
                    else:
                        raise ValueError(f"unknown policy {policy!r}")
                    out[d][i] = on
    return out


def _extra_w(run, d, i) -> float:
    """Power on top of the normal on/standby level at this step (injected spikes)."""
    kind = sim.DEVICES[d][2]
    normal = run.demand_w[d][i] if run.base_on[d][i] else sim.STANDBY_W[kind]
    return run.true_w[d][i] - normal


def evaluate_policy(policy: str | None, run, steps: list | None = None) -> dict:
    """policy None = the as-is baseline."""
    steps = steps or run.focus_steps
    dec = decide(policy, run, steps) if policy else {}
    kwh_total = kwh_ctrl = 0.0
    unocc_min = comfort_dev_min = comfort_zone_steps = occupied_zone_steps = false_off = false_off_arrival = unc_off = on_off = 0
    state_changed_fixed = {"critical": 0, "manual_only": 0, "non_controllable": 0}
    recs = []
    for d in sim.DEVICES:
        meta = sim.device_meta(d)
        z, kind = meta["zone_id"], meta["kind"]
        ctrl = eligible(meta)
        prev = None
        for i in steps:
            on_base = run.base_on[d][i]
            on = dec[d][i] if (policy and ctrl) else on_base
            if policy and not ctrl and on != on_base:
                state_changed_fixed["critical" if meta["criticality"] == "CRITICAL" else "manual_only" if not meta["automatic_control_enabled"] else "non_controllable"] += 1
            w = (run.demand_w[d][i] if on else sim.STANDBY_W[kind]) + (_extra_w(run, d, i) if on else 0.0)
            kwh_total += w * STEP_H / 1000.0
            if ctrl:
                kwh_ctrl += w * STEP_H / 1000.0
                people = run.people[z][i]
                if on and people == 0:
                    unocc_min += sim.STEP_MIN
                if kind in ("hvac", "lighting") and people > 0 and not on:
                    comfort_dev_min += sim.STEP_MIN
                if prev is True and not on and on_base:    # a switch-off the POLICY caused (not the operators' own)
                    on_off += 1
                    dd = run.decisions[z].get(i)
                    if people > 0:
                        false_off += 1      # occupied during the step the shutdown takes effect (strict)
                        if i > 0 and run.people[z][i - 1] == 0:
                            false_off_arrival += 1     # ...but empty the step before: people arrived as it took effect
                    if not _confident_vacant(dd):
                        unc_off += 1
                    if policy == "occupancy_adaptive" and len(recs) < 40:
                        recs.append({"step": i, "ts": sim.ts_of(i).isoformat(), "zone_id": z, "device_id": d, "device": meta["name"],
                                     "action": "recommend_off", "occupancy_state": dd["state"] if dd else None,
                                     "confidence": dd["confidence"] if dd else None,
                                     "reason": f"{HOLD_STEPS} consecutive confident VACANT decisions (>= {MIN_CONF}); device is non-critical, "
                                               f"controllable and not manual-only; no timetabled session starting within 30 min for HVAC.",
                                     "estimated_saving_w": round(run.demand_w[d][i] - sim.STANDBY_W[kind], 1),
                                     "truly_occupied": people > 0})
                prev = on
    for z in sim.ZONES:
        if not any(eligible(sim.device_meta(d)) for d in sim.DEVICES if sim.DEVICES[d][0] == z):
            continue
        for i in steps:
            if run.people[z][i] > 0:
                occupied_zone_steps += 1
                devs = [d for d in sim.DEVICES if sim.DEVICES[d][0] == z and eligible(sim.device_meta(d)) and sim.DEVICES[d][2] in ("hvac", "lighting")]
                if policy and any(not dec[d][i] for d in devs):
                    comfort_zone_steps += 1
    cov_n = cov_have = unc_steps = 0
    for z in sim.ZONES:
        if not any(eligible(sim.device_meta(d)) for d in sim.DEVICES if sim.DEVICES[d][0] == z):
            continue
        for i in steps:
            cov_n += 1
            d = run.decisions[z].get(i)
            cov_have += d is not None and d["evidence"] > 0
            unc_steps += d is not None and d["state"] == "UNCERTAIN"
    return {"policy": policy or "as_is_baseline", "total_kwh": round(kwh_total, 3), "controllable_kwh": round(kwh_ctrl, 3),
            "unoccupied_device_runtime_min": unocc_min, "comfort_lost_device_min": comfort_dev_min,
            "comfort_lost_zone_min": comfort_zone_steps * sim.STEP_MIN, "occupied_zone_min": occupied_zone_steps * sim.STEP_MIN,
            "shutdown_events": on_off, "false_shutdown_events": false_off, "false_shutdown_at_arrival_boundary": false_off_arrival, "shutdowns_without_confident_vacancy": unc_off,
            "constraint_checks": {"fixed_devices_state_changes": state_changed_fixed,
                                  "critical_devices_switched": state_changed_fixed["critical"],
                                  "manual_only_devices_switched": state_changed_fixed["manual_only"]},
            "occupancy_data_coverage": round(cov_have / cov_n, 4) if cov_n else None,
            "uncertain_step_fraction": round(unc_steps / cov_n, 4) if cov_n else None,
            "recommendations": recs}


def compare(run, steps=None) -> dict:
    base = evaluate_policy(None, run, steps)
    out = {"baseline": base, "policies": {}}
    for p in POLICIES:
        r = evaluate_policy(p, run, steps)
        r["savings_kwh"] = round(base["total_kwh"] - r["total_kwh"], 3)
        r["savings_pct_of_total"] = round(100 * r["savings_kwh"] / base["total_kwh"], 2) if base["total_kwh"] else None
        r["savings_pct_of_controllable"] = round(100 * r["savings_kwh"] / base["controllable_kwh"], 2) if base["controllable_kwh"] else None
        r["unoccupied_runtime_reduction_min"] = base["unoccupied_device_runtime_min"] - r["unoccupied_device_runtime_min"]
        out["policies"][p] = r
    return out
