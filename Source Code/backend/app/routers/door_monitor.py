"""Door Monitor: admin live view of a door node (status events + on-demand camera). See door_monitor_service."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import get_db
from ..services import audit_service, door_heartbeat, door_monitor_service as mon
from .face import require_node_key

router = APIRouter(tags=["door-monitor"])
_EVENT_KINDS = {"face_detected", "attempt", "granted", "denied", "camera_error", "node_started", "armed", "idle"}


class NodeEvent(BaseModel):
    kind: str = Field(max_length=30)
    text: str = Field(default="", max_length=160)


class NodeMonitorIn(BaseModel):
    door_code: str = Field(max_length=40)
    events: List[NodeEvent] = Field(default_factory=list, max_length=20)


def _door(db: Session, door_id: int) -> models.Door:
    d = db.get(models.Door, door_id)
    if not d:
        raise HTTPException(status_code=404, detail="Door not found")
    return d


# ---------------------------------------------------------------- node side (X-Node-Key)
@router.post("/api/face/node/monitor", dependencies=[Depends(require_node_key)])
def node_monitor(payload: NodeMonitorIn, db: Session = Depends(get_db)):
    """Node heartbeat + events. The reply tells the node whether to send camera frames right now."""
    door = db.query(models.Door).filter(models.Door.code == payload.door_code).first()
    if door is not None:
        door_heartbeat.touch(db, door)          # a talking node means an online door
    if not settings.DOOR_LIVE_VIEW_ENABLED:
        return {"stream": False}
    for e in payload.events:
        if e.kind in _EVENT_KINDS:
            mon.add_event(payload.door_code, e.kind, e.text)
    return {"stream": mon.node_poll(payload.door_code)}


@router.post("/api/face/node/monitor/frame", dependencies=[Depends(require_node_key)])
async def node_frame(request: Request, door_code: str):
    data = await request.body()
    if not settings.DOOR_LIVE_VIEW_ENABLED or len(data) > mon.MAX_FRAME_BYTES or not data.startswith(b"\xff\xd8\xff"):
        raise HTTPException(status_code=400, detail="Frame rejected")
    return {"stored": mon.put_frame(door_code, data)}


# ---------------------------------------------------------------- admin side
@router.get("/api/monitor/doors/{door_id}")
def monitor_state(door_id: int, since: int = 0, auto: bool = False, db: Session = Depends(get_db),
                  admin=Depends(security.require_unrestricted_admin)):
    door = _door(db, door_id)
    if auto and settings.DOOR_LIVE_VIEW_ENABLED:
        mon.arm(door.code)
    return {"enabled": settings.DOOR_LIVE_VIEW_ENABLED, "door_code": door.code, "door_name": door.name,
            **mon.snapshot(door.code, since)}


@router.post("/api/monitor/doors/{door_id}/watch")
def monitor_watch(door_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    if not settings.DOOR_LIVE_VIEW_ENABLED:
        raise HTTPException(status_code=403, detail="Live door view is disabled on this server")
    door = _door(db, door_id)
    if mon.watch(door.code):
        audit_service.log(db, actor=admin, action="live_view_start", resource_type="door", resource_id=door.door_id,
                          resource_label=f"{door.name} ({door.code})", description="Admin opened the live door camera")
    return {"watching": True}


@router.post("/api/monitor/doors/{door_id}/stop")
def monitor_stop(door_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    door = _door(db, door_id)
    mon.stop(door.code)
    mon.disarm(door.code)
    return {"watching": False}


@router.get("/api/monitor/doors/{door_id}/frame")
def monitor_frame(door_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    door = _door(db, door_id)
    jpeg = mon.get_frame(door.code)
    if jpeg is None:
        return Response(status_code=204)
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
