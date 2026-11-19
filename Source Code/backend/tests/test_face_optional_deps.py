"""The base backend must start (and report face enrollment UNAVAILABLE) without numpy/dlib/Pillow."""
import subprocess
import sys
import textwrap
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent


def test_backend_imports_without_face_packages():
    code = textwrap.dedent("""
        import sys
        class Block:
            def find_spec(self, name, path=None, target=None):
                if name.split('.')[0] in ('numpy', 'dlib', 'face_recognition_models', 'PIL'):
                    raise ImportError('blocked ' + name)
        sys.meta_path.insert(0, Block())
        import os
        os.environ['DATABASE_URL'] = 'sqlite:///:memory:'
        os.environ['DISABLE_MQTT'] = 'true'
        import app.main
        from app.services import face_embedding
        assert face_embedding.real_enrollment_available() is False
        print('OK')
    """)
    r = subprocess.run([sys.executable, "-c", code], cwd=BACKEND, capture_output=True, text=True,
                       env={**__import__("os").environ, "PYTHONDONTWRITEBYTECODE": "1"})
    assert r.returncode == 0 and "OK" in r.stdout, r.stderr[-800:]
