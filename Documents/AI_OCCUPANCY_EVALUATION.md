# AI occupancy engine: evaluation

*Phase 3A, 2026-11-15, branch `feature/campus-digital-twin`. Engine `occ-fusion-1.0`.*

> **Every number below comes from a deterministic simulator with invented noise models. It says how the engine behaves on those scenarios. It is not a real-world accuracy figure, and no real sensor, room or student was measured.**

Reproduce: `cd "Source Code/backend" && python -m scripts.evaluate_occupancy_fusion ../../Documents/ai_occupancy_evaluation_results.json`. The raw results (all scenarios, ablations, harsher-noise run) are in `Documents/ai_occupancy_evaluation_results.json`.

## 1. Method

- **Scenarios:** 13, each 120 one-minute steps (1560 evaluated steps in total). Each has a ground-truth occupant count per minute; "occupied" means one or more people.
- **Evidence:** PIR, mmWave and CO2 (as the scenario defines which sensor types exist), the timetable, and history made of the engine's own earlier confident decisions (at least 0.85 confidence, 30-minute window).
- **Predictors compared:**
  1. PIR only: occupied if the PIR fired in the last 5 minutes; a missing or failed PIR counts as vacant. (A stronger baseline than "latest reading only".)
  2. Timetable only: occupied exactly when a session is timetabled.
  3. Fusion: the engine in `occupancy_fusion_service`.
- **Positive class:** occupied. False positive = predicted occupied, room empty. False negative = predicted vacant, room occupied.
- **Three-state output:** fusion can answer UNCERTAIN, so two views are shown. *Fail-safe* maps UNCERTAIN to "occupied", which is what energy automation should do with an unsure room. *Decided only* scores just the steps where fusion committed and reports coverage, the share of steps it committed on.
- **Calibration:** reliability bins and Brier score of P(occupied) against ground truth on steps with live evidence, plus expected calibration error (ECE, 5 bins).

## 2. Overall results

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only (5 min hold) | 0.710 | 0.739 | 0.596 | 0.660 | 0.188 | 0.404 |
| Timetable only | 0.752 | 0.820 | 0.607 | 0.697 | 0.119 | 0.393 |
| Fusion, UNCERTAIN counted as occupied | 0.852 | 0.764 | 0.993 | 0.863 | 0.274 | 0.007 |
| Fusion, decided steps only | 0.983 | 0.974 | 0.992 | 0.983 | 0.028 | 0.008 |

Confusion counts:

- pir_only: TP 438, FP 155, TN 670, FN 297
- schedule_only: TP 446, FP 98, TN 727, FN 289
- fusion_fail_safe: TP 730, FP 226, TN 599, FN 5
- fusion_decided_only: TP 636, FP 17, TN 599, FN 5

Fusion committed on 0.806 of steps and was UNCERTAIN on 303. Among committed steps it made 22 confident errors.

How to read this:

- Fail-safe fusion misses almost no occupied steps (false negative rate 0.007 against 0.404 for PIR-only and 0.393 for timetable-only). That protects against switching equipment off in a used room.
- The price is a high fail-safe false positive rate (0.274): many empty-room steps are reported UNCERTAIN, and the fail-safe view counts those as occupied. This is by design and means less energy saving than a decisive answer would give.
- Where fusion does decide, accuracy is 0.983. That figure is conditional on the steps it chose to answer, so it is not comparable to the other rows without the coverage.
- Timetable-only does well in scenarios built around timetabled lectures and badly where reality differs from the timetable (section 3). The scenario mix is invented and lecture-heavy, so the overall ranking of the baselines depends on that mix.

## 3. Per scenario

| Scenario | PIR-only acc. | Timetable-only acc. | Fusion acc. (fail-safe) | Fusion recall | Fusion FPR | UNCERTAIN steps | Confident errors |
|---|---|---|---|---|---|---|---|
| empty_room | 0.817 | 1.000 | 0.917 | n/a | 0.083 | 10 | 0 |
| normal_lecture | 0.800 | 0.967 | 0.958 | 0.988 | 0.111 | 4 | 2 |
| students_enter_leave | 0.925 | 0.458 | 0.958 | 1.000 | 0.091 | 6 | 1 |
| pir_false_positives | 0.783 | 1.000 | 0.825 | n/a | 0.175 | 18 | 3 |
| mmwave_stationary | 0.400 | 0.167 | 0.975 | 0.980 | 0.050 | 15 | 2 |
| co2_after_departure | 0.800 | 1.000 | 0.900 | 1.000 | 0.171 | 11 | 2 |
| sensor_failure | 0.633 | 1.000 | 0.983 | 1.000 | 0.067 | 8 | 2 |
| stale_telemetry | 0.583 | 0.917 | 0.650 | 1.000 | 0.840 | 64 | 0 |
| conflicting_sensors | 0.700 | 0.583 | 0.700 | 0.960 | 0.486 | 47 | 4 |
| schedule_mismatch_empty | 0.892 | 0.417 | 0.917 | n/a | 0.083 | 9 | 1 |
| unscheduled_occupancy | 0.750 | 0.267 | 0.908 | 1.000 | 0.220 | 9 | 2 |
| pir_only_zone | 0.800 | 1.000 | 0.733 | 1.000 | 0.762 | 51 | 3 |
| co2_only_zone | 0.350 | 1.000 | 0.650 | 1.000 | 1.000 | 51 | 0 |

Notable cases:

