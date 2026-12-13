# PREREGISTRATION v5 — DRAFT (NOT FROZEN)
**Posterior-intervention experiment for EIG experiment selection — OFFLINE_SYNTHETIC**
Draft date: 2026-12-10. Status: **DRAFT**. Evaluation seeds may not be run until the researcher approves, this text is copied to `PREREGISTRATION_v5.md`, and `prereg_hash_v5.json` is written with `"status": "FROZEN"` (the runner refuses otherwise; see `tests/test_v5_runner.py`).
Prepared by Claude Code (AI) at the researcher's request; design decisions remain the researcher's to approve.

---

## 0. Provenance and honesty statement (read first)
1. **These hypotheses were formed after seeing the v4 results** (12-09 confirmatory run, seeds 2000–2029) and the 12-09 exploratory diagnosis (seeds 0–29). They are not independent of the data that suggested them. v5 is "confirmatory" only in this limited sense: new seeds, new noise tag, and a plan fixed before any v5 evaluation seed is run.
2. Some design choices were made knowing v4. The following are disclosed as data-informed:
   - the budget-1 primary endpoint for F4, because v4 showed the gap is concentrated at budget 1;
   - the focus on log-rate in F1 and F2, because v4 showed truth outside the Laplace interval for the rate;
   - the defensive proposal component that explores each coordinate over its prior range, because the rate likelihood can be one-sided;
   - the seed count, from v4 paired SDs; see §8.
3. **Old seeds are not reused.** No SNIS or posterior-corrected analysis was run on seeds 0–29 or 2000–2029. Any such analysis done later is EXPLORATORY and must be reported separately.
4. Development used dev seeds 5000–5002 only, for crash, NaN, runtime and SNIS effective-sample-size checks. Arm rankings on dev seeds were not printed or inspected. The analysis script prints only a structure check in dev mode.
5. Everything here is **OFFLINE_SYNTHETIC**. None of it is a MAX-E1 measurement. The 12 servo conditions are hypotheses about a low-cost servo, not identified properties of the 2XL430-W250.

## 1. Question
In v4, EIG lost to the model-free max-step rule in S0, S1, S4 and X1. In seeds 0–29 and 2000–2029, those losses were associated with EIG's first pick (sine_160 rather than step_160). That pick in turn co-occurred with the true rate lying outside the Laplace 95% interval (association, not causation).

v5 asks whether **errors of the approximate posterior cause the poor first pick**. It tests this by intervening on the posterior's centre and width, holding everything else fixed.

## 2. Hypotheses (each tested separately; none is assumed)
| ID | Statement | Testable where |
|---|---|---|
| H1 | The Laplace posterior is too narrow: it covers the true log-rate less often than a sampling-based Bayesian posterior (SNIS) under the same prior and likelihood. | 8 M2-class conditions (truth defined) |
| H2 | The Laplace centre (MAP) of log-rate is farther from the truth than the SNIS posterior mean (centre bias). | 8 M2-class conditions |
| H3 | Correcting the posterior (centre and width, arm `eig_CW`) changes EIG's first pick toward a good first experiment. | all 12 conditions |
| H4 | `eig_CW` lowers held-out RMSE relative to the uncorrected `eig_LL`. | 8 M2-class conditions |
| H5 | The H4 improvement persists under structural mismatch. | X2–X5 (4 conditions) |
| H6 | `eig_CW` is practically better than `max_step`, not just statistically different. | all 12 conditions |

**Not hypotheses (diagnostics only):** `oracle_center` and `oracle_first` use the true parameters or a separate validation set. They are not deployable algorithms. They estimate the headroom that perfect posterior centring or a perfect first pick would give.

## 3. Fixed elements (identical to v4 unless stated)
- **Oracles:** `oracles_v4.CONDITIONS`, all 12 conditions:
  - M2-class (8): S0, S1, S2, S3, S4, S5, N1, X1;
  - structural mismatch (4): X2 backlash, X3 second-order, X4 asymmetric load, X5 acceleration limit.
- **Learner:** `fit_m2_v3` (unchanged), WEAK_PRIOR, delays 0–5.
- **Initial data and pool:** D0 = step_70. Full pool of 12 commands (step/sine/triangle/pulse × 60/110/160). Budget 8, without replacement.
- **Test set:** chirp and multi_step at 75 and 135 (= v4), never in the pool.
- **Validation set** (oracle_first only): chirp and multi_step at 100 and 150, drawn with a separate noise phase. It is disjoint from the test set.
- **Noise:** per (seed, phase, candidate) via tag `v5pi`. The noise is independent of condition, so the same seed is paired across conditions (common random numbers).
- **Seeds:** evaluation 4000–4059 (**N = 60**; see §8), dev 5000+. Both ranges are disjoint from all earlier seeds.
- **Posterior RNG phase:** `v5_A` for eig_v4 and uncertainty. The CRN draws (`v5z`, `v5d`) and the SNIS stream (`v5is`) are keyed by (seed, phase, iteration) only, and are therefore identical across arms.

