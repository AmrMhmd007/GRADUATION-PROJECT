# AI occupancy engine: architecture and design

*Phase 3A, hardened in Phase 3A.1 (2026-11-15), branch `feature/campus-digital-twin`. Engine version `occ-fusion-1.0` (behaviour changes listed in section 13). Results are in `AI_OCCUPANCY_EVALUATION.md`.*

## 1. What it is, and what it is not

An additive, **advisory** occupancy engine. It combines PIR motion, mmWave presence, CO2, the timetable and recent history into one of three states (`OCCUPIED`, `VACANT`, `UNCERTAIN`) with a confidence, the evidence behind it, any conflicts, and the time of the last evidence. It is pure software: no hardware is required, and every input can come from a simulator, a test, an API call or, later, an ESP32 / Raspberry Pi / MQTT adapter.

It does **not** replace the existing automation engine, write to the database, publish to MQTT or command any device. The existing engine's "any fresh occupied signal wins" verdict remains the authority.

## 2. What already existed (audit)

| Area | Found | Used or left alone |
|---|---|---|
| `Zone`, `Sensor` (`PIR`, `MMWAVE`, `ESP32`, `DOOR_EVENT`, `RFID_EVENT`, `OTHER`), `OccupancyEvent` | Per-sensor boolean, `last_seen`, `data_source` (REAL or SIMULATED), event history | PIR and mmWave rows are read as evidence; event history feeds the history prior |
| `Zone.occupancy_state / confidence / evidence` and `automation_engine.sense_zone_occupancy` | Live OCCUPIED / EMPTY / UNKNOWN verdict; confidence is the weighted share of fresh signals that agree; any fresh occupied signal wins | **Unchanged.** Shown beside the fusion result, never overwritten |
| `OccupancyReading` and `occupancy_service` | Camera people-count with sensor status and REAL/SIMULATED | Read as `people_counter` evidence |
| `Schedule` (door timetable), `ZoneSchedule` (opening hours) | Course sessions per door; opening hours for automation | `Schedule` gives the timetable prior; `ZoneSchedule` is not used (operating hours are not sessions) |
| `AutomationRule`, `AutomationLog`, `Device.criticality`, `automatic_control_enabled`, `controllable`, `EmergencyOverride` | Rules with `minimum_confidence`, audit log with confidence and evidence snapshot, critical-device protection, manual-only flag, door overrides | Read by the advisory gate; nothing is written |
| MQTT telemetry (`mqtt_service`) | Occupancy node counts and sensor telemetry; HVAC temperature | No CO2 field or handler exists |
| Anomaly detection | Access-event anomalies (not occupancy) | Not related, untouched |
| Dashboard | "Occupancy" tab (counts, health, REAL/SIMULATED badges), room profile | Left as is; a new "Occupancy AI" tab was added |
| Tests and simulation | `PUT /api/sensors/{id}/reading` manual writes, `data_source` flags | A deterministic simulator did not exist |

**Gaps this phase fills:** a three-state answer with an explicit UNCERTAIN, conflict detection, CO2 evidence, a timetable that is a prior and never proof, explanations per decision, a reproducible simulator and an evaluation against baselines, and a dashboard view.

**Still missing after this phase:** CO2 telemetry storage and an MQTT handler for it; an ESP32 / door / RFID reliability model; any wiring into the automation engine; real labelled data.

## 3. Files

| File | Role |
|---|---|
| `backend/app/services/occupancy_fusion_service.py` | The engine: pure, deterministic, no database or clock |
| `backend/app/services/occupancy_simulation_service.py` | Deterministic simulator, 13 scenarios, every record `SIMULATED` |
| `backend/app/services/occupancy_evaluation_service.py` | Baselines, metrics, calibration |
| `backend/app/services/occupancy_intel_service.py` | Read-only database adapter and advisory automation gate |
| `backend/app/routers/occupancy_intel.py` | API (admin only), registered in `main.py` |
| `backend/scripts/evaluate_occupancy_fusion.py` | Writes `Documents/ai_occupancy_evaluation_results.json` |
| `backend/tests/test_occupancy_fusion.py`, `test_occupancy_simulation.py`, `test_occupancy_intel_api.py`, `test_occupancy_hardening.py` | 121 tests |
| `dashboard/src/components/physical/OccupancyIntelligence.jsx` (+ CSS, `api/client.js`, tab in `PhysicalWorkspace.jsx`) | "Occupancy AI" tab |

No database table, column or migration was added.

## 4. Data flow

