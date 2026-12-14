"""
Face-based door access (backend-authoritative).

Pipeline: door-node camera -> node-side embedding + liveness -> THIS service
(match -> identity -> evaluate_door_authorization -> GRANT/DENY) -> AccessEvent
(method="face") -> AuditLog. A schedule alone never reaches GRANT here: a face
must match an ENROLLED template AND the existing WHO/WHEN evaluation must
pass. Every failure path (no match, ambiguous, low quality, liveness fail,
revoked/inactive user, unauthorized, node fault) resolves to DENY or
UNAVAILABLE - never GRANT. UNAVAILABLE (node/camera fault) is NOT a denial of
the person and NOT a grant: no AccessEvent decision is fabricated.

Templates are Fernet-encrypted (crypto.py) and only decrypted in-process to
compare; they are never returned by any schema.
"""
from __future__ import annotations

import datetime
import json
import math

from .. import crypto, models
from ..config import settings
from . import access_authorization_service as authz
from . import audit_service, door_access_requests, emergency_override_service

EVIDENCE_SOURCE_FACE = "face_door_node"
DLIB_MODEL_VERSION = "dlib-resnet-v1-128d"  # must equal aiu_face_core.MODEL_VERSION (asserted in tests)


def _norm(v):
    n = math.sqrt(sum(x * x for x in v))
    if n == 0:
        raise ValueError("embedding has zero magnitude")
    return [x / n for x in v]


def validate_embedding(embedding) -> list[float]:
    if not isinstance(embedding, (list, tuple)) or not (8 <= len(embedding) <= 4096):
        raise ValueError("embedding must be a numeric vector of length 8-4096")
    try:
        vec = [float(x) for x in embedding]
    except (TypeError, ValueError):
        raise ValueError("embedding must contain only numbers")
    if any(math.isnan(x) or math.isinf(x) for x in vec):
        raise ValueError("embedding contains non-finite values")
    return _norm(vec)


def cosine(a, b) -> float:
    return sum(x * y for x, y in zip(a, b))


def active_face(db, user_id: int):
    return (db.query(models.FaceCredential)
            .filter(models.FaceCredential.user_id == user_id, models.FaceCredential.status == "ENROLLED")
            .order_by(models.FaceCredential.face_id.desc()).first())


def face_status(db, user_id: int) -> dict:
    """Metadata only - never the template."""
    f = active_face(db, user_id)
    if f is None:
        last = (db.query(models.FaceCredential).filter(models.FaceCredential.user_id == user_id)
                .order_by(models.FaceCredential.face_id.desc()).first())
        return {"user_id": user_id, "status": "REVOKED" if last and last.status == "REVOKED" else
                ("DISABLED" if last and last.status == "DISABLED" else "NOT_ENROLLED"),
                "enrolled_at": None, "model_version": None, "quality_score": None,
                "liveness_passed": None, "source": None}
    return {"user_id": user_id, "status": "ENROLLED", "enrolled_at": f.enrolled_at,
            "model_version": f.model_version, "quality_score": f.quality_score,
            "liveness_passed": f.liveness_passed, "source": f.enrolled_source}


