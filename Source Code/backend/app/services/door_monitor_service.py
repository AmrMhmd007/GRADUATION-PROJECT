"""Live door monitor: status events + an on-demand camera relay. IN MEMORY ONLY.

Privacy design (nothing here touches the database or disk):
- The node sends camera frames ONLY while an admin is watching (watch is renewed by the open page every
  few seconds and expires by itself after WATCH_TTL; opening the page alone sends nothing).
- Only the single newest frame per door is kept (overwritten), served only to an unrestricted admin,
  and treated as absent after FRAME_MAX_AGE seconds.
- Starting a watch session is written to the audit log by the router (who, which door, when).
- Kill switch: DOOR_LIVE_VIEW_ENABLED=false on the backend, or AIU_LIVE_VIEW=off on the Pi.
"""
from __future__ import annotations

import collections
import threading
import time

WATCH_TTL = 30.0          # seconds a watch lasts after the last renewal
ARM_TTL = 15.0            # auto mode: stays armed this long after the last page poll
AUTO_WATCH = 60.0         # a detected face starts a watch of this length (auto mode)
FRAME_MAX_AGE = 6.0
MAX_EVENTS = 60
MAX_FRAME_BYTES = 300_000

_lock = threading.Lock()
_doors: dict[str, dict] = {}


def _d(code: str) -> dict:
    return _doors.setdefault(code, {"events": collections.deque(maxlen=MAX_EVENTS), "watch_until": 0.0, "armed_until": 0.0,
                                    "frame": None, "frame_at": 0.0, "node_seen": 0.0, "seq": 0, "watch_started": False, "unlock_until": 0.0, "lock_until": 0.0})


def reset() -> None:  # tests
    with _lock:
        _doors.clear()


def add_event(code: str, kind: str, text: str = "", now: float | None = None) -> None:
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        d["seq"] += 1
        d["events"].append({"seq": d["seq"], "at": now, "kind": str(kind)[:30], "text": str(text)[:160]})
        if kind == "face_detected" and d["armed_until"] > now:
            d["watch_until"] = max(d["watch_until"], now + AUTO_WATCH)   # auto camera: open as soon as a face shows


def node_poll(code: str, now: float | None = None) -> bool:
    """Called by the node on each cycle. Returns True when it should send frames."""
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        d["node_seen"] = now
        return d["watch_until"] > now


def watch(code: str, now: float | None = None) -> bool:
    """Renew a watch. Returns True when this started a new session (audit it once)."""
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        started = d["watch_until"] <= now
        d["watch_until"] = now + WATCH_TTL
        return started


def stop(code: str) -> None:
    with _lock:
        d = _d(code)
        d["watch_until"] = 0.0
        d["frame"] = None


def arm(code: str, now: float | None = None) -> None:
    now = now if now is not None else time.time()
    with _lock:
        _d(code)["armed_until"] = now + ARM_TTL


def disarm(code: str) -> None:
    with _lock:
        _d(code)["armed_until"] = 0.0


def put_frame(code: str, jpeg: bytes, now: float | None = None) -> bool:
    """Stores the newest frame only if someone is watching; otherwise the frame is dropped."""
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        if d["watch_until"] <= now:
            return False
        d["frame"], d["frame_at"] = bytes(jpeg), now
        return True


def get_frame(code: str, now: float | None = None):
    now = now if now is not None else time.time()
    with _lock:
        d = _doors.get(code)
        if not d or d["frame"] is None or now - d["frame_at"] > FRAME_MAX_AGE or d["watch_until"] <= now:
            return None
        return d["frame"]


def snapshot(code: str, since: int = 0, now: float | None = None) -> dict:
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        return {"node_online": now - d["node_seen"] < 8 if d["node_seen"] else False,
                "node_last_seen_seconds": round(now - d["node_seen"], 1) if d["node_seen"] else None,
                "watching": d["watch_until"] > now, "armed": d["armed_until"] > now,
                "has_frame": d["frame"] is not None and now - d["frame_at"] <= FRAME_MAX_AGE,
                "seq": d["seq"],
                "events": [e for e in d["events"] if e["seq"] > since][-MAX_EVENTS:]}


UNLOCK_TTL = 60.0         # an admin's "let in" is valid this long; the node consumes it once


def request_watch(code: str, seconds: float = AUTO_WATCH, now: float | None = None) -> None:
    """A door request opens the camera feed for the admin without anyone clicking Live camera."""
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        d["watch_until"] = max(d["watch_until"], now + seconds)


def approve_unlock(code: str, now: float | None = None) -> None:
    now = now if now is not None else time.time()
    with _lock:
        _d(code)["unlock_until"] = now + UNLOCK_TTL


def take_unlock(code: str, now: float | None = None) -> bool:
    """True exactly once per approval (and only while it is still fresh)."""
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        if d["unlock_until"] > now:
            d["unlock_until"] = 0.0
            return True
        return False


def request_lock(code: str, now: float | None = None) -> None:
    """Admin pressed Lock: the node secures the door at its next poll (only while still fresh)."""
    now = now if now is not None else time.time()
    with _lock:
        _d(code)["lock_until"] = now + UNLOCK_TTL


def take_lock(code: str, now: float | None = None) -> bool:
    now = now if now is not None else time.time()
    with _lock:
        d = _d(code)
        if d.get("lock_until", 0.0) > now:
            d["lock_until"] = 0.0
            return True
        return False
