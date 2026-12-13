# Pre-registration P10-B (PRE-FREEZE REVIEW DRAFT): does direction-dependent compensation add real tracking improvement beyond standard time-delay compensation on servo ID 1?

- **Status: DRAFT, NOT FROZEN, NOT APPROVED.** Written 2026-12-12 by Claude Code (AI) for the researcher's review. This is revision 2, the pre-freeze review; §11 lists what changed against revision 1 and why. No P10 data exist.
  - **Internal self-registration.** It is not registered with any external registry, and there is no external timestamp.
  - **Freezing** happens only after the researcher approves this text. Then `py scripts/analyze_p10_b.py --freeze` hashes into `prereg_hash_p10_b.json`:
    - this file;
    - the code;
    - the parameter source, `results/run_real_v2/real_v2_report.json`.
  - The REAL analysis uses only recordings stamped after the freeze, and it runs once.
- **Freezing is not permission to drive the robot.** B still needs:
  - the P0 check (§8);
  - the researcher's explicit approval of the study;
  - a phrase for every run.

  That the runner is on the hardware-write list means only that the code passed review. It is not an approval.
- **Data label:** REAL_HARDWARE_COMMANDED_SINGLE_JOINT. MAX-E1, servo ID 1, robot supine.
  - **Settings, the same as C4/R:**
    - Goal PWM 265;
    - Profile Velocity 30;
    - Profile Acceleration 0.
  - **Write path:** the frozen `gate2_control.run`.

## 0. The research question
**Main question:** does the **direction-dependent** compensation (a model-based offset that depends on whether the joint last moved up or down) give a real improvement in control performance **in addition to** a standard time-delay compensation?

The time-delay part is not the novelty, so it is a baseline. The study is a 2 × 2 factorial, so that each part and their combination can be compared on the same targets.

**Control performance** means how close the joint comes to the target the user wanted: the **uncompensated target r**.
- Every metric is computed against r, in every condition.
- **The compensated command u is never used as the reference.** A test checks this: when the joint follows u perfectly in BPD, the error against r is the size of the offsets, not 0.
- How well a model predicts the joint is a different question. It is reported separately as exploratory, labelled "not control performance".

### What was seen before drafting (exploratory)
- **C4 tracking RMSE against the target:** 1.48°.
- **Counterfactual on recorded data:** shifting the measured response back by about 0.12 s reduced this to 0.64°. Nothing was commanded.
- **Sine lag:** 0.094–0.108 s.
- **Hold errors:** 8.33 ticks after raising, −0.63 ticks after lowering.
- **On the M2b model plant:** preview + direction offsets reduced the RMSE from 1.58° to 0.42°.
  - That plant is the model the compensation was built from, so the number is optimistic.
  - On a plant without asymmetry, the direction offsets made the holds worse.

None of this shows that any compensation works on the robot.

## 1. Conditions (2 × 2 factorial; `src/maxe1lab/p10_commands.py`, hashed)
All parameters are fixed from data recorded **before** this study. Nothing is fitted on P10 data.

| | Preview (temporal) | Direction offsets | Command sent u(t) |
|---|---|---|---|
| **B0** | – | – | u = r (no compensation) |
| **BP** | ✓ | – | u(t) = r(t + 0.10 s) |
| **BD** | – | ✓ | u = r − 5.566 ticks after a raising move, r − 1.505 after a lowering move |
| **BPD** | ✓ | ✓ | the preview, then the same direction offsets |

**What the parts are:**
- **Preview** is **planned-trajectory feed-forward (preview compensation).**
  - It sends the target 0.10 s early, using the fact that the whole target trajectory is known before the run.
  - It is not real-time closed-loop control. Nothing is measured and fed back.
  - It applies only where the future target is known.
- **Direction offsets** are open-loop feed-forward from a fixed model.
  - The values are the M2b bias ± dead band, fitted on the REAL-v1 training set T.
  - They are not adapted during or after the study.
- The empirical-offset condition of revision 1 (B3, offsets taken from seen hold errors) is dropped. It answered no question of the factorial, and it used seen data.

