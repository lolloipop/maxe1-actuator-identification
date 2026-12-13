# Pre-registration P10-MECH (PRE-FREEZE REVIEW DRAFT): which mechanisms produce the direction-dependent settling error of servo ID 1?

- **Status: DRAFT, NOT FROZEN, NOT APPROVED.** Written 2026-12-12 by Claude Code (AI) for the researcher's review. Revision 2 (pre-freeze review): see §12 for what changed against revision 1 and why. No P10 data exist (`data/real/p10_incoming/` is absent).
  - **Internal self-registration.** It is not registered with any external registry, and there is no external timestamp.
  - **Freezing** happens only after the researcher approves this text. Then `py scripts/analyze_p10_mech.py --freeze` writes the SHA-256 of this file and of the code files (§11) to `prereg_hash_p10_mech.json`. Before freezing, the status line is changed to FROZEN and nothing else.
  - The REAL analysis refuses to run unless every hash matches. It uses only recordings stamped after the freeze, and it runs once per study.
- **Freezing is not permission to drive the robot.** Freezing fixes the analysis. Every study still needs:
  - its own physical safety check (§9);
  - the researcher's explicit approval for that study;
  - an approval phrase for every run, `P10-<EXP>-<COMMAND>-<LABEL>-<S>-R<k>-ID1`.

  That the P10 runner is on the list of hardware-write scripts (`hardware_write_approved/`) means only that the code passed review. **It is not an approval to run it.**
- **Data label:** REAL_HARDWARE_COMMANDED_SINGLE_JOINT. MAX-E1, servo ID 1 (right shoulder), robot lying on its back.
- **Write path:** the frozen `gate2_control.run`.
  - ID 1 only.
  - Goal Position 1150..1800.
  - Offsets ≤ 160 ticks.
  - ≤ 30 s per run.
  - Torque OFF on every exit.

  The power switch is the emergency stop.

## 0. What was seen before drafting (exploratory; `results/run_p9_offline_2026-12-12/p9_offline.json`)
- **Sign convention**, given by the researcher on 2026-12-12: the robot is supine, and on ID 1 **decreasing ticks raises the arm** toward the ceiling.
- **At standstill**, Present PWM = −5 × (q − u) (p5). This is what a proportional position term alone would give. The servo's gain registers were not read for P10, and they are not changed.
- **Settling errors of all 71 ID 1 recordings so far:**
  - after raising: s_raise = 8.33 ticks
  - after lowering: s_lower = −0.63 ticks
- **Holds near 1205..1600** showed a weak slope of the lowering error on position (+0.23 per 100 ticks).
- **Range visited so far** (C1–C3): 1211..1667. The researcher reported (2026-12-12) that the arm touches neither the table nor the body in the poses used so far.
- **Torque-off behaviour (C4R, 34 rest pairs):** after Torque OFF the unloaded arm stayed within 0–2 ticks of its last position over 30–60 s rests. So the gear train holds the unloaded arm without power. Whether it holds with an added mass has not been tested.
- **Temperature:** max 37 °C in all runs so far.

**Nothing so far manipulated a cause.** The 8.33 / −0.63 pattern is one observation that several mechanisms can produce (§1). The studies below each manipulate one variable.

## 1. What is measured, and what it is not
- **Shortfall:** the distance still missing in the direction of the move, in encoder ticks (1 tick = 0.0879°).
  - raise (target decreased): q − r
  - lower (target increased): r − q
- **Two phenomenological components** at one level of one recording:
  - **c = (s_raise − s_lower)/2**: the part of the error that points the same way (towards increasing ticks) whatever the direction of the move.
  - **h = (s_raise + s_lower)/2**: the part that opposes the move in both directions (a hysteresis half-width).
- **c and h are not measurements of gravity torque or friction force.** They are derived from the encoder error.
  - Under the working model H_GF (proportional drive + constant load G + Coulomb friction F), c = G/Kp and h = F/Kp. This gives the earlier pooled values G = 4.48 [4.29, 4.69] and F = 3.85 [3.65, 4.03] ticks.
  - Several other mechanisms also produce c > 0 and h > 0 (table below).
  - In this text, **G and F are used only as names of model parameters**. Every result is stated in c and h.

### 1.1 Competing mechanisms, and which study can separate them
More than one mechanism may act at the same time. c is then a sum of contributions; each study tests only whether a contribution of a given kind is present.

