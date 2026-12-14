"""HTTP client for the backend's door-node endpoints. Fail-closed: anything other than a
well-formed 200 response is reported as an error, never as a decision."""
from __future__ import annotations

import requests

MODEL_VERSION_HEADER = None  # model version travels in the JSON body


class BackendError(Exception):
    """Network failure, timeout, auth failure, or malformed reply. NEVER treated as GRANT."""


class BackendClient:
    session_open = False

    def __init__(self, cfg, session=None):
        self.cfg = cfg
        self.http = session or requests.Session()
        self.http.headers.update({"X-Node-Key": cfg.node_key, "Accept": "application/json"})

    def _get(self, path: str, params: dict) -> dict:
        try:
            r = self.http.get(self.cfg.backend_url + path, params=params, timeout=self.cfg.request_timeout,
                              allow_redirects=False)
        except requests.exceptions.RequestException as exc:
            raise BackendError(f"backend unreachable ({type(exc).__name__})")
        if r.status_code in (401, 403):
            raise BackendError("backend rejected the node key")
        if r.status_code != 200:
            raise BackendError(f"backend returned HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError:
            raise BackendError("backend reply was not JSON")
        if not isinstance(data, dict):
            raise BackendError("backend reply had an unexpected shape")
        return data

    def fetch_templates(self, known_etag=None) -> dict:
        return self._get("/api/face/node/templates", {"known_etag": known_etag} if known_etag else {})

    def fetch_photo(self, user_id: int) -> bytes:
        try:
            r = self.http.get(f"{self.cfg.backend_url}/api/face/node/profiles/{int(user_id)}/photo",
                              timeout=self.cfg.request_timeout, allow_redirects=False)
        except requests.exceptions.RequestException as exc:
            raise BackendError(f"backend unreachable ({type(exc).__name__})")
        if r.status_code != 200 or not r.content.startswith(b"\xff\xd8"):
            raise BackendError(f"no photo (HTTP {r.status_code})")
        return r.content

    def _post(self, path: str, payload: dict) -> dict:
        try:
            r = self.http.post(self.cfg.backend_url + path, json=payload, timeout=self.cfg.request_timeout,
                               allow_redirects=False)
        except requests.exceptions.RequestException as exc:
            raise BackendError(f"backend unreachable ({type(exc).__name__})")
        if r.status_code in (401, 403):
            raise BackendError("backend rejected the node key")
        if r.status_code != 200:
            raise BackendError(f"backend returned HTTP {r.status_code}")
        try:
            data = r.json()
        except ValueError:
            raise BackendError("backend reply was not JSON")
        if not isinstance(data, dict):
            raise BackendError("backend reply had an unexpected shape")
        return data

    def verify(self, *, embedding, quality, liveness_passed, model_version, node_status="ok", claimed_user_id=None) -> dict:
        body = {"door_code": self.cfg.door_code, "node_id": self.cfg.node_id, "node_status": node_status}
        if embedding is not None:
            body.update(embedding=[float(x) for x in embedding], quality=float(quality),
                        liveness_passed=bool(liveness_passed), model_version=model_version)
            if claimed_user_id is not None:
                body["claimed_user_id"] = int(claimed_user_id)   # a HINT; the backend re-verifies the face
        data = self._post("/api/face/node/verify", body)
        decision = data.get("decision")
        if decision not in ("GRANT", "DENY", "UNAVAILABLE"):
            raise BackendError("backend reply had no valid decision")
        if decision == "GRANT" and not isinstance(data.get("event_id"), int):
            raise BackendError("GRANT without an event id is ignored")
        return data

    def report_node_fault(self, status: str) -> None:
        """Tell the backend the camera/verifier failed (decision is UNAVAILABLE, not a denial)."""
        try:
            self.verify(embedding=None, quality=None, liveness_passed=None, model_version=None, node_status=status)
        except BackendError:
            pass

    def ack(self, event_id: int, unlocked: bool) -> bool:
        try:
            self._post("/api/face/node/ack", {"door_code": self.cfg.door_code, "event_id": int(event_id), "unlocked": bool(unlocked)})
            return True
        except BackendError:
            return False

    # ---- live monitor (admin Door Monitor) -------------------------------------------------------
    def monitor(self, events, locked=None):
        """Heartbeat + events. Returns (stream, unlock, lock) = stream frames now? / admin approved one entry / admin pressed Lock;
        None = unreachable. `locked` (when known) is the relay's real state."""
        body = {"door_code": self.cfg.door_code, "events": events}
        if locked is not None:
            body["locked"] = bool(locked)
        try:
            data = self._post("/api/face/node/monitor", body)
        except BackendError:
            return None
        return bool(data.get("stream")), bool(data.get("unlock")), bool(data.get("lock"))

    def send_frame(self, jpeg: bytes) -> bool:
        try:
            r = self.http.post(self.cfg.backend_url + "/api/face/node/monitor/frame", params={"door_code": self.cfg.door_code},
                               data=jpeg, headers={"Content-Type": "image/jpeg"}, timeout=self.cfg.request_timeout,
                               allow_redirects=False)
            return r.status_code == 200
        except requests.exceptions.RequestException:
            return False

    def schedule(self):
        """(armed, reason) from the backend, or None when it cannot be reached (the node then keeps its last state)."""
        try:
            d = self._get("/api/face/node/schedule", {"door_code": self.cfg.door_code})
        except BackendError:
            return None
        self.session_open = bool(d.get("session_open"))
        return bool(d.get("armed")), str(d.get("reason", ""))[:120]

    def lock_state(self, locked: bool) -> None:
        """The relay really opened/closed: keep the dashboard's Locked/Unlocked in step with the physical lock."""
        import datetime
        self._post("/api/face/node/lock_state", {"door_code": self.cfg.door_code, "locked": bool(locked),
                                                 "observed_at": datetime.datetime.utcnow().isoformat()})

    def lock_rejected(self) -> None:
        """The relay could not carry out an admin command: the dashboard stops waiting and says so."""
        self._post("/api/face/node/lock_state", {"door_code": self.cfg.door_code, "locked": True, "rejected": True})

    def occupancy(self, occupied: bool, motion: bool = None, sound: bool = None) -> None:
        """Room module -> backend: is anyone inside? (Door.occupied). Raises BackendError on failure."""
        self._post("/api/face/node/occupancy", {"door_code": self.cfg.door_code, "occupied": bool(occupied),
                                                 "motion": motion, "sound": sound})
