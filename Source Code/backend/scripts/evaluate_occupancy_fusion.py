"""Run the occupancy fusion evaluation on the SIMULATED scenarios and write the results as JSON.

    python -m scripts.evaluate_occupancy_fusion [output.json]

Deterministic: same code -> same numbers. Simulated data only; not a real-world accuracy figure.
Also runs ablations (without schedule / history / CO2) and a harsher-noise simulator variant so the
reader can see how much the numbers depend on the invented noise model.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.services import occupancy_evaluation_service as ev  # noqa: E402
from app.services import occupancy_simulation_service as sim  # noqa: E402
from app.services.occupancy_fusion_service import DEFAULT_CONFIG, FusionConfig  # noqa: E402


def _brief(o):
    pick = lambda m: {k: m[k] for k in ("accuracy", "precision", "recall", "f1", "false_positive_rate", "false_negative_rate")}
    return {"fusion_fail_safe": pick(o["fusion_fail_safe"]), "fusion_decided_only": {**pick(o["fusion_decided_only"]),
            "coverage": o["fusion_decided_only"]["coverage"]}, "uncertain_steps": o["fusion_uncertain_steps"],
            "confident_errors": o["fusion_confident_errors"], "brier": o["fusion_calibration"]["brier"],
            "ece": o["fusion_calibration"]["ece"]}


def main(out_path):
    base = ev.evaluate()
    result = {"source": "SIMULATED", "warning": base["warning"], "baseline_run": base}
    ab = {}
    for name, cfg in {"no_schedule_prior": FusionConfig(use_schedule=False), "no_history_prior": FusionConfig(use_history=False),
                      "no_co2": FusionConfig(use_co2=False),
                      "no_priors_no_co2": FusionConfig(use_schedule=False, use_history=False, use_co2=False)}.items():
        ab[name] = _brief(ev.evaluate(cfg)["overall"])
    result["ablations"] = ab
    saved = (sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD)
    try:
        sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD = 0.80, 0.08, 0.08, 12.0, 20.0
        result["harsher_simulator_noise"] = {"changes": {"mmwave_detect": 0.80, "pir_empty_fp": 0.08, "mmwave_empty_fp": 0.08,
                                                         "co2_per_person_ppm": 12, "co2_noise_sd_ppm": 20},
                                             "overall": _brief(ev.evaluate(DEFAULT_CONFIG)["overall"]),
                                             "pir_only": ev.evaluate()["overall"]["pir_only"],
                                             "schedule_only": ev.evaluate()["overall"]["schedule_only"]}
    finally:
        sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD = saved
    Path(out_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    o = base["overall"]
    print(json.dumps({k: o[k] for k in ("pir_only", "schedule_only", "fusion_fail_safe", "fusion_decided_only")}, indent=1))
    print("ablations:", json.dumps(ab, indent=1))
    print("harsher:", json.dumps(result["harsher_simulator_noise"], indent=1))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "occupancy_evaluation_results.json")