| Mechanism | What it predicts | A1 (Goal PWM) | A2 (position) | M (mass) | V (speed) | Separated by |
|---|---|---|---|---|---|---|
| Gravity load on the arm | c > 0; c ∝ cos(elevation); grows with mass | raise stalls below ≈5·(c+h) PWM, lower unaffected | c larger in the high range | c grows with mass | — | **M and A2 together** |
| Constant torque offset (e.g. internal bias, calibration) | c > 0, independent of position and mass | same as gravity | no c change | no c change | — | M, A2 (null in both) |
| Direction-dependent friction (more when raising) | c > 0 with no load | **same as gravity** (synthetic check §8) | no c change | no c change | — | M, A2 |
| Symmetric gear friction | h > 0, c = 0 | raising still works at 25–35 (threshold ≈5·h ≈ 20) | no change | no change | — | **A1** |
| Load-dependent friction | h grows with load | raise threshold shifts | h differs between ranges | h grows with mass (estimated, not tested) | — | M (secondary estimate), A2 (H-A2a) |
| PWM limit / saturation shaping the error | error changes with the Goal PWM | **s_raise changes already at 60–120 (H-A1a fails)** | — | — | — | **A1** |
| Elastic element (cable, spring) | c depends on position, sign set by its rest point | — | c changes with position (like gravity) | no change | — | M (null) vs A2 (effect) |
| Internal position controller (P only, gain fixed) | every error ∝ 1/Kp | not separable | not separable | not separable | — | **not testable in P10** (gains are not changed) |
| Arm contact / torso interference | abrupt, position-specific errors | — | non-smooth c over levels | — | — | **P0 physical check** (§9.1); the data can only show anomalies |
| Wrong coordinate direction | the sign of c relative to gravity flips | — | the A2 prediction flips sign | — | — | **P0 check** of the sign convention; sign of the A2 difference |

- **A1 alone cannot separate gravity, a constant torque offset and strongly direction-dependent friction.** All three give the same A1 result. This was checked on synthetic plants (§8), and the analysis code states it (`study_a1` → `reading`).
- **Gravity is supported only if:**
  - M finds c growing with mass, **and**
  - A2 finds c larger toward horizontal, in the direction the measured elevation predicts.

  Even then, part of c at 0 g may have another cause. The M intercept and slope are reported, but **no split of c into "gravity" and "rest" is claimed**, because the arm's own mass and centre of mass are unknown.
- **The internal controller** (P-only behaviour) is a common factor of every error. P10 neither changes nor reads the gains, so it cannot be tested here; it is stated as a limitation.

## 2. Common definitions (`src/maxe1lab/p10_analysis.py`, hashed)
- **Hold:** a constant segment of the uncompensated target, ≥ 1.0 s long, starting at t ≥ 4.3 s.
  - Each hold is evaluated at the last sample that is at least 0.12 s before the hold's last sample. The same rule applies in every study.
- **Target:** the target as gate2 applied it.
  - The runner builds the plan from the read-only probe, and gate2 adds the offsets to its own start reading.
  - Every absolute level is therefore shifted by (start − probe), with |start − probe| ≤ 3.
  - On the robot so far, this shift was 0 in 40 of 41 runs.
- **Pre-positioning (every run, 4.3 s):**
  1. Ramp to HOME − 50 in 1.0 s.
  2. Hold 0.8 s.
  3. Ramp to HOME in 0.5 s.
  4. Hold 2.0 s.

  Then the waveform, then 1.0 s at HOME.

## 3. A1: Goal PWM sweep (does raising stop below a PWM limit, while lowering does not?)
**Manipulation:** the Goal PWM limit, through the SafeWriter.
- **Session S1 order** (fixed, by hand): 265, 45, 120, 35, 60, 25, 50, 40, 265.
- **Session S2:** the same order reversed.
- That gives 18 runs. Each level appears equally early and late over the two sessions, so slow drift and order effects are balanced.
- Every value is ≤ 265, the value used so far. Lower PWM is **not assumed to be safe** (§9.2).

**Command `A1_steps`** (25.3 s):
- The start must be at or above HOME, i.e. arm raised: 1460..1500. The pre-positioning then ends at HOME by lowering, even when raising is impossible.
- Waveform: 5 cycles of 1.0 s at HOME → 1.5 s at HOME + 30 (lowering) → 1.5 s at HOME (raising).
- Range 1450..1530, inside the visited range.