## 2. Targets: 8 shapes, none used before
| Name | Content | Holds (steady state) |
|---|---|---|
| B_steps | 12 irregular levels (fixed list written by hand), holds 0.6–1.2 s, ±95 ticks | yes |
| B_steps2 | a second fixed list of 12 levels, holds 0.7–1.2 s | yes |
| B_stair | staircase of 40-tick steps in both directions, 1.2 s each | yes |
| B_mixed | levels reached from above and from below with different step sizes, 1.0 s holds | yes |
| B_sine035 | 80 ticks, 0.35 Hz | – |
| B_sine08 | 50 ticks, 0.8 Hz | – |
| B_tri | triangle 80 ticks, 0.3 Hz | – |
| B_msine | 0.25 + 0.55 + 1.0 Hz, peak 90, tapered | – |

**Every run**
- Pre-positioning to HOME 1500 from below, 4.3 s.
- The start must lie in 1460..1540, set by hand with torque off.
- Then the target, then 1.0 s at HOME.

**Offline checks** (`check_all`, every target × condition at both edges of the start range: PASS, 53 combinations in all P10 studies):
- Range 1394..1595, inside the 1211..1667 visited so far.
- Offsets ≤ 160.
- Jumps ≤ 143 ticks.
- Continuous rate below 0.9 × 469 tick/s.
- No added direction reversals.

## 3. Sessions and order
- Two sessions, S1 and S2, each with all 32 (target × condition) runs once: **64 runs** in total.
- The order is a block-balanced Latin square.
  - Each session has 4 blocks of 8 runs. Every block contains each target once and each condition twice.
  - The condition of target i in block b is condition (i + b + shift) mod 4, with shift 0 in S1 and 2 in S2.
  - The order inside a block is a fixed permutation, numpy seeds 2026121211 (S1) and 2026121212 (S2).
  - The orders are written out in `scripts/run_p10_session.py`, so no software version can change them.
  - So drift, fatigue and heating within a session fall equally on all four conditions. A test checks the balance.
- Rest of 30 s between runs. The arm is set to the start range by hand, with torque off.

## 4. Metrics: all against the uncompensated r
- **RMSE (°)** and **max |error| (°)**, 1 tick = 0.0879°.
- **Hold error (ticks):** |q − r| at each hold (≥ 0.6 s) of the four step targets.
  - Each hold is evaluated at the last sample ≥ 0.12 s before the hold's last sample.
  - Why: a previewed command already moves to the next level 0.10 s before the target changes. Without the guard, BP and BPD would be charged with the next move. The guard is the same for every condition, and it is varied in the sensitivity analysis.
- **Overshoot (ticks):** the largest excursion beyond each new step target, on the step targets.
- **Evaluation window:**
  - **primary:** t ≥ 4.3 s (the target plus the final 1 s at HOME).
  - **Sensitivity windows** ("waveform": the target only, without the final hold; "late": t ≥ 4.8 s, dropping the first 0.5 s after pre-positioning) check that the choice of window does not favour one method.
- **Side effects (descriptive):**
  - settling time to within 3 ticks;
  - largest |u − r|;
  - direction reversals added to the command;
  - the Present PWM at the evaluated hold samples (PWM is not torque, current or energy).

## 5. Hypotheses and decisions (`scripts/analyze_p10_b.py`, hashed)
### 5.1 Units
- **RMSE and max error:** the **target** (n = 8). The difference of a contrast is averaged over S1 and S2 for each target.
- **Hold error and overshoot:** the **(step target × session) cluster** (n = 8). The paired holds of the two conditions are averaged inside the cluster.
  - The two sessions of one target share its shape, so they are not fully independent.
  - The per-target means are reported as well (`P2_by_target_session_mean`), so a decision carried by one target is visible.

### 5.2 Primary (family of 2, Holm)
| | Contrast | Metric | Decision: supported if |
|---|---|---|---|
| **P1** | BPD − BP | RMSE | one-sided Wilcoxon (less), Holm-adjusted p < 0.05, **and** bootstrap 95 % CI of the mean < 0, **and** mean ≤ −0.05° |
| **P2** | BPD − BP | hold error | the same rules, with mean ≤ −1 tick |

