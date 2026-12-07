"""REAL Face ID: server-side image enrollment (trusted pipeline) and door recognition with real
dlib embeddings. Uses a real face photograph bundled with scikit-image (test-only dependency);
the whole module is skipped when dlib / scikit-image are not installed (pip install -r requirements-face.txt).
"""
import io
import json
import os
import tempfile

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("dlib")
pytest.importorskip("face_recognition_models")
skdata = pytest.importorskip("skimage.data")
from PIL import Image  # noqa: E402

from app import crypto, models, security  # noqa: E402
from app.config import settings  # noqa: E402
from app.services import aiu_face_core as core  # noqa: E402
from app.services import face_embedding, face_service  # noqa: E402

NODE = {"X-Node-Key": "node-secret"}
CONSENT = {"consent": "true", "consent_version": settings.FACE_CONSENT_VERSION}


@pytest.fixture(autouse=True)
def _real_face(monkeypatch):
    monkeypatch.setattr(settings, "FACE_NODE_API_KEY", "node-secret")
    monkeypatch.setattr(settings, "FACE_EMBEDDING_PROVIDER", "dlib")
    face_embedding.reset_rate_limits()
    yield
    face_embedding.reset_rate_limits()


# ----------------------------------------------------------------- helpers
def _astro() -> Image.Image:
    return Image.fromarray(skdata.astronaut())


def _png(img: Image.Image, fmt="JPEG", **kw) -> bytes:
    b = io.BytesIO()
    img.save(b, format=fmt, **kw)
    return b.getvalue()


@pytest.fixture(scope="module")
def face_img():
    return _astro().crop((90, 20, 330, 260)).resize((480, 480), Image.LANCZOS)


@pytest.fixture(scope="module")
def face_jpeg(face_img):
    return _png(face_img, "JPEG", quality=92)


def mk_user(db, name, role="doctor", status="active"):
    u = models.User(name=name, email=f"{name.lower()}@example.edu", role=role, status=status,
                    password_hash=security.hash_password("pw123456"))
    db.add(u); db.commit(); db.refresh(u)
    return u


def auth(client, name):
    r = client.post("/api/auth/login", json={"email": f"{name.lower()}@example.edu", "password": "pw123456"})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def mk_room(db, code="R1"):
    d = models.Door(code=code, name=f"Room {code}", building="B", fail_mode="secure", online=True, locked=True)
    db.add(d); db.flush()
    db.add(models.Zone(name=f"Room {code}", zone_type="CLASSROOM", door_id=d.door_id, floor="1", capacity=30))
    db.commit(); db.refresh(d)
    return d


def assign(db, door, user):
    db.add(models.DoorAssignment(door_id=door.door_id, instructor_id=user.user_id)); db.commit()


def post_image(client, headers, data, name="face.jpg", ctype="image/jpeg", extra=None):
    return client.post("/api/face/me/enroll-image", headers=headers,
                       files={"file": (name, data, ctype)}, data={**CONSENT, **(extra or {})})


def faces(db):
    return db.query(models.FaceCredential).all()


def verify(client, door, embedding, **kw):
    body = {"door_code": door.code, "embedding": embedding, "quality": 0.9, "liveness_passed": True,
            "model_version": core.MODEL_VERSION, **kw}
    return client.post("/api/face/node/verify", json=body, headers=NODE)


def embed_of(img: Image.Image, jitters=1):
    return core.analyze_single_face(np.asarray(img.convert("RGB"), dtype=np.uint8), jitters).embedding


# ----------------------------------------------------------------- enrollment
def test_real_enrollment_succeeds_and_binds_to_session_user(client, db_session, face_jpeg):
    u = mk_user(db_session, "Ann")
    other = mk_user(db_session, "Bob")
    r = post_image(client, auth(client, "Ann"), face_jpeg, extra={"user_id": str(other.user_id)})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "ENROLLED" and body["source"] == "REAL"
    assert body["model_version"] == core.MODEL_VERSION and body["quality_score"] >= settings.FACE_MIN_QUALITY
    assert "embedding" not in r.text and "template" not in r.text
    rows = faces(db_session)
    assert len(rows) == 1 and rows[0].user_id == u.user_id and rows[0].enrolled_by_id == u.user_id
    assert rows[0].template_dim == core.EMBEDDING_DIM and rows[0].liveness_checked is False
    assert [x.action for x in db_session.query(models.AuditLog).all() if x.action.startswith("face_")] \
        == ["face_enroll", "face_consent"]


