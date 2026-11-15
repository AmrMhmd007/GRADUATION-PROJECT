# AI Energy Intelligence: evaluation (Phase 3B)

> **Everything below is SIMULATED.** The building, loads, operators, noise and ground truth are invented by `energy_simulation_service.py` to exercise the software. None of these numbers is a real accuracy, and **no saving here is a real-world saving.** Regenerate with `python -m scripts.evaluate_energy_intelligence` (about 80 s, deterministic). The API refuses to call the results fresh if the simulator digests no longer match (`stale: true`).

## 1. Protocol

- **Data:** 28 days of 15-minute readings for 9 devices in 3 zones (hall, lab, server room), 11 scenarios (`Documents/AI_ENERGY_INTELLIGENCE.md` section 7). Hourly series come out of the validated pipeline, not straight from the simulator.
- **Chronological split (hourly series, 672 hours):** train = days 0-13 (hours 0-335), validation = days 14-20 (336-503), test = days 21-27 (504-671). `chronological_split` refuses overlapping or unordered ranges. Injected events happen only in the test week, so training data is anomaly-free by construction (optimistic).
- **Leakage control:** a predictor receives only history before the forecast origin, calendar/timetable features, and occupancy decisions up to the origin (a `ForecastContext`). Tests mutate everything after the origin and prove forecasts do not change.
- **Validation week:** models fitted on train; used for empirical prediction-interval calibration and model selection (lowest validation MAE). **Test week:** models refitted on train + validation, rolling origins every 3 hours (48 origins per horizon), history strictly before each origin. Test numbers are never used for selection.
- **Horizon metrics** are on the total kWh over the next 1, 6 or 24 hours. MAPE is reported only when every actual in the sample is at least 0.05 kWh per hour of horizon (otherwise `n/a`). Forecast coverage = share of origins where the model produced a forecast. Interval coverage = share of test totals inside the empirical 80% interval, shown only when the validation week supplied at least 30 errors.
- **Baselines:** persistence, 24-hour moving average, same hour last week. The 1-hour persistence number is a fair baseline; the 24-hour persistence number (last hour held flat for 24 hours) is deliberately weak and is shown for completeness.

## 2. Forecasting: normal lecture week, building level (test week, 48 origins)

| Model | 1 h MAE | 1 h RMSE | 6 h MAE | 6 h RMSE | 24 h MAE | 24 h RMSE | 24 h MAPE | forecast coverage | 80% interval coverage (1 h / 6 h / 24 h) |
|---|---|---|---|---|---|---|---|---|---|
| `exp_smoothing_level` | 1.267 | 1.744 | 12.911 | 16.304 | 42.295 | 51.839 | 39% | 100% | 78% / 80% / 76% |
| `exp_smoothing_seasonal` | 0.115 | 0.185 | 0.671 | 1.033 | 2.042 | 2.852 | 2% | 100% | 84% / 82% / 82% |
| `moving_average_24h` (baseline) | 2.256 | 2.651 | 12.540 | 14.430 | 17.786 | 27.413 | 21% | 100% | 84% / 78% / 76% |
| `persistence` (baseline) | 0.406 | 0.851 | 9.668 | 13.845 | 55.781 | 64.961 | 50% | 100% | 80% / 80% / 82% |
| `regression_schedule_occupancy` | 0.591 | 0.732 | 2.385 | 3.067 | 2.473 | 3.167 | 2% | 100% | 73% / 71% / 82% |
| `seasonal_naive_week` (baseline) | 0.141 | 0.231 | 0.786 | 1.250 | 2.195 | 3.281 | 2% | 100% | 80% / 80% / 76% |
| `seasonal_profile` **selected** | 0.121 | 0.192 | 0.700 | 1.085 | 2.122 | 2.989 | 2% | 100% | 82% / 82% / 80% |

MAE and RMSE are in kWh. The simulated building uses roughly 105 kWh per day, so a 24-hour MAE of about 2 kWh is about 2% of a day's consumption.

**What the table supports, and what it does not**
- The weekly-seasonal methods (`seasonal_profile`, `exp_smoothing_seasonal`, `seasonal_naive_week`) are close to each other and far better than persistence, the 24-hour moving average and flat exponential smoothing. The simulated building is strongly weekly-periodic by construction, so this is expected and says little about a real campus.
- Differences between the three seasonal methods (within about 7% of each other on 48 origins) are not shown to be significant. `seasonal_profile` is the default because it was best on validation MAE for all three horizons at building level and is the simplest to explain. At zone level the validation winner differed (see below), so no single model is claimed best.
- **`regression_schedule_occupancy` (timetable, calendar, recent level, recent occupancy decisions) did not beat the seasonal baselines** at 1 h or 6 h and was about 17% worse at 24 h MAE. A more complex model is therefore **not justified by this data**, and no further ML model (gradient boosting, neural networks, etc.) was introduced.
- Empirical 80% intervals covered 71-84% of test totals across the models at building level, close to nominal for 48 origins, but **only** on the normal week (see section 3).