## 4. Arms
| Arm | Centre of φ = (log τ, deadzone, log rate) | Covariance | Delay | Role |
|---|---|---|---|---|
| eig_v4 | MAP per delay | Laplace | profile weights | continuity with v3/v4 (own RNG stream) |
| eig_LL | MAP per delay | Laplace | profile weights | **reference** for the 2×2 (CRN) |
| eig_LW | MAP per delay | SNIS covariance | profile weights | width only (H1 mechanism) |
| eig_CL | SNIS mean | Laplace | profile weights | centre only (H2 mechanism) |
| eig_CW | SNIS mean | SNIS covariance | profile weights | **primary corrected arm** |
| eig_IS | 32 draws resampled from SNIS (non-Gaussian, SNIS delay) | — | SNIS | secondary |
| uncertainty, max_step, max_amplitude | v4 implementations | | | baselines |
| oracle_center | **true** φ and delay | Laplace (MAP delay) | true | DIAGNOSTIC, M2-class only |
| oracle_first | first pick = best one-step **validation** RMSE; then eig_v4 | | | DIAGNOSTIC |

**SNIS posterior (fixed procedure).** The posterior is prior(φ) × uniform(delay 0–5) × Gaussian likelihood of the training trials with σ = the learner's σ̂.
- **Proposal:** 0.25 × prior + 0.25 × N(MAP, 2² × Laplace) + Σ_j (0.5/3) × Q_j. Here Q_j is the inflated Laplace with coordinate j replaced by its prior marginal.
- **Draws:** 20,000, with out-of-bounds samples rejected. If ESS < 200, there is one retry with 80,000 draws.
- **No truth leakage:** the SNIS posterior uses only the training trials, the prior and the learner fit. `select_eig_arm` has no truth or condition argument; this is enforced by tests.

**Known approximation.** The Gaussian arms (LL/LW/CL/CW) take delays from the learner's profile weights. Only `eig_IS` uses the SNIS delay posterior. The CW centre is the SNIS mean marginalised over delay.

## 5. Endpoints and confirmatory families
**Primary per hypothesis.** α = 0.05, two-sided. Holm correction within each family. Families are not corrected against each other, because each family answers a different question.

| Family | Hypothesis | Endpoint | Test | Conditions | Supported in a condition if |
|---|---|---|---|---|---|
| F1 | H1 | budget-0 coverage of the true log-rate by the Laplace vs SNIS 95% interval (Laplace interval = mixture over delays, 4,000 draws; SNIS = weighted quantiles) | exact McNemar on discordant seeds | 8 M2-class | Holm p < .05 **and** SNIS covers in more discordant seeds |
| F2 | H2 | d = \|SNIS mean − true\| − \|MAP − true\| in log-rate at budget 0 | sign-flip permutation of the mean (exact if ≤ 16 non-zero, otherwise 200k MC), 10k bootstrap CI | 8 M2-class | Holm p < .05 **and** CI upper bound < 0 |
| F3 | H3 | "good first pick" = one-step test RMSE of the picked candidate ≤ 1.05 × the best of the 12 (from 12 one-step fits per cell) | exact McNemar, eig_CW vs eig_LL | 12 | Holm p < .05 **and** CW good in more discordant seeds |
| F4 | H4 / H5 | budget-1 held-out RMSE, eig_CW − eig_LL | sign-flip permutation and bootstrap CI | 12 (H4 read on the 8 M2-class, H5 on X2–X5) | Holm p < .05 **and** CI upper bound < 0 |
| F5 | H6 | AULC (mean RMSE over budgets 1–8), eig_CW − max_step | as F4, plus SESOI | 12 | "practically superior" = Holm p < .05 **and** CI upper bound < −5% of the max_step mean |

**Overall readings, fixed in advance:**
- **H4 supported** if F4 is supported in at least one M2-class condition and contradicted (Holm-significant higher error) in none. Report the counts of supported, contradicted and null conditions verbatim.
- **H5:** the same rule over X2–X5. In addition, report descriptively the mean F4 difference in M2-class vs mismatch conditions. No test, because the conditions are not exchangeable.
- **H6 supported** if at least one condition is practically superior **and** none shows Holm-significant higher error for CW vs max_step.
- **Mechanism chain.** The claim "posterior error causes poor first pick" requires all of:
  - F1 or F2 supported in a condition;
  - F3 supported in the same condition;
  - F4 directionally consistent there.
  Any other pattern is reported as "mechanism not established".

**Sensitivity analyses (pre-specified, reported but not verdict-changing):**
- good-pick threshold 1.02 and 1.10;
- SESOI 2.5% and 10%;
- Wilcoxon (zsplit, pratt, wilcox), sign test and paired t for F4 and F5;
- Clopper-Pearson 95% CIs for coverage and for first-pick change rates.

**Secondary (descriptive, unadjusted, labelled SECONDARY):**
- **2×2 decomposition at budget 1:**
  - width effect LW − LL;
  - centre effect CL − LL;
  - interaction CW − LW − CL + LL.
