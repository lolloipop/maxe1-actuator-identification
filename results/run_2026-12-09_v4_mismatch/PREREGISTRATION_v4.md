# Pre-registration v4 — When does model-based experiment selection beat simple rules? (model-mismatch benchmark)

- Status: **FROZEN before any evaluation seed (2000–2029) was run.** SHA-256 of this file and of every
  file that determines the results is written to `prereg_hash_v4.json` (with a local timestamp)
  immediately after freezing; `scripts/benchmark_v4_mismatch.py` refuses to run evaluation seeds if any
  frozen file changed. There is no external timestamp or git history: this is a **self-registered**
  protocol (same limitation as v3).
- Written by: Claude Code (AI) for the researcher, 2026-12-09. Data label: **OFFLINE_SYNTHETIC** only.
  Nothing here is a MAX-E1 measurement.
- Relation to earlier work: extends `results/run_2026-12-06/v3_synthetic/PREREGISTRATION_v3.md`
  (v3, seeds 0–29) and the 2026-12-08 audit (`outputs/audit_2026-12-08/`). It does **not** replace or
  re-analyse the v3 confirmatory result; v3 verdicts stand as published in the v0.3 draft.

## 0. Disclosure — what was known before freezing
1. v3 results on seeds 0–29 (EIG best of the 5 pre-registered selectors; EIG vs uncertainty
   inconclusive, Holm p = 0.058).
2. 2026-12-08 exploratory post-hoc result on the same seeds: the model-free **max-step** rule
   (= `max_slew`) had AULC 0.0654° vs EIG 0.0705° in regime A (max-step lower in 24/30 seeds);
   **max-amplitude** (= `largest_ptp`) was worse than EIG (0.110°).
3. 2026-12-09 exploratory diagnosis on seeds 0–29 (`results/run_2026-12-09_eig_diagnosis/`,
   summarised in §0.1). This diagnosis motivated the mechanism predictions P1–P3 below.
4. Noise-free physics of every v4 condition (which commands hit the rate limit; table in §3).
   No selection method had been run on any v4 condition except the dev smoke seeds 3000–3001,
   which were inspected **only** for crashes, non-finite values and run time.
