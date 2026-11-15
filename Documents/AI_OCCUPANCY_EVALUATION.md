# AI occupancy engine: evaluation

*Phase 3A, hardened in Phase 3A.1 (2026-11-15), branch `feature/campus-digital-twin`. Engine `occ-fusion-1.0`.*

> **Every number below comes from a deterministic simulator with invented noise models. It is SIMULATED and says how the engine behaves on those scenarios. It is not a real-world accuracy figure; no real sensor, room or student was measured.**

Reproduce: `cd "Source Code/backend" && python -m scripts.evaluate_occupancy_fusion ../../Documents/ai_occupancy_evaluation_results.json`. An independent re-computation (own loop, own ground truth taken directly from the scenario definitions, own metrics) reproduced every confusion matrix below exactly, for the normal and the harsher runs; see `PHASE_3A_1_HARDENING_REPORT.md`.

## 1. Method

- **Core set:** 13 scenarios x 120 one-minute steps = 1560 steps. **Stress set:** 2 scenarios x 120 = 240 steps (sensor outage, correlated misses). The stress set is reported separately and never mixed into the core numbers.
- **Ground truth:** the simulator's occupant count per minute; occupied means one or more people. **Positive class:** occupied. False positive: predicted occupied, room empty. False negative: predicted vacant, room occupied.
- **Predictors:** PIR only (occupied if the PIR fired in the last 5 minutes; a missing or failed PIR counts as vacant), timetable only (occupied exactly when a session is timetabled), and fusion.
- **Three-state output:** *fail-safe* counts UNCERTAIN as occupied (what automation would do with an unsure room); *decided only* scores the steps where fusion committed and reports coverage.
- **Fusion inputs:** PIR, mmWave and CO2 as each scenario defines, the timetable, and history made of the engine's own earlier decisions with confidence 0.85 or more. The engine is told which sensor types the zone has (`expected_kinds`), as the database adapter does.
- **Calibration:** Brier score and 5-bin expected calibration error (ECE) of P(occupied); and a decision-level table of reported confidence against correctness.

## 2. Core results (hardened engine)

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only (5 min hold) | 0.710 | 0.739 | 0.596 | 0.660 | 0.188 | 0.404 |
| Timetable only | 0.752 | 0.820 | 0.607 | 0.697 | 0.119 | 0.393 |
| Fusion, UNCERTAIN counted as occupied | 0.840 | 0.749 | 0.995 | 0.855 | 0.297 | 0.005 |
| Fusion, decided steps only (coverage 0.793) | 0.983 | 0.974 | 0.994 | 0.984 | 0.029 | 0.006 |

Confusion counts:

- pir_only: TP 438, FP 155, TN 670, FN 297
- schedule_only: TP 446, FP 98, TN 727, FN 289
- fusion_fail_safe: TP 731, FP 245, TN 580, FN 4
- fusion_decided_only: TP 636, FP 17, TN 580, FN 4

Fusion committed on 0.793 of steps and was UNCERTAIN on 323; among committed steps 21 were confident errors.

- Fail-safe fusion misses few occupied steps (false negative rate 0.005 against 0.404 for PIR-only and 0.393 for timetable-only), at the price of a high fail-safe false positive rate (0.297): many empty-room steps are UNCERTAIN, which fail-safe counts as occupied. That means less energy saving than a decisive answer would give.
- Decided-only accuracy (0.983) is conditional on the steps fusion chose to answer and cannot be compared with the other rows without the coverage.
- Timetable-only does well where the timetable matches reality and badly where it does not. The scenario mix is invented and lecture-heavy, so the ranking of the baselines depends on it.
- **The core false negative rate is optimistic.** The core simulator draws every mmWave miss independently per minute, which is exactly what the hold window repairs. Section 5 shows what happens with correlated misses.

## 3. Stress results (sensor outage and correlated misses)

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only (5 min hold) | 0.412 | 0.940 | 0.315 | 0.472 | 0.100 | 0.685 |
| Timetable only | 0.167 | n/a | 0.000 | 0.000 | 0.000 | 1.000 |
| Fusion, UNCERTAIN counted as occupied | 0.867 | 0.967 | 0.870 | 0.916 | 0.150 | 0.130 |
| Fusion, decided steps only (coverage 0.613) | 0.816 | 0.989 | 0.768 | 0.864 | 0.029 | 0.232 |

Confusion counts:

- pir_only: TP 63, FP 4, TN 36, FN 137
- schedule_only: TP 0, FP 0, TN 40, FN 200
- fusion_fail_safe: TP 174, FP 6, TN 34, FN 26
- fusion_decided_only: TP 86, FP 1, TN 34, FN 26

