"""Copies the canonical aiu_face_core.py into the backend so both stay byte-identical."""
import pathlib
import shutil

here = pathlib.Path(__file__).resolve().parent
dst = here.parent / "backend" / "app" / "services" / "aiu_face_core.py"
shutil.copyfile(here / "aiu_face_core.py", dst)
print(f"copied -> {dst}")