def enroll(db, user: models.User, *, embedding, quality: float, liveness_passed: bool | None,
           model_version: str | None, source: str, actor: models.User,
           trusted_pipeline: bool = False, liveness_attested: bool = False) -> models.FaceCredential:
    """Quality-gated enrollment. Re-enrollment supersedes (REVOKES) the
    previous ENROLLED row rather than overwriting it.

    Defence in depth: a REAL credential may only be created by a trusted
    server-side pipeline (which passes trusted_pipeline=True). No such
    pipeline exists yet, so every current caller can only create SIMULATED
    rows, whatever its input says.

    `liveness_attested` (trusted pipeline only): the server-side enrollment
    pipeline cannot run real anti-spoofing on a single still image, so instead
    of FAKING liveness_passed=True it records liveness as NOT checked and
    relies on the authenticated session. Door-time liveness is unaffected."""
    if source not in ("REAL", "SIMULATED"):
        raise ValueError("source must be REAL or SIMULATED")
    if source == "REAL" and not trusted_pipeline:
        raise PermissionError("REAL Face ID credentials can only be created by the trusted enrollment pipeline")
    if user.status != "active":
        raise ValueError("Account is not active")
    if quality is None or quality < settings.FACE_MIN_QUALITY:
        raise ValueError(f"Capture quality too low (need >= {settings.FACE_MIN_QUALITY})")
    if liveness_attested and not trusted_pipeline:
        raise PermissionError("liveness_attested is only valid for the trusted enrollment pipeline")
    if settings.FACE_REQUIRE_LIVENESS and liveness_passed is not True and not liveness_attested:
        raise ValueError("Liveness check did not pass")
    vec = validate_embedding(embedding)
    # One face, one account: refuse a face that already belongs to somebody else (same model, same dimension,
    # similarity at or above that model's match threshold).
    threshold, _margin = _thresholds_for(model_version)
    for other, tmpl, mv in _candidates(db):
        if other.user_id != user.user_id and mv == model_version and len(tmpl) == len(vec) and cosine(vec, tmpl) >= threshold:
            raise ValueError("This face is already registered to another account")
    now = datetime.datetime.utcnow()
    prev = active_face(db, user.user_id)
    if prev is not None:
        prev.status = "REVOKED"
        prev.revoked_at = now
        prev.revoked_by_id = actor.user_id
        prev.revoke_reason = "re-enrolled"
    row = models.FaceCredential(
        user_id=user.user_id, status="ENROLLED", template_enc=crypto.encrypt_blob(json.dumps(vec)),
        template_dim=len(vec), model_version=model_version, quality_score=quality,
        liveness_checked=liveness_passed is not None, liveness_passed=liveness_passed,
        enrolled_source=source, enrolled_by_id=actor.user_id,
    )
    db.add(row)
    db.flush()
    audit_service.log(db, actor, "face_reenroll" if prev else "face_enroll", "face_credential",
                      resource_id=row.face_id, resource_label=user.email,
                      description=f"Face ID {'re-enrolled' if prev else 'enrolled'} for {user.email} (source={source})")
    return row


def revoke(db, user: models.User, *, actor: models.User, reason: str | None, disable_only: bool = False) -> bool:
    f = active_face(db, user.user_id)
    if f is None:
        return False
    f.status = "DISABLED" if disable_only else "REVOKED"
    f.revoked_at = datetime.datetime.utcnow()
    f.revoked_by_id = actor.user_id
    f.revoke_reason = (reason or "")[:200] or None
    from . import face_profiles
    face_profiles.delete_photo(user.user_id)      # retention: the profile photo goes with the Face ID
    audit_service.log(db, actor, "face_disable" if disable_only else "face_revoke", "face_credential",
                      resource_id=f.face_id, resource_label=user.email,
                      description=f"Face ID {'disabled' if disable_only else 'revoked'} for {user.email}")
    return True


def _candidates(db):
    rows = (db.query(models.FaceCredential, models.User)
            .join(models.User, models.User.user_id == models.FaceCredential.user_id)
            .filter(models.FaceCredential.status == "ENROLLED").all())
    out = []
    for fc, u in rows:
        raw = crypto.decrypt_blob(fc.template_enc)
        if raw is None:
            continue  # unreadable template can never match
        if fc.enrolled_source != "REAL" and not settings.FACE_ALLOW_SIMULATED_AT_DOOR:
            continue  # production setting: self-supplied (SIMULATED) templates never open a door
        out.append((u, json.loads(raw), fc.model_version))
    return out


def _thresholds_for(model_version: str | None) -> tuple[float, float]:
    """(match threshold, ambiguity margin) for a template's model. Unknown/legacy/simulated
    templates keep the global values; the real dlib model has its own calibrated pair."""
    if model_version == DLIB_MODEL_VERSION:
        return settings.FACE_DLIB_MATCH_THRESHOLD, settings.FACE_DLIB_AMBIGUITY_MARGIN
    return settings.FACE_MATCH_THRESHOLD, settings.FACE_AMBIGUITY_MARGIN


def identify(db, probe: list[float], model_version: str | None = None):
    """Returns (user|None, best_score, reason). Ambiguity => no identity.

    Only templates of the same dimension are compared; when the node declares
    its model_version, only templates of that exact model are compared (an
    embedding from a different model is never matched against). The caller
    never supplies an identity: the user is derived solely from the match."""
    scored = sorted(((cosine(probe, t), u, mv) for u, t, mv in _candidates(db)
                     if len(t) == len(probe) and (model_version is None or mv == model_version)),
                    key=lambda x: -x[0])
    if not scored:
        return None, 0.0, "No enrolled faces"
    best, user, best_mv = scored[0]
    threshold, margin = _thresholds_for(best_mv)
    if best < threshold:
        return None, best, "No enrolled face matched"
    if len(scored) > 1 and best - scored[1][0] < margin and scored[1][1].user_id != user.user_id:
        return None, best, "Ambiguous match between enrolled faces"
    return user, best, "Matched"


