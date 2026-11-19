"""Measure same-person vs different-person cosine similarity on YOUR captures to choose
FACE_DLIB_MATCH_THRESHOLD. Layout:  <dir>/<person>/<image>.jpg   (>=2 people, >=2 images each).

    python -m scripts.face_calibrate /path/to/captures

Prints genuine/impostor statistics and the lowest threshold that gives zero false accepts
on the supplied data. Images are read locally and never stored; only numbers are printed.
"""
import itertools
import pathlib
import sys

import numpy as np
from PIL import Image

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.services import aiu_face_core as core  # noqa: E402


def main(root: str) -> int:
    people = {}
    for pdir in sorted(p for p in pathlib.Path(root).iterdir() if p.is_dir()):
        vecs = []
        for f in sorted(pdir.glob("*")):
            if f.suffix.lower() not in (".jpg", ".jpeg", ".png"):
                continue
            try:
                img = np.asarray(Image.open(f).convert("RGB"), dtype=np.uint8)
                vecs.append(np.array(core.analyze_single_face(img, jitters=3).embedding))
            except Exception as exc:
                print(f"  skipped {pdir.name}/{f.name}: {getattr(exc, 'code', type(exc).__name__)}")
        if len(vecs) >= 2:
            people[pdir.name] = vecs
    if len(people) < 2:
        print("Need at least 2 people with >=2 usable images each.")
        return 1
    gen = [float(a @ b) for v in people.values() for a, b in itertools.combinations(v, 2)]
    imp = [float(a @ b) for (_, p), (_, q) in itertools.combinations(people.items(), 2) for a in p for b in q]
    print(f"people={len(people)} genuine pairs={len(gen)} impostor pairs={len(imp)}")
    print(f"genuine  cosine: min={min(gen):.3f} mean={np.mean(gen):.3f}")
    print(f"impostor cosine: max={max(imp):.3f} mean={np.mean(imp):.3f}")
    safe = max(imp) + 0.005
    print(f"zero false accepts on this data at threshold >= {safe:.3f}; "
          f"false rejects there: {sum(g < safe for g in gen)}/{len(gen)}")
    print("Pick a threshold with margin above the impostor max; collect many more samples before production.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]) if len(sys.argv) > 1 else 2)