- **Further pairs:** eig_IS vs CW; eig_LL vs eig_v4 (implementation equivalence); oracle_center − LL (centre headroom); oracle_first − eig_v4 (first-pick headroom); CW vs uncertainty; CW vs max_amplitude.
- **Endpoints for those pairs:** AULC, budget-8 RMSE and n_reach (experiments until RMSE stays ≤ 1.10 × the all-data floor; censored at 9).
- **Calibration of other parameters:** log τ and deadzone coverage; SNIS probability of the true delay.
- **Posterior width over the budget:** Laplace log-rate SD (MAP delay) and SNIS log-rate SD at each step.

## 6. Validity rules and exclusions (fixed)
1. **SNIS reliability.** Compute the fraction of SNIS-using steps with ESS < 200 after the retry, per condition. If it exceeds 10%, that condition's corrected-arm results (F1–F5 involving SNIS) are labelled "not interpretable: SNIS unreliable". They are still reported, never deleted.
2. **No seed or condition exclusions.** No seed or condition is excluded for its outcome. Non-finite RMSE is reported, never dropped; if any occur, the family is re-run with them as ties and both results are shown.
3. **Reference-arm equivalence check.** If eig_LL differs from eig_v4 at budget 1 by more than 5% with a CI excluding 0, the 2×2 results are flagged. Both arms use the same posterior family, so a large difference would indicate an implementation or Monte Carlo problem.
4. **Interpreting oracle arms.** Oracle arms never enter H1–H6 verdicts. If oracle_center does not beat eig_LL, "centre error matters" is weakened regardless of F2.
5. **Fairness assertions in the runner.** The run must satisfy all of the following:
   - each arm picks 8 distinct candidates;
   - the budget-0 model is identical across arms;
   - the floor is identical across arms.

## 7. Failure criteria (what we will conclude if a hypothesis fails)
- **F1 and F2 both null in all M2-class conditions.** The posterior approximation is not shown to be wrong. The v4 association (truth outside the interval ↔ sine pick) would then reflect something else, such as the EIG objective itself or the command features. Report as "posterior-error hypothesis not supported".
- **F1/F2 supported but F3 null.** The posterior is miscalibrated, but correcting it does not change the decision. EIG's pick is driven by something other than posterior error.
- **F3 supported but F4 null.** Picks change without a measurable RMSE benefit. The first-pick mechanism is real but practically small.
- **H6 not supported.** In this benchmark, a corrected EIG does not justify itself over a fixed model-free rule. Report this directly; do not weaken it to "comparable".
- **SNIS unreliable in many conditions.** The experiment is inconclusive about H1–H5 there. Do not substitute a post-hoc posterior method.

## 8. Sample size (planning; uses v4 data — disclosed)
- **Source of the paired SDs.** v4 confirmatory paired SDs of (EIG − max_step) give the minimum detectable effect at 80% power, Holm-12 level, N = 30:
  - budget-1 RMSE: 40–90% of the comparator mean in most conditions;
  - AULC: 2–23%.
  Budget-1 RMSE is bimodal because the first pick is categorical.
- **Choice of N = 60** (seeds 4000–4059). This scales the minimum detectable effect by about 1/√2. The F4 power remains limited when CW and LL rarely pick differently, so F3 (paired binary) is the more direct mechanism test.
- **Runtime.** Estimated from the dev smoke:
  - about 94 s per cell single-process; about 45 s per cell effective with 7 workers;
  - 720 cells ≈ 9 h, resumable.
  If the researcher prefers N = 30, this must be decided **before** the freeze.

## 9. Physical interpretation (pre-specified reporting)
- **Report every RMSE difference in four units:**
  - degrees;
  - ticks (÷ 0.0879°/tick);
  - multiples of the synthetic noise SD (0.7 tick = 0.0615°);
  - number of experiments (n_reach).
- **Data-collection cost.** Each experiment is a 3.2 s command plus reset and operator time. A 1-experiment difference in n_reach matters more on the real robot than a 0.005° RMSE difference.
- **Two kinds of significance are kept separate:**
  - "statistically detectable across 60 simulated seeds" (a sub-tick model-prediction difference can be detectable because RMSE averages about 320 samples);
  - "meaningful for a robot task", which requires a task-level tolerance that does not exist yet for MAX-E1.
- Sub-tick differences are **not** declared meaningless automatically, and **not** declared meaningful without a task tolerance.
- **Lever-arm example (hypothetical, for scale only):** at a 100 mm link, 0.01° ≈ 0.017 mm of tip displacement.

## 10. Files to be frozen (SHA-256 recorded at freeze)
`PREREGISTRATION_v5.md`, `src/maxe1lab/posterior_v5.py`, `scripts/benchmark_v5_posterior.py`, `scripts/analyze_v5_posterior.py`, `scripts/analyze_v4_mismatch.py` (helpers imported), `src/maxe1lab/{oracles_v4,selectors_v4,acquisition_v3,m2_identification,acquisition_v2,synthetic}.py`.
- **Compute environment:** record the Python and NumPy versions and thread settings at freeze.
- **Thread count:** BLAS thread count can change floating-point order. The run must use the same environment for all cells; `OMP_NUM_THREADS=1` is recommended and is to be decided at freeze.

## 11. Deviations
Any change after the freeze goes into `DEVIATIONS_v5.md`, with date, reason and whether results had been seen.
