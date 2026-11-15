# AI Energy Intelligence (Phase 3B)

Branch `feature/campus-digital-twin`. Local only; not pushed or merged. Companion document: `AI_ENERGY_EVALUATION.md` (all measured results). Occupancy fusion (Phase 3A / 3A.1) is **unchanged**: no weight, threshold or prior was touched.

**Status:** an advisory software capability with deterministic simulation, held-out evaluation and tests. It is **not connected to any device or to the automation engine**. All evaluation figures are SIMULATED. Live data in this build is simulated too (no power meters exist), so live forecasts and anomalies are labelled accordingly and are unavailable until enough history exists.

## 1. Existing energy system (audit) and what was reused

| Existing piece | What it does | Used by Phase 3B |
|---|---|---|
| `EnergyReading` (models.py) | zone/device time series: `power` W, `energy_kwh` (interval energy), voltage, current, `source` REAL or SIMULATED (DB constraint) | read-only input |
| `energy_timeseries_service` | the only writer (`record_reading`); `aggregate()` hourly to monthly buckets with real/simulated counts; `current_snapshot()`; `estimate_savings_watts()` (rated power of devices currently off) | left unchanged; reused as the model for provenance |
| `energy_service` | 20 s simulation loop writing SIMULATED readings only while an AC or plug is on; legacy `PowerReading`; `high_power_empty_room` alert; daily checkout sweep (default 18:00) | unchanged |
| `mqtt_service._handle_v2_device_state` | writes a REAL `EnergyReading` when a node reports power | unchanged |
| `Device` | `rated_power`, `current_power`, `power_source`, `criticality`, `controllable`, `automatic_control_enabled` | eligibility and provenance |
| `automation_engine` | sense, analyse, verify, decide, act; shuts non-critical loads only when the zone schedule is CLOSED and the room confirmed empty after a verification window | **never called**; modelled (approximately) as one comparison policy |
| `occupancy_fusion_service`, `occupancy_intel_service` (3A) | occupancy decision, advisory gate (`automation_advice`) | decisions are inputs; the gate is reused for live recommendations |
| `routers/zones.py` `/energy/*`, `SmartBuildingDashboard` | current power by zone, timeseries, savings estimate | unchanged |

**Missing or limited, and reported as such rather than invented:** no real power meters; the legacy loop writes nothing for devices that are off, so their consumption is unknown (never zero); no stored history of occupancy decisions; no outdoor temperature or weather feed; no CO2 store; `energy_kwh` is an interval value, not a meter total, so the pipeline prefers `power` and uses `energy_kwh` only when power is absent.

## 2. Architecture

```
EnergyReading rows ──► energy_intel_service (read-only adapter)
simulator (SIMULATED) ─►                 │
                                         ▼
                 energy_data_service  (validate, units, outliers, hourly device/zone/building series, provenance)
                    │            │               │
                    ▼            ▼               ▼
      energy_forecast_service  energy_anomaly_service  energy_optimization_service (replay + policies; advisory)
                    └───────────────┬───────────────────┘
                        energy_evaluation_service ──► scripts/evaluate_energy_intelligence.py ──► app/data/energy_evaluation_results.json
                                    │
                        routers/energy_intel.py (GET only, admin only) ──► dashboard "Energy AI" tab
```

All modules are pure functions over lists/dicts except the adapter (SELECT only) and the router (GET only). None imports `mqtt_service`, `automation_engine` or hardware modules (a test scans the source).

## 3. Data pipeline (`energy_data_service`)