**Moves counted:** only *informative* moves, where the joint was ≥ 15 ticks from the new target when the target jumped. After a stalled raise, the next lowering has nothing to do.
- A move **completed** if it ended ≤ 15 ticks short.
- A move **stalled** if it ended ≥ 20 ticks short.

**A stalled move is a result, not missing data.**
- **Stopped runs are not discarded (§10.3).** Every move whose hold ended before the stop counts.
- The move in progress at the stop is listed separately. It is never counted as completed or stalled.

**Predictions (H_GF, with the pre-P10 estimates)**
- Raising needs drive > c + h. The predicted threshold is 5·(c + h) = 41.7 PWM units [39.7, 43.6].
- Lowering is helped by the load and needs no drive.
- Move-to-move friction scatter makes outcomes near the threshold vary, so the rules use fractions.

| | Role | Decision rule (informative moves) |
|---|---|---|
| **H-A1b** | primary | At PWM 25 **and** at 35: ≥ 80 % of raises stalled; **all** lowerings completed; mean lowering shortfall within ±3 ticks of that at 265 |
| **H-A1c** | primary | Completed raise fraction ≥ 0.5 at every PWM from some p upward; the lowest such p is 40, 45 or 50; the fraction is < 0.5 at 25 and at 35 |
| **H-A1a** | secondary | Mean shortfall of the completed raises at PWM 60 and at PWM 120 each within ±2 ticks of that at 265 (both 265 runs pooled) |

- **What A1 can separate:**
  - a PWM-limit cause, which makes H-A1a fail;
  - symmetric friction without a direction-independent part, which makes H-A1b and H-A1c fail.
- **What it cannot separate:** gravity, a constant torque offset and direction-dependent friction (§1.1).
- **Reported with every result:**
  - completed and stalled fractions at every PWM, with Wilson 95 % intervals;
  - per session;
  - per recording;
  - the Present PWM at each evaluated sample (descriptive; PWM is not torque);
  - the number of non-informative moves.
- **Wilson intervals are descriptive.** They treat the 5 moves of one run as independent, which they are not, so they are too narrow. The per-recording fractions show the run-to-run spread. The decision rules are fixed thresholds, not significance tests.

## 4. A2: c and h across positions (does c change with arm angle while h stays the same?)
**Manipulation:** the position of the joint. The arm's angle relative to gravity changes with it.

**Commands:** four commands of 25.3 s each. Every level is approached from above (a raising move of 25 ticks) and from below (lowering), with 0.8 s approach and 1.2 s hold.

| Command | Levels | HOME, start range | Range covered |
|---|---|---|---|
| `A2_lo_up` / `A2_lo_dn` | 1280, 1330, 1380, 1430, 1480 (ascending / descending) | 1380, 1350..1410 | 1255..1505, inside the visited range |
| `A2_hi_up` / `A2_hi_dn` | 1520, 1570, 1620, 1670, 1720 | 1620, 1595..1645 | **1495..1745: up to 78 ticks (6.9°) beyond the visited 1667** |

- The A2_hi start range is ±25, not ±30. At 1650, gate2's preflight check ("start leaves room for the plan") would refuse.

**Order:** 12 runs, 3 per command, interleaved: lo_up, hi_dn, lo_dn, hi_up, hi_up, lo_dn, hi_dn, lo_up, lo_up, hi_dn, lo_dn, hi_up.
- Each range runs in both orders equally often, so a drift during a run cancels in the range means.
- The arm is placed by hand, with torque off, between runs.

**Predictions**
- **Gravity with a cosine torque:** increasing ticks lowers the arm toward horizontal, so c is larger in the high range.
  - With the elevation θ measured by the researcher before A2 (from horizontal, at 1500), c changes by about 4.48·tan θ·0.1534 ticks per 100 ticks.
  - At θ = 20°: about +0.6 between the range centres. At θ = 30°: about +1.0.
  - h is constant.
- **Constant offset or direction-dependent friction:** no change of c.
- **Wrong sign convention:** the sign of the difference flips.

**Unit of analysis:** the recording. c and h of a recording are the means over its 5 levels.