5. The SESOI (5% of the comparator's mean AULC) was chosen **with knowledge** of the v3 effect sizes
   (EIG−uncertainty −4.1%, EIG−max-step +7.9%). It is therefore a convention, not an independent
   threshold; labels at 2.5% and 10% are reported as a pre-specified sensitivity analysis.
6. The capped-pool cell (§3.3) was motivated by the v3 finding that max-step depends on a
   rate-saturating 160-tick step; it is **secondary** and cannot carry a confirmatory claim.

### 0.1 Diagnosis summary (exploratory, seeds 0–29; full report `outputs/research_2026-12-09/01_EIG_FAILURE_ANALYSIS.md`)
Regime A (one 70-tick step as D0), 30 seeds, `results/run_2026-12-09_eig_diagnosis/diagnosis_summary.json`:
- EIG's first pick: sine_160 in 20 seeds, step_160 in 10. Uncertainty: sine_160 in 30/30.
- In the 20 sine_160 seeds the budget-0 Laplace posterior was centred on a low rate limit (median MAP
  275 ticks/s; true 550 inside its 95% interval in 1/20 seeds; 96% of posterior samples below the truth).
  In the 10 step_160 seeds the truth was inside the interval in 10/10 (median 551).
- In the true (simulated) servo, sine_160 never reaches the rate limit (0% of samples) while step_160 and
  pulse_160 do (5% / 3.7%). The realised best single next experiment was step_160 or pulse_160 in 30/30 seeds.
- Held-out error after one extra experiment tracked the rate-limit error (Spearman 0.72), not tau,
  deadzone or delay (correlational).
- **Interventions (causal within the simulator):** forcing EIG's first pick to step_160 lowered its AULC
  by 0.0052° [−0.0075, −0.0031] and made it equal to max-step (−0.00006° [−0.00016, +0.00003]); forcing
  max-step's first pick to sine_160 raised its AULC by 0.0081° (worse in 29/30 seeds). On the 10 seeds where
  EIG did not start with sine_160, EIG − max-step = −0.00016° [−0.0004, +0.00003].
- An oracle EIG linearised at the TRUE parameters (same covariance) chose like max-step (one-step regret
  0.0003° vs 0.042° for the deployed EIG).
- Interpretation used to write P1–P3: the gap is produced by an over-confident, wrongly centred Laplace
  posterior for a parameter (rate limit) that D0 does not excite; the max-step rule wins because its
  first command happens to saturate the rate limit of this oracle.

## 1. Research questions
- RQ1. Under which servo conditions does EIG (model-based) select more useful experiments than the
  model-free max-step rule, and under which does it select less useful ones?
- RQ2. Does the v3 EIG-vs-uncertainty difference (inconclusive) appear under other conditions?
- RQ3. Is the max-step advantage in the nominal oracle explained by excitation of the rate limit?
- RQ4. Do the conclusions survive structural mismatch between the oracle and the M2 learner?

## 2. Hypotheses (directional statements are predictions, the tests are two-sided)
- **H1 (replication, F1 in S0):** in S0_nominal, max-step has lower AULC than EIG (EIG − max-step > 0).
- **H2 (F1, all other conditions):** no directional prediction; we report in which conditions
  EIG − max-step is < 0, > 0, or not distinguishable.
- **H3 (F2):** no directional prediction for EIG − uncertainty.
- **Mechanism predictions (secondary, difference-in-differences vs S0, paired by seed):**
  - P1 `S1_rate_inactive`: if the max-step advantage comes from exciting the rate limit, it should
    vanish when the rate limit never binds: DiD < 0 (EIG − max-step moves toward 0 or below).
  - P2 `S3_slow_tau`: same prediction as P1 (rate limit never binds by a different physical route).
  - P3 `S2_rate_low`: EIG's favoured 160-tick sine **does** saturate this servo (42% of samples), so the
    EIG first-pick failure should not occur: DiD < 0.
  - A DiD CI entirely below 0 is "consistent with the prediction"; a CI containing 0 or above 0 is
    "not supported". No other condition carries a mechanism prediction.

## 3. Design

### 3.1 Oracle conditions (all 12 are confirmatory cells for F1 and F2)
Common: dt 0.04 s, 3.2 s trials, start 1503 ticks, D0 = one step of 70 ticks (= v3 regime A).
Noise draws depend only on (seed, phase, candidate), **not** on the condition (common random numbers).

| Condition | Group | Change vs S0 | Plausibility for a low-cost servo (judgement) | Rate limit binds on |
|---|---|---|---|---|
| S0_nominal | reference | tau 0.21 s, delay 2, deadzone 5, rate 550 ticks/s, σ 0.7 | reference (v3 oracle) | step_160, pulse_160; test multi_step_135 |
| S1_rate_inactive | parameter shift | rate 3500 | plausible (no profile-velocity limit) | nothing |
| S2_rate_low | parameter shift | rate 300 | plausible (strong profile velocity / heavy load) | step_110/160, pulse_110/160, **sine_160**; test chirp_135, multi_step |
| S3_slow_tau | parameter shift | tau 0.45 s | plausible (soft gain / load inertia) | nothing |
| S4_long_delay | parameter shift | delay 4 samples (160 ms) | plausible upper end | as S0 |
| S5_large_deadzone | parameter shift | deadzone 15 ticks | uncertain (not measured) | step_160, pulse_160 (less) |
| N1_high_noise | parameter shift | σ 2.0 ticks | uncertain (static log suggests lower noise) | as S0 |
| X1_quantized_lownoise | structural (observation) | round(y + N(0, 0.3²)) | plausible (REAL_STATIC Present constant at 1503) | as S0 |
| X2_backlash | structural | 8-tick play operator at the output | uncertain (simplified structure) | as S0 |
| X3_second_order | structural | ω_n 7 rad/s, ζ 0.6 (≈10% overshoot) + rate 550 | plausible | step_160, pulse_160; test chirp_135, multi_step_135 |
| X4_asymmetric_load | structural | tau 0.25/0.18 s, rate 400/700 (+/−) | plausible (gravity) | step_160, pulse_160; test chirp_135, multi_step_135 |
| X5_accel_limit | structural | |Δv| ≤ 2500 ticks/s² · dt | plausible (profile acceleration) | step_160, pulse_160 (more); test multi_step_135 |

Exact parameters: `src/maxe1lab/oracles_v4.py` (frozen). The learner is **M2-v3 unchanged** in every
condition; X2–X5 are outside its model class, X1 differs only in the observation model.

### 3.2 Conditions considered and rejected as artificial (would favour a method by construction)
| Rejected condition | Why rejected |
|---|---|
| Test set made only of sines / of steps | Would reward whichever family a method prefers; the v3 test set (chirp + multi_step, never in the pool) is kept. |
| Rate limit tuned so that only sine_160 saturates | Constructed to make EIG's v3 choice optimal; no physical motivation. |
| Removing steps from the pool entirely | Removes max-step's input by construction. (A milder, physically motivated cap is the secondary cell in §3.3.) |
| Giving EIG the true parameters / an oracle posterior | Not deployable; used only as a diagnostic reference in the exploratory analysis. |
| Changing the learner, prior, posterior samples or budget for any single method | Breaks the like-for-like comparison. |
| Heavy-tailed outlier noise tuned per method | No evidence for such outliers in the REAL_STATIC log (150/150 valid samples). |

### 3.3 Secondary cell
`S0_nominal` with a **capped pool**: step_160 and pulse_160 removed (10 candidates), motivated as a
possible real-robot safety envelope that forbids the largest instantaneous command jumps. Reported
descriptively; it was designed knowing max-step relies on step_160 (§0.6).

### 3.4 Methods (identical learner, D0, pool, budget, oracle noise, test set)
fixed, random, uniform (v2 code unchanged), uncertainty, EIG (v3 code unchanged; same 32 posterior
samples per step, RNG phase `v4_A`), **max_step** (largest |u[k]−u[k−1]|, ties → larger peak-to-peak →
pool order), **max_amplitude** (largest peak-to-peak, ties → pool order). Budget 8 of 12, without
replacement. Held-out test: chirp and multi_step at amplitudes 75 and 135, generated by the same
condition's oracle.

## 4. Endpoints
- **Primary:** per-seed AULC = mean held-out open-loop RMSE (deg) over budgets 1–8 (as in v3).
- Secondary: RMSE at budgets 1, 2, 8; **experiments-to-threshold** n_reach = smallest budget b such that
  RMSE ≤ 1.10 × floor for all budgets ≥ b (9 = never within 8, reported as censored), where floor =
  RMSE of the M2-v3 fit on D0 + all pool candidates (method-independent); parameter-recovery errors
  where the condition has true M2 parameters; first-pick counts; rate-bound fraction of chosen trials.

## 5. Statistical analysis (implemented in `scripts/analyze_v4_mismatch.py`, frozen)
- Unit: seed (n = 30). Paired difference EIG − comparator (negative = EIG lower error).
- **F1:** EIG − max_step, AULC, 12 conditions, Holm over 12. **F2:** EIG − uncertainty, AULC, 12
  conditions, Holm over 12. Two-sided.
- Test: paired **sign-flip permutation test of the mean** (exact for ≤ 16 non-zero differences, else
  200,000 Monte-Carlo sign vectors, RNG 20261210). Zero differences are retained and cannot change the
  statistic, so there is **no tie-handling choice** (the reason the v3 p = 0.058 was fragile).
- CI: percentile seed-bootstrap of the mean difference, 10,000 resamples, RNG from (20261209, cell, pair).
- Verdict: "EIG lower error" iff Holm p < 0.05 **and** CI < 0; "EIG higher error" iff Holm p < 0.05
  **and** CI > 0; otherwise "no evidence of a difference".
- Practical importance, SESOI = 5% of the comparator mean AULC: "practically relevant" iff |mean| ≥ SESOI;
  "practically equivalent" iff the CI lies within ±SESOI; else "inconclusive about practical size".
  Also at 2.5% and 10% (sensitivity).
- Effect sizes always reported: mean and median difference, relative %, wins/ties/losses,
  probability of superiority, Cohen dz.
- Sensitivity tests for F1/F2 (never change the verdict): Wilcoxon zsplit / pratt / wilcox, sign test,
  paired t.
- Secondary, descriptive, **unadjusted**: all 21 method pairs × 5 endpoints × 13 cells; method ranking
  with t-CIs; mechanism DiD (P1–P3) with bootstrap CIs; capped-pool cell.

## 6. Exclusions and failures
- No seed or cell is excluded for its results. All per-seed rows are published.
- A cell with a crash, a non-finite RMSE or a failed fairness assertion is reported as such and not
  replaced. If more than 3 of 30 seeds fail in a condition, that condition is declared "not
  interpretable" and dropped from its Holm family (stated explicitly).
- Fairness assertions (hard): 8 distinct candidates per run; identical budget-0 model and floor across
  methods within a cell.

## 7. Seeds and randomness
- Evaluation seeds **2000–2029**, never used before. Development/smoke seeds 3000–3001.
- Oracle noise: `sha256('v4mm|seed|phase|candidate')`, phases `init`, `cand`, `test`.
- Posterior samples: `stable_rng('v3post', seed, 'v4_A', iteration)` (same for uncertainty and EIG).
- Random selector: v2 rule `default_rng(seed + 149·iteration)`.
- Bootstrap RNG 20261209-derived, permutation RNG 20261210-derived.

## 8. Interpretation plan (written before the results)
- If EIG − max-step > 0 or no evidence in most conditions, the paper's hypothesis "model-based
  selection is more data-efficient than simple rules" is **not supported** in this simulator and must be
  revised to a conditional statement (or to "simple excitation rules suffice").
- If EIG < max-step only in conditions where max-step's fixed order misses the informative excitation
  (e.g. S2), the contribution is a **characterisation** of when model-based selection is needed, not a
  general superiority claim.
- Practical size is judged by the SESOI and by n_reach (experiments saved); statistical significance
  alone is not a contribution.
- None of these outcomes says anything about the physical MAX-E1.

## 9. Deviations
Any change after freezing is listed in `DEVIATIONS_v4.md` with reason and impact, and every affected
result is labelled exploratory.
