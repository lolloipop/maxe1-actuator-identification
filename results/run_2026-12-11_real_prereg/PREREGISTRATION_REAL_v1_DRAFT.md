# Pre-registration REAL-v1 (DRAFT) — M0/M1/M2 and experiment selection on real MAX-E1 single-joint data

- Status: **DRAFT, NOT FROZEN.** Written by Claude Code (AI) on 2026-12-11 for the researcher's review.
  - Freezing happens after review, after the analysis code is written and tested on synthetic fixtures, and **before** the test collection C2 is recorded.
  - At freezing, the SHA-256 of this file, the code and the C1 data go into `prereg_hash_real_v1.json`, and the analysis script refuses to run if any of them changed.
  - Self-registered: there is no external timestamp.
- Data label: **REAL_HARDWARE_COMMANDED_SINGLE_JOINT**.
  - MAX-E1, servo ID 1 (right shoulder), 2XL430-W250, PC position commands.
  - Limits: Goal PWM 265 (about 30 %) and Profile Velocity 30. The robot lies on its back; the other joints have torque off.
  - Results describe **this joint, this posture and these limits only**.
- Separation: the v5 offline study (`results/run_2026-12-10_v5_posterior/`, D1–D5 rules) is independent and unchanged. No v5 evaluation seed has been run.

## 0. Disclosure — what was seen before drafting
1. Gate 1a passive traces (manual, torque off): sampling interval median 47 ms (CV about 0.2); rest noise SD 0.15–0.36 tick; Goal mirrors Present when torque is off.
2. G2-1 hold (no motion) and **G2-2 ±30-tick steps ×3**. These responses were inspected in detail:
   - The decreasing direction leaves a steady-state error of about 6–7 ticks; the increasing direction about 0–1 tick.
   - The target is reached in about 0.15 s.
3. C1 pool (12 runs, 2026-12-11 13:51–13:58). Only **quality summaries** were computed: sample counts, command and response ranges, max/RMS of (u − q), peak PWM, peak |velocity|, temperature.
   - Observed: Present Velocity saturates at 30 units, which equals the configured Profile Velocity. The decreasing-direction undershoot is about 6–10 ticks.
   - **No model was fitted to any real trial.**
4. SHA-256 of all Gate 2 files that existed at drafting: `data_manifest_C1.json`.

## 1. Data
| Set | Content | Role |
|---|---|---|
| D0 | G2-2 trial `gate2_G2-2_step30x3_dir-1_axis1_20261211_120600` (three 30-tick steps) | Initial design for selection replay. It is small and barely saturates the rate, as with the 70-tick D0 of v3/v4 regime A. Chosen with knowledge of its response (§0.2) |
| C1 | 12 G2-3 trials (4 families × 60/110/160 ticks, 2026-12-11) | Candidate pool and training data |
| **C2** | **Same 12 commands, recorded AFTER freezing** in the same posture, with the same limits and the same start window (arm near 1500) | **Held-out test set** |

**C2 collection order:** a fixed random permutation of the 12 commands, generated at freezing with `numpy.random.default_rng(20261211).permutation(12)` over the list sorted by (amplitude, family). This avoids confounding order and warm-up with amplitude. The permutation is written into the frozen hash file.

**Exclusion (pre-specified):** a run is excluded if any of the following holds:
- `stop_reason != plan_completed`
- torque off not confirmed
- valid samples < 95 %
- sampling CV > 0.25

An excluded run is re-recorded **once** under a new approval, and all attempts are reported. No other exclusion is allowed.

**Trial definition:**
- `t` = PC `elapsed_s` of valid samples, re-zeroed.
- `u` = `commanded_goal_raw` (the PC command; **not** the Goal register).
- `q` = `present_position_raw`.
- q0 = first measured q.
- The whole 4.2 s (3.2 s waveform + 1 s hold) is used.
- Implemented by `real_trials.load_gate2_trial` (added with this draft, synthetic-fixture tests only).

