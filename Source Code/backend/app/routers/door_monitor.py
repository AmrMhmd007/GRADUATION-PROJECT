"""Door Monitor: admin live view of a door node (status events + on-demand camera). See door_monitor_service."""
import datetime
import json
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import get_db
from ..services import audit_service, door_access_requests, door_heartbeat, door_command_service, door_monitor_service as mon
from .face import require_node_key

router = APIRouter(tags=["door-monitor"])
_EVENT_KINDS = {"access_request", "face_detected", "attempt", "granted", "denied", "camera_error", "node_started", "armed", "idle", "admin_unlock", "room_state", "room_occupancy"}


class NodeEvent(BaseModel):
    kind: str = Field(max_length=30)
    text: str = Field(default="", max_length=160)


class NodeMonitorIn(BaseModel):
    door_code: str = Field(max_length=40)
    events: List[NodeEvent] = Field(default_factory=list, max_length=20)
    observed_at: Optional[datetime.datetime] = None
    locked: Optional[bool] = None      # the relay's real state, repeated on every heartbeat so a lost lock_state report heals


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
        if payload.locked is not None:
            door_command_service.apply_node_state(db, door, payload.locked, payload.observed_at)
        door_command_service.expire(db, door)
        db.commit()
    if not settings.DOOR_LIVE_VIEW_ENABLED:
        return {"stream": False, "unlock": mon.take_unlock(payload.door_code), "lock": mon.take_lock(payload.door_code)}
    for e in payload.events:
        if e.kind in _EVENT_KINDS:
            mon.add_event(payload.door_code, e.kind, e.text)
    return {"stream": mon.node_poll(payload.door_code), "unlock": mon.take_unlock(payload.door_code),
            "lock": mon.take_lock(payload.door_code)}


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


def _resolve_requests(db: Session, door: models.Door, decision: str | None = None, admin=None) -> list:
    """Closes the pending requests. When `decision` is given, each request also lands in Access Events
    (method admin_approval, granted/denied) with who decided, so an approval is as visible as a refusal."""
    pending = door_access_requests.pending_requests(db, door.door_id)
    names = [a.requested_by_name or "unknown person" for a in pending]
    for a in pending:
        a.resolved = True
        if decision:
            db.add(models.AccessEvent(
                door_id=door.door_id, credential_id=None, method="admin_approval", result=decision,
                user_id=a.requested_by,
                evidence_snapshot=json.dumps({"decision": "admin_" + decision, "decided_by": getattr(admin, "name", None),
                                              "decided_by_id": getattr(admin, "user_id", None),
                                              "requested": a.requested_by_name or "unknown person"})))
    db.commit()
    return names


@router.post("/api/monitor/doors/{door_id}/let-in")
def let_in(door_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    """Admin approves a pending door request: the node unlocks ONCE and keeps it open for AIU_ADMIN_UNLOCK_SECONDS (default 120 s). Needs a pending
    request (so the button cannot be used to open a door nobody asked for); the approval expires after 60 s."""
    door = _door(db, door_id)
    if not door_access_requests.pending_requests(db, door.door_id):
        raise HTTPException(status_code=409, detail="There is no pending request at this door")
    who = _resolve_requests(db, door, "granted", admin)
    mon.approve_unlock(door.code)
    mon.add_event(door.code, "admin_unlock", f"{admin.name} let {', '.join(who)} in")
    audit_service.log(db, actor=admin, action="remote_entry_approved", resource_type="door", resource_id=door.door_id,
                      resource_label=f"{door.name} ({door.code})", description=f"Entry approved for: {', '.join(who)}")
    return {"approved": True}


@router.post("/api/monitor/doors/{door_id}/reject")
def reject_entry(door_id: int, db: Session = Depends(get_db), admin=Depends(security.require_unrestricted_admin)):
    door = _door(db, door_id)
    who = _resolve_requests(db, door, "denied", admin)
    audit_service.log(db, actor=admin, action="remote_entry_rejected", resource_type="door", resource_id=door.door_id,
                      resource_label=f"{door.name} ({door.code})", description=f"Entry refused for: {', '.join(who) or 'nobody'}")
    return {"rejected": True}
