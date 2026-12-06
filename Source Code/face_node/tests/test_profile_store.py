import json
import os

import pytest

from backend_client import BackendError
from profile_store import ProfileStore, valid_folder

KEY = "k" * 40
JPEG = b"\xff\xd8\xff\xe0" + b"fake-jpeg-bytes" * 20


def prof(uid, name, enrolled=False, tag=None, role="instructor", folder=None):
    return {"user_id": uid, "folder": name if folder is None else folder, "name": name, "role": role, "enrolled": enrolled, "photo_tag": tag}


@pytest.fixture
def ps(tmp_path):
    return ProfileStore(str(tmp_path / "profiles"), KEY)


def test_folder_is_named_after_the_user_and_created_before_enrolment(ps, tmp_path):
    st = ps.sync([prof(7, "mohamedtarek")], lambda uid: JPEG)
    d = tmp_path / "profiles" / "mohamedtarek"
    assert st["created"] == 1 and json.loads((d / "profile.json").read_text())["name"] == "mohamedtarek"
    assert "code" not in json.loads((d / "profile.json").read_text())
    assert not (d / "photo.enc").exists()


def test_arabic_names_work(ps, tmp_path):
    ps.sync([prof(9, "محمد_طارق")], lambda uid: JPEG)
    assert os.listdir(tmp_path / "profiles") == ["محمد_طارق"]


def test_photo_is_downloaded_encrypted_and_only_refetched_on_change(ps, tmp_path):
    calls = []
    def fetch(uid): calls.append(uid); return JPEG
    ps.sync([prof(7, "Hana", True, "t1")], fetch)
    raw = (tmp_path / "profiles" / "Hana" / "photo.enc").read_bytes()
    assert JPEG not in raw and not raw.startswith(b"\xff\xd8") and ps.read_photo("Hana") == JPEG
    ps.sync([prof(7, "Hana", True, "t1")], fetch)
    assert calls == [7]
    ps.sync([prof(7, "Hana", True, "t2")], fetch)
    assert calls == [7, 7]
    if os.name == "posix":
        assert oct((tmp_path / "profiles" / "Hana" / "photo.enc").stat().st_mode & 0o777) == oct(0o600)


def test_photo_removed_when_revoked_and_folder_removed_when_person_gone(ps, tmp_path):
    ps.sync([prof(7, "Hana", True, "t1"), prof(8, "Omar")], lambda uid: JPEG)
    ps.sync([prof(7, "Hana", False, None), prof(8, "Omar")], lambda uid: JPEG)
    assert not (tmp_path / "profiles" / "Hana" / "photo.enc").exists() and ps.read_photo("Hana") is None
    st = ps.sync([prof(7, "Hana")], lambda uid: JPEG)
    assert st["removed"] == 1 and not (tmp_path / "profiles" / "Omar").exists()


def test_rename_moves_the_folder_and_never_mixes_people(ps, tmp_path):
    ps.sync([prof(7, "Hana", True, "t1")], lambda uid: JPEG)
    ps.sync([prof(7, "Hana2", True, "t1"), prof(8, "Hana")], lambda uid: JPEG)       # 7 renamed, 8 takes the old name
    names = sorted(os.listdir(tmp_path / "profiles"))
    assert names == ["Hana", "Hana2"]
    assert json.loads((tmp_path / "profiles" / "Hana" / "profile.json").read_text())["user_id"] == 8
    assert ps.read_photo("Hana") is None                                              # 7's photo did not leak to 8
    assert ps.read_photo("Hana2") == JPEG


def test_failed_photo_download_is_retried_next_time(ps, tmp_path):
    def boom(uid): raise BackendError("down")
    ps.sync([prof(7, "Hana", True, "t1")], boom)
    assert not (tmp_path / "profiles" / "Hana" / "photo.enc").exists()
    ps.sync([prof(7, "Hana", True, "t1")], lambda uid: JPEG)
    assert ps.read_photo("Hana") == JPEG


def test_hostile_names_never_become_paths_and_foreign_dirs_survive(ps, tmp_path):
    (tmp_path / "profiles").mkdir()
    keep = tmp_path / "profiles" / "my-notes"; keep.mkdir(); (keep / "a.txt").write_text("x")
    ps.sync([prof(1, "x", folder="../../etc"), prof(2, "y", folder="a/b"), prof(3, "z", folder=".hidden"),
             prof(4, "w", folder="a\\b"), prof(5, "v", folder=""), prof(6, "ok", folder="Ok Name"), prof(7, "dup", folder="Ok Name")],
            lambda u: JPEG)
    assert sorted(os.listdir(tmp_path / "profiles")) == ["Ok Name", "my-notes"]
    assert (keep / "a.txt").exists() and not (tmp_path / "etc").exists()
    ps.sync([], lambda u: JPEG)                                                        # our folder goes, foreign one stays
    assert os.listdir(tmp_path / "profiles") == ["my-notes"]


def test_valid_folder_rules():
    for ok in ("Hana", "Dr. Hana", "محمد", "a-b_c"):
        assert valid_folder(ok)
    for bad in ("", ".", "..", ".x", "a/b", "a\\b", "x\x00y", " lead", "trail ", "z" * 61, None, 5):
        assert not valid_folder(bad)
