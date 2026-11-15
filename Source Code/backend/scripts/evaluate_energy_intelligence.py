"""Run the Phase 3B energy-intelligence evaluation on the SIMULATED scenarios.

    python -m scripts.evaluate_energy_intelligence [output.json]

Writes app/data/energy_evaluation_results.json (served by the API, with a staleness check against the
simulator digests) and, if a path is given, a copy there. Deterministic: same code -> same numbers.
Simulated data only; none of this is a real-world accuracy or saving.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services import energy_evaluation_service as ev  # noqa: E402


def main():
    res = ev.evaluate_all()
    text = json.dumps(res, indent=1, sort_keys=True, default=str)
    out = ROOT / "app" / "data" / "energy_evaluation_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print("wrote", out)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text, encoding="utf-8")
        print("wrote", sys.argv[1])


if __name__ == "__main__":
    main()