| | Role | Decision rule |
|---|---|---|
| **H-A2b** (c larger high) | primary | Welch 95 % CI of mean c(high runs) − mean c(low runs) has a lower bound > 0 |
| **H-A2a** (h the same) | secondary | Welch 95 % CI of mean h(high) − mean h(low) lies inside ±1.0 tick |

**Reported, not tested:**
- slopes of c and h on level with one intercept per recording (t-based CI);
- the observed difference next to the size predicted from the measured θ (not made if θ was not measured);
- c by level, to show non-smooth jumps, which could indicate contact.

**A2 is on HOLD.** A2_hi leaves the visited range, so A2 needs the physical check of §9.3 and an explicit approval before any run. If the check shows that the hi range must be narrowed, the levels are changed **by a frozen amendment before any A2 data exist**, and the design check (§8) is rerun.

## 5. M: added mass (does c grow with load?)
**Manipulation:** a known mass fixed to the forearm by the researcher, with torque off.
- Masses 0, 20, 40 g in the order 0, 20, 40, 40, 20, 0, 0, 20, 40, 40, 20, 0: 12 runs, 4 per mass.
- The ABCCBA order cancels a linear drift in the slope.

**Command `M_levels`** (17.3 s): levels 1450, 1500, 1550 (HOME 1500, start 1460..1540), each approached from both sides.

**Predictions**
- **Gravity:** c grows with mass.
- **Constant offset, direction-dependent friction, elastic element:** no change of c with mass.
- **Load-dependent friction:** h grows with mass. In geared servos this is plausible, so it is estimated, not tested.
- **Rough order of magnitude, not a threshold:** if PWM were proportional to torque, 40 g at about 0.1 m would add roughly as much as the present c. PWM is not torque, so this is only a reason to expect a detectable effect.

**Unit:** the recording. OLS of c on mass over 12 recordings, with a t-based CI (df = 10).

| | Role | Decision rule |
|---|---|---|
| **H-M1** (c grows with mass) | primary | 95 % CI of the slope of c on mass has a lower bound > 0 |

**Secondary estimate, no decision:**
- the change of h at 40 g (40 × slope of h on mass) with its 95 % CI;
- the means by mass, and whether they are monotonic;
- the intercept c(0 g).

**M is on HOLD.** It adds load to the arm, which has not been done before. It needs the physical check of §9.4 and an explicit approval. The masses (20, 40 g) and the attachment point may be changed **by a frozen amendment before any M data exist**, and the design check is rerun with the new values.

## 6. V: Profile Velocity (does Profile Velocity set the rate, and not the settling error?)
**Manipulation:** Profile Velocity 30, 15, 45, 30, each with `V_steps` and then `V_sine`: 8 runs.
- 45 is **higher than any speed used so far** (30) but below the hard cap of 60.
- `V_steps`: 0, 60, 0, −60, 0, 120, 0, −120, 0 at 1.2 s each.
- `V_sine`: 80 ticks at 0.35 Hz.

**Predictions:**
- The measured rate during the 120-tick steps scales with the setting (469 tick/s at 30).
- The settling errors do not depend on speed.

| | Role | Decision rule |
|---|---|---|
| **H-V1** | primary | Rate of each 120-tick move = OLS slope of q on the recorded time over the samples between 10 % and 90 % of the move (≥ 3 samples); median over the moves, divided by 469·v/30, inside 0.9..1.1 at v = 15 and at v = 30 |
| **H-V2** | secondary | s_raise and s_lower (pooled holds of `V_steps`) at v = 15 and at v = 45 each within ±1.5 ticks of v = 30 |

- v = 45 is not used in H-V1: a 120-tick move then takes about 0.17 s, about 3 samples.
- The largest two-sample slope (the rule of revision 1) is reported descriptively only. In the design check it was biased upward by read noise (ratio 1.09 at v = 15) and gave the right decision in only 68 % of the "+nuisance" replicates; the OLS slope gave 99 % (100 replicates, `p10_fastsim`).
- `V_sine` is reported descriptively (gain and lag), not tested.

## 7. Statistics: summary of the rules
- **Hypotheses:**
  - primary: H-A1b, H-A1c, H-A2b, H-M1, H-V1;
  - secondary: H-A1a, H-A2a, H-V2;
  - estimates without a decision: the h change in M, the slopes in A2, the V_sine gain and lag.
