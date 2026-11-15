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


def _both(cfg):
    core = ev.evaluate(cfg)["overall"]
    stress = ev.evaluate(cfg, sim.scenario_names("stress"))["overall"]
    return {"core": _brief(core), "stress": _brief(stress)}


def main(out_path):
    stress_names = sim.scenario_names("stress")
    base = ev.evaluate()
    result = {"source": "SIMULATED", "warning": base["warning"], "baseline_run": base,
              "stress_run": ev.evaluate(DEFAULT_CONFIG, stress_names)}
    variants = {
        "hardened_default": DEFAULT_CONFIG,
        "old_no_stillness_gate": FusionConfig(vacant_requires_stillness_sensor=False),
        "no_hold_window": FusionConfig(hold_s={"pir": 0, "mmwave": 0, "people_counter": 0}),
        "no_schedule_prior": FusionConfig(use_schedule=False),
        "no_history_prior": FusionConfig(use_history=False),
        "no_co2": FusionConfig(use_co2=False),
        "no_priors_no_co2": FusionConfig(use_schedule=False, use_history=False, use_co2=False),
    }
    result["variants"] = {k: _both(c) for k, c in variants.items()}
    saved = (sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD)
    try:
        sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD = 0.80, 0.08, 0.08, 12.0, 20.0
        harsh_core, harsh_stress = ev.evaluate(DEFAULT_CONFIG), ev.evaluate(DEFAULT_CONFIG, stress_names)
        result["harsher_simulator_noise"] = {
            "changes": {"mmwave_detect": 0.80, "pir_empty_fp": 0.08, "mmwave_empty_fp": 0.08, "co2_per_person_ppm": 12, "co2_noise_sd_ppm": 20},
            "core": harsh_core["overall"], "stress": harsh_stress["overall"],
            "core_old_no_stillness_gate": _brief(ev.evaluate(variants["old_no_stillness_gate"])["overall"])}
    finally:
        sim.MMWAVE_DETECT, sim.PIR_EMPTY_FP, sim.MMWAVE_EMPTY_FP, sim.CO2_PER_PERSON, sim.CO2_NOISE_SD = saved
    Path(out_path).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print("wrote", out_path)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "occupancy_evaluation_results.json")
