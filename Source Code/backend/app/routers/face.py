"""Face ID enrollment (self-service) and door-node verification endpoints.

Templates are never serialized: every response here carries metadata only.
Door-node endpoints are authenticated by the shared X-Node-Key and are
DISABLED (403) when FACE_NODE_API_KEY is unset - never open by default.
"""
import datetime
import hmac
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from .. import models, security
from ..config import settings
from ..database import get_db
from ..services import audit_service, face_embedding, face_profiles, face_service, door_heartbeat, hardware_health_service, door_command_service

router = APIRouter(prefix="/api/face", tags=["face-id"])


class FaceStatusOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user_id: int
    status: str  # NOT_ENROLLED | ENROLLED | REVOKED | DISABLED
    enrolled_at: Optional[str] = None
    model_version: Optional[str] = None
    quality_score: Optional[float] = None
    liveness_passed: Optional[bool] = None
    source: Optional[str] = None


class FaceStaffRow(FaceStatusOut):
    name: str
    email: str
    role: str


class EnrollIn(BaseModel):
    embedding: List[float]
    quality: float
    liveness_passed: Optional[bool] = None
    model_version: Optional[str] = None
    # This endpoint accepts a CLIENT-SUPPLIED embedding, which can never be
    # trusted as a real biometric. It therefore only records SIMULATED
    # credentials; REAL ones need the (not yet built) server-side pipeline.
    source: str = "SIMULATED"


class RevokeIn(BaseModel):
    reason: Optional[str] = None


class NodeVerifyIn(BaseModel):
    door_code: str
    node_id: Optional[str] = None
    embedding: Optional[List[float]] = None
    quality: Optional[float] = None
    liveness_passed: Optional[bool] = None
    node_status: str = "ok"  # ok | camera_error | verifier_error | degraded
    # Embedding model the node used. When given, only templates of the same
    # model are compared. Never an identity: the user is derived by matching.
    model_version: Optional[str] = Field(default=None, max_length=40)
    # The door node's LOCAL match (a hint, e.g. "this looks like user 7"). The backend re-verifies the
    # embedding itself and DENIES if it identifies someone else; it never grants on the claim alone.
    claimed_user_id: Optional[int] = Field(default=None, ge=1)


class NodeAckIn(BaseModel):
    door_code: str
    event_id: int
    unlocked: bool


def _status(db, user_id) -> dict:
    d = face_service.face_status(db, user_id)
    if d["enrolled_at"] is not None:
        d["enrolled_at"] = d["enrolled_at"].isoformat()
    return d


def require_node_key(x_node_key: Optional[str] = Header(default=None)):
    expected = settings.FACE_NODE_API_KEY
    if not expected or not x_node_key or not hmac.compare_digest(expected, x_node_key):
        raise HTTPException(status_code=403, detail="Door node authentication failed")


@router.get("/capabilities")
def capabilities(_user=Depends(security.get_current_user_any)):
    provider = settings.FACE_EMBEDDING_PROVIDER
    real = face_embedding.real_enrollment_available()
    if provider == "none":
        note = ("Face capture needs an embedding adapter on an enrollment device (e.g. the door Raspberry Pi). "
                "None is configured on this server.")
    elif real:
        note = ("Camera enrollment is available. One small enrollment photo is kept encrypted in your door profile." if settings.FACE_STORE_ENROLLMENT_PHOTO else "Camera enrollment is available. Your photo is processed in memory and never stored.")
    else:
        note = f"Face provider '{provider}' is configured but its models could not be loaded on this server."
    return {
        "embedding_provider": provider,
        "capture_available": real,
        "capture_status": "AVAILABLE" if real else "UNAVAILABLE",
        "real_enrollment_available": real,
        "embedding_model": face_embedding.MODEL_VERSION if real else None,
        "consent_version": settings.FACE_CONSENT_VERSION,
        "stores_enrollment_photo": bool(settings.FACE_STORE_ENROLLMENT_PHOTO),
        "max_image_bytes": settings.FACE_ENROLL_MAX_IMAGE_BYTES,
        "note": note,
        "node_api_enabled": bool(settings.FACE_NODE_API_KEY),
        "liveness_required": settings.FACE_REQUIRE_LIVENESS,
    }