def test_template_is_encrypted_at_rest_and_is_only_an_embedding(client, db_session, face_jpeg):
    mk_user(db_session, "Cy")
    assert post_image(client, auth(client, "Cy"), face_jpeg).status_code == 201
    row = faces(db_session)[0]
    assert row.template_enc.startswith("gAAAA")            # Fernet token, not JSON
    vec = json.loads(crypto.decrypt_blob(row.template_enc))
    assert len(vec) == core.EMBEDDING_DIM and abs(sum(x * x for x in vec) - 1.0) < 1e-6
    assert str(vec[0])[:8] not in row.template_enc


def test_no_original_image_retained(client, db_session, face_jpeg, monkeypatch):
    mk_user(db_session, "Di")
    watched = [tempfile.gettempdir(), os.getcwd(), str(models.__file__ and os.path.dirname(os.path.dirname(models.__file__)))]
    media = os.path.join(os.path.dirname(os.path.dirname(models.__file__)), "media")
    before = {d: sorted(os.listdir(d)) for d in watched + ([media] if os.path.isdir(media) else [])}
    opened_for_write = []
    real_open = open

    def spy(file, mode="r", *a, **k):
        if isinstance(file, (str, bytes, os.PathLike)) and any(c in mode for c in "wax+"):
            opened_for_write.append(str(file))
        return real_open(file, mode, *a, **k)
    monkeypatch.setattr("builtins.open", spy)
    assert post_image(client, auth(client, "Di"), face_jpeg).status_code == 201
    monkeypatch.undo()
    after = {d: sorted(os.listdir(d)) for d in before}
    new = {d: sorted(set(after[d]) - set(before[d])) for d in before}
    assert all(not v or all(n.startswith(("test_access_control", ".pytest")) or n.endswith(("-journal", ".db")) for n in v)
               for v in new.values()), new
    assert not [p for p in opened_for_write if p.lower().endswith((".jpg", ".jpeg", ".png", ".webp", ".bmp"))]
    # nothing in the credential row except the encrypted vector can contain image data
    row = faces(db_session)[0]
    assert len(row.template_enc) < 5000


def test_reenrollment_supersedes_previous_credential(client, db_session, face_jpeg):
    mk_user(db_session, "Eve")
    h = auth(client, "Eve")
    assert post_image(client, h, face_jpeg).status_code == 201
    assert post_image(client, h, face_jpeg).status_code == 201
    rows = sorted(faces(db_session), key=lambda f: f.face_id)
    assert [f.status for f in rows] == ["REVOKED", "ENROLLED"] and rows[0].revoke_reason == "re-enrolled"
    assert client.post("/api/face/me/revoke", json={}, headers=h).status_code == 200
    assert client.get("/api/face/me", headers=h).json()["status"] == "REVOKED"
    assert post_image(client, h, face_jpeg).status_code == 201          # can enrol again after revoke
    assert client.get("/api/face/me", headers=h).json()["status"] == "ENROLLED"


def test_no_face_detected(client, db_session):
    mk_user(db_session, "Fay")
    img = Image.fromarray(skdata.coffee()).resize((480, 480))
    r = post_image(client, auth(client, "Fay"), _png(img))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_face"
    assert faces(db_session) == []


def test_multiple_faces_rejected(client, db_session, face_img):
    mk_user(db_session, "Gus")
    two = Image.new("RGB", (960, 480)); two.paste(face_img, (0, 0)); two.paste(face_img, (480, 0))
    r = post_image(client, auth(client, "Gus"), _png(two))
    assert r.status_code == 422 and r.json()["detail"]["code"] == "multiple_faces"
    assert faces(db_session) == []


