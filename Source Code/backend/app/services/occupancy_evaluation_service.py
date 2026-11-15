"""
Evaluation of the occupancy fusion engine on SIMULATED ground truth (Phase 3A).

Compares three predictors step by step over every scenario:
  - pir_only      occupied iff the PIR fired within the last 5 minutes
  - schedule_only occupied iff a session is timetabled now
  - fusion        occupancy_fusion_service.fuse (three states)

Positive class = occupied. Fusion can answer UNCERTAIN, so two binary views are
reported: "fail_safe" maps UNCERTAIN to occupied (what automation would do: an
unsure room is never switched off), and "decided_only" scores only the steps
where fusion committed, together with its coverage. Everything here is computed
on simulated data and says nothing about real-world accuracy.
"""
from __future__ import annotations

import datetime

from . import occupancy_simulation_service as sim
from .occupancy_fusion_service import DEFAULT_CONFIG, FusionConfig, HistoryObs, fuse

PIR_HOLD_S = 300
HISTORY_MIN_CONFIDENCE = 0.85


def _pir_only(step, run) -> bool:
    cutoff = step.now - datetime.timedelta(seconds=PIR_HOLD_S)
    for e in step.visible:
        if e.kind == "pir" and e.status == "ok" and e.value is True and e.ts is not None and e.ts >= cutoff:
            return True
    return False


def _schedule_only(step) -> bool:
    return bool(step.schedule.has_timetable and step.schedule.in_session)


def run_scenario(name: str, config: FusionConfig = DEFAULT_CONFIG, keep_decisions: bool = False) -> dict:
    run = sim.generate(name)
    history: list = []
    rows = []
    decisions = []
    expected = tuple(run.scenario.sensors)   # the zone is known to have these sensor types
    for st in run.steps:
        d = fuse(1, st.now, st.visible, st.schedule, list(history), config, expected_kinds=expected)
        if keep_decisions:
            decisions.append(d)
        if d.state in ("OCCUPIED", "VACANT") and d.confidence >= HISTORY_MIN_CONFIDENCE:
            history.append(HistoryObs(st.now, d.state == "OCCUPIED", d.data_source if d.data_source in ("REAL", "SIMULATED") else "SIMULATED"))
        rows.append({"t": st.t, "truth": st.occupied, "people": st.people, "fusion": d.state,
                     "p_occupied": d.p_occupied, "confidence": d.confidence,
                     "hard_conflict": d.conflict["hard"], "reasons": d.reasons,
                     "pir_only": _pir_only(st, run), "schedule_only": _schedule_only(st)})
    out = {"scenario": name, "rows": rows}
    if keep_decisions:
        out["decisions"] = decisions
    return out


def decision_at(name: str, t: int, config: FusionConfig = DEFAULT_CONFIG):
    """The full Decision at minute t, computed exactly as the evaluation computes it."""
    return run_scenario(name, config, keep_decisions=True)["decisions"][t]


def _binary_metrics(pairs) -> dict:
    tp = sum(1 for t, p in pairs if t and p)
    fp = sum(1 for t, p in pairs if not t and p)
    tn = sum(1 for t, p in pairs if not t and not p)
    fn = sum(1 for t, p in pairs if t and not p)
    n = tp + fp + tn + fn
    div = lambda a, b: round(a / b, 4) if b else None
    prec, rec = div(tp, tp + fp), div(tp, tp + fn)
    f1 = round(2 * prec * rec / (prec + rec), 4) if prec and rec and (prec + rec) else (0.0 if n and (prec == 0 or rec == 0) else None)
    return {"n": n, "tp": tp, "fp": fp, "tn": tn, "fn": fn, "accuracy": div(tp + tn, n),
            "precision": prec, "recall": rec, "f1": f1,
            "false_positive_rate": div(fp, fp + tn), "false_negative_rate": div(fn, fn + tp)}


def _calibration(rows, bins: int = 5) -> dict:
    """Reliability of p_occupied against truth over steps that had live evidence."""
    pts = [(r["p_occupied"], r["truth"]) for r in rows if r["p_occupied"] is not None]
    if not pts:
        return {"n": 0, "brier": None, "ece": None, "bins": []}
    brier = sum((p - (1.0 if t else 0.0)) ** 2 for p, t in pts) / len(pts)
    out, ece = [], 0.0
    for b in range(bins):
        lo, hi = b / bins, (b + 1) / bins
        sel = [(p, t) for p, t in pts if (lo <= p < hi) or (b == bins - 1 and p == 1.0)]
        if not sel:
            continue
        mp = sum(p for p, _ in sel) / len(sel)
        fr = sum(1 for _, t in sel if t) / len(sel)
        ece += len(sel) / len(pts) * abs(mp - fr)
        out.append({"range": [round(lo, 2), round(hi, 2)], "n": len(sel), "mean_predicted": round(mp, 3),
                    "observed_occupied": round(fr, 3)})
    return {"n": len(pts), "brier": round(brier, 4), "ece": round(ece, 4), "bins": out}


def summarise(rows) -> dict:
    fail_safe = [(r["truth"], r["fusion"] != "VACANT") for r in rows]
    decided = [(r["truth"], r["fusion"] == "OCCUPIED") for r in rows if r["fusion"] != "UNCERTAIN"]
    n = len(rows)
    unc = sum(1 for r in rows if r["fusion"] == "UNCERTAIN")
    wrong_confident = sum(1 for r in rows if r["fusion"] != "UNCERTAIN" and (r["fusion"] == "OCCUPIED") != r["truth"])
    return {
        "steps": n,
        "pir_only": _binary_metrics([(r["truth"], r["pir_only"]) for r in rows]),
        "schedule_only": _binary_metrics([(r["truth"], r["schedule_only"]) for r in rows]),
        "fusion_fail_safe": _binary_metrics(fail_safe),
        "fusion_decided_only": {**_binary_metrics(decided), "coverage": round(len(decided) / n, 4) if n else None},
        "fusion_uncertain_steps": unc,
        "fusion_confident_errors": wrong_confident,
        "fusion_calibration": _calibration(rows),
    }


def evaluate(config: FusionConfig = DEFAULT_CONFIG, names=None) -> dict:
    names = names or sim.scenario_names()   # core group by default: the 13 scenarios / 1,560 steps
    per, all_rows = {}, []
    for n in names:
        r = run_scenario(n, config)
        per[n] = summarise(r["rows"])
        all_rows.extend(r["rows"])
    return {"source": "SIMULATED", "engine_version": __import__("app.services.occupancy_fusion_service",
            fromlist=["ENGINE_VERSION"]).ENGINE_VERSION, "scenarios": names, "overall": summarise(all_rows), "per_scenario": per,
            "warning": "Computed on simulated data with invented noise models. Not a real-world accuracy figure."}
