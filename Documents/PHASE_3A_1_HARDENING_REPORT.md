# Phase 3A.1: Occupancy AI hardening and verification report

*2026-11-15, branch `feature/campus-digital-twin`, local only (not pushed, not merged, `main` untouched). Reviewed commits: c7685f7, 4106e22, bd3e1d5. Everything about the evaluation is **SIMULATED**.*

## 1. Summary

The audit found real defects, mainly a way for the engine to say VACANT with high confidence for a room that was occupied. They are fixed and covered by regression tests. The full backend suite passes, the independent re-computation of the evaluation matches the engine's own numbers exactly, and the dashboard tab was checked in a real browser for the simulation and live-zone views. One failure mode (correlated misses by every presence sensor) is **not** fixed and is documented as a known limitation. Fusion is still not connected to any device control.

## 2. Full backend regression

Run on the final code, in 10 chunks (the tool time limit prevents one single run), covering every file in `tests/`:

| Chunk | Passed | Failed | Skipped |
|---|---|---|---|
| 0 | 97 | 0 | 0 |
| 1 | 98 | 0 | 0 |
| 2 | 73 | 0 | 0 |
| 3 | 100 | 0 | 0 |
| 4 | 92 | 0 | 0 |
| 5 | 85 | 0 | 0 |
| 6 | 82 | 0 | 0 |
| 7 | 84 (1 warning) | 0 | 0 |
| 8 | 75 | 0 | 0 |
| 9 | 31 | 0 | 0 |
| **Total** | **817** | **0** | **0** |

Collected: 817 tests = the 777 that existed before Phase 3A.1 plus the 40 new hardening tests. A first full run before any 3A.1 change also gave 777 passed, 0 failed, 0 skipped. The one warning is a pre-existing SQLAlchemy identity-map `SAWarning` in `test_org_hierarchy.py`, unrelated. No test was weakened; one assertion in `test_occupancy_intel_api.py` was updated from "13 scenarios" to "15 scenarios (13 core, 2 stress)" because the scenario list legitimately grew. No unrelated production code was touched.

## 3. Fusion engine audit

### Verified correct
- **Log-odds arithmetic.** `LLR = ln(sens/fpr)` or `ln((1-sens)/(1-fpr))` reproduces the displayed contributions: PIR +1.76 / -1.08, mmWave +3.15 / -2.62, people counter +3.45 / -2.96 (checked by hand and visible in the explanation tables). The sigmoid is numerically stable for large inputs.
- **Evidence weighting.** Freshness `0.5^(age/half_life)` decays toward zero, never toward the opposite sign. A degraded sensor counts half.
- **Stale and invalid evidence** is excluded and listed with a reason; it is never read as vacant (unit tests and the stale-telemetry scenario).
- **Missing evidence.** No live evidence gives UNCERTAIN with confidence unavailable, never 0% or vacant. Missing CO2 is not a reading and not zero.
- **Priors.** A timetable or history alone never produces OCCUPIED or VACANT; the schedule prior cannot flip a negative sensor reading in session (tests).
- **Conflicts.** PIR-motion with mmWave-empty is a hard conflict (damped, UNCERTAIN unless P is at least 0.90); PIR-silent with mmWave-present is only soft because PIR cannot see still people.

### Defects found, fixed, and tested (`tests/test_occupancy_hardening.py`)

| # | Defect | Evidence | Fix |
|---|---|---|---|
| 1 | **Confident VACANT from a PIR "no motion" alone** outside a session (P 0.229, "VACANT 77%"), and with vacant history (86%) | probe; PIR cannot see still people | VACANT needs a live negative from mmWave or a people counter |
| 2 | **Silent, stale or errored mmWave beside a quiet PIR gave VACANT** while the room was occupied | probe: 29 wrong steps in one custom scenario; 58 of 100 occupied steps in `stress_mmwave_outage_still` | VACANT withheld if a registered mmWave or people counter has no live reading (`expected_kinds`, supplied by the database adapter and simulator). That scenario now has 0 wrong VACANT steps |
| 3 | Reported confidence reached 1.0 and the summary said "100%" (seen in the real browser next to a tile showing 99% after the cap) | real-browser screenshot | Reported values capped at 0.99 / 0.01 and the summary uses the capped value |
| 4 | **Provenance leak:** SIMULATED history could influence a REAL decision that was still labelled REAL | code audit | History sources now feed `data_source` (MIXED), and advice is blocked for anything not REAL |
| 5 | `NaN` / `Infinity` in a posted reading caused **HTTP 500**; arbitrary objects were echoed back | probe against the API | Readings sanitised; strict JSON guaranteed |
| 6 | Live timeline events had no source label | audit | Each event carries `data_source` or `UNKNOWN` |
| 7 | An old sample beyond the stale limit looked like a stale sensor even when a fresh reading existed (real browser) | screenshot | Marked `superseded` |
| 8 | UNCERTAIN card showed a leaning probability under the label "Confidence" | audit | Relabelled "Leaning probability"; reasons explained in words |
| 9 | Scenario decision endpoint duplicated the evaluation's history logic | audit | One shared code path (`decision_at`) |