**Hall A (zone 1), 24 h test MAE (kWh) and validation winner:** `exp_smoothing_level` 23.324, `exp_smoothing_seasonal` 0.605, `moving_average_24h` 9.476, `persistence` 30.807, `regression_schedule_occupancy` 1.948, `seasonal_naive_week` 0.784, `seasonal_profile` 0.624; winner on validation: `exp_smoothing_seasonal`.

**Lab B (zone 2), 24 h test MAE (kWh) and validation winner:** `exp_smoothing_level` 17.227, `exp_smoothing_seasonal` 0.603, `moving_average_24h` 7.690, `persistence` 22.223, `regression_schedule_occupancy` 1.965, `seasonal_naive_week` 0.728, `seasonal_profile` 0.639; winner on validation: `seasonal_naive_week`.

## 3. Forecasting under the other scenarios (`seasonal_profile`, building, 24 h)

| Scenario | seasonal_profile MAE | persistence MAE | seasonal_naive_week MAE | 80% interval coverage | input coverage | validation winner |
|---|---|---|---|---|---|---|
| normal_lecture_day | 2.122 | 55.781 | 2.195 | 80% | 100% | `seasonal_profile` |
| weekend | 1.679 | 54.895 | 2.101 | 67% | 100% | `seasonal_profile` |
| holiday | 3.883 | 53.422 | 3.944 | 57% | 100% | `seasonal_profile` |
| empty_building | 6.019 | 48.277 | 7.475 | 24% | 100% | `exp_smoothing_seasonal` |
| unexpected_occupancy | 4.125 | 59.282 | 4.403 | 47% | 100% | `exp_smoothing_seasonal` |
| hvac_after_hours | 4.194 | 52.916 | 5.194 | 43% | 100% | `exp_smoothing_seasonal` |
| lighting_left_on | 2.882 | 55.136 | 2.974 | 47% | 100% | `exp_smoothing_seasonal` |
| missing_energy_readings | 1.198 | 44.121 | 1.175 | 88% | 99% | `seasonal_naive_week` |
| sensor_failures | 2.758 | 55.880 | 2.680 | 47% | 100% | `seasonal_profile` |
| abnormal_spike | 2.592 | 57.831 | 1.758 | 92% | 100% | `exp_smoothing_seasonal` |
| high_occupancy_high_demand | 3.724 | 54.826 | 4.055 | 76% | 100% | `exp_smoothing_seasonal` |

- **Intervals are not reliable when the week is unusual.** In `empty_building` the nominal 80% interval covered 24% of the totals; in `holiday`, `hvac_after_hours`, `lighting_left_on`, `unexpected_occupancy` and `sensor_failures` it covered 43-57%, and in `weekend` 67%. It held (75-92%) in `abnormal_spike`, `missing_energy_readings` and `high_occupancy_high_demand`. The intervals were calibrated on a normal week, so they measure normal forecast noise, not regime change. The dashboard labels them "empirical, when calibrated" and live data shows none.
- A timetable-driven forecast cannot know a holiday or an empty building, which is why occupancy-aware optimisation exists; the forecast only reports what the calendar implies.
- In `missing_energy_readings` the hall meters were silent for 7 hours and 8% of readings dropped in the test week: input coverage was 98.7% of hours, those hours are unknown (never zero), and forecasts were still produced because every origin had enough valid history.

**Re-drawn simulator noise (seeds 1 and 2, normal week, building, 24 h MAE):** seed 1: `seasonal_profile` 1.515 vs persistence 57.299, seed 2: `seasonal_profile` 3.570 vs persistence 57.041. The seasonal-versus-persistence ordering held; the absolute error varies by about a factor of two between noise draws, which is the realistic size of the uncertainty on these MAE figures.

## 4. Anomaly detection against injected ground truth

