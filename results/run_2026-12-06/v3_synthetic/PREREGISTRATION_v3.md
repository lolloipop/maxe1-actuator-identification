# Pre-registration — v3 synthetic active-calibration benchmark

Frozen 2026-12-06 **before** any evaluation seed (0–29) was run. Its SHA-256 is recorded in
`../test_logs/prereg_hash.txt` immediately after writing. Any later change to code or settings
that affects the results below is reported as **exploratory**, not confirmatory.

## What was looked at before freezing (disclosure)
- v2 saved results (all seeds) — used for the diagnosis that motivated v3.
- Development seeds 1000–1011 for the M2-v3 fitter (parameter recovery, optimizer misses 4/36,
  within 2 nats). Development seeds 1000–1001 for one benchmark smoke run, inspected only for
  NaNs/crashes/runtime (147 s per seed), **not** for method rankings.

## Data source
OFFLINE_SYNTHETIC only. Oracle = `maxe1lab.synthetic.generate` (M2-structured toy servo,
nominal tau 0.21 s, delay 2 samples, deadzone 5 ticks, rate 550 ticks/s; changed 0.34/3/12/360;
noise N(0, 0.7 tick)). Not MAX-E1 data. Noise seeds use tag `v3eval`, disjoint from v2.

## Learner (identical for every method)
`m2_identification.fit_m2_v3` (MAP, delay profiled 0–5, weak prior, sigma re-estimated).
Adaptation refits use post-change trials only, prior centred on the common pre-change MAP with
sd (0.5 log-tau, 8 ticks, 0.5 log-rate), sigma fixed to the pre-change estimate.

## Methods
Primary: fixed, random, uniform (v2 implementations unchanged), uncertainty (trace of the
posterior-sample predictive covariance), **eig** (0.5 logdet(I + C/sigma^2), proposed).
`uncertainty` and `eig` use the same 32 posterior samples per (seed, regime, step).
Secondary/exploratory: v2_heuristic (v2 'proposed' selector, M1-based).

## Regimes, budget, pool, test
A_scarce (D0 = step 70), B_v2D0 (D0 = step 70, sine 100, triangle 140), C_adapt (common
pre-change model). Budget 8 of the same 12-candidate pool as v2, without replacement.
Held-out test: chirp & multi_step at amplitudes 75 and 135 (families never in the pool).

## Endpoints and decision rule
- **Primary:** regime A_scarce, per-seed mean held-out open-loop RMSE over budgets 1–8
  (normalised area under the learning curve), paired by seed, eig minus each of
  {fixed, random, uniform, uncertainty}.
- Inference: two-sided Wilcoxon signed-rank test per comparison, Holm correction over the 4
  comparisons, plus seed-bootstrap 95% CI of the mean paired difference (5000 resamples).
- Claim "eig better than X" only if Holm-adjusted p < 0.05 **and** the CI lies below 0.
  Otherwise report "no evidence of a difference" (or "worse" if the CI lies above 0).
- Secondary (same tests, reported regardless of outcome): A_scarce at budget 2 and 8;
  B_v2D0 AULC; C_adapt AULC; parameter-recovery errors.
- 30 paired seeds (0–29). No seed is excluded. All per-seed rows are published.