@router.get("/me", response_model=FaceStatusOut)
def my_status(user=Depends(security.get_current_user_any), db: Session = Depends(get_db)):
    return _status(db, user.user_id)


@router.post("/me/enroll", response_model=FaceStatusOut, status_code=201)
def enroll_me(payload: EnrollIn, user=Depends(security.get_current_user_any), db: Session = Depends(get_db)):
    if payload.source not in ("REAL", "SIMULATED"):
        raise HTTPException(status_code=400, detail="source must be REAL or SIMULATED")
    if payload.source != "SIMULATED":
        raise HTTPException(status_code=403, detail="REAL Face ID enrollment from client-supplied data is not "
                                                     "permitted; only SIMULATED enrollment is available until the "
                                                     "trusted server-side enrollment pipeline exists")
    try:
        face_service.enroll(db, user, embedding=payload.embedding, quality=payload.quality,
                            liveness_passed=payload.liveness_passed, model_version=payload.model_version,
                            source=payload.source, actor=user)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    db.commit()
    return _status(db, user.user_id)


@router.post("/me/enroll-image", response_model=FaceStatusOut, status_code=201)
async def enroll_me_image(request: Request, file: UploadFile = File(...), consent: bool = Form(False),
                          consent_version: str = Form(""),
                          user=Depends(security.get_current_user_any), db: Session = Depends(get_db)):
    """REAL enrollment. The identity is ALWAYS the authenticated session user; no user id is accepted.
    The image is validated and turned into an embedding in memory, then discarded."""
    if not face_embedding.real_enrollment_available():
        raise HTTPException(status_code=503, detail="Face enrollment is not available on this server")
    if not consent or consent_version != settings.FACE_CONSENT_VERSION:
        raise HTTPException(status_code=400, detail="You must accept the current Face ID consent to continue")
    limit = settings.FACE_ENROLL_MAX_IMAGE_BYTES
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit + 64 * 1024:
        raise HTTPException(status_code=413, detail="Image is too large")
    data = await file.read(limit + 1)  # never buffer more than the limit
    await file.close()
    try:
        face_embedding.check_rate_limit(user.user_id)
        analysis, thumb = face_embedding.analyze_upload(data, want_thumbnail=settings.FACE_STORE_ENROLLMENT_PHOTO)
    except face_embedding.EnrollmentImageError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})
    finally:
        data = b""
    try:
        face_service.enroll(db, user, embedding=analysis.embedding, quality=analysis.quality,
                            liveness_passed=None, model_version=face_embedding.MODEL_VERSION, source="REAL",
                            actor=user, trusted_pipeline=True, liveness_attested=True)
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=422, detail={"code": "enroll_rejected", "message": str(exc)})
    if thumb is not None:   # profile photo (opt-in): ONE enrollment photo, encrypted, replaced on re-enrollment
        face_profiles.save_photo(user.user_id, thumb)
    audit_service.log(db, user, "face_consent", "face_credential", resource_label=user.email,
                      description=f"Face ID consent {settings.FACE_CONSENT_VERSION} accepted by {user.email}"
                                  f" (profile photo {'stored' if thumb is not None else 'not stored'})")
    db.commit()
    return _status(db, user.user_id)


@router.post("/me/revoke", response_model=FaceStatusOut)
def revoke_me(payload: RevokeIn, user=Depends(security.get_current_user_any), db: Session = Depends(get_db)):
    if not face_service.revoke(db, user, actor=user, reason=payload.reason or "self-revoked"):
        raise HTTPException(status_code=404, detail="No active Face ID")
    db.commit()
    return _status(db, user.user_id)


