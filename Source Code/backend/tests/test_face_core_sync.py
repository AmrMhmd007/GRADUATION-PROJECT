"""The enrollment (backend) and door (Raspberry Pi) embedding code must be the same file."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_backend_and_pi_core_are_byte_identical():
    a = (ROOT / "face_node" / "aiu_face_core.py").read_bytes()
    b = (ROOT / "backend" / "app" / "services" / "aiu_face_core.py").read_bytes()
    assert a == b, "run: python face_node/sync_core.py"