```
Sensor rows (PIR, MMWAVE) ─┐
OccupancyReading (counter) ┼─> occupancy_intel_service.collect() ─> Evidence[] ─┐
Schedule (timetable) ──────┤                                      ScheduleContext ├─> fuse() ─> Decision
OccupancyEvent (history) ──┘                                      HistoryObs[]  ──┘               │
simulator / API payload ──────────────────────────────────────────────────────────────────────────┘
                                                              Decision ─> automation_advice()  (read-only)
```

## 5. Evidence and validation

An `Evidence` has `kind` (`pir`, `mmwave`, `people_counter`, `co2`), `ts` (observation time), `value`, `status` (`ok`, `degraded`, `error`), `source` (`REAL` or `SIMULATED`, always explicit) and an optional `sensor_id`.

A reading is excluded, and listed with the reason, if: the kind or source or status is unknown; `status` is `error`; it has no timestamp; its timestamp is more than 5 s in the future; the value has the wrong type (PIR/mmWave must be boolean, a count a non-negative integer, CO2 a finite number); or CO2 is outside 250 to 10 000 ppm. It is excluded as **stale** if it is older than the per-kind limit.

An excluded reading is never read as "vacant". No live evidence gives `UNCERTAIN`. A zone does not need every sensor type: absent types are simply reported in `missing_kinds`.

## 6. Formulas

Log-odds combination. For one decision:

```
logit(P_occupied) = prior + damping × Σ_i  f_i × w_i × LLR_i
```

**Presence sensors.** `LLR = ln(sens / fpr)` for a positive reading and `ln((1 − sens) / (1 − fpr))` for a negative one, with assumed values

| Kind | P(positive given occupied) | P(positive given vacant) | LLR positive | LLR negative |
|---|---|---|---|---|
| PIR | 0.70 | 0.12 | +1.76 | −1.08 |
| mmWave | 0.93 | 0.04 | +3.15 | −2.62 |
| People counter (count > 0) | 0.95 | 0.03 | +3.45 | −2.96 |

The PIR is deliberately weak on "no motion" because it cannot see still people; mmWave can.

**Freshness.** `f = 0.5 ^ (age / half_life)`, with half-lives PIR 60 s, mmWave 45 s, counter 90 s, CO2 300 s, and hard stale limits 180, 120, 180 and 900 s. Beyond the limit the reading is excluded. A degraded sensor gets weight `w = 0.5`.

**Short-window smoothing.** For each presence sensor, a positive reading inside its hold window (PIR 120 s, mmWave 90 s, counter 90 s) is kept over later negative readings; otherwise the latest reading is used. This stops one missed sample from declaring a room vacant. Several sensors of one kind: the strongest is used, the rest are marked redundant, and disagreement is reported.

**CO2** (slow, so weak and capped at ±1.0). With baseline 450 ppm, excess = ppm − 450, and a least-squares slope over the last 10 minutes (needs at least 3 samples spanning 4 minutes):

| Condition | LLR |
|---|---|
| slope ≥ +2 ppm/min and excess ≥ 60 | +1.0 |
| excess ≥ 250 and slope > −1 | +1.0 |
| slope ≤ −2 and excess ≥ 60 (emptied or ventilating) | −0.4 (0 if excess ≥ 400) |
| excess < 40 and flat | −0.8 |
| no slope: excess ≥ 250 / excess < 40 | +0.5 / −0.4 |
| otherwise | 0 |

**Priors (never evidence of presence).**

- Timetable: +0.4 if a session is timetabled now, −0.2 if the door has a timetable but no session now, 0 if no timetable.
- History: recent observations in the last 30 minutes with a 10-minute half-life, `0.6 × (2 × occupied fraction − 1) × min(1, n/3)`.
- The sum is clipped to ±1.0.

**Conflicts.**

- *Hard:* a presence sensor says present while mmWave or the people counter says absent. The summed sensor evidence is damped by 0.6, and the decision stays `UNCERTAIN` unless P ≥ 0.90 (or ≤ 0.10).
- *Soft:* PIR says no motion while another sensor says present (expected for still people); CO2 contradicting the presence sensors (CO2 lags); same-kind sensors disagreeing. Reported, no damping.

**Decision.**

```
P ≥ 0.75 and some live evidence is positive  → OCCUPIED
P ≤ 0.25 and some live evidence is negative  → VACANT, but only if a live mmWave or people counter is negative
                                                (a PIR cannot see still people) and no registered mmWave or
                                                people counter is silent (Phase 3A.1)
otherwise                                     → UNCERTAIN
```