- P1 and P2 are the main question: do the direction offsets add to the preview?
- With n = 8, the smallest one-sided Wilcoxon p is 1/256. A Holm-adjusted p < 0.05 needs a raw p < 0.025 for the smaller of the two, which allows **at most 2 of the 8 units to be positive, and only the two smallest**. The test is strict by design.

### 5.3 Secondary (family of 4, Holm)
| | Contrast | Metric | Threshold |
|---|---|---|---|
| S1 | BP − B0 | RMSE | ≤ −0.20° |
| S2 | BD − B0 | hold error | ≤ −1 tick |
| S3 | BD − B0 | RMSE | ≤ −0.05° |
| S4 | BPD − B0 | RMSE | ≤ −0.20° |

The decision rules are the same as for the primary.

### 5.4 Non-inferiority (side effects must not get worse by more than 2 ticks)
| | Contrast | Metric | Non-inferior if |
|---|---|---|---|
| N1 | BPD − BP | max error | bootstrap 95 % CI upper bound < +2 ticks |
| N2 | BPD − B0 | max error | idem |
| N3 | BPD − BP | overshoot | idem |
| N4 | BPD − B0 | overshoot | idem |

### 5.5 Sensitivity (pre-specified; single tests, no Holm)
- P1 on the "waveform" and "late" windows.
- P2 with hold guards of 0.06 s and 0.20 s.
- A primary decision is called **robust** only if every variant gives the same decision (`P1_robust`, `P2_robust`). A decision that is not robust is reported as such.

### 5.6 Descriptive, no decision
- The factorial interaction (BPD − BP) − (BD − B0) for RMSE and hold error, with a bootstrap CI.
- Results by session.
- Means by condition.
- Settling time.
- Side effects.
- **Exploratory:** model prediction RMSE (M2b rollout of the sent command vs measured q) by condition. It is labelled **"not control performance"** and is never used as evidence.

## 6. Exclusions, re-records, stops
- **Exclusion rules:** the same as P10-MECH §10.1:
  - the frozen `load_gate2_trial` rules;
  - the start inside 1460..1540;
  - |start − probe| ≤ 3.
- **Stop rules:** the same as P10-MECH §10.2:
  - the gate2 automatic stops;
  - operator stops;
  - two stops in one session end the session.
- **Re-records and stopped runs:**
  - A run excluded for measurement quality (dt CV, valid fraction, start moved) is re-recorded up to **3 times** (P10-MECH §10.1, `MAX_REREC = 3`).
  - A stopped run is re-recorded **once**, at the end of the same session, by the researcher after the cause is known.
  - Stopped runs are listed in the report with their stop reason and their data up to the stop (`stopped_runs`). They are never silently dropped.
  - Stopped runs do not enter the tests. A stop in B is a safety or measurement event, not a control result. Whether stops happen more often in one condition is reported.
- **Incomplete design:** if any of the 64 recordings is still missing after these re-records, **no hypothesis is evaluated**. The recordings are reported descriptively.

## 7. What a result will and will not be allowed to mean
- **P1 and P2 supported:** "on this joint, under these settings and on these 8 new targets in two sessions, adding the M2b direction offsets to the preview reduced the tracking error against the target."
  - This does not mean the model or its explanation is correct.
  - It does not mean the compensation generalises to other joints, loads, speeds or unplanned trajectories.
  - It is not self-calibration or sim-to-real.
- **Only S1 supported:** the preview alone helped. The direction offsets added nothing that could be shown.
- **Not supported:** reported as such, with every number. The compensation is not retuned on P10 data and then re-tested on the same data.
- **P1 and P2 disagree, a decision is not robust, or non-inferiority fails:** all are reported. None is hidden.
- B results are **not evidence for a physical mechanism.** An offset that helps is consistent with several mechanisms (P10-MECH §1.1).