- `schedule_mismatch_empty` and `unscheduled_occupancy`: the timetable baseline is wrong exactly where the room differs from the timetable; fusion follows the sensors.
- `mmwave_stationary`: PIR-only mostly misses motionless students; fusion finds them through mmWave.
- `pir_false_positives`: fusion is cautious but still has UNCERTAIN steps and some confident errors.
- `stale_telemetry`: after about ten minutes without data fusion is UNCERTAIN, never vacant. CO2's slow decay keeps it informative for a few minutes first.
- `conflicting_sensors`: hard conflicts are flagged and most disputed steps are UNCERTAIN; confident errors remain (for example a missed-detection window where the PIR was also quiet).
- `pir_only_zone` and `co2_only_zone`: with one sensor type the engine answers UNCERTAIN much more often. The CO2-only zone made no confident errors, because CO2 is capped as weak evidence.

## 4. Calibration

Brier score 0.042, ECE 0.055 over 1501 steps with live evidence.

| P(occupied) bin | Steps | Mean predicted | Observed occupied |
|---|---|---|---|
| 0.0-0.2 | 645 | 0.027 | 0.006 |
| 0.2-0.4 | 107 | 0.302 | 0.093 |
| 0.4-0.6 | 63 | 0.481 | 0.762 |
| 0.6-0.8 | 47 | 0.704 | 0.617 |
| 0.8-1.0 | 639 | 0.938 | 0.978 |

The probabilities line up with outcomes on this simulator. That is expected here and proves little: the engine's assumed sensor parameters and the simulator's differ, but both were written with the same picture of how sensors behave. Real calibration needs labelled real data.

## 5. Ablations

| Variant | Fail-safe acc. | Fail-safe FPR | Fail-safe FNR | Decided-only acc. | Coverage | Confident errors | Brier |
|---|---|---|---|---|---|---|---|
| Full engine | 0.852 | 0.274 | 0.007 | 0.983 | 0.806 | 22 | 0.042 |
| no schedule prior | 0.839 | 0.299 | 0.007 | 0.980 | 0.735 | 23 | 0.050 |
| no history prior | 0.857 | 0.266 | 0.005 | 0.982 | 0.798 | 22 | 0.051 |
| no co2 | 0.839 | 0.298 | 0.007 | 0.971 | 0.744 | 34 | 0.042 |
| no priors no co2 | 0.833 | 0.310 | 0.007 | 0.971 | 0.713 | 32 | 0.060 |

Dropping CO2 or the schedule prior lowers decided-only accuracy and coverage and raises confident errors, with modest differences; dropping the history prior changes accuracy and confident errors almost not at all and only trims coverage. These runs use the same scenarios the engine was developed on, so they show which parts matter in this simulator, not in a classroom.

## 6. Sensitivity to the simulator's noise

The same engine, unchanged, on a harsher simulator (mmWave detection 0.80, PIR and mmWave empty-room false positives 0.08, CO2 per person 12 ppm, CO2 noise 20 ppm):

| Predictor | Accuracy | Precision | Recall | F1 | False positive rate | False negative rate |
|---|---|---|---|---|---|---|
| PIR only | 0.641 | 0.625 | 0.596 | 0.610 | 0.319 | 0.404 |
| Timetable only | 0.752 | 0.820 | 0.607 | 0.697 | 0.119 | 0.393 |
| Fusion, fail-safe | 0.790 | 0.694 | 0.991 | 0.816 | 0.389 | 0.009 |
| Fusion, decided only | 0.949 | 0.918 | 0.988 | 0.952 | 0.093 | 0.012 | coverage 0.737

Results degrade as expected (confident errors: 59). The ordering against the PIR-only baseline holds in this run, but it is the same simulator family, so it is not independent evidence.

## 7. Assumptions

- The engine's sensor sensitivities, false-positive rates, CO2 rules, freshness half-lives, thresholds and prior sizes are **assumed** values (listed in `AI_OCCUPANCY_ENGINE.md`), not fitted to data.
- The simulator's noise is also invented, and deliberately differs from the engine's assumptions so the evaluation is not circular by construction.
- Ground truth is the simulator's own occupant count, so it is perfect by definition; real ground truth (door counts, manual counts) is noisy.
- Scenarios are 13 hand-written situations of two hours each, not a statistical sample of campus use.

## 8. Limitations and honest notes

- **No real-world claim.** Nothing here was measured on hardware, and no REAL record was used.
- **Developed on the evaluated data.** The first run exposed a design flaw: single missed mmWave samples produced confident "vacant" answers. I added a short hold window for positive readings and re-ran. That is one tuning step on the same scenarios, so the reported results are optimistic. Before the fix, fail-safe accuracy was 0.851 with 43 confident errors; after it, 0.852 with 22. The PIR-only baseline also improved when given the same sample history (accuracy 0.628 to 0.710), so the comparison uses the stronger baseline.
- **Self-referential history.** History comes from the engine's own earlier confident decisions, so an early error can reinforce itself. The history prior is capped small (at most +/-0.6 in log-odds) for that reason.
- **Small effective sample.** The 1,560 steps are strongly autocorrelated (each scenario is a sequence), so confidence intervals would be wide; none are given.
- **Warm-up.** The CO2 trend needs about 4 minutes of samples, so the first steps of each scenario carry less evidence; they are included in the scores.
- **Not simulated.** The people-counter evidence type is unit-tested but not part of the simulator.

## 9. What would make this evidence real

Collect labelled data from real rooms (independent head counts at intervals, with sensor logs including failures), re-check every assumed parameter, evaluate on rooms and weeks the engine never saw, and report intervals. Only then can an accuracy claim be made.