- `stress_mmwave_outage_still` (mmWave offline for 70 minutes, still occupants, PIR quiet): no confident VACANT while occupied after hardening (58 of the 100 occupied steps before, see section 6).
- `stress_mmwave_blind_spots` (mmWave misses in 8-minute bursts while the PIR is quiet): **this remains a known failure.** When every presence sensor misses together, nothing in the evidence says "occupied", and the engine reports VACANT. Only the existing automation verification window and rules stand between such a verdict and an action.

## 4. Per scenario

| Scenario | PIR-only acc. | Timetable-only acc. | Fusion acc. (fail-safe) | Fusion recall | Fusion FPR | UNCERTAIN steps | Confident errors |
|---|---|---|---|---|---|---|---|
| empty_room | 0.817 | 1.000 | 0.883 | n/a | 0.117 | 14 | 0 |
| normal_lecture | 0.800 | 0.967 | 0.958 | 0.988 | 0.111 | 4 | 2 |
| students_enter_leave | 0.925 | 0.458 | 0.958 | 1.000 | 0.091 | 6 | 1 |
| pir_false_positives | 0.783 | 1.000 | 0.800 | n/a | 0.200 | 21 | 3 |
| mmwave_stationary | 0.400 | 0.167 | 0.983 | 0.990 | 0.050 | 16 | 1 |
| co2_after_departure | 0.800 | 1.000 | 0.900 | 1.000 | 0.171 | 11 | 2 |
| sensor_failure | 0.633 | 1.000 | 0.983 | 1.000 | 0.067 | 8 | 2 |
| stale_telemetry | 0.583 | 0.917 | 0.650 | 1.000 | 0.840 | 64 | 0 |
| conflicting_sensors | 0.700 | 0.583 | 0.700 | 0.960 | 0.486 | 47 | 4 |
| schedule_mismatch_empty | 0.892 | 0.417 | 0.900 | n/a | 0.100 | 11 | 1 |
| unscheduled_occupancy | 0.750 | 0.267 | 0.908 | 1.000 | 0.220 | 9 | 2 |
| pir_only_zone | 0.800 | 1.000 | 0.650 | 1.000 | 1.000 | 61 | 3 |
| co2_only_zone | 0.350 | 1.000 | 0.650 | 1.000 | 1.000 | 51 | 0 |
| stress_mmwave_outage_still | 0.317 | 0.167 | 0.958 | 1.000 | 0.250 | 78 | 1 |
| stress_mmwave_blind_spots | 0.508 | 0.167 | 0.775 | 0.740 | 0.050 | 15 | 26 |

## 5. Hold window and optimistic bias

The hold window keeps a positive presence reading over later negative ones for 90 to 120 seconds.

| Condition | Hold off | Hold on |
|---|---|---|
| Core, independent misses: fail-safe false negative rate | 0.048 | 0.005 |
| Core: confident errors | 43 | 21 |
| Stress, correlated misses: fail-safe false negative rate | 0.190 | 0.130 |
| Stress: confident errors | 39 | 27 |

The hold window cuts the core false negative rate by roughly nine-tenths because the core simulator's misses are independent. With bursty misses it helps much less. Real mmWave misses (blind spots, shielding, a person behind furniture) are more likely to be correlated, so the realistic expectation is nearer the stress number than the core number. The hold window also delays the switch to VACANT after people leave by about one minute.

## 6. Hardening comparison (Phase 3A.1)

The audit found that a PIR "no motion" reading (which cannot see still people) or a silent or failed mmWave could produce a confident VACANT, especially outside a timetabled session. The fix is a structural gate, not a weight change: VACANT now requires a live negative reading from a stillness-capable sensor (mmWave or people counter), and is withheld if a registered stillness-capable sensor is silent. Comparison of the old behaviour (`old no stillness gate`) with the hardened default:

| Variant | Core fail-safe acc. | Core FNR | Core FPR | Core decided acc. | Core coverage | Core confident errors | Stress fail-safe FNR | Stress confident errors |
|---|---|---|---|---|---|---|---|---|
| hardened default | 0.840 | 0.005 | 0.297 | 0.983 | 0.793 | 21 | 0.130 | 27 |
| old no stillness gate | 0.852 | 0.007 | 0.274 | 0.983 | 0.806 | 22 | 0.420 | 85 |
| no hold window | 0.844 | 0.048 | 0.252 | 0.965 | 0.785 | 43 | 0.190 | 39 |
| no schedule prior | 0.833 | 0.005 | 0.310 | 0.981 | 0.728 | 22 | 0.130 | 27 |
| no history prior | 0.833 | 0.005 | 0.310 | 0.982 | 0.774 | 22 | 0.130 | 27 |
| no co2 | 0.833 | 0.007 | 0.310 | 0.970 | 0.737 | 34 | 0.130 | 27 |
| no priors no co2 | 0.833 | 0.007 | 0.310 | 0.971 | 0.713 | 32 | 0.130 | 27 |