## 8. Safety
- **P0** (P10-MECH §9.1): the researcher checks by hand, torque off, that the arm touches nothing over 1380..1610, and confirms the sign convention.
- **Range:** 1394..1595, inside the visited 1211..1667.
- **Settings:** Goal PWM, Profile Velocity and Profile Acceleration are the same as C4/R.
- **Command differences:**
  - The compensated commands differ from r by at most the direction offsets (≤ 5.6 ticks, about 0.5°), plus the 0.10 s preview.
  - The offsets move the command a few ticks toward raising. They do not add speed or range.
- **The gate2 automatic stops apply.**
- **Priority:** B is P1 in the P10 order, after the P0 check (P10-MECH §9.6).

## 9. Design check on synthetic plants (OFFLINE_SYNTHETIC; not robot data)
`scripts/simulate_p10_power.py` runs the whole 64-run study **1000 times** per scenario on hand-built plants (`src/maxe1lab/p10_fastsim.py`), through this analysis.

**Variation and scenarios:** the variation and the "+nuisance" settings are those of P10-MECH §8. The scenarios also include plants where the model behind the compensation is wrong:
- extra latency;
- no direction asymmetry;
- symmetric or direction-dependent friction without a load;
- a constant torque offset;
- load-dependent friction;
- parameters other than the model's.

**Correct decision in each scenario:**
- P2 should be supported wherever the plant has a direction-independent offset c, whatever causes it.
- P2 should not be supported where the plant has none.
- P1 has a fixed expectation only where the answer is clear from the plant.

Results: 1000 replicates per scenario. Sources in `results/p10_power_synthetic_2026-12-12/`: `p10_power_v2.json` (all 34 scenarios, one re-record, run 2026-12-12 20:05–23:51); the "+nuisance" rows are from `p10_power_v2_rerecord3.json` (rerun with the revision-2 rule of up to 3 re-records), the V rows from `p10_power_v2_V_moverate.json` (rerun with the revision-2 OLS rate metric and 3 re-records). Cells: rate of "supported" (what a correct decision would be on that plant). Wilson intervals and correct-decision rates are in the JSON files.

| Study | Synthetic plant | P1 | P2 | S1 | S2 | S3 | S4 | incomplete |
|---|---|---|---|---|---|---|---|---|
| B | H_GF | 0.942 (should: yes) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.982 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | H_GF+nuisance | 0.885 (should: yes) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.982 (no expectation) | 1.000 (no expectation) | 0.001 |
| B | extra_latency_50ms | 0.951 (no expectation) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.936 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | no_direction_offsets | 0.000 (should: no) | 0.000 (should: no) | 1.000 (no expectation) | 0.000 (no expectation) | 0.000 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | sym_friction_no_load | 0.000 (no expectation) | 0.000 (no expectation) | 1.000 (no expectation) | 0.000 (no expectation) | 0.001 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | dir_friction_no_load | 0.876 (no expectation) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.972 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | torque_offset_no_gravity | 0.945 (no expectation) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.994 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | params_differ_G3_F5 | 0.454 (no expectation) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.937 (no expectation) | 1.000 (no expectation) | 0.000 |
| B | load_dependent_friction | 0.931 (no expectation) | 1.000 (should: yes) | 1.000 (no expectation) | 1.000 (no expectation) | 0.982 (no expectation) | 1.000 (no expectation) | 0.000 |

| Synthetic plant | mean P1 (BPD − BP RMSE, °) | mean P2 (BPD − BP hold, ticks) | P1 robust | P2 robust | N1–N4 non-inferior |
|---|---|---|---|---|---|
| H_GF | -0.105 | -2.81 | 0.98 | 1.00 | 0.38 / 1.00 / 1.00 / 1.00 |
| H_GF+nuisance | -0.101 | -2.85 | 0.97 | 1.00 | 0.36 / 1.00 / 1.00 / 1.00 |
| extra_latency_50ms | -0.170 | -2.81 | 0.99 | 1.00 | 0.60 / 1.00 / 1.00 / 1.00 |
| no_direction_offsets | +0.162 | +3.37 | 1.00 | 1.00 | 0.00 / 1.00 / 0.00 / 0.00 |
| sym_friction_no_load | +0.125 | -0.23 | 1.00 | 1.00 | 0.00 / 1.00 / 0.00 / 0.00 |
| dir_friction_no_load | -0.091 | -2.09 | 0.98 | 1.00 | 0.37 / 1.00 / 1.00 / 1.00 |
| torque_offset_no_gravity | -0.105 | -2.75 | 0.98 | 1.00 | 0.36 / 1.00 / 1.00 / 1.00 |
| params_differ_G3_F5 | -0.051 | -2.08 | 0.80 | 1.00 | 0.31 / 1.00 / 1.00 / 1.00 |
| load_dependent_friction | -0.106 | -2.75 | 0.99 | 1.00 | 0.39 / 1.00 / 1.00 / 1.00 |