| Scenario | injected events | detected | alerts | false alerts | info-only events | alert types |
|---|---|---|---|---|---|---|
| normal_lecture_day | 0 | 0 | 0 | 0 | 1 | - |
| weekend | 0 | 0 | 0 | 0 | 0 | - |
| holiday | 0 | 0 | 0 | 0 | 0 | - |
| empty_building | 0 | 0 | 0 | 0 | 0 | - |
| unexpected_occupancy | 0 | 0 | 0 | 0 | 2 | - |
| hvac_after_hours | 1 | 1 | 1 | 0 | 0 | device_left_on_unoccupied |
| lighting_left_on | 1 | 1 | 1 | 0 | 2 | device_left_on_unoccupied |
| missing_energy_readings | 0 | 0 | 0 | 0 | 0 | - |
| sensor_failures | 1 | 1 | 1 | 0 | 0 | after_hours_consumption |
| abnormal_spike | 1 | 1 | 1 | 0 | 0 | consumption_spike |
| high_occupancy_high_demand | 0 | 0 | 0 | 0 | 2 | - |

- Seed 0 (the data the thresholds were adjusted on): 4/4 events detected, 0 false alerts.
- **Held-out noise seeds 1-4** (44 scenario runs, same scenarios with different noise): 16/16 detected, **3 false alerts**, all in `high_occupancy_high_demand` (a genuinely high but legitimate load larger than the 1 kW the detector will attribute to attendance alone).
- Two rules were added after looking at seed 0 (events under 0.25 kWh are info only; in-session excess above 1 kW is not attributed to attendance). They are heuristics chosen on this evaluation; the held-out seeds are the fairer figure.
- Every seed-0 alert started at the first interval of the injected event (offset 0 minutes) because detection is run over the whole week after the fact; this is **not** a real-time detection delay.
- Missing readings never created an anomaly (`missing_energy_readings`: 0 alerts, 5 data gaps reported separately). An isolated glitch in the training weeks was quarantined by the pipeline and never alerted. With sensors failed (`sensor_failures`) the left-on lighting was still flagged but as `after_hours_consumption` with "vacancy NOT claimed", never as an unoccupied device.

## 5. Optimisation policies against the as-is baseline (test-week focus days)

Baseline = the simulated building as its operators ran it (HVAC and lighting on 07:30-18:30 on weekdays or whenever people are present, plug loads always on, plus any injected left-on fault). Energy for every policy is computed from the same noise-free demand model, so differences between policies are exact within the simulation. Percentages are of total building energy over the scenario's focus days (all seven test days unless noted: `weekend` two days, `holiday` one day, `unexpected_occupancy` two days).

| Scenario | baseline kWh | fixed schedule | existing rule-based (modelled) | occupancy-aware adaptive | adaptive range, 5 seeds | adaptive comfort lost (zone-min of occupied) | fixed comfort lost |
|---|---|---|---|---|---|---|---|
| abnormal_spike | 742.9 | 142.3 kWh (19.1%) | 5.9 (0.8%) | 118.3 (15.9%) | 14.5% to 15.9% | 30 of 2850 | 0 of 2850 |
| empty_building | 691.6 | 142.1 kWh (20.5%) | 5.9 (0.9%) | 204.6 (29.6%) | 28.7% to 30.5% | 0 of 0 | 0 of 0 |
| high_occupancy_high_demand | 740.2 | 150.2 kWh (20.3%) | 5.7 (0.8%) | 113.9 (15.4%) | 14.2% to 15.4% | 15 of 3030 | 180 of 3030 |
| holiday | 111.5 | 27.4 kWh (24.6%) | 0.6 (0.6%) | 41.6 (37.3%) | 32.5% to 37.3% | 0 of 0 | 0 of 0 |
| hvac_after_hours | 747.4 | 157.4 kWh (21.1%) | 19.9 (2.7%) | 131.1 (17.5%) | 16.6% to 17.5% | 30 of 2850 | 0 of 2850 |
| lighting_left_on | 731.0 | 142.0 kWh (19.4%) | 8.2 (1.1%) | 110.8 (15.2%) | 15.2% to 16.1% | 0 of 2850 | 0 of 2850 |
| missing_energy_readings | 732.3 | 140.5 kWh (19.2%) | 5.9 (0.8%) | 115.1 (15.7%) | 13.9% to 15.7% | 15 of 2850 | 0 of 2850 |
| normal_lecture_day | 732.8 | 140.2 kWh (19.1%) | 5.7 (0.8%) | 111.3 (15.2%) | 14.6% to 15.4% | 0 of 2850 | 0 of 2850 |
| sensor_failures | 734.9 | 143.1 kWh (19.5%) | 5.8 (0.8%) | 99.3 (13.5%) | 12.2% to 13.5% | 30 of 2850 | 0 of 2850 |
| unexpected_occupancy | 137.9 | 17.9 kWh (12.9%) | 2.2 (1.6%) | 2.8 (2.0%) | 2.0% to 2.1% | 0 of 360 | 360 of 360 |
| weekend | 128.0 | 3.4 kWh (2.6%) | 2.5 (2.0%) | 3.2 (2.5%) | 2.5% to 2.5% | 0 of 0 | 0 of 0 |