No weight, sensitivity, threshold or prior size was changed.

### Hold window and optimistic bias (confirmed)
- On the core set the hold window lowers the fail-safe false negative rate from 0.0476 to 0.0054, because the core simulator's mmWave misses are **independent per minute**.
- With correlated 8-minute blind spots (stress) the hold window helps much less (stress false negative rate 0.190 without it, 0.130 with it), and 26 confident VACANT-while-occupied steps remain either way.
- It adds about one minute of delay before VACANT after people leave.
- **Conclusion:** the headline core false negative rate (0.5%) is optimistic. The stress figure (13%) is the more realistic indication, and neither is a real-world rate.
- The hold window and the gate were both introduced after looking at results on the same scenarios, so the numbers are biased in their favour.

### Calibration
- Core: Brier 0.0415, ECE 0.0570. At decision level, confidence of 0.95 or more was correct about 99.5% of the time on core, and mid-range decisions were under-confident (stated about 0.80, correct about 0.95).
- Stress: Brier 0.3186, ECE 0.3956. Decisions reported at 0.95 or more were correct only about 71% of the time. **The confidence is not a calibrated probability when sensors fail together.**

## 4. Evaluation integrity (independent reproduction)

`outputs/verify/verify_eval.py` (a scratch script, not committed) re-ran the evaluation with its own loop, its own ground truth taken directly from each scenario's occupant segments (and asserted equal to the simulator's), its own PIR-only and timetable baselines, and its own metric code. It does not call `occupancy_evaluation_service`.

- The pre-hardening run reproduced the original published confusion matrices exactly: fusion fail-safe TP 730, FP 226, TN 599, FN 5; PIR-only 438/155/670/297; timetable-only 446/98/727/289.
- The hardened core run reproduced the committed results exactly: fusion fail-safe TP 731, FP 245, TN 580, FN 4; Brier 0.0415; ECE 0.0570.
- The harsher-noise core and stress runs matched the committed results exactly (core 728/346/479/7; stress 169/11/29/31).
- Positive class is occupied; false positive rate is FP/(FP+TN), false negative rate FN/(FN+TP); coverage is decided steps over all steps; fail-safe counts UNCERTAIN as occupied.

Headline numbers (SIMULATED): see `AI_OCCUPANCY_EVALUATION.md`. Core, hardened, fail-safe: accuracy 0.8404, recall 0.9946, false positive rate 0.2970; decided-only accuracy 0.9830 at coverage 0.7929. Stress, fail-safe: accuracy 0.8667, false negative rate 0.1300.

Caveats that remain: results come from 15 hand-written scenarios of an invented simulator; steps are autocorrelated; history is self-referential.

## 5. Data provenance audit

| Check | Result |
|---|---|
| REAL / SIMULATED / MIXED / NONE never confused | Every decision carries `data_source`; scenarios, timelines, evaluation and decisions say SIMULATED at top level; REAL sensors plus SIMULATED history now read MIXED (fixed). Tests cover REAL, SIMULATED, MIXED and NONE |
| Missing CO2 not zero | No CO2 contribution exists when there is no CO2 telemetry; a live-zone note says so; `missing_kinds` lists it. Out-of-range 0 ppm is rejected as invalid |
| Missing sensors not vacant | Silent sensors give UNCERTAIN; sensors with no recorded `data_source` are excluded, not assumed REAL |
| Stale data visible | `stale` chips with age and reason in the evidence table (seen in the real browser); superseded samples labelled as such |
| No fabricated metrics | Unavailable confidence and last evidence render as "Unavailable" (real browser); metric ratios with no denominator are `null`/"n/a"; P(occupied) is null without live evidence |
| API provenance | Preserved in every response; live timeline events now carry a source |

## 6. Automation safety