- **Units.** Power in `W`/`kW`, energy in `Wh`/`kWh`; normalised to W and kWh. Any other unit (A, V, BTU...) is `invalid_unit` and is never aggregated. Power and energy quantities are never mixed in one bucket.
- **Missing is not zero.** An hourly bucket needs at least 50% of its expected samples (power) or 90% (energy); otherwise its value is `None` with a coverage figure. Energy is never scaled up to fill a gap.
- **Validation flags** (readings are flagged, never dropped or rewritten): `invalid_unit`, `unknown_source`, `sensor_error`, `missing_timestamp`, `future_timestamp`, `missing_value` (None, non-numeric, bool), `non_finite`, `negative`, `implausible` (> 100 kW per scope), `duplicate`, `isolated_outlier`.
- **Outliers.** A single sample that deviates from its neighbours' median by more than max(6 robust deviations, 50%, 200 W) while both direct neighbours do not is quarantined from aggregates (the raw reading stays visible). Two or more consecutive deviating samples are a real event and are left for the anomaly detector. A genuine one-sample (15 min) event is indistinguishable from a glitch and is quarantined; documented trade-off.
- **Aggregation.** Device buckets sum to a zone bucket only if every expected device has a valid bucket; otherwise the zone value is `None` and `partial_kwh` plus `devices_missing` are reported. Zones sum to a building bucket the same way.
- **Provenance.** Each bucket is REAL, SIMULATED, MIXED or NONE from the sources actually used. A source other than exactly `REAL`/`SIMULATED` invalidates the reading; nothing is promoted to REAL.
- **Quality report.** Counts per flag, coverage, gaps (more than two missing intervals), latest reading age and staleness (default 1 h). Gaps and staleness are findings, never consumption.

## 4. Forecasting (`energy_forecast_service`, model version 1.0)

Hourly kWh; horizons 1, 6 and 24 hours. Models, simplest first: `persistence` (last valid hour, at most 6 h old), `moving_average_24h`, `seasonal_naive_week`, `seasonal_profile` (mean per day-of-week and hour, fitted on the fit window), `exp_smoothing_level`, `exp_smoothing_seasonal` (per-slot exponential smoothing, alpha 0.4), and `regression_schedule_occupancy` (ridge regression per lead hour on timetable fraction, weekend flag, one-hot hour, recent 24 h level and recent occupancy decisions; pure-Python solver).

- **Chronological split and leakage.** `chronological_split` returns ordered, disjoint train/validation/test ranges and raises otherwise. A predictor receives a `ForecastContext` holding only history before the origin, calendar/timetable features (known in advance) and occupancy decisions up to the origin. Tests mutate everything later and assert identical forecasts for every model.
- **Intervals** are empirical 10th/90th percentiles of rolling-origin validation errors (per lead hour and per horizon total) and are produced only with at least 30 errors. The live API returns none (no validation split on live data).
- **Outputs** (`forecast()`): predicted kWh (hourly and horizon total), horizon, model name and version, input coverage over the last 168 h, input provenance, optional interval, `kind: "FORECAST"` (distinct from `MEASURED`), and an unavailable reason when history is insufficient.
- **Selection.** On simulated data the seasonal methods win and the regression model does not beat them, so no heavier ML model was introduced. `seasonal_profile` is the default; this choice rests on simulated data only.

## 5. Anomaly detection (`energy_anomaly_service`)

Baseline: mean zone power per (day-of-week, quarter-hour) from the training window; noise scale from out-of-sample validation residuals per (weekend, hour). A step is high when it exceeds the baseline by max(5 x scale, 250 W); runs of at least 2 valid steps (merged across at most 2 normal steps) become candidates. Classification uses occupancy decisions and the timetable:

| Type | Condition |
|---|---|
| `device_left_on_unoccupied` | zone VACANT (confidence >= 0.85, no conflict) for >= 80% of a run of >= 4 steps, explained by a switchable non-critical device |
| `unscheduled_use` (info) | outside the timetable but the zone is OCCUPIED |
| `after_hours_consumption` | outside the timetable, occupancy not confirmed vacant (the text says vacancy is **not** claimed) |
| `consumption_spike` / `baseline_deviation` | otherwise, by duration (<= 8 steps or longer); in-session excess up to 1 kW with an OCCUPIED zone is info "explained by occupancy" |
| daily `baseline_deviation` | day >= 20% and >= 3 kWh above expectation, no other event, >= 90% valid steps |

Severity: info (< 0.25 kWh or explained), low, medium (>= 1.5 kWh), high (>= 6 kWh). Every anomaly carries severity, explanation, supporting readings (observed and expected W), occupancy context, provenance and the sentence "Investigation signal only: not proof of equipment failure or waste". **Missing readings never create an anomaly**: they break runs and appear as `data_gaps`. UNCERTAIN occupancy is never described as unoccupied. Live detection needs 21 days of history and has no occupancy history, so it never uses the "unoccupied" type.