@pytest.mark.parametrize("name,make", [
    ("blurry", lambda im: im.filter(__import__("PIL.ImageFilter", fromlist=["x"]).GaussianBlur(8))),
    ("dark", lambda im: Image.fromarray((np.asarray(im, dtype=float) * 0.12).astype(np.uint8))),
    ("tiny_face", lambda im: _tiny(im)),
])
def test_poor_quality_rejected(client, db_session, face_img, name, make):
    mk_user(db_session, "Hal")
    r = post_image(client, auth(client, "Hal"), _png(make(face_img)))
    assert r.status_code == 422, (name, r.text)
    assert r.json()["detail"]["code"] in ("low_quality", "no_face")
    assert faces(db_session) == []


def _tiny(im):
    canvas = Image.new("RGB", (900, 900), (120, 120, 120))
    canvas.paste(im.resize((70, 70)), (400, 400))
    return canvas


def test_invalid_corrupt_and_wrong_format_images(client, db_session, face_jpeg, face_img):
    mk_user(db_session, "Ian")
    h = auth(client, "Ian")
    assert post_image(client, h, b"not an image at all").status_code == 415
    assert post_image(client, h, face_jpeg[: len(face_jpeg) // 3]).status_code in (415, 422)    # truncated JPEG
    assert post_image(client, h, b"\xff\xd8\xff" + b"\x00" * 500).status_code == 422               # JPEG magic, junk body
    assert post_image(client, h, b"").status_code in (400, 422)
    gif = _png(face_img.convert("P"), "GIF")
    assert post_image(client, h, gif, "x.jpg", "image/jpeg").status_code == 415                   # MIME/name lie
    assert post_image(client, h, _png(face_img, "WEBP"), "x.jpg", "image/jpeg").status_code == 415
    assert post_image(client, h, face_jpeg, "evil.exe", "application/octet-stream").status_code == 201  # content decides
    assert len(faces(db_session)) == 1


def test_oversized_image_rejected(client, db_session, face_jpeg, monkeypatch):
    mk_user(db_session, "Jo")
    monkeypatch.setattr(settings, "FACE_ENROLL_MAX_IMAGE_BYTES", 1000)
    r = post_image(client, auth(client, "Jo"), face_jpeg)
    assert r.status_code == 413 and faces(db_session) == []


def test_pixel_bomb_rejected(client, db_session, monkeypatch):
    mk_user(db_session, "Kim")
    monkeypatch.setattr(settings, "FACE_ENROLL_MAX_PIXELS", 10_000)
    big = _png(Image.new("RGB", (400, 400), (90, 90, 90)), "PNG")
    r = post_image(client, auth(client, "Kim"), big, "x.png", "image/png")
    assert r.status_code in (413, 422) and faces(db_session) == []


def test_unauthenticated_and_node_key_cannot_enroll(client, db_session, face_jpeg):
    r = client.post("/api/face/me/enroll-image", files={"file": ("a.jpg", face_jpeg, "image/jpeg")}, data=CONSENT)
    assert r.status_code in (401, 403)
    r = client.post("/api/face/me/enroll-image", headers=NODE, files={"file": ("a.jpg", face_jpeg, "image/jpeg")}, data=CONSENT)
    assert r.status_code in (401, 403)
    assert faces(db_session) == []


def test_consent_required_and_versioned(client, db_session, face_jpeg):
    mk_user(db_session, "Lee")
    h = auth(client, "Lee")
    files = {"file": ("a.jpg", face_jpeg, "image/jpeg")}
    assert client.post("/api/face/me/enroll-image", headers=h, files=files).status_code == 400
    assert client.post("/api/face/me/enroll-image", headers=h, files=files, data={"consent": "false", "consent_version": settings.FACE_CONSENT_VERSION}).status_code == 400
    assert client.post("/api/face/me/enroll-image", headers=h, files=files, data={"consent": "true", "consent_version": "old"}).status_code == 400
    assert faces(db_session) == []


def test_provider_none_disables_real_enrollment(client, db_session, face_jpeg, monkeypatch):
    mk_user(db_session, "Max")
    monkeypatch.setattr(settings, "FACE_EMBEDDING_PROVIDER", "none")
    h = auth(client, "Max")
    assert post_image(client, h, face_jpeg).status_code == 503
    caps = client.get("/api/face/capabilities", headers=h).json()
    assert caps["real_enrollment_available"] is False and caps["capture_status"] == "UNAVAILABLE"


def test_capabilities_report_real_enrollment(client, db_session):
    mk_user(db_session, "Ned")
    caps = client.get("/api/face/capabilities", headers=auth(client, "Ned")).json()
    assert caps["real_enrollment_available"] is True and caps["capture_status"] == "AVAILABLE"
    assert caps["embedding_model"] == core.MODEL_VERSION and caps["consent_version"] == settings.FACE_CONSENT_VERSION


def test_rate_limited(client, db_session, monkeypatch):
    mk_user(db_session, "Oz")
    monkeypatch.setattr(settings, "FACE_ENROLL_MAX_ATTEMPTS_PER_HOUR", 2)
    h = auth(client, "Oz")
    codes = [post_image(client, h, b"junk").status_code for _ in range(4)]
    assert codes[-1] == 429 and 429 not in codes[:2]


def test_legacy_client_embedding_path_still_cannot_make_real(client, db_session):
    mk_user(db_session, "Pat")
    r = client.post("/api/face/me/enroll", json={"embedding": [0.1] * 128, "quality": 0.9, "liveness_passed": True,
                                                   "source": "REAL"}, headers=auth(client, "Pat"))
    assert r.status_code == 403 and faces(db_session) == []


def test_service_still_refuses_real_without_trusted_pipeline_and_attestation(db_session):
    u = mk_user(db_session, "Quin")
    with pytest.raises(PermissionError):
        face_service.enroll(db_session, u, embedding=[0.1] * 128, quality=0.9, liveness_passed=None,
                            model_version="x", source="REAL", actor=u, liveness_attested=True)
    with pytest.raises(PermissionError):
        face_service.enroll(db_session, u, embedding=[0.1] * 128, quality=0.9, liveness_passed=True,
                            model_version="x", source="REAL", actor=u)


# ----------------------------------------------------------------- recognition
@pytest.fixture
def enrolled(client, db_session, face_jpeg):
    u = mk_user(db_session, "Rita")
    assert post_image(client, auth(client, "Rita"), face_jpeg).status_code == 201
    door = mk_room(db_session, "R1")
    assign(db_session, door, u)
    return u, door


def _variant(face_img):
    im = np.clip(np.asarray(face_img, dtype=float) * 0.85 + 12, 0, 255).astype(np.uint8)
    return Image.fromarray(im).rotate(3)


def test_correct_identity_grants_and_identity_is_derived_from_embedding(client, db_session, enrolled, face_img):
    u, door = enrolled
    r = verify(client, door, embed_of(_variant(face_img)))
    assert r.status_code == 200 and r.json()["decision"] == "GRANT", r.text
    assert r.json()["user_id"] == u.user_id
    ev = db_session.query(models.AccessEvent).order_by(models.AccessEvent.event_id.desc()).first()
    face = json.loads(ev.evidence_snapshot)["face"]
    assert face["match_score"] >= settings.FACE_DLIB_MATCH_THRESHOLD and "embedding" not in json.dumps(face)


def test_claimed_identity_is_ignored(client, db_session, enrolled):
    u, door = enrolled
    other = mk_user(db_session, "Sam"); assign(db_session, door, other)
    rng = np.random.default_rng(1)
    unit = (lambda v: (v / np.linalg.norm(v)).tolist())(rng.normal(size=128))
    r = client.post("/api/face/node/verify", headers=NODE, json={
        "door_code": door.code, "embedding": unit, "quality": 0.9, "liveness_passed": True,
        "model_version": core.MODEL_VERSION, "user_id": other.user_id, "email": other.email})
    assert r.json()["decision"] == "DENY" and r.json()["user_id"] is None


def test_unknown_identity_denied(client, db_session, enrolled):
    _, door = enrolled
    rng = np.random.default_rng(7)
    for _ in range(20):
        v = rng.normal(size=128); v = (v / np.linalg.norm(v)).tolist()
        assert verify(client, door, v).json()["decision"] == "DENY"


def test_different_real_person_embedding_denied_below_threshold(client, db_session, enrolled):
    """A vector with cosine 0.90 to the template (typical impostor level for dlib) must not match at 0.92."""
    u, door = enrolled
    tpl = np.array(json.loads(crypto.decrypt_blob(faces(db_session)[0].template_enc)))
    rng = np.random.default_rng(3)
    ortho = rng.normal(size=128); ortho -= ortho.dot(tpl) * tpl; ortho /= np.linalg.norm(ortho)
    for cos, expect in ((0.88, "DENY"), (0.90, "DENY"), (0.935, "GRANT"), (0.97, "GRANT")):
        probe = (cos * tpl + np.sqrt(1 - cos ** 2) * ortho).tolist()
        assert verify(client, door, probe).json()["decision"] == expect, cos


def test_ambiguous_match_between_two_people_denied(client, db_session, enrolled):
    u, door = enrolled
    tpl = np.array(json.loads(crypto.decrypt_blob(faces(db_session)[0].template_enc)))
    twin = mk_user(db_session, "Twin"); assign(db_session, door, twin)
    rng = np.random.default_rng(5)
    o = rng.normal(size=128); o -= o.dot(tpl) * tpl; o /= np.linalg.norm(o)
    near = (0.995 * tpl + np.sqrt(1 - 0.995 ** 2) * o)
    face_service.enroll(db_session, twin, embedding=near.tolist(), quality=0.9, liveness_passed=None,
                        model_version=core.MODEL_VERSION, source="REAL", actor=twin, trusted_pipeline=True,
                        liveness_attested=True)
    db_session.commit()
    r = verify(client, door, tpl.tolist()).json()
    assert r["decision"] == "DENY" and "Ambiguous" in r["reason"]


def test_invalid_embeddings_denied(client, db_session, enrolled):
    _, door = enrolled
    for bad in ([], [0.1] * 3, [0.0] * 128, [float("nan")] * 128 if False else ["a"] * 128, [0.1] * 5000, "x", {"a": 1}):
        r = verify(client, door, bad)
        assert r.status_code in (200, 422) and r.json().get("decision", "DENY") != "GRANT"


def test_poor_quality_and_failed_liveness_denied(client, db_session, enrolled, face_img):
    _, door = enrolled
    e = embed_of(_variant(face_img))
    assert verify(client, door, e, quality=0.2).json()["decision"] == "DENY"
    assert verify(client, door, e, quality=None).json()["decision"] == "DENY"
    assert verify(client, door, e, liveness_passed=False).json()["decision"] == "DENY"
    assert verify(client, door, e, liveness_passed=None).json()["decision"] == "DENY"
    assert verify(client, door, e).json()["decision"] == "GRANT"


def test_inactive_user_denied(client, db_session, enrolled, face_img):
    u, door = enrolled
    u.status = "inactive"; db_session.commit()
    r = verify(client, door, embed_of(_variant(face_img))).json()
    assert r["decision"] == "DENY" and "not active" in r["reason"]


def test_unauthorized_room_denied(client, db_session, enrolled, face_img):
    u, _ = enrolled
    other_door = mk_room(db_session, "R2")                       # Rita has no assignment here
    r = verify(client, other_door, embed_of(_variant(face_img))).json()
    assert r["decision"] == "DENY" and r["user_id"] == u.user_id


def test_revoked_credential_denied(client, db_session, enrolled, face_img):
    u, door = enrolled
    assert client.post("/api/face/me/revoke", json={}, headers=auth(client, "Rita")).status_code == 200
    assert verify(client, door, embed_of(_variant(face_img))).json()["decision"] == "DENY"


def test_node_authentication_failures(client, db_session, enrolled, face_img):
    _, door = enrolled
    body = {"door_code": door.code, "embedding": embed_of(_variant(face_img)), "quality": 0.9, "liveness_passed": True}
    assert client.post("/api/face/node/verify", json=body).status_code == 403
    assert client.post("/api/face/node/verify", json=body, headers={"X-Node-Key": "wrong"}).status_code == 403


def test_camera_failure_is_unavailable_not_grant(client, db_session, enrolled):
    _, door = enrolled
    r = client.post("/api/face/node/verify", headers=NODE, json={"door_code": door.code, "node_status": "camera_error"})
    assert r.json()["decision"] == "UNAVAILABLE"


def test_template_of_other_model_never_compared(client, db_session, enrolled, face_img):
    _, door = enrolled
    e = embed_of(_variant(face_img))
    assert verify(client, door, e, model_version="some-other-model").json()["decision"] == "DENY"


def test_simulated_templates_can_be_blocked_at_the_door(client, db_session, monkeypatch):
    u = mk_user(db_session, "Tess"); door = mk_room(db_session, "R3"); assign(db_session, door, u)
    vec = (np.ones(128) / np.sqrt(128)).tolist()
    face_service.enroll(db_session, u, embedding=vec, quality=0.9, liveness_passed=True, model_version="sim",
                        source="SIMULATED", actor=u); db_session.commit()
    body = {"door_code": "R3", "embedding": vec, "quality": 0.9, "liveness_passed": True}
    assert client.post("/api/face/node/verify", json=body, headers=NODE).json()["decision"] == "GRANT"
    monkeypatch.setattr(settings, "FACE_ALLOW_SIMULATED_AT_DOOR", False)
    assert client.post("/api/face/node/verify", json=body, headers=NODE).json()["decision"] == "DENY"


def test_no_raw_embedding_in_logs(client, db_session, enrolled, face_img, caplog):
    _, door = enrolled
    e = embed_of(_variant(face_img))
    with caplog.at_level("DEBUG"):
        verify(client, door, e)
    assert repr(e[0])[:9] not in caplog.text


def test_core_model_version_matches_service_constant():
    assert core.MODEL_VERSION == face_service.DLIB_MODEL_VERSION == face_embedding.MODEL_VERSION


# ----------------------------------------------------------------- door-node template sync + claimed identity
def _sync(client, **params):
    return client.get("/api/face/node/templates", params=params, headers=NODE)


def test_template_sync_requires_node_key(client, db_session, enrolled):
    assert client.get("/api/face/node/templates").status_code == 403
    assert client.get("/api/face/node/templates", headers={"X-Node-Key": "nope"}).status_code == 403
    u = mk_user(db_session, "Syncer")
    assert client.get("/api/face/node/templates", headers=auth(client, "Syncer")).status_code == 403   # a user token is not a node key


def test_template_sync_contents_etag_and_changes(client, db_session, enrolled, face_jpeg):
    u, door = enrolled
    snap = _sync(client).json()
    assert snap["model_version"] == core.MODEL_VERSION and snap["match_threshold"] == settings.FACE_DLIB_MATCH_THRESHOLD
    assert [t["user_id"] for t in snap["templates"]] == [u.user_id] and snap["templates"][0]["name"] == "Rita"
    assert len(snap["templates"][0]["embedding"]) == core.EMBEDDING_DIM
    assert _sync(client, known_etag=snap["etag"]).json() == {"etag": snap["etag"], "unchanged": True}
    # a second person enrols -> etag changes and the template appears
    mk_user(db_session, "Uma")
    assert post_image(client, auth(client, "Uma"), face_jpeg).status_code == 201
    snap2 = _sync(client, known_etag=snap["etag"]).json()
    assert snap2["etag"] != snap["etag"] and len(snap2["templates"]) == 2
    # revoke / deactivate -> removed from the cache source
    assert client.post("/api/face/me/revoke", json={}, headers=auth(client, "Uma")).status_code == 200
    u.status = "inactive"; db_session.commit()
    assert _sync(client).json()["templates"] == []


def test_template_sync_excludes_simulated(client, db_session):
    u = mk_user(db_session, "Simu")
    face_service.enroll(db_session, u, embedding=[0.1] * 128, quality=0.9, liveness_passed=True, model_version="x",
                        source="SIMULATED", actor=u); db_session.commit()
    assert _sync(client).json()["templates"] == []


def test_claimed_identity_matching_is_granted(client, db_session, enrolled, face_img):
    u, door = enrolled
    r = verify(client, door, embed_of(_variant(face_img)), claimed_user_id=u.user_id).json()
    assert r["decision"] == "GRANT" and r["user_id"] == u.user_id
    ev = db_session.query(models.AccessEvent).order_by(models.AccessEvent.event_id.desc()).first()
    assert json.loads(ev.evidence_snapshot)["face"]["node_claimed_user_id"] == u.user_id


def test_claim_for_a_different_person_is_denied(client, db_session, enrolled, face_img):
    u, door = enrolled
    other = mk_user(db_session, "Other"); assign(db_session, door, other)
    r = verify(client, door, embed_of(_variant(face_img)), claimed_user_id=other.user_id).json()
    assert r["decision"] == "DENY" and "claimed" in r["reason"] and r["user_id"] is None


def test_claim_cannot_open_the_door_without_a_matching_face(client, db_session, enrolled):
    u, door = enrolled
    rng = np.random.default_rng(11)
    v = rng.normal(size=128); v = (v / np.linalg.norm(v)).tolist()
    assert verify(client, door, v, claimed_user_id=u.user_id).json()["decision"] == "DENY"
    # claim only, no embedding: no decision is made (UNAVAILABLE), never a grant
    r = client.post("/api/face/node/verify", headers=NODE, json={"door_code": door.code, "claimed_user_id": u.user_id})
    assert r.json()["decision"] == "UNAVAILABLE"


def test_claimed_user_id_must_be_a_positive_integer(client, db_session, enrolled, face_img):
    _, door = enrolled
    for bad in (0, -3, "abc", 1.5):
        r = verify(client, door, embed_of(_variant(face_img)), claimed_user_id=bad)
        assert r.status_code == 422


# ----------------------------------------------------------------- profile code + single enrollment photo
from app.services import face_profiles  # noqa: E402


@pytest.fixture
def photo_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FACE_PROFILE_DIR", str(tmp_path / "profiles"))
    monkeypatch.setattr(settings, "FACE_STORE_ENROLLMENT_PHOTO", True)
    return tmp_path / "profiles"


def test_profile_folder_is_named_after_the_user_and_unique(client, db_session):
    a = mk_user(db_session, "Codey", role="instructor")
    b = mk_user(db_session, "Docky", role="doctor")
    names = face_profiles.folder_names([a, b])
    assert names == {a.user_id: "Codey", b.user_id: "Docky"}
    twin = models.User(name="codey", email="x@example.edu", role="doctor", status="active", password_hash="x")
    db_session.add(twin); db_session.commit(); db_session.refresh(twin)
    n2 = face_profiles.folder_names([a, b, twin])
    assert n2[a.user_id] == "Codey" and n2[twin.user_id] == f"codey-{twin.user_id}"       # case-insensitive filesystems
    assert face_profiles.slug("  Dr. Sara/../Ali  ") == "Dr_Sara_.._Ali" or "/" not in face_profiles.slug("  Dr. Sara/../Ali  ")
    assert face_profiles.slug("..") == "user" and face_profiles.slug("محمد طارق") == "محمد_طارق"
    assert "profile_code" not in client.get("/api/face/me", headers=auth(client, "Codey")).json()


def test_photo_is_not_stored_by_default(client, db_session, face_jpeg, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "FACE_PROFILE_DIR", str(tmp_path / "profiles"))
    u = mk_user(db_session, "Nophoto")
    assert post_image(client, auth(client, "Nophoto"), face_jpeg).status_code == 201
    assert face_profiles.read_photo(u.user_id) is None and not (tmp_path / "profiles").exists()


def test_single_enrollment_photo_is_encrypted_small_and_replaced(client, db_session, face_jpeg, photo_dir):
    u = mk_user(db_session, "Photo")
    h = auth(client, "Photo")
    assert post_image(client, h, face_jpeg).status_code == 201
    files = list(photo_dir.iterdir())
    assert [f.name for f in files] == [f"{u.user_id}.enc"]
    raw = files[0].read_bytes()
    assert not raw.startswith(b"\xff\xd8") and b"JFIF" not in raw and raw.startswith(b"gAAAA")      # Fernet token, not a JPEG
    img = Image.open(io.BytesIO(face_profiles.read_photo(u.user_id)))
    assert img.format == "JPEG" and max(img.size) <= face_profiles.THUMB_MAX and not img.getexif()
    assert oct(files[0].stat().st_mode & 0o777) == oct(0o600)
    tag1 = face_profiles.photo_tag(u.user_id)
    assert post_image(client, h, face_jpeg).status_code == 201           # re-enrol: replaced, still ONE file
    assert len(list(photo_dir.iterdir())) == 1 and face_profiles.photo_tag(u.user_id) is not None
    assert tag1 is not None


def test_photo_deleted_on_revoke_and_admin_disable(client, db_session, face_jpeg, photo_dir):
    u = mk_user(db_session, "Gone")
    admin = mk_user(db_session, "Boss", role="admin")
    assert post_image(client, auth(client, "Gone"), face_jpeg).status_code == 201
    assert face_profiles.read_photo(u.user_id) is not None
    assert client.post("/api/face/me/revoke", json={}, headers=auth(client, "Gone")).status_code == 200
    assert face_profiles.read_photo(u.user_id) is None
    assert post_image(client, auth(client, "Gone"), face_jpeg).status_code == 201
    r = client.post(f"/api/face/users/{u.user_id}/disable", json={"reason": "x"}, headers=auth(client, "Boss"))
    assert r.status_code == 200 and face_profiles.read_photo(u.user_id) is None


def test_failed_enrollment_stores_no_photo(client, db_session, photo_dir):
    u = mk_user(db_session, "Fail")
    img = Image.fromarray(skdata.coffee()).resize((480, 480))
    assert post_image(client, auth(client, "Fail"), _png(img)).status_code == 422
    assert face_profiles.read_photo(u.user_id) is None


def test_node_can_fetch_photo_only_with_node_key(client, db_session, face_jpeg, photo_dir):
    u = mk_user(db_session, "Fetch")
    assert post_image(client, auth(client, "Fetch"), face_jpeg).status_code == 201
    url = f"/api/face/node/profiles/{u.user_id}/photo"
    assert client.get(url).status_code == 403
    assert client.get(url, headers=auth(client, "Fetch")).status_code == 403
    r = client.get(url, headers=NODE)
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg" and r.content.startswith(b"\xff\xd8")
    assert client.get("/api/face/node/profiles/999999/photo", headers=NODE).status_code == 404


def test_snapshot_lists_profiles_for_new_accounts_before_enrolment(client, db_session, face_jpeg, photo_dir):
    snap0 = _sync(client).json()
    t = mk_user(db_session, "NewTA", role="instructor")
    mk_user(db_session, "AnAdmin", role="admin")
    mk_user(db_session, "Gone2", role="doctor", status="inactive")
    snap1 = _sync(client).json()
    assert snap1["etag"] != snap0["etag"]                                  # account creation changes the etag
    prof = {p["user_id"]: p for p in snap1["profiles"]}
    names = {p["name"] for p in snap1["profiles"]}
    assert "NewTA" in names and "AnAdmin" not in names and "Gone2" not in names       # staff only, active only
    assert prof[t.user_id]["folder"] == "NewTA" and prof[t.user_id]["enrolled"] is False and "code" not in prof[t.user_id]
    assert snap1["templates"] == []
    assert post_image(client, auth(client, "NewTA"), face_jpeg).status_code == 201
    snap2 = _sync(client).json()
    p = next(x for x in snap2["profiles"] if x["user_id"] == t.user_id)
    assert p["enrolled"] is True and p["photo_tag"] and snap2["etag"] != snap1["etag"]
    assert "/9j/" not in json.dumps(snap2) and len(snap2["templates"]) == 1        # no image bytes ride along in the sync reply