def template_snapshot(db) -> dict:
    """Templates a door node may cache for LOCAL matching: REAL, ENROLLED, current-model credentials of
    ACTIVE users only. The backend still re-verifies every attempt, so a stale or tampered cache can
    never grant access by itself. `etag` changes whenever the set changes (enroll/revoke/disable/user status)."""
    import hashlib
    rows = (db.query(models.FaceCredential, models.User)
            .join(models.User, models.User.user_id == models.FaceCredential.user_id)
            .filter(models.FaceCredential.status == "ENROLLED", models.FaceCredential.enrolled_source == "REAL",
                    models.FaceCredential.model_version == DLIB_MODEL_VERSION, models.User.status == "active")
            .order_by(models.FaceCredential.face_id).all())
    out = []
    for fc, u in rows:
        raw = crypto.decrypt_blob(fc.template_enc)
        if raw is None:
            continue
        out.append({"face_id": fc.face_id, "user_id": u.user_id, "name": u.name, "embedding": json.loads(raw)})
    from . import face_profiles
    enrolled = {t["user_id"]: t["face_id"] for t in out}
    people = (db.query(models.User).filter(models.User.status == "active", models.User.role.in_(("doctor", "instructor")))
              .order_by(models.User.user_id).all())
    folders = face_profiles.folder_names(people)
    profiles = [{"user_id": u.user_id, "folder": folders[u.user_id], "name": u.name, "role": u.role,
                 "enrolled": u.user_id in enrolled, "photo_tag": face_profiles.photo_tag(u.user_id) if u.user_id in enrolled else None}
                for u in people]
    etag = hashlib.sha256(json.dumps([[(t["face_id"], t["user_id"], t["name"]) for t in out],
                                      [(p["user_id"], p["folder"], p["name"], p["enrolled"], p["photo_tag"]) for p in profiles]]).encode()).hexdigest()[:32]
    match, margin = _thresholds_for(DLIB_MODEL_VERSION)
    return {"etag": etag, "model_version": DLIB_MODEL_VERSION, "match_threshold": match,
            "ambiguity_margin": margin, "templates": out, "profiles": profiles}


def _record(db, door, *, result, user, evidence, reason):
    ev = models.AccessEvent(door_id=door.door_id, credential_id=None, method="face", result=result,
                            user_id=user.user_id if user else None,
                            evidence_snapshot=json.dumps(evidence, default=str))
    db.add(ev)
    db.flush()
    audit_service.log(db, None, "face_access_" + result, "door", resource_id=door.door_id,
                      resource_label=door.code,
                      description=f"Face access {result.upper()} at {door.code}: {reason}",
                      result="success")
    return ev