`confidence` is P(state) for decided states (reported values are capped at 0.99 so nothing is shown as certain; decisions use the uncapped value), the leading side's probability for `UNCERTAIN` (with `leaning`), and 0 with `p_occupied = null` when there is no live evidence. Gates and conflict rules can only move a decision toward `UNCERTAIN`.

## 7. Output (`Decision`)

`state`, `confidence`, `p_occupied`, `leaning`, `reasons` (why uncertain: `no_live_evidence`, `hard_conflict`, `insufficient_margin`, `vacant_needs_stillness_capable_sensor`, `expected_sensor_silent`), `expected_silent` (registered mmWave or people counter with no live reading), `conflict {hard, soft, details}`, `data_source` (`REAL`, `SIMULATED`, `MIXED` or `NONE`; it now also counts the source of history observations used as a prior), `evaluated_at`, `last_evidence_at` (newest reading used), `last_reading_at` (newest received, even if stale), `evidence_age_s`, `contributions` (one item per reading with age, freshness, LLR, status and a note), `priors`, `missing_kinds`, a one-line `summary`, and `engine_version`.

## 8. Simulator

`occupancy_simulation_service` has 13 core scenarios (the headline evaluation) and 2 stress scenarios (`stress_mmwave_outage_still`, `stress_mmwave_blind_spots`, reported separately). It starts at a fixed Monday 09:00 UTC, steps one minute at a time, and uses one `random.Random` per sensor seeded from the scenario seed. It reads no clock and no database. Records are rounded and their SHA-256 is pinned in `test_occupancy_simulation.py`, so any change has to be deliberate.

| Scenario | Situation |
|---|---|
| `empty_room` | Nobody present |
| `normal_lecture` | Students arrive, sit still for a lecture, leave |
| `students_enter_leave` | Small groups come and go, no timetable |
| `pir_false_positives` | Empty room, PIR bursts |
| `mmwave_stationary` | Two motionless students, PIR mostly silent |
| `co2_after_departure` | Lecture ends; CO2 stays high afterwards |
| `sensor_failure` | mmWave errors, PIR offline, CO2 reports 0 ppm |
| `stale_telemetry` | All telemetry stops; one sensor resends an old timestamp |
| `conflicting_sensors` | mmWave blind spot, then a stuck PIR in an empty room |
| `schedule_mismatch_empty` | Lecture timetabled, nobody comes |
| `unscheduled_occupancy` | Twelve people, no session timetabled |
| `pir_only_zone` | A zone with only a PIR |
| `co2_only_zone` | A zone with only a CO2 sensor |

Every record carries `"source": "SIMULATED"`. The simulator's noise parameters differ from the engine's assumptions on purpose (see the evaluation document).

## 9. API (all admin only, read-only, no writes)

| Method and path | Purpose |
|---|---|
| `GET /api/occupancy-intel/zones/{zone_id}` | Fuse the zone's real database evidence now; also returns notes (for example "CO2 unavailable"), the existing automation state and the last 3 hours of sensor events |
| `GET /api/occupancy-intel/zones/{zone_id}/advice` | The decision plus the advisory automation gate (section 10) |
| `POST /api/occupancy-intel/evaluate` | Stateless: fuse evidence supplied in the body (each reading must declare `REAL` or `SIMULATED`); nothing is stored. Intended for ESP32 / Pi payload testing |
| `GET /api/occupancy-intel/simulation/scenarios` | List the 13 core and 2 stress scenarios (each has a `group` field) |
| `GET /api/occupancy-intel/simulation/scenarios/{name}` | Per-minute timeline (ground truth, fusion state, P, conflict) and metrics |
| `GET /api/occupancy-intel/simulation/scenarios/{name}/decision?t=N` | Full explanation at minute N |
| `GET /api/occupancy-intel/simulation/evaluation` | Cached evaluation: core scenarios in `overall`, stress scenarios in `stress` (all SIMULATED) |

No existing endpoint or schema changed.

## 10. Automation integration (designed, advisory only, not activated)

`occupancy_intel_service.automation_advice` computes what the decision **would** allow. It issues no command, writes no log and changes no rule (a test checks the log count and zone state are unchanged).

A zone is eligible for an energy-saving action only if **all** hold: the fusion state is `VACANT`; confidence is at least 0.85; there is no hard or soft conflict; the evidence is all `REAL` (a `SIMULATED` or `MIXED` source can never authorise a real-device action); the newest evidence is no older than 120 s; the existing engine does not read the zone as `OCCUPIED`; and no emergency override is active on the zone's door. Each device is then excluded if it is `CRITICAL`, marked manual-only (`automatic_control_enabled` false, so manual overrides are respected) or not controllable.