- **Independent units:**
  - A2 and M: the recording (5 or 3 levels averaged inside it).
  - A1: moves, with the caveat in §3.
  - V: the median over the jumps of one setting.
- **Repeated measures:** levels within a recording are averaged before testing. No test treats them as independent.
- **Order and balance:**
  - A1: fixed order with anchors, reversed in S2.
  - A2: interleaved and balanced.
  - M: ABCCBA × 2.
  - V: 30 at both ends.
- **Multiplicity:** every study answers its own question, and each primary hypothesis is a separate decision. There is no family-wise correction across studies, and none is implied.
  - Within A1, the two primaries are threshold rules, not tests.
  - H-A2b and H-M1 are one-sided at 2.5 % each, through the lower bound of a 95 % CI.
- **Practical thresholds:**
  - A1, V: the thresholds in the tables.
  - A2, M: the question is the presence and direction of an effect, so the rule is a CI bound. The size is reported next to the prediction.
- **Changes after seeing data:** none. Not-supported results are reported with their numbers, and H_GF is not changed after the fact. A new model may be proposed only as exploratory.

## 8. Design check on synthetic plants (OFFLINE_SYNTHETIC; not robot data, not evidence of a mechanism)
`scripts/simulate_p10_power.py` repeats every study **1000 times** per scenario on hand-built plants (`src/maxe1lab/p10_fastsim.py`). Each replicate runs the whole study in its frozen order and goes through the same analysis functions as the real data.
- The fast simulator emulates the gate2 loop: write, latency, read, the 0.05 s schedule, and the dt-CV exclusion with one re-record.
- A test checks it against the gate2 fixture path (`tests/test_p10.py::test_fast_simulator_agrees_with_the_gate2_fixture`).

**Variation in every scenario:**
- sampling jitter with SD 9 ms (real C4R runs: dt CV median 0.19, p90 0.21);
- friction scatter of 0.8 ticks from move to move and 0.2 between runs;
- read noise of 0.3 ticks;
- start positions over the middle half of the start range.

**"+nuisance" scenarios** add:
- read noise of 1 tick;
- jitter SD 9.5 ms with occasional 0.1 s stalls;
- session shifts of c (SD 0.4) and h (SD 0.3);
- starts over the whole start range;
- probe shifts;
- in M, a drift of c by 0.05 ticks per run.

**What the table shows:** the rate of "supported", the rate of decisions that are correct for that plant, and the rate of incomplete designs. "Correct" means:
- "supported" where the plant has the effect;
- "not supported" where it lacks it;
- no rate where the study is not designed to decide.

Results: 1000 replicates per scenario. Sources in `results/p10_power_synthetic_2026-12-12/`: `p10_power_v2.json` (all 34 scenarios, one re-record, run 2026-12-12 20:05–23:51); the "+nuisance" rows are from `p10_power_v2_rerecord3.json` (rerun with the revision-2 rule of up to 3 re-records), the V rows from `p10_power_v2_V_moverate.json` (rerun with the revision-2 OLS rate metric and 3 re-records). Cells: rate of "supported" (what a correct decision would be on that plant). Wilson intervals and correct-decision rates are in the JSON files.

| Study | Synthetic plant | H-A1b | H-A1c | H-A1a | incomplete |
|---|---|---|---|---|---|
| A1 | H_GF | 0.996 (should: yes) | 1.000 (should: yes) | 1.000 (should: yes) | 0.000 |
| A1 | H_GF+nuisance | 0.967 (should: yes) | 0.999 (should: yes) | 1.000 (should: yes) | 0.000 |
| A1 | sym_friction_no_load | 0.000 (should: no) | 0.000 (should: no) | 1.000 (should: yes) | 0.000 |
| A1 | dir_friction_no_load | 0.996 (should: yes) | 1.000 (should: yes) | 1.000 (should: yes) | 0.000 |
| A1 | torque_offset_no_gravity | 0.996 (should: yes) | 1.000 (should: yes) | 1.000 (should: yes) | 0.000 |
| A1 | pwm_soft_saturation | 1.000 (no expectation) | 0.987 (no expectation) | 0.475 (should: no) | 0.000 |
| A1 | load_dependent_friction | 0.998 (should: yes) | 1.000 (should: yes) | 1.000 (should: yes) | 0.000 |