The gate costs about 1.3 points of coverage and about 1.1 points of fail-safe accuracy on the core set, and removes the confident-VACANT-while-occupied cases of an outage. PIR-only zones can no longer be declared vacant at all (they stay UNCERTAIN), which is the intended safe behaviour.

## 7. Calibration

Core: Brier 0.042, ECE 0.057 over 1501 steps with live evidence.

| P(occupied) bin | Steps | Mean predicted | Observed occupied |
|---|---|---|---|
| 0.0-0.2 | 645 | 0.029 | 0.006 |
| 0.2-0.4 | 107 | 0.302 | 0.093 |
| 0.4-0.6 | 63 | 0.481 | 0.762 |
| 0.6-0.8 | 47 | 0.704 | 0.617 |
| 0.8-1.0 | 639 | 0.936 | 0.978 |

Decision-level reliability, core scenarios:

| Reported confidence | Decided steps | Mean confidence | Actually correct |
|---|---|---|---|
| 0.75-0.85 | 110 | 0.802 | 0.945 |
| 0.85-0.95 | 185 | 0.897 | 0.946 |
| 0.95-1.00 | 942 | 0.987 | 0.995 |

Decision-level reliability, stress scenarios:

| Reported confidence | Decided steps | Mean confidence | Actually correct |
|---|---|---|---|
| 0.75-0.85 | 38 | 0.810 | 0.974 |
| 0.85-0.95 | 24 | 0.890 | 0.958 |
| 0.95-1.00 | 85 | 0.981 | 0.706 |

Reading: on the core set the mid and upper probability bins are roughly in line with outcomes (some mid-range bins are under- or over-confident, with small step counts). **Under correlated failure the engine is badly over-confident**: decisions reported at 95% or more were correct far less often. The naive-Bayes combination treats sensors as independent, and correlated errors break that. Reported confidence is also capped at 0.99 so no decision is displayed as certain. Do not read the confidence as a calibrated probability when sensors may fail together.

## 8. Harsher simulator noise

Same engine on a noisier simulator (mmWave detection 0.80, empty-room false positives 0.08 for PIR and mmWave, CO2 12 ppm per person with 20 ppm noise):

Core, harsher noise:

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only (5 min hold) | 0.641 | 0.625 | 0.596 | 0.610 | 0.319 | 0.404 |
| Timetable only | 0.752 | 0.820 | 0.607 | 0.697 | 0.119 | 0.393 |
| Fusion, UNCERTAIN counted as occupied | 0.774 | 0.678 | 0.991 | 0.805 | 0.419 | 0.009 |
| Fusion, decided steps only (coverage 0.721) | 0.948 | 0.918 | 0.988 | 0.952 | 0.098 | 0.012 |

Stress, harsher noise:

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only (5 min hold) | 0.383 | 0.851 | 0.315 | 0.460 | 0.275 | 0.685 |
| Timetable only | 0.167 | n/a | 0.000 | 0.000 | 0.000 | 1.000 |
| Fusion, UNCERTAIN counted as occupied | 0.825 | 0.939 | 0.845 | 0.889 | 0.275 | 0.155 |
| Fusion, decided steps only (coverage 0.554) | 0.752 | 0.973 | 0.696 | 0.811 | 0.065 | 0.304 |

Confident errors: core 59, stress 33. Performance falls as expected, and the fail-safe false negative rate stays low on the core set while the stress set stays hard. This is the same simulator family, so it is not independent evidence.

## 9. Assumptions

- All engine parameters are assumed, not measured (`AI_OCCUPANCY_ENGINE.md`).
- The simulator's noise is invented, deliberately different from the engine's assumptions. Ground truth is perfect by construction.
- 15 hand-written two-hour scenarios are not a statistical sample of campus use.

## 10. Limitations and honest notes

- **No real-world claim.** Nothing was measured on hardware; no REAL record was used.
- **Developed on the evaluated data.** The hold window and the stillness gate were each added after looking at results on these same scenarios, so the headline numbers are optimistic. Before the hold window the core fail-safe accuracy was 0.851 with 43 confident errors; the PIR-only baseline improved too (0.628 to 0.710) when given the same sample history, so the stronger baseline is used.
- **Self-referential history.** History comes from the engine's own confident decisions and can reinforce errors; it is capped at +/-0.6 in log-odds. It now counts toward the REAL/SIMULATED/MIXED label.
- **Autocorrelated steps.** The 1560 core steps are sequences, so effective sample size is far smaller; no intervals are given.
- **Correlated sensor failure is not solved** (section 3, section 7).
- **Not simulated:** the people-counter evidence type (unit-tested only).

## 11. What would make this real

Labelled data from real rooms (independent head counts, sensor logs including failures), a re-check of every assumed parameter, evaluation on unseen rooms and weeks, and intervals. Only then can an accuracy claim be made.
