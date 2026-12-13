# CHANGELOG 2026-12-06 (Claude Code, offline only)

No robot connection, no COM port access, no task/firmware/torque changes. `robot_source/` and `data/real/`
unchanged (hashes re-checked against the manifest).

## Added
- `src/maxe1lab/m2_identification.py` — v3 M2 identification: delay profile 0–5, global grid + coordinate
  refinement with two starts, Laplace covariance, weak / adaptation priors, posterior sampling.
- `src/maxe1lab/acquisition_v3.py` — fixed/random/uniform (delegated to v2), uncertainty (trace of predictive
  covariance) and EIG (½·logdet(I + C/σ²)) on shared posterior samples; candidates scored from `q0` only;
  unapproved candidates refused; proposals carry `commands_sent: False`.
- `src/maxe1lab/real_trials.py` — Gate 1 CSV → trial dict (rejects irregular sampling; provenance copied, not upgraded).
- Scripts: `benchmark_v3.py`, `analyze_v3.py`, `model_comparison_v3.py`, `verify_adaptation_fairness.py`,
  `check_v2_reproduction.py`, `diagnose_v2.py`.
- `tests/test_v3_identification.py` (20 tests). Full suite: 134 passed.
- Results: `results/run_2026-12-06/` (see its README).

## Changed
- `src/maxe1lab/models.py`: docstring of `fit_m2` now states it is KNOWN DEFECTIVE. Code unchanged so v2 stays
  reproducible.

## Findings (synthetic)
- v2 M2 fitter: training MSE 54.2 vs 0.52 tick² at true parameters (seed 0, 9 trials); held-out 0.630°;
  v3 fitter held-out 0.066° vs true-param 0.0655°.

## 2026-12-07 addendum
- Added `scripts/verify_paper_claims.py`: recomputes every number in `RESEARCH_RESULTS_FOR_PAPER.md` from saved files.
- It caught three wording errors in the paper summary, now corrected: v2 held-out RMSE 0.634° → 0.630° (unsupported
  value; 0.631 was double rounding of 0.6305); "v2 fits identical to the last decimal" → delay/deadzone/rate identical,
  τ 0.3406–0.3413; "after budget 4 every method reaches the noise floor" → false for random (0.0985° at b4, 0.070° at b8).
- Disclosure clarified: both `m2_identification.py` and `acquisition_v3.py` changed after pre-registration
  (behaviour-neutral, see `results/run_2026-12-06/test_logs/post_prereg_code_change_check.log`).
- v2 acquisition scores U and I were rank-identical (Spearman median 1.000); one selection sequence for all seeds.
- v3 pre-registered primary endpoint: EIG better than fixed/random/uniform; **no evidence of a difference vs
  uncertainty sampling** (Holm p = 0.058).