"robust" = the rate at which every sensitivity variant gave the same decision as the primary.

**Reading (fixed before any data):**
- **P2 is the robust part.** It is supported (1.000) on every plant with a direction-independent offset, whatever causes it, and not supported (0.000) on the plant without one. A supported P2 therefore does **not** identify the mechanism.
- **P1 depends on how well the fixed offsets match the plant:** 0.89–0.95 when they match, and **0.45** when the plant's parameters differ (G 3, F 5). A "not supported" P1 with a supported P2 would mean that the offsets fix the steady state but do not lower the RMSE enough to count.
- **N1 (max error, BPD − BP) is expected to fail often, even on the plant the compensation was built from** (non-inferior in only 0.31–0.60). The direction offsets switch when the direction of motion changes, and that adds a transient error.
  - This is a real side effect of the method, not an artefact. It is reported as such and is not a reason to change the rule.
  - N2–N4 hold (1.00) wherever offsets exist.
- **Without direction offsets in the plant,** the direction compensation makes things worse: mean P1 +0.16°, mean P2 +3.4 ticks. The analysis reports this as "not supported".
- **Incomplete designs:** 0.001 with up to 3 re-records. It was 0.20 with one re-record.

The plant families include the model the compensation was built from, so the rates for those plants are optimistic. **The rates check that the analysis detects an effect of the assumed size and comes out negative when there is none. They do not predict the robot.**

## 10. Code (hashed at freezing)
- `scripts/analyze_p10_b.py`
- `src/maxe1lab/p10_analysis.py`, `p10_commands.py`, `compensation.py`, `m2_asym.py`, `real_trials.py`, `gate2_control.py`
- `hardware_write_approved/maxe1_p10_single_joint.py`
- `scripts/run_p10_session.py`
- `results/run_real_v2/real_v2_report.json` (parameter source)

**Tests:** `tests/test_p10.py`.
- metrics against r, not u;
- known offset and delay;
- the hold guard;
- Latin-square balance;
- the end-to-end analysis on a plant with and without offsets.

## 11. Changes against revision 1 (review of 2026-12-12) and why
| Change | Why |
|---|---|
| B0/B1/B2/B3 → **2 × 2 factorial B0/BP/BD/BPD**; B3 dropped | The main question is whether the direction offsets add to a standard time-delay compensation; each part must be compared alone and combined |
| Primary = **BPD − BP** (RMSE and hold) | That is the contrast that answers the main question |
| 6 → 8 targets (B_steps2, B_mixed added); 48 → 64 runs; block-balanced Latin square | More units; the main contrast needs holds; balance against drift within a session |
| Every metric against r; a test with q = u shows a non-zero error | Requested: never use the compensated command as the reference |
| Sensitivity windows and hold guards; robustness flag | Check that the choice of window does not favour one method |
| Side effects (max error, overshoot, settling, |u − r|, reversals, hold PWM); non-inferiority on max error and overshoot | Requested |
| Preview named **planned-trajectory feed-forward / preview compensation**, not closed-loop control | Requested |
| Stopped runs reported; incomplete design → no test | Requested |
| Design check 1000 replicates with nuisance variation and wrong-model plants | 20 replicates was preliminary |
| Up to 3 re-records for measurement-quality exclusions | With one re-record, 20 % of the synthetic B replicates with nuisance variation ended "incomplete" because of sampling irregularity alone |