Sum over all scenarios (not a prediction for any real building): baseline 6231 kWh; estimated saving fixed 1206 kWh (19.4%), existing rule-based 68 kWh (1.1%), occupancy-aware adaptive 1052 kWh (16.9%).

### Operational and safety measures (all scenarios, seed 0; totals across 5 seeds in brackets)

| Policy | shutdowns | false shutdown events (strict) | shutdowns without confident vacancy | critical / manual-only devices switched | unoccupied device runtime, all scenarios (min) |
|---|---|---|---|---|---|
| Fixed schedule | 369 | 0 (0) | 321 (1584) | 0 | 12105 |
| Existing rule-based (modelled) | 1624 | 0 (0) | 5 (31) | 0 | 135165 |
| Occupancy-aware adaptive | 731 | 0 (6) | 0 (0) | 0 | 30735 |

Baseline unoccupied device runtime over the same scenarios: 224820 device-minutes.

**Reading these results honestly**
- **No policy switched a critical or manual-only device, in any scenario or seed.** The adaptive policy produced **zero shutdowns without a confident VACANT decision** (UNCERTAIN, OCCUPIED, conflicting or missing occupancy never caused one). The fixed schedule and the modelled existing rule shut devices without any occupancy confirmation by design.
- **"False shutdown events (strict)"** counts an OFF recommendation that takes effect in a 15-minute step during which people are present. The adaptive policy's few cases are all people arriving as a correct-at-the-time VACANT recommendation took effect (the `at_arrival_boundary` field); none was a shutdown on an already occupied room. Across all 11 scenarios and 5 seeds, all 6 strict false shutdowns were of this kind. They cost 15-30 comfort-minutes. On `sensor_failures` the adaptive policy lost 30 of 2,850 occupied zone-minutes of comfort; the fixed schedule lost none there.
- **The timetable policy wins when the timetable is right.** On `normal_lecture_day` the fixed schedule saved more (about 19%) than the adaptive policy (about 15%) with no comfort loss, because simulated attendance follows the timetable exactly and the adaptive policy keeps a 30-minute vacancy hold and HVAC pre-conditioning. The adaptive policy's advantage appears only where reality departs from the timetable: `holiday` (37% vs 25%), `empty_building` (30% vs 21%), and `unexpected_occupancy`, where the fixed schedule switched loads off on people for 100% of occupied zone-minutes (360 of 360) while the adaptive policy lost none.
- **The modelled "existing rule-based" policy saves about 1%.** That is partly an artefact: the simulated operators already switch HVAC and lighting off at 18:30, which is when the existing engine would act, so the model has little left to remove. It is an approximation of `automation_engine.py` derived from reading the code (no action while the building is open; after closing, non-critical loads go off once sensors report the room empty; unknown readings change nothing), not a replay of it. Do not read the 1% as a measurement of the real engine.
- **Sensor failure costs savings, not safety.** With occupancy sensors failed or silent, the adaptive policy saved 13.5% instead of about 15% and still made no unconfident shutdown.
- The 5-seed ranges (only simulator noise is re-drawn, so they understate real uncertainty) are narrow for most scenarios and widest for `holiday` (32.5-37.3%).

## 6. What this evaluation cannot show

1. No real energy measurement exists in this build (no power meters), so no figure here can be compared with reality.
2. Simulated attendance follows the timetable closely and sensor misses are independent; correlated sensor failures (documented in `AI_OCCUPANCY_EVALUATION.md`) would produce false shutdowns that this run barely exercises.
3. The seasonal methods look good because the simulator is strictly weekly-periodic with small noise. Real consumption has weather, term structure, holidays and equipment changes.
4. Thresholds, the hold window and the 1 kW attendance cap were set after viewing results on the same simulated scenarios; held-out noise seeds reduce but do not remove that bias.
5. The 80% intervals are only meaningful for normal weeks; they failed under regime change.
6. Savings are estimates from a demand model, with HVAC and lighting demand invented, not measured.