@router.get("/users", response_model=List[FaceStaffRow])
def list_staff(db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    """Enrollment STATUS only for staff the admin is scoped to - no templates,
    no quality vectors beyond the summary score."""
    staff = db.query(models.User).filter(models.User.role.in_(["doctor", "instructor", "student"])).order_by(models.User.name).all()
    rows = []
    for u in staff:
        if not security.is_staff_authorized(u, admin, db):
            continue
        rows.append({**_status(db, u.user_id), "name": u.name, "email": u.email, "role": u.role})
    return rows


def _target(db, user_id, admin):
    u = db.get(models.User, user_id)
    if u is None:
        raise HTTPException(status_code=404, detail="User not found")
    security.require_staff_access(u, admin, db)
    return u


@router.post("/users/{user_id}/revoke", response_model=FaceStatusOut)
def revoke_user(user_id: int, payload: RevokeIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    u = _target(db, user_id, admin)
    if not face_service.revoke(db, u, actor=admin, reason=payload.reason):
        raise HTTPException(status_code=404, detail="No active Face ID")
    db.commit()
    return _status(db, u.user_id)


@router.post("/users/{user_id}/disable", response_model=FaceStatusOut)
def disable_user(user_id: int, payload: RevokeIn, db: Session = Depends(get_db), admin=Depends(security.require_admin)):
    u = _target(db, user_id, admin)
    if not face_service.revoke(db, u, actor=admin, reason=payload.reason, disable_only=True):
        raise HTTPException(status_code=404, detail="No active Face ID")
    db.commit()
    return _status(db, u.user_id)


# ---------------------------------------------------------------- door node
@router.post("/node/verify", dependencies=[Depends(require_node_key)])
def node_verify(payload: NodeVerifyIn, db: Session = Depends(get_db)):
    door = db.query(models.Door).filter(models.Door.code == payload.door_code).first()
    if door is None:
        raise HTTPException(status_code=404, detail="Unknown door")
    door_heartbeat.touch(db, door)
    result = process_verification(db, door, payload.model_dump())
    if result.get("decision") == "GRANT" and result.get("user_id"):
        door_heartbeat.resolve_access_requests(db, door.door_id, result["user_id"])
    return result


def process_verification(db, door, data: dict) -> dict:
    """Shared by the HTTP endpoint and the MQTT handler so both paths run the
    exact same backend authorization."""
    node_id = data.get("node_id") or f"face-door-{door.code}"
    node_status = data.get("node_status") or "ok"
    hardware_health_service.record_heartbeat(
        db, node_id=node_id,
        payload={"sensor_healthy": node_status == "ok", "error_state": None if node_status == "ok" else node_status},
        zone_id=_zone_id_for_door(db, door))
    return face_service.decide(db, door, embedding=data.get("embedding"), quality=data.get("quality"),
                               liveness_passed=data.get("liveness_passed"), node_status=node_status,
                               node_id=node_id, model_version=data.get("model_version"),
                               claimed_user_id=data.get("claimed_user_id"))


def _zone_id_for_door(db, door):
    z = db.query(models.Zone).filter(models.Zone.door_id == door.door_id).first()
    return z.zone_id if z else None


ARM_LEAD = datetime.timedelta(minutes=2)     # the node wakes up this long before a slot starts
ARM_GRACE = datetime.timedelta(minutes=2)    # ...and stays up this long after it ends


@router.get("/node/schedule", dependencies=[Depends(require_node_key)])
def node_schedule(door_code: str, db: Session = Depends(get_db)):
    """Tells the node whether its camera should be watching the door right now (saves the camera/CPU when nobody
    can be let in anyway). `armed` is true when a permanent assignment exists for the door, a timetable/temporary
    window is active (or about to start / just ended), or an emergency override is active. This is only a hint
    for the node: every access decision is still made by /node/verify."""
    door = db.query(models.Door).filter(models.Door.code == door_code).first()
    if door is None:
        raise HTTPException(status_code=404, detail="Unknown door")
    now = datetime.datetime.utcnow()
    permanent = db.query(models.DoorAssignment).filter(models.DoorAssignment.door_id == door.door_id).first() is not None
    from ..services import access_authorization_service as authz
    reason, armed = "no timetable slot is active", False
    if permanent:
        armed, reason = True, "a permanent door assignment exists"
    else:
        for w in db.query(models.AccessWindow).filter(models.AccessWindow.door_id == door.door_id).all():
            for t, why in ((now, "a slot is active"), (now + ARM_LEAD, "a slot starts within 2 minutes"),
                           (now - ARM_GRACE, "a slot ended less than 2 minutes ago")):
                if authz.is_window_active(w, t)[0]:
                    armed, reason = True, why
                    break
            if armed:
                break
    from ..services import attendance_service
    sess = attendance_service._open_session_for(db, door, now)
    return {"door_code": door.code, "armed": armed, "reason": reason, "server_time": now.isoformat() + "Z",
            "session_open": sess is not None, "session_id": sess.session_id if sess else None}


class NodeOccupancy(BaseModel):
    door_code: str = Field(min_length=1, max_length=50)
    occupied: bool
    motion: Optional[bool] = None
    sound: Optional[bool] = None


@router.post("/node/occupancy", dependencies=[Depends(require_node_key)])
def node_occupancy(p: NodeOccupancy, db: Session = Depends(get_db)):
    """The room module on the node (PIR + sound sensors) reports whether anyone is inside. Same effect as the legacy
    MQTT topic site/{code}/occupancy/status: it updates Door.occupied."""
    door = db.query(models.Door).filter(models.Door.code == p.door_code).first()
    if door is None:
        raise HTTPException(status_code=404, detail="Unknown door")
    door.occupied = bool(p.occupied)
    db.commit()
    return {"ok": True, "occupied": door.occupied}


class NodeLockState(BaseModel):
    door_code: str = Field(min_length=1, max_length=50)
    locked: bool
    observed_at: Optional[datetime.datetime] = None    # when the node read the relay (stale reports are ignored)
    rejected: bool = False                            # the node refused the last admin command


@router.post("/node/lock_state", dependencies=[Depends(require_node_key)])
def node_lock_state(p: NodeLockState, db: Session = Depends(get_db)):
    """The node reports that the relay really opened/closed the lock, so the dashboard's Locked/Unlocked follows
    the physical door (including the automatic re-lock after a grant and the room module securing it)."""
    door = db.query(models.Door).filter(models.Door.code == p.door_code).first()
    if door is None:
        raise HTTPException(status_code=404, detail="Unknown door")
    if p.rejected:
        door_command_service.reject(db, door)
        door.last_seen = datetime.datetime.utcnow()
        outcome = "rejected"
    else:
        outcome = door_command_service.apply_node_state(db, door, bool(p.locked), p.observed_at)
    db.commit()
    return {"ok": True, "locked": door.locked, "outcome": outcome, "pending": door.pending_command}


@router.get("/node/templates", dependencies=[Depends(require_node_key)])
def node_templates(known_etag: Optional[str] = None, db: Session = Depends(get_db)):
    """Template cache for door nodes (local matching). Node-key protected; send over HTTPS in production.
    Pass `known_etag` to get `{unchanged: true}` when nothing changed."""
    snap = face_service.template_snapshot(db)
    if known_etag and known_etag == snap["etag"]:
        return {"etag": snap["etag"], "unchanged": True}
    return snap


@router.get("/node/profiles/{user_id}/photo", dependencies=[Depends(require_node_key)])
def node_profile_photo(user_id: int):
    """The single enrollment photo (JPEG) for a door node's profile folder. Node key only; 404 if none stored."""
    from fastapi.responses import Response
    data = face_profiles.read_photo(user_id)
    if data is None:
        raise HTTPException(status_code=404, detail="No profile photo")
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/node/ack", dependencies=[Depends(require_node_key)])
def node_ack(payload: NodeAckIn, db: Session = Depends(get_db)):
    door = db.query(models.Door).filter(models.Door.code == payload.door_code).first()
    if door is None:
        raise HTTPException(status_code=404, detail="Unknown door")
    if not face_service.confirm_physical(db, door, payload.event_id, payload.unlocked):
        raise HTTPException(status_code=409, detail="Event not found, not a face event, or already confirmed")
    return {"ok": True}
