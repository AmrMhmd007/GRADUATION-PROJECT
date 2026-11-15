"""Energy intelligence: read-only data quality, forecasting, anomaly signals and advisory
optimisation. Admin only. Never writes to the database, never commands a device."""
import functools
import json
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import (energy_data_service as data, energy_evaluation_service as ev, energy_forecast_service as fc,
                        energy_intel_service as intel, energy_optimization_service as opt,
                        energy_simulation_service as sim)

router = APIRouter(prefix="/api/energy-intel", tags=["energy-intel"])
RESULTS = Path(__file__).resolve().parent.parent / "data" / "energy_evaluation_results.json"


def _zone_or_404(db, zone_id):
    z = db.get(models.Zone, zone_id)
    if z is None:
        raise HTTPException(status_code=404, detail="Zone not found")
    return z


@router.get("/status")
def get_status(db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    return intel.status(db)


@router.get("/current")
def get_current(zone_id: Optional[int] = None, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    return intel.current(db, zone_id)


@router.get("/series")
def get_series(scope: str = Query("building", pattern="^(building|zone)$"), zone_id: Optional[int] = None,
               hours: int = Query(168, ge=1, le=24 * 60), db: Session = Depends(get_db),
               admin=Depends(security.require_unrestricted_admin)):
    if scope == "zone":
        if zone_id is None:
            raise HTTPException(status_code=422, detail="zone_id required for scope=zone")
        _zone_or_404(db, zone_id)
    return intel.series_public(intel.series(db, scope, zone_id, hours))


@router.get("/forecast")
def get_forecast(zone_id: Optional[int] = None, model: str = intel.DEFAULT_LIVE_MODEL,
                 horizon: int = Query(24, ge=1, le=24), db: Session = Depends(get_db),
                 admin=Depends(security.require_unrestricted_admin)):
    if zone_id is not None:
        _zone_or_404(db, zone_id)
    return intel.live_forecast(db, zone_id, model, horizon)


@router.get("/anomalies/{zone_id}")
def get_anomalies(zone_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    _zone_or_404(db, zone_id)
    return intel.live_anomalies(db, zone_id)


@router.get("/recommendations/{zone_id}")
def get_recommendations(zone_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    _zone_or_404(db, zone_id)
    return intel.live_recommendations(db, zone_id)


@router.get("/simulation/scenarios")
def list_scenarios(admin=Depends(security.require_unrestricted_admin)):
    return {"source": "SIMULATED", "scenarios": [sim.describe(n) for n in sim.scenario_names()]}


@functools.lru_cache(maxsize=64)
def _scenario_detail(name: str, model: str, origin_hour: int):
    p = ev.prepare(name)
    sp = fc.chronological_split(len(p["hours"]), ev.TRAIN_H, ev.VAL_H, ev.TEST_H)
    scopes = {}
    for scope in ("building", "zone_1", "zone_2", "zone_3"):
        s = p["series"][scope]
        scopes[scope] = [{"hour": b["hour"].isoformat(), "kwh": None if b["kwh"] is None else round(b["kwh"], 4),
                          "coverage": round(b["coverage"], 3), "provenance": b["provenance"]} for b in s[-ev.TEST_H - 48:]]
    # forecast the 24 h after test_start + origin_hour using only earlier history
    scope = "building"
    s = p["series"][scope]
    hours = [b["hour"] for b in s]
    values = [b["kwh"] for b in s]
    o = sp["test"][0] + origin_hour
    m = fc.MODELS[model]
    session, occ = p["session"][scope], p["occ"][scope]
    st_val = m.fit(hours[:sp["train"][1]], values[:sp["train"][1]], session, occ)
    calib = fc.calibrate_intervals(fc.rolling_forecasts(m, st_val, hours, values, session, occ, *sp["validation"], 3))
    pred_state = m.fit(hours[:sp["test"][0]], values[:sp["test"][0]], session, occ)
    ctx = fc.make_context(hours, values, o, session, occ)
    pred = m.predict(pred_state, ctx, 24)
    forecast = {"kind": "FORECAST", "model": m.name, "model_version": m.version, "origin": ctx.origin.isoformat(),
                "total_kwh": {str(H): (None if any(x is None for x in pred[:H]) else round(sum(pred[:H]), 3)) for H in fc.HORIZONS},
                "intervals": {str(H): ({"lo": round(max(0, sum(pred[:H]) + calib["total"][H]["lo"]), 3), "hi": round(sum(pred[:H]) + calib["total"][H]["hi"], 3),
                                        "nominal": 0.8, "calibration_n": calib["total"][H]["n"]}
                                       if calib["total"][H]["lo"] is not None and not any(x is None for x in pred[:H]) else None) for H in fc.HORIZONS},
                "hourly": [{"hour": t.isoformat(), "kwh": None if x is None else round(x, 4),
                            "lo": None if (x is None or calib["lead"][k + 1]["lo"] is None) else round(max(0.0, x + calib["lead"][k + 1]["lo"]), 4),
                            "hi": None if (x is None or calib["lead"][k + 1]["hi"] is None) else round(x + calib["lead"][k + 1]["hi"], 4),
                            "actual_kwh": None if (o + k >= len(values) or values[o + k] is None) else round(values[o + k], 4)}
                           for k, (t, x) in enumerate(zip(ctx.target_hours(24), pred))],
                "input_coverage_168h": data.series_coverage(s[max(0, o - 168):o]), "input_provenance": data.series_provenance(s[max(0, o - 168):o]),
                "history_used_until": hours[o - 1].isoformat()}
    return {"source": "SIMULATED", "scenario": sim.describe(name), "split_hours": {k: list(v) for k, v in sp.items()},
            "measured_series": scopes, "forecast": forecast, "anomalies": ev.detect_anomalies(name),
            "anomaly_score": ev.score_anomalies(name), "optimization": ev.evaluate_optimization(name),
            "quality": data.quality_report(p["validation"], sim.ts_of(0), sim.ts_of(sim.N_STEPS), sim.ts_of(sim.N_STEPS), data.PipelineConfig(900), expected_scopes=len(sim.DEVICES))}


@router.get("/simulation/scenarios/{name}")
def scenario_detail(name: str, model: str = "seasonal_profile", origin_hour: int = Query(0, ge=0, le=144),
                    admin=Depends(security.require_unrestricted_admin)):
    if name not in sim.SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    if model not in fc.MODELS:
        raise HTTPException(status_code=422, detail=f"unknown model; choose one of {sorted(fc.MODELS)}")
    return _scenario_detail(name, model, origin_hour)


@router.get("/simulation/evaluation")
def evaluation(admin=Depends(security.require_unrestricted_admin)):
    if not RESULTS.exists():
        return {"available": False, "source": "SIMULATED", "reason": "run python -m scripts.evaluate_energy_intelligence"}
    res = json.loads(RESULTS.read_text(encoding="utf-8"))
    current = {n: sim.readings_digest(n) for n in res.get("scenarios", [])}
    res["stale"] = current != res.get("simulator_digests")
    res["available"] = True
    return res