## 6. Optimisation (`energy_optimization_service`) - advisory evaluation only

The harness replays simulated days under three policies against the as-is baseline:

1. **Fixed schedule:** HVAC on from 30 min before to 15 min after timetabled sessions, lighting and plugs from 15 min before; ignores who is present.
2. **Existing rule-based (modelled):** no action while the building is open (07:30-18:30 weekdays); after closing, non-critical loads go off once sensors report the room empty; unknown changes nothing. An approximation of `automation_engine.py` from reading it, not a replay.
3. **Occupancy-aware adaptive:** recommends a load OFF only after two consecutive confident VACANT fusion decisions (30 min); never on UNCERTAIN, OCCUPIED, conflict or no data; HVAC keeps pre-conditioning ahead of a timetabled session; OCCUPIED releases the hold. It can only withhold power the operators would have supplied, never add load.

Measured per policy: energy and estimated saving (kWh, %), comfort lost (occupied zone-minutes with HVAC or lighting off), unoccupied device runtime, shutdown and false-shutdown counts, shutdowns without confident vacancy, critical/manual-only state changes, occupancy data coverage and UNCERTAIN fraction, and the range over 5 simulator seeds as the (limited) uncertainty estimate.

Live recommendations (`/recommendations/{zone}`) reuse the Phase 3A gate: zone must be VACANT, confidence >= 0.85, no conflict, all-REAL evidence <= 120 s old, existing engine not OCCUPIED, no emergency override; then each device is excluded if CRITICAL, manual-only or non-controllable. The estimated saving is the device's `current_power` with its source, or "Unavailable" when unmetered. No command is ever issued (`commands_issued: 0`).

