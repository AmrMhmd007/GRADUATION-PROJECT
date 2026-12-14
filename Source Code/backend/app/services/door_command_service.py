"""Admin Lock/Unlock as a two-step command.

`Door.locked` is the PHYSICAL state and is only ever written from something the node reported (heartbeat, lock_state,
a face/MQTT acknowledgment). An admin command only sets `pending_command`; the door is shown as Locked/Unlocked once
the node confirms, and as "not confirmed" if it never does (timeout / node offline / rejected)."""
from __future__ import annotations

import datetime
from typing import Optional

from .. import models
from ..config import settings


def _now() -> datetime.datetime:
    return datetime.datetime.utcnow()


def _naive(t: Optional[datetime.datetime]) -> Optional[datetime.datetime]:
    if t is not None and t.tzinfo is not None:
        t = t.astimezone(datetime.timezone.utc).replace(tzinfo=None)
    return t


def issue(db, door: models.Door, action: str, now: Optional[datetime.datetime] = None) -> None:
    """Records that `action` was sent. The physical state (door.locked) is NOT touched."""
    door.pending_command = action
    door.pending_since = now or _now()
    door.last_command = action
    door.last_command_result = None
    door.last_command_at = door.pending_since


def _finish(door: models.Door, result: str, now: datetime.datetime) -> None:
    door.last_command = door.pending_command
    door.last_command_result = result
    door.last_command_at = now
    door.pending_command = None
    door.pending_since = None


def apply_node_state(db, door: models.Door, locked: bool, observed_at: Optional[datetime.datetime] = None,
                     now: Optional[datetime.datetime] = None) -> str:
    """A node reported the relay's real state. Returns what happened: 'stale' (older than what we already hold,
    ignored), 'confirmed' (matched the pending command), or 'updated'. Reporting the same state twice is harmless."""
    now = now or _now()
    observed = min(_naive(observed_at) or now, now)       # a node clock running ahead can't outrank real time
    if door.lock_state_at is not None and observed < door.lock_state_at:
        return "stale"
    door.locked = bool(locked)
    door.lock_state_at = observed
    door.last_seen = now
    if door.pending_command:
        wanted_locked = door.pending_command == "lock"
        if bool(locked) == wanted_locked and (door.pending_since is None or observed >= door.pending_since):
            _finish(door, "confirmed", now)
            return "confirmed"
    return "updated"


def reject(db, door: models.Door, now: Optional[datetime.datetime] = None) -> bool:
    """The node refused the command (e.g. relay fault, maintenance). The physical state is unchanged."""
    if not door.pending_command:
        return False
    _finish(door, "rejected", now or _now())
    return True


def expire(db, door: models.Door, now: Optional[datetime.datetime] = None) -> bool:
    """Gives up on a command nobody confirmed in time. Returns True if it changed the door."""
    if not door.pending_command or door.pending_since is None:
        return False
    now = now or _now()
    if (now - door.pending_since).total_seconds() < settings.DOOR_COMMAND_TIMEOUT_SECONDS:
        return False
    _finish(door, "timeout" if door.online else "node_offline", now)
    return True


def expire_all(db, now: Optional[datetime.datetime] = None) -> int:
    n = 0
    for door in db.query(models.Door).filter(models.Door.pending_command.isnot(None)).all():
        if expire(db, door, now):
            n += 1
    if n:
        db.commit()
    return n


def handle_lock_status(db, door: models.Door, raw: str) -> str:
    """MQTT `site/{code}/lock/status`: 'locked' | 'unlocked' | 'rejected' or JSON {locked, rejected, at}."""
    import json
    text = (raw or "").strip()
    observed = None
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            if data.get("at"):
                observed = datetime.datetime.fromisoformat(str(data["at"]).replace("Z", "+00:00"))
            if data.get("rejected"):
                text = "rejected"
            elif "locked" in data:
                text = "locked" if data["locked"] else "unlocked"
    except Exception:
        text = text.lower()
    if text == "rejected":
        reject(db, door)
        return "rejected"
    if text in ("locked", "unlocked"):
        return apply_node_state(db, door, text == "locked", observed)
    return "ignored"