| Study | Synthetic plant | H-A2b | H-A2a | incomplete |
|---|---|---|---|---|
| A2 | gravity_20deg | 0.880 (should: yes) | 0.990 (should: yes) | 0.000 |
| A2 | gravity_30deg | 0.999 (should: yes) | 0.981 (should: yes) | 0.000 |
| A2 | gravity_20deg+nuisance | 0.576 (should: yes) | 0.820 (should: yes) | 0.006 |
| A2 | torque_offset_constant | 0.020 (should: no) | 0.985 (should: yes) | 0.000 |
| A2 | elastic_element_centre_1500 | 0.000 (should: no) | 0.993 (should: yes) | 0.000 |
| A2 | dir_friction_no_load | 0.030 (should: no) | 0.999 (should: yes) | 0.000 |
| A2 | h_slope_0.5_per_100 | 0.886 (should: yes) | 0.001 (should: no) | 0.000 |
| A2 | load_dependent_friction | 0.859 (should: yes) | 0.949 (no expectation) | 0.000 |

| Study | Synthetic plant | H-M1 | incomplete |
|---|---|---|---|
| M | gravity_+1tick_at_40g | 0.920 (should: yes) | 0.000 |
| M | gravity_+2.4ticks_at_40g | 1.000 (should: yes) | 0.000 |
| M | gravity_+2.4+nuisance+drift | 0.998 (should: yes) | 0.000 |
| M | torque_offset_no_mass_effect | 0.020 (should: no) | 0.000 |
| M | dir_friction_no_mass_effect | 0.027 (should: no) | 0.000 |
| M | drift_only_no_mass_effect | 0.018 (should: no) | 0.000 |
| M | load_dependent_friction | 1.000 (should: yes) | 0.000 |

| Study | Synthetic plant | H-V1 | H-V2 | incomplete |
|---|---|---|---|---|
| V | H_GF | 1.000 (should: yes) | 0.963 (should: yes) | 0.000 |
| V | H_GF+nuisance | 0.994 (should: yes) | 0.761 (should: yes) | 0.000 |
| V | rate_15pct_slower | 0.000 (should: no) | 0.962 (should: yes) | 0.000 |

**Reading (fixed before any data):**
- **A1:** symmetric friction is rejected (0.000). Direction-dependent friction and a constant torque offset give the same result as gravity (≥ 0.996), as §1.1 states. H-A1a flags PWM soft saturation in only about half of the replicates (0.475 supported), so a supported H-A1a is weak evidence against a PWM-limit cause.
- **A2:** at 30° the change is found (0.999); at 20° in 0.88, and in only **0.58** with nuisance variation. A "not supported" H-A2b at a small measured elevation is therefore weak evidence against gravity.
  - Plants without a position effect gave "supported" in 0.000–0.030. The highest is 30 of 1000, Wilson [0.021, 0.043], against the nominal 0.025.
  - H-A2a fails in 18 % of the noisy gravity replicates. It is secondary.
- **M:** +1 tick at 40 g is found in 0.92; plants without a mass effect (including a drift of c over the session) gave 0.018–0.027.
- **V:** H-V1 decides correctly in ≥ 0.994. H-V2 holds in only 0.76 of the noisy replicates, so a failed H-V2 is weak evidence that speed changes the settling error.

**These rates say whether the design can detect effects of the assumed sizes, and how often it is fooled by the competing plants.** They say nothing about which mechanism the robot has.

## 9. Safety (the studies are not run until each item is satisfied)
### 9.1 P0: before any P10 run (researcher, by hand, torque off, no software)
1. Check that the arm touches neither the table, the body, nor any cable over the range of the study about to be run, moving it slowly by hand.
2. Confirm the sign convention: the arm rises toward the ceiling when ticks decrease. A read-only probe for this needs its own approval.
3. Note the robot's position on the table, the power switch within reach, and the cables.

If any contact or doubt is found, the study is not run.

