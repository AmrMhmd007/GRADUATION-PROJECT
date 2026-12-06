"""A person at the door who is not allowed in right now (or is unknown) becomes a request for the admin.

The camera feed opens for the admin automatically (door_monitor_service.request_watch) and the request appears as an
alert with Live camera / Let in / Reject. Nothing opens the door by itself: only an admin's approval does, once."""
import datetime

from .. import models
from . import door_monitor_service as mon

UNKNOWN_TYPE = "unknown_face_request"
REQUEST_TYPE = "access_requested"
UNKNOWN_COOLDOWN = datetime.timedelta(seconds=60)


def raise_request(db, door: models.Door, user: models.User | None, now: datetime.datetime | None = None):
    """Creates (or returns the existing) pending request. `user` is None for a face the system does not know."""
    now = now or datetime.datetime.utcnow()
    q = db.query(models.Alert).filter(models.Alert.door_id == door.door_id, models.Alert.resolved.is_(False))
    if user is not None:
        pending = q.filter(models.Alert.type == REQUEST_TYPE, models.Alert.requested_by == user.user_id).first()
    else:
        pending = q.filter(models.Alert.type == UNKNOWN_TYPE, models.Alert.alert_time > now - UNKNOWN_COOLDOWN).first()
    mon.request_watch(door.code)
    if pending is not None:
        return pending
    alert = models.Alert(door_id=door.door_id, type=REQUEST_TYPE if user is not None else UNKNOWN_TYPE,
                         severity="WARNING", requested_by=user.user_id if user is not None else None, alert_time=now)
    db.add(alert)
    db.commit()
    db.refresh(alert)
    mon.add_event(door.code, "access_request", f"{user.name if user is not None else 'Unknown person'} is asking to enter")
    return alert


def pending_requests(db, door_id: int):
    return db.query(models.Alert).filter(models.Alert.door_id == door_id, models.Alert.resolved.is_(False),
                                         models.Alert.type.in_((REQUEST_TYPE, UNKNOWN_TYPE))).all()