def decide(db, door: models.Door, *, embedding, quality: float | None, liveness_passed: bool | None,
           node_status: str = "ok", node_id: str | None = None, now=None,
           model_version: str | None = None, claimed_user_id: int | None = None) -> dict:
    """Returns {decision: GRANT|DENY|UNAVAILABLE, reason, event_id, user_id}."""
    now = now or datetime.datetime.utcnow()
    base = {"face_door_node": True, "node_id": node_id, "node_status": node_status,
            "face_match_threshold": settings.FACE_MATCH_THRESHOLD, "node_model_version": model_version,
            "node_claimed_user_id": claimed_user_id}

    # Hardware/node failure: neither grant nor a verdict about the person.
    if node_status != "ok" or embedding is None:
        return {"decision": "UNAVAILABLE", "reason": "Door node could not produce a face verification "
                f"(node_status={node_status}) - no access decision made", "event_id": None, "user_id": None}

    def deny(reason, user=None, extra=None):
        ev = {"authorization_source": EVIDENCE_SOURCE_FACE, "authorized": False, "reason": reason,
              "face": {**base, "quality": quality, "liveness_passed": liveness_passed, **(extra or {})}}
        e = _record(db, door, result="denied", user=user, evidence=ev, reason=reason)
        db.commit()
        return {"decision": "DENY", "reason": reason, "event_id": e.event_id,
                "user_id": user.user_id if user else None}

    if quality is None or quality < settings.FACE_DOOR_MIN_QUALITY:
        return deny("Capture quality too low")
    try:
        probe = validate_embedding(embedding)
    except ValueError as exc:
        return deny(f"Invalid face data: {exc}")

    # Identify first, so a failed liveness check is still logged against the person it looked like (never granted).
    user, score, why = identify(db, probe, model_version)
    if settings.FACE_REQUIRE_LIVENESS and liveness_passed is not True:
        out = deny("Liveness check failed or not performed", user=user,
                   extra={"match_score": round(score, 4)} if user is not None else None)
        if user is not None and user.status == "active":
            # A known person whose blink could not be confirmed is never let in automatically, but the admin gets
            # the request with the live camera and can decide by looking at the person.
            door_access_requests.raise_request(db, door, user, now)
            out["request_sent"] = True
        return out
    if user is None:
        out = deny(why, extra={"match_score": round(score, 4)})
        if "ambiguous" not in (why or "").lower():           # a face nobody matches -> request for the admin
            door_access_requests.raise_request(db, door, None, now)
        return out
    # The node's local match is only a HINT. The backend's own match decides; a disagreement is a DENY
    # (never "trust the claim", never "switch to the other person").
    if claimed_user_id is not None and user.user_id != claimed_user_id:
        return deny("Identity claimed by the door node does not match the face", extra={"match_score": round(score, 4)})
    if user.status != "active":
        return deny("Account is not active", user=user, extra={"match_score": round(score, 4)})

    if user.role == "student":
        # Students never open the door: they are recorded as attending a lecture the assigned staff member opened.
        from . import attendance_service
        ev_base = {"face": {**base, "quality": quality, "liveness_passed": liveness_passed,
                            "match_score": round(score, 4), "identity_resolved": True}}
        return attendance_service.student_decision(
            db, door, user, now, ev_base,
            lambda result, reason, evidence: _record(db, door, result=result, user=user, evidence=evidence, reason=reason))

    evaluation = authz.evaluate_door_authorization(db, user, door, now=now)
    evidence = authz.build_authorization_evidence(evaluation, source=EVIDENCE_SOURCE_FACE)
    evidence["face"] = {**base, "quality": quality, "liveness_passed": liveness_passed,
                        "match_score": round(score, 4), "identity_resolved": True}
    ov = emergency_override_service.active_override_for_door(db, door.door_id)
    evidence["emergency_override_active"] = (
        {"override_id": ov.override_id, "action": ov.action, "reason": ov.reason, "expires_at": ov.expires_at}
        if ov else None)
    if not evaluation["authorized"]:
        evidence["reason"] = "Face verified but not authorized: " + evaluation["reason"]
        e = _record(db, door, result="denied", user=user, evidence=evidence, reason=evidence["reason"])
        db.commit()
        door_access_requests.raise_request(db, door, user, now)   # known person, not allowed now -> asks the admin
        return {"decision": "DENY", "reason": evidence["reason"], "event_id": e.event_id, "user_id": user.user_id,
                "request_sent": True}

    e = _record(db, door, result="granted", user=user, evidence=evidence,
                reason="Face verified + authorized + valid schedule/window")
    out = {"decision": "GRANT", "reason": "Face verified and authorized", "event_id": e.event_id,
           "user_id": user.user_id}
    # Assigned lecturer inside a course timetable window: start the lecture and keep the door open until it ends.
    if user.role in ("doctor", "instructor"):
        from . import attendance_service
        w = attendance_service.active_lecture_window(db, user, door, now)
        if w is not None:
            session, hold = attendance_service.open_session(db, door, user, w, now)
            out.update({"hold_seconds": hold, "session_id": session.session_id})
    db.commit()
    return out


def confirm_physical(db, door: models.Door, event_id: int, unlocked: bool) -> bool:
    """The door node reports whether it ACTUALLY unlocked. Only this sets
    door.locked=False for a face grant - a sent decision is not a physical
    action. Recorded on the original event's evidence (append-only note)."""
    e = db.get(models.AccessEvent, event_id)
    if e is None or e.door_id != door.door_id or e.method != "face":
        return False
    ev = json.loads(e.evidence_snapshot or "{}")
    if "physical_confirmation" in ev:
        return False
    ev["physical_confirmation"] = {"unlocked": bool(unlocked), "at": datetime.datetime.utcnow().isoformat() + "Z"}
    e.evidence_snapshot = json.dumps(ev, default=str)
    if e.result == "granted" and unlocked:
        from . import door_command_service
        door_command_service.apply_node_state(db, door, False)
    db.commit()
    return True
