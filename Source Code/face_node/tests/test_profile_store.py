import json
import os

import pytest

from backend_client import BackendError
from profile_store import ProfileStore

KEY = "k" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"fake-jpeg-bytes" * 20


def prof(uid, name, enrolled=False, tag=None, role="instructor", code=None):
    return {"user_id": uid, "code": code or f"TA-{uid:05d}", "name": name, "role": role, "enrolled": enrolled, "photo_tag": tag}


@pytest.fixture
def ps(tmp_path):
    return ProfileStore(str(tmp_path / "profiles"), KEY)


def test_folder_created_for_new_account_before_enrolment(ps, tmp_path):
    st = ps.sync([prof(7, "Dr Hana")], lambda uid: JPEG)
    d = tmp_path / "profiles" / "TA-00007"
    assert st["created"] == 1 and json.loads((d / "profile.json").read_text())["name"] == "Dr Hana"
    assert not (d / "photo.enc").exists()


def test_photo_is_downloaded_encrypted_and_only_refetched_on_change(ps, tmp_path):
    calls = []
    def fetch(uid): calls.append(uid); return JPEG
    ps.sync([prof(7, "Hana", True, "t1")], fetch)
    raw = (tmp_path / "profiles" / "TA-00007" / "photo.enc").read_bytes()
    assert JPEG not in raw and not raw.startswith(b"\xff\xd8") and ps.read_photo("TA-00007") == JPEG
    ps.sync([prof(7, "Hana", True, "t1")], fetch)
    assert calls == [7]                                           # unchanged tag: no second download
    ps.sync([prof(7, "Hana", True, "t2")], fetch)
    assert calls == [7, 7]
    if os.name == "posix":
        assert oct((tmp_path / "profiles" / "TA-00007" / "photo.enc").stat().st_mode & 0o777) == oct(0o600)


def test_photo_removed_when_revoked_and_folder_removed_when_person_gone(ps, tmp_path):
    ps.sync([prof(7, "Hana", True, "t1"), prof(8, "Omar")], lambda uid: JPEG)
    ps.sync([prof(7, "Hana", False, None), prof(8, "Omar")], lambda uid: JPEG)
    assert not (tmp_path / "profiles" / "TA-00007" / "photo.enc").exists() and ps.read_photo("TA-00007") is None
    st = ps.sync([prof(7, "Hana")], lambda uid: JPEG)
    assert st["removed"] == 1 and not (tmp_path / "profiles" / "TA-00008").exists()


def test_failed_photo_download_is_retried_next_time(ps, tmp_path):
    def boom(uid): raise BackendError("down")
    ps.sync([prof(7, "Hana", True, "t1")], boom)
    assert not (tmp_path / "profiles" / "TA-00007" / "photo.enc").exists()
    ps.sync([prof(7, "Hana", True, "t1")], lambda uid: JPEG)
    assert ps.read_photo("TA-00007") == JPEG


def test_hostile_codes_never_become_paths_and_foreign_dirs_survive(ps, tmp_path):
    (tmp_path / "profiles").mkdir()
    keep = tmp_path / "profiles" / "notes"; keep.mkdir()
    ps.sync([prof(1, "x", code="../../etc"), prof(2, "y", code="TA-1"), prof(3, "z", code="ta-00003"), prof(4, "ok")], lambda u: JPEG)
    names = sorted(os.listdir(tmp_path / "profiles"))
    assert names == ["TA-00004", "notes"] and keep.exists() and not (tmp_path / "etc").exists()