## 2. Learners (unchanged code)
- M0: q = u (`models.rollout(kind='M0')`).
- M1: `models.fit_m1`.
- M2: `m2_identification.fit_m2_v3` with `WEAK_PRIOR`, `DELAYS`, σ̂ floor 0.3 tick, used **unchanged**.
  - The real rest noise (0.15–0.36) is near or below the floor; the floor is kept to avoid a data-driven change.
  - The actual Δt_k is used, as in the code.
- No asymmetric model in the confirmatory part (see §5).

## 3. Hypotheses and decision rules
**R1 — model comparison (primary).** Train M0/M1/M2 on D0 + C1 (13 trials). Metric: open-loop rollout RMSE (ticks; degrees = ticks × 360/4096) on each of the 12 C2 trials.
- Paired per-trial differences: M2 − M1 and M2 − M0.
- Report: mean, bootstrap 95 % CI (10 000 trial resamples, seed 20261211), and a two-sided Wilcoxon signed-rank test (n = 12, `zero_method='zsplit'`). Holm correction over the 2 comparisons.
- "M2 better than M1" requires all of: mean < 0, CI excludes 0, and Holm p < 0.05.
- Caveat: the 12 trials come from one robot in one session, so they are not independent replications of hardware.

**R2 — known rate limit (validation).** Profile Velocity 30 implies a trajectory rate of 30 × 0.229 rpm × 4096 / 60 ≈ **469 tick/s** (e-Manual units).
- Pass if the M2 MAP rate fitted on D0 + C1 lies in **[375, 563] tick/s (±20 %)**.
- Report whether the Laplace 95 % interval contains 469.
- Caveats: the servo's internal profile, PWM cap and load can lower the effective rate. A miss is reported as a miss, not re-explained.

**R3 — selection replay (primary for active selection).**
- Methods: `selectors_v4.METHODS_V4` = fixed, random, uniform, uncertainty, eig, max_step, max_amplitude. All unchanged.
- Start from D0. Select 8 of the 12 C1 candidates without replacement.
  - Candidate scoring uses only the candidates' commands and time grids (`candidate_scores`), never their responses.
  - After each pick, the chosen C1 trial's real response is revealed (replay).
- Refit M2 after each pick and evaluate the RMSE on all 12 C2 trials.
- AULC = mean C2 RMSE over budgets 1–8 (degrees), as in v4.
- Replicates: algorithmic seeds 0–29 for every method. Deterministic methods give identical results across seeds; this is reported.
- Decision:
  - Comparisons: EIG − max_step, EIG − random, EIG − uncertainty (mean over seeds).
  - Practical relevance: SESOI = 5 % of the comparator's mean AULC, as in v4.
  - Labels: "practically better / worse / equivalent / inconclusive" from the seed distribution (2.5–97.5 % percentile interval).
  - **No p-values across methods.** Seed variance is algorithmic, not hardware variance, and there is one physical pool.
- Secondary: RMSE at budgets 1, 2 and 8; first pick per method; n_reach (budget at which RMSE ≤ 1.10 × floor; floor = M2 fit on D0 + all C1).

## 4. What would change the conclusions (stated before data)
- If R1 fails, the claim "M2 captures the real servo better than first-order M1" is **not** supported on this joint.
- If R2 fails, M2 rate identification is not validated on hardware, even against a known rate.
- R3 results describe one pool on one joint. Agreement or disagreement with the synthetic v4 ranking is reported descriptively. It is **not** proof of generality.

## 5. Exploratory (labelled as such, cannot support confirmatory claims)
- Asymmetric deadzone or offset model; per-direction steady-state error.
- Effect of the σ̂ floor; delay identifiability at a 47 ms sampling interval.
- Leave-one-family-out within C1.
- Comparison of C1 and C2 repeatability (same command, two recordings).

## 6. Before freezing (checklist)
- [ ] Researcher review of this draft (and optional third-party review).
- [ ] Analysis script `scripts/analyze_real_v1.py` written and tested on **synthetic** Gate 2 fixtures only; hash-guarded.
- [ ] `prereg_hash_real_v1.json` written (this file, code, C1/D0 data, C2 permutation).
- [ ] Then: C2 collection (12 runs, separate approval), then analysis, run once.