- **Read-only, proven three ways.** (1) A test records every SQL statement executed while calling all seven endpoints (zone decision, advice, scenarios, scenario run, scenario decision, evaluation, stateless evaluate): only SELECT statements occurred. (2) A source scan of the five advisory modules finds no import of `mqtt_service`, `automation_engine` or hardware modules, no `publish_`, relay, commit, flush, `db.add/delete/execute`. (3) The advice endpoint leaves `AutomationLog` and the zone's state unchanged (test).
- **Cannot command devices.** The advisory service returns `advisory_only: true, commands_issued: 0` and has no code path to a command function.
- **Manual overrides respected.** A device with `automatic_control_enabled` false is never eligible; an active emergency override on the zone's door blocks the zone.
- **Critical devices.** A CRITICAL device is never eligible, even when the zone qualifies, including a CRITICAL device that is not manual-only (test).
- **UNCERTAIN and OCCUPIED never qualify**, in all 15 scenarios (test); simulated data can never qualify because only REAL evidence is accepted.
- **Existing automation stays authoritative.** If the existing engine reads the zone as OCCUPIED, advice is blocked. Fusion is not wired into `process_zone_once`.

## 7. Frontend verification

- `npm run lint`: 15 warnings, 0 errors (the same warning count as before Phase 3A). `vite build`: succeeds.
- **jsdom** (real components, API responses captured from the real backend): 25/25 checks on the data path (scenario selector with stress labels, timeline, scrubber, chart click, decision explanation, evaluation tables for core and stress, expected-sensor-silent card, stale chips, "Leaning probability", silent zone showing Unavailable and No data, stale-sensor zone, REAL-data zone, advisory wording, no console errors) and 2/2 on the access-denied path.
- **Real browser** (Chrome, your running dashboard at localhost:5173, already signed in as admin): opened Campus Intelligence > Occupancy AI; the Simulation view loaded 15 scenarios, the timeline chart rendered with the conflict markers and thresholds, clicking the chart moved the scrubber (minute 40 to minute 99) and reloaded the decision, the evidence table showed used, trend-sample and stale readings, and the SIMULATED banner and chips were present. Live zone showed "Room A101": UNCERTAIN, Leaning probability "Unavailable", Last evidence "Unavailable", "No data" source chip, CO2 unavailable note, "no sensor events", and the advice check returned "Blocked" with the reason. Screenshots are in `AIU-Phase-3A1-screenshots` on your Desktop. Screenshot 01 shows the "100%" text defect that was then fixed, so it differs from the current code.
- **Not tested in a real browser:** the access-denied view (it needs a non-admin session; checked in jsdom only), the REAL-data chip (no real sensors exist), switching scenarios and dragging the slider (only the chart click was exercised), and narrow screens. The backend that served the browser reloaded my edits partway through, so the browser saw a mix of before and after versions of some fixes; the final state is covered by jsdom and the test suite.
- Observation: for a zone with no sensors the existing automation engine still showed its stored verdict "EMPTY" while fusion said UNCERTAIN with no live evidence. That divergence is expected (the stored verdict can lag), and is why the UI says the existing engine remains the authority.

## 8. Documentation updated
- `AI_OCCUPANCY_ENGINE.md`: corrections (section 13), gate, outputs, API, limitation.
- `AI_OCCUPANCY_EVALUATION.md`: regenerated with core, stress, before/after hardening, hold-window analysis, decision-level calibration, harsher noise and the reproduction note.
- `ai_occupancy_evaluation_results.json`: regenerated.

## 9. Remaining risks
1. **Correlated sensor failure** (PIR and mmWave both miss still occupants) still yields VACANT, and confidence is over-confident there. Protection is the existing verification window.
2. All sensor parameters are assumed; there is no real labelled data. Nothing here is a real accuracy.
3. PIR-only zones can never be declared VACANT now (always UNCERTAIN): safe, but no energy saving from them.
4. The timetable uses the server's local clock (legacy `Schedule` convention); a server in UTC would shift sessions by the campus offset.
5. No CO2 store or handler exists; ESP32, door and RFID sensors are not modelled; several sensors posted without ids count as one.
6. Results were tuned on the data they are reported on (hold window, gate): optimistic.
7. Fusion is advisory and unwired; wiring it needs the shadow-mode phase described in `AI_OCCUPANCY_ENGINE.md`.
8. The running dev backend picked up changes mid-session; restart it before judging the final behaviour in a browser.