### 9.2 A1: low Goal PWM is not assumed to be safe
| Risk | Assessment | Control |
|---|---|---|
| Cannot hold against gravity | The unloaded arm is held by the gear train without power (C4R: 0–2 ticks over 30–60 s, 34 rests). A lower PWM therefore cannot make the unloaded arm fall further than with torque off. | A1 runs with **no added mass**. The start is raised (1460..1500) and the range is 1450..1530 only. |
| Unintended descent | Lowering is gravity-assisted, but at most the Profile Velocity trajectory demands it; the drive brakes overshoot up to the PWM limit, and the gear holds the arm at standstill. | gate2 stops on present position outside 1130..1820 and on a tracking error > 150 ticks for 0.5 s. The operator stops on any motion that does not match the expected step pattern. |
| Continuous drive at standstill (stalled raise) | A stalled raise keeps the PWM at its limit (25–50 of 885 at the levels where stalls are expected) for ≤ 1.5 s per move. That is below the 265 limit already used in every hold so far; no heating figure is claimed for it. | gate2 stops at 55 °C. Preflight refuses above 45 °C. The rest between runs is ≥ 30 s. The temperature is recorded in every row. |
| Heating over the session | The max so far was 37 °C. | **Session stop:** if a preflight sees > 45 °C, wait with torque off until ≤ 40 °C; if that happens twice, stop the session. |
| Contact | P0 check over 1440..1540. | Operator stop at any touch. Contact puts all P10 studies on hold until the cause is understood. |

### 9.3 A2: unverified range (HOLD)
A2_hi reaches **1745, beyond the visited 1667**. Before A2 can be approved:
1. The researcher moves the arm by hand (torque off) to the positions of 1495..1745. These positions are read off a read-only probe, which needs its own approval; or the researcher marks the angles physically.
2. At each position: no contact with the table, body or cables, and enough clearance; the arm is not near a mechanical end stop.
3. The elevation θ at 1500 is measured (inclinometer or protractor). It sets the predicted size of the A2 effect.
4. An explicit approval of A2 by the researcher, naming the range.

If any position fails, the A2_hi levels are reduced by a frozen amendment before any A2 data.

### 9.4 M: added load (HOLD)
Before M can be approved, the researcher records and checks:
1. Each mass, weighed (g).
2. The attachment point and its distance from the shoulder axis (mm).
3. The attachment method; the mass must not slip or swing.
4. **Allowable load:** the added torque (mass × g × distance) is compared with the servo's rated torque from the official ROBOTIS datasheet, with a margin. The value is not invented here: the researcher looks it up, and this text is amended with it before approval.
5. **Holding without power:** with the mass attached and torque off, the arm is left for 60 s at 1500. It must not sag by more than 2 ticks, which is the C4R observation for the unloaded arm. This needs a read-only probe (its own approval), or a physical mark.
6. No interference with the table, body or cables over 1425..1575 with the mass attached.
7. An explicit approval of M by the researcher, naming the masses.

If any item fails, M is not run. A smaller mass or a closer attachment point may be fixed by a frozen amendment before any M data, with the design check rerun.

### 9.5 V
45 is faster than any speed used so far. The researcher approves V separately. The range is 1380..1620, inside the visited range.

### 9.6 Priority and order of studies
| Priority | Study | Status |
|---|---|---|
| **P0** | contact / environment check (§9.1) | physical, by the researcher |
| **P1** | B (compensation) within the visited range: separate pre-registration `PREREGISTRATION_P10_B.md` | needs approval |
| **P2** | A1 (direction-wise PWM response) | needs approval |
| **P3** | A2 (position-dependent load) | **HOLD** (§9.3) |
| **P4** | M (added mass) | **HOLD** (§9.4) |
| **P5** | V (speed / generalisation) | needs approval |

A study lower in the list is not started before the ones above it are complete or explicitly set aside by the researcher. **Any study that cannot be shown to be safe stays on hold.**

## 10. Exclusions, re-records, stops
### 10.1 Exclusion rules (fixed)
The frozen rules of `real_trials.load_gate2_trial`:
- stop_reason = plan_completed;
- torque off confirmed;
- ≥ 95 % valid samples;
- dt CV ≤ 0.25.

The P10 loader adds:
- the start lies inside the command's start range;
- |start − probe| ≤ 3.

The first valid recording per (experiment, session, command, condition, repeat) is used.

**Re-records:**
- A run that completed safely but was excluded **for measurement quality** is re-recorded up to **3 times**. Measurement quality covers:
  - dt CV;
  - valid fraction;
  - the start moving between probe and run.
- Why 3: these exclusions come from the Windows timer and the read path, not from the condition. 4 of 81 real gate2 runs so far had dt CV > 0.25. With one re-record, a 64-run study would lose a slot in about 15 % of sessions.
- Every attempt stays on disk and in the analysis log. The number of exclusions is reported per condition.
- `scripts/run_p10_session.py` implements this (`MAX_REREC = 3`).