Proposed wiring, **not implemented** (it changes real-device behaviour, so it needs its own verification phase):

1. *Shadow mode first.* Run fusion beside `process_zone_once`, log its verdict next to the existing one, and compare for a period. No action.
2. *Veto only.* Fusion may block or delay an action the existing engine wants (for example UNCERTAIN, or a conflict, extends the existing verification window). It may never make the engine act earlier or more aggressively.
3. *Same audit trail.* Any later use would write the fusion decision, confidence and `contributions` into the existing `AutomationLog.confidence` and `evidence_snapshot` fields, so decisions stay explainable and traceable with no new log format, and existing rules (`minimum_confidence`, grace periods) stay in force.
4. *Uncertain means no aggressive action.* UNCERTAIN and conflicting states map to "do nothing"; CRITICAL devices and manual-only devices are excluded everywhere.

## 11. Assumptions and limitations

- Every sensor parameter, threshold and prior size is an **assumption**, not measured. Tuning them needs labelled real data. They live in `FusionConfig`, not in the code paths.
- The naive-Bayes combination treats sensors as conditionally independent given occupancy. PIR and mmWave errors can be correlated (HVAC airflow, doors), so the combined confidence can be over-optimistic.
- A timetable is a prior only; it never decides alone, and a scheduled session with no sensor evidence is `UNCERTAIN`.
- History is built from the engine's own earlier confident decisions in the simulation, so it can reinforce errors; it is capped small.
- CO2 depends on room volume, ventilation and door state, none of which are modelled; it is capped weak.
- No CO2 telemetry exists in the backend, so live CO2 evidence is unavailable until a handler and store are added. ESP32 / door / RFID sensors are listed as "not modelled" and ignored, and `OTHER` sensors are excluded in favour of the people-counter readings.
- The engine is not real-time-verified: it has never seen a real sensor stream. **Correlated sensor failure is not solved:** when PIR and mmWave both miss still occupants, the engine can report VACANT, and its confidence is over-confident under correlated errors. The existing automation verification window is the protection.
- Occupancy is a presence estimate, not a head count and not identity. Nothing identifies a person.

## 12. Verification status

See `PHASE_3A_1_HARDENING_REPORT.md`: full backend suite run, independent reproduction of the evaluation, and a real-browser check of the Simulation and Live zone views (the access-denied view was checked in jsdom only).

## 13. Phase 3A.1 corrections (confirmed by testing)

| Defect found | Fix |
|---|---|
| A PIR "no motion" alone, or a silent or failed mmWave beside a quiet PIR, could give a confident VACANT, especially outside a timetabled session | VACANT needs a live negative from mmWave or a people counter, and is withheld if a registered one is silent (`FusionConfig.vacant_requires_stillness_sensor`, default on). The database adapter and simulator pass `expected_kinds` |
| Reported confidence reached 1.0 and the summary text said 100% | Reported confidence and P(occupied) are capped to 0.99 / 0.01, and the summary uses the capped value |
| Simulated history could influence a REAL decision without changing the label | History sources now feed `data_source`, so REAL sensors plus SIMULATED history read MIXED and advice is blocked |
| `NaN` / `Infinity` in a posted reading caused HTTP 500; arbitrary objects were echoed back | Readings are sanitised before echoing; strict JSON is guaranteed |
| Live timeline events had no provenance | Each event carries the sensor's `data_source`, or `UNKNOWN` |
| A stale old sample next to a fresh one from the same sensor showed as "stale" | Marked `superseded`; "stale" is kept for sensors with nothing newer |
| The UNCERTAIN card labelled a leaning probability as "Confidence" | Shown as "Leaning probability"; uncertain reasons are explained in words |
| The scenario decision endpoint duplicated the evaluation's history logic | It now calls `evaluation_service.decision_at`, so one code path decides |

No weight, sensitivity, threshold or prior size was changed. The hold window and the gate are structural choices; their effect is measured in `AI_OCCUPANCY_EVALUATION.md` sections 5 and 6.

Known and unchanged: the timetable uses the server's local clock (the legacy `Schedule` convention); `ESP32`, `DOOR_EVENT`, `RFID_EVENT` sensors are not modelled; several sensors posted without ids are treated as one sensor; correlated sensor failure remains unsolved.
