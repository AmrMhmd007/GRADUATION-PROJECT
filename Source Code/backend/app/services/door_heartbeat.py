"""A door node that talks to the backend is alive: mark its door online and clear stale "offline" alerts.
Throttled so the 1 s node poll writes to the database at most every HEARTBEAT_EVERY seconds."""
import datetime

from .. import models

HEARTBEAT_EVERY = 8.0   # seconds; must stay well below DOOR_STALE_AFTER_SECONDS


def touch(db, door: models.Door, now: datetime.datetime | None = None) -> bool:
    now = now or datetime.datetime.utcnow()
    if getattr(door, "maintenance", False):          # switched off by an admin: talking is not a reason to come back
        door.last_seen = now
        db.commit()
        return False
    if door.online and door.last_seen and (now - door.last_seen).total_seconds() < HEARTBEAT_EVERY:
        return False
    door.online = True
    door.last_seen = now
    db.query(models.Alert).filter(models.Alert.door_id == door.door_id, models.Alert.type == "offline",
                                  models.Alert.resolved.is_(False)).update({"resolved": True}, synchronize_session=False)
    db.commit()
    return True


def resolve_access_requests(db, door_id: int, user_id: int) -> None:
    """The person got in: their pending "access requested" alert is answered."""
    db.query(models.Alert).filter(models.Alert.door_id == door_id, models.Alert.type == "access_requested",
                                  models.Alert.requested_by == user_id, models.Alert.resolved.is_(False)
                                  ).update({"resolved": True}, synchronize_session=False)
    db.commit()