### 10.2 Stop rules
- **Automatic (gate2):**
  - 3 consecutive communication failures;
  - a hardware alert;
  - present position outside 1130..1820;
  - ≥ 55 °C;
  - servo voltage < 10.8 V;
  - tracking error > 150 ticks for 0.5 s.
- **Operator:**
  - any contact;
  - unexpected motion;
  - unusual sound or smell;
  - a loose mass (M).
- **Session:**
  - two stops of any kind in one session end the session;
  - any contact puts the study on hold;
  - a hardware alert puts **all** P10 studies on hold until the cause is reviewed.

### 10.3 Stopped runs are recorded and analysed, not dropped
- Every stopped run is listed in the report (`stopped_runs`), with:
  - its stop reason;
  - the torque-off check;
  - the number of samples;
  - the holds completed before the stop.
- **A1:** the moves of a stopped run are results (§3).
  - **Primary:** one recording per slot (session, PWM, repeat). This is the first completed recording if one exists, otherwise the stopped one.
  - **Sensitivity:** every completed and stopped attempt pooled. Whether a decision changes is reported (`sensitivity_all_attempts`).
- **A2, M, V:** after a stop, the session runner ends the call. The researcher re-records the run once, and only after the cause is known and safe. Its partial data are reported descriptively.
- **Incomplete design:** if a study lacks any of its recordings after these re-records, **no hypothesis of the study is evaluated**, and the recordings are reported descriptively. For A1, a slot with only a stopped recording counts as present.

### 10.4 Deviations
Any deviation from this text, whether in order, number of runs, a skipped condition, an amendment or a physical change, is listed in the report with its reason. It is never silently absorbed.

## 11. Code (hashed at freezing)
- `scripts/analyze_p10_mech.py`
- `src/maxe1lab/p10_analysis.py`, `p10_commands.py`, `compensation.py`, `real_trials.py`, `gate2_control.py`
- `hardware_write_approved/maxe1_p10_single_joint.py`
- `scripts/run_p10_session.py`

Thresholds and decision rules are in `analyze_p10_mech.py` and are identical to this text.

**Tests:** `tests/test_p10.py`. These include ground-truth checks of the metrics, the stopped-run rule, the order balance, and the agreement of the two synthetic paths.

## 12. Changes against revision 1 (review of 2026-12-12) and why
| Change | Why |
|---|---|
| G, F → **c, h** (phenomenological); §1 states they are not torque or force measurements | They come from encoder error; several mechanisms produce them |
| §1.1 table of competing mechanisms and what each study can separate; multiple causes allowed | The reviewer asked which hypotheses A1, A2 and M can support or refute. The synthetic check showed that A1 cannot separate gravity from a torque offset or from direction-dependent friction |
| A1: two sessions, S2 reversed (18 runs); H-A1b and H-A1c primary, H-A1a secondary; Wilson intervals labelled descriptive; per-recording fractions | Order and drift balance. A1's main question is the direction asymmetry. Moves within a run are correlated |
| A1 stopped runs counted, with a sensitivity analysis | A stall or stop at low PWM is a result, not invalid data |
| A2 / M **on HOLD** with explicit physical checks (§9.3, §9.4); amendments allowed only before data | A2_hi leaves the visited range; M adds load; safety cannot yet be shown |
| §9.2 low-PWM risk table | Lower PWM is not automatically safe |
| Priority P0–P5 | Requested order |
| Design check: 20 → 1000 replicates, nuisance variation, competing plants, correct-decision rates | 20 replicates was preliminary; the analysis must be checked on plants where H_GF is false |
| Freezing ≠ hardware approval; allow-list ≠ approval | Requested separation |
| H-V1 rate metric: largest two-sample slope → OLS slope over 10–90 % of each move | The old metric was biased by read noise and decided correctly in 68 % of noisy synthetic replicates (99 % with the OLS slope) |
| Up to 3 re-records for measurement-quality exclusions (was 1); the session runner changed accordingly | With one re-record, the design check put 20 % of B replicates (and 1–4 % of the others) into "incomplete design" because of sampling irregularity alone. The real rate of dt CV > 0.25 is 4 of 81 runs. |