**Integration path (not built):** shadow mode (log recommendations next to the automation engine's own decisions), then veto-only (fusion can block an automatic shutdown, never trigger one), through the existing `AutomationLog` trail. Each step needs real-data validation first.

## 7. Simulation scenarios (`energy_simulation_service`)

Four weeks, 15-minute steps, three zones (lecture hall, lab, server room), nine devices (HVAC, lighting, plugs, manual-only bench equipment, CRITICAL server and cooling). Counter-based hashing makes records independent of call order. Every record is `source: SIMULATED`; a digest of each scenario is pinned in tests and recorded in the results file so stale results are detected. Events occur in the test week (days 21-27).

| Scenario | What is injected | Ground truth |
|---|---|---|
| normal_lecture_day | ordinary week; one isolated 15x glitch in training | none |
| weekend | two empty days, no timetable | none |
| holiday | Wednesday timetable lists sessions, nobody attends | none (waste is a timetable error) |
| empty_building | exam-break week, timetable still listed | none |
| unexpected_occupancy | untimetabled lab Saturday and hall Sunday use | none (legitimate use) |
| hvac_after_hours | hall HVAC left on 18:30 to 06:00 | 1 left-on event |
| lighting_left_on | lab lighting left on 18:30 to midnight | 1 left-on event |
| missing_energy_readings | hall meters silent 7 h plus 8% random drops | none (gaps only) |
| sensor_failures | hall occupancy sensors error 08:00-23:00 while lighting left on; lab mmWave silent a day | 1 left-on event, occupancy UNCERTAIN |
| abnormal_spike | +3.5 kW on lab plugs for 45 min during a session | 1 spike |
| high_occupancy_high_demand | 1.8x attendance and a 110-person evening event | none (legitimate demand) |

Occupancy evidence (per-minute PIR and mmWave, with failures) is run through the real fusion engine, so the policies see realistic, sometimes uncertain decisions.

## 8. API (all GET, admin only, read-only: a test records the SQL and finds only SELECTs)

`/api/energy-intel/`: `status` (counts by source, latest reading, staleness, history days, readiness, limitations), `current` (per-device power with source and age; total only from fresh sourced devices), `series` (hourly, with coverage/provenance/flags), `forecast` (live, labelled FORECAST, unavailable with a reason when under 14 days of history), `anomalies/{zone}` (needs 21 days), `recommendations/{zone}`, `simulation/scenarios`, `simulation/scenarios/{name}?model=&origin_hour=` (series, forecast from an origin using only earlier history, anomalies with score, policies, data quality), `simulation/evaluation` (stored results plus a `stale` flag).

## 9. Dashboard (Campus Intelligence, "Energy AI" tab)

Live: data status with limitations, current measured consumption (unknown or stale shown as Unavailable, total only from fresh sourced devices), building history with forecast, zone anomaly feed and advisory recommendations. Simulation: scenario, model and forecast-origin selectors, measured vs forecast chart (measured simulated = amber solid, measured real = navy solid, forecast = dashed blue with an interval band when calibrated, gaps drawn as gaps), horizon totals with intervals, anomaly feed, zone and building comparison (missing hours counted, totals marked lower bounds), policy comparison with ESTIMATE chip and 5-seed range, explainable example recommendations, data quality. Evaluation: forecast, anomaly and optimisation tables with a stale-results warning. Verified with a jsdom harness on responses captured from the real backend (39/39 checks plus the access-denied path); a real-browser check against the running dashboard and backend (Live and Simulation views, signed-in admin session) found and fixed one defect: a device with a power value but no stored reading was counted as fresh in the live total (now excluded; regression test added). The Evaluation view and the access-denied view were not opened in the real browser (jsdom only).

## 10. Safety constraints (enforced and tested)

- Read-only everywhere; no write to any table, no MQTT, no automation call, no device command.
- CRITICAL, manual-only (`automatic_control_enabled` false) and non-controllable devices are never eligible; the harness counts state changes to them (0 in all 55 scenario-seed runs).
- UNCERTAIN, OCCUPIED, conflicting or missing occupancy never yields a shutdown recommendation (0 unconfident shutdowns for the adaptive policy); UNCERTAIN is never called unoccupied in anomalies.
- Live recommendations need REAL evidence; SIMULATED or MIXED evidence can never unlock a recommendation.
- Anomalies are investigation signals and say so; gaps never alert.
- Savings are labelled ESTIMATE and SIMULATED; unavailable values render as "Unavailable".

## 11. Tests (75 new)

`test_energy_data_quality.py` (16): missing, low coverage, units, invalid values, unknown source, future timestamps, duplicates, outliers vs sustained spikes, partial zone/building aggregation, provenance, staleness and gaps. `test_energy_forecast.py` (13): chronological split, leakage for every model, reproducibility, interval gating, MAPE rule, metrics, held-out evaluation, missing-data behaviour. `test_energy_anomaly.py` (12): detection of injected events, no false alerts on benign scenarios, gaps and glitches, occupancy explanations, UNCERTAIN wording, CRITICAL devices never blamed, provenance, held-out noise seeds. `test_energy_optimization.py` (17): scenario inventory, determinism and digest pin, constraints across all scenarios, eligibility, no unconfident shutdown across seeds, hold on UNCERTAIN, manual override, comparative behaviour, uncertainty ranges, static scan for any path to device control. `test_energy_intel_api.py` (17): admin-only, empty data, unknown power, stale exclusion, provenance MIXED, forecast/anomaly readiness, recommendations with protected devices, SQL read-only, scenario and evaluation endpoints, results freshness.

## 12. Limitations and risks

1. Everything quantitative is simulated; real accuracy and savings are unknown.
2. The simulator is strictly weekly-periodic and attendance follows the timetable, flattering seasonal models and the fixed schedule on normal weeks.
3. Intervals fail under regime change (24% coverage in an empty building).
4. Anomaly rules and thresholds were adjusted on the evaluated seed; held-out seeds produced 3 false alerts in 44 runs, all in the high-demand scenario.
5. The "existing rule-based" policy is a model of the engine, not the engine; its ~1% saving is an artefact of the simulated operators.
6. No weather input: temperature-driven HVAC variation appears as noise or low-level false positives.
7. Live data cannot support forecasts (<14 days) or anomalies (<21 days) yet, there is no occupancy-decision history, and the legacy loop records nothing for switched-off devices.
8. Savings use a simple demand model; real equipment has start-up peaks, comfort setpoints and inertia that are not modelled.
9. Correlated occupancy-sensor failures (see `AI_OCCUPANCY_EVALUATION.md`) would translate into false shutdown recommendations; the strict false-shutdown count here only exercises arrival-boundary cases.
10. Not wired into automation; doing so needs shadow-mode validation on real data first.
