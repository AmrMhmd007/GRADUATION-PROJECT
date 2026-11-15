"""Adaptive occupancy intelligence: read-only fusion, simulation and evaluation.
Admin only. Does not write to the database or command any device."""
import datetime
import functools
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..database import get_db
from ..services import (occupancy_evaluation_service as evaluation, occupancy_fusion_service as fusion,
                        occupancy_intel_service as intel, occupancy_simulation_service as sim)

router = APIRouter(prefix="/api/occupancy-intel", tags=["occupancy-intel"])


class EvidenceIn(BaseModel):
    kind: str
    observed_at: Optional[datetime.datetime] = None
    value: object = None
    status: str = "ok"
    source: str
    sensor_id: Optional[str] = None


class ScheduleIn(BaseModel):
    has_timetable: bool = False
    in_session: Optional[bool] = None
    label: Optional[str] = None


class HistoryIn(BaseModel):
    ts: datetime.datetime
    occupied: bool
    source: str = "REAL"


class EvaluateIn(BaseModel):
    zone_id: Optional[int] = None
    now: Optional[datetime.datetime] = None
    evidence: List[EvidenceIn] = Field(default_factory=list, max_length=200)
    schedule: ScheduleIn = ScheduleIn()
    history: List[HistoryIn] = Field(default_factory=list, max_length=200)


def _naive(dt):
    return dt.astimezone(datetime.timezone.utc).replace(tzinfo=None) if dt is not None and dt.tzinfo else dt


@router.post("/evaluate")
def evaluate_payload(body: EvaluateIn, admin=Depends(security.require_unrestricted_admin)):
    """Stateless: fuse evidence supplied in the request. Nothing is stored. The
    caller must state whether each reading is REAL or SIMULATED."""
    now = _naive(body.now) or datetime.datetime.utcnow()
    ev = [fusion.Evidence(e.kind, _naive(e.observed_at), e.value, e.status, e.source, e.sensor_id) for e in body.evidence]
    d = fusion.fuse(body.zone_id, now, ev, fusion.ScheduleContext(**body.schedule.model_dump()),
                    [fusion.HistoryObs(_naive(h.ts), h.occupied, h.source) for h in body.history])
    return {"decision": d.to_dict(), "mode": "STATELESS_PAYLOAD"}


@router.get("/zones/{zone_id}")
def zone_decision(zone_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    zone = db.get(models.Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")
    out = intel.evaluate_zone(db, zone)
    since = datetime.datetime.utcnow() - datetime.timedelta(hours=3)
    out["timeline"] = [{"t": e.created_at.isoformat(), "occupied": e.occupancy_state, "kind": "sensor_event"}
                       for e in db.query(models.OccupancyEvent)
                       .filter(models.OccupancyEvent.zone_id == zone_id, models.OccupancyEvent.created_at >= since)
                       .order_by(models.OccupancyEvent.created_at).limit(300).all()]
    return out


@router.get("/zones/{zone_id}/advice")
def zone_advice(zone_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    zone = db.get(models.Zone, zone_id)
    if zone is None:
        raise HTTPException(status_code=404, detail="Zone not found")
    now = datetime.datetime.utcnow()
    c = intel.collect(db, zone, now)
    d = fusion.fuse(zone.zone_id, now, c["evidence"], c["schedule"], c["history"])
    return {"decision": d.to_dict(), "advice": intel.automation_advice(db, zone, d, now)}


@router.get("/simulation/scenarios")
def list_scenarios(admin=Depends(security.require_unrestricted_admin)):
    return {"source": "SIMULATED", "scenarios": [sim.describe(n) for n in sim.scenario_names()]}


@router.get("/simulation/scenarios/{name}")
def run_scenario(name: str, admin=Depends(security.require_unrestricted_admin)):
    if name not in sim.SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    run = evaluation.run_scenario(name)
    steps = sim.generate(name).steps
    timeline = [{"t_min": r["t"], "truth_occupied": r["truth"], "people": r["people"], "state": r["fusion"],
                 "p_occupied": r["p_occupied"], "confidence": r["confidence"], "hard_conflict": r["hard_conflict"],
                 "reasons": r["reasons"], "in_session": s.schedule.in_session} for r, s in zip(run["rows"], steps)]
    return {"source": "SIMULATED", "scenario": sim.describe(name), "timeline": timeline,
            "summary": evaluation.summarise(run["rows"])}


@router.get("/simulation/scenarios/{name}/decision")
def scenario_decision(name: str, t: int = Query(..., ge=0), admin=Depends(security.require_unrestricted_admin)):
    """Full explanation of the fusion decision at minute t of a simulated scenario."""
    if name not in sim.SCENARIOS:
        raise HTTPException(status_code=404, detail="Unknown scenario")
    run = sim.generate(name)
    if t >= len(run.steps):
        raise HTTPException(status_code=422, detail=f"t must be below {len(run.steps)}")
    st = run.steps[t]
    hist = [fusion.HistoryObs(s.now, r["fusion"] == "OCCUPIED", "SIMULATED")
            for s, r in zip(run.steps[:t], evaluation.run_scenario(name)["rows"][:t])
            if r["fusion"] in ("OCCUPIED", "VACANT") and r["confidence"] >= evaluation.HISTORY_MIN_CONFIDENCE]
    d = fusion.fuse(None, st.now, st.visible, st.schedule, hist)
    return {"source": "SIMULATED", "t_min": t, "truth_occupied": st.occupied, "people": st.people, "decision": d.to_dict()}


@functools.lru_cache(maxsize=1)
def _evaluation_cached():
    return evaluation.evaluate()


@router.get("/simulation/evaluation")
def simulation_evaluation(admin=Depends(security.require_unrestricted_admin)):
    return _evaluation_cached()
