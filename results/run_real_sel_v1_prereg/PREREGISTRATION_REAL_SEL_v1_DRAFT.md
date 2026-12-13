# Pre-registration REAL-SEL-v1 (DRAFT): offline experiment selection with M2 vs M2b on real single-joint data

- Status: **DRAFT, NOT FROZEN.** Written by Claude Code (AI) on 2026-12-11 for the researcher's review.
- Nothing in this design has been run.
- **Type:** offline replay on existing REAL data (no hardware). This is a **pilot**: under any outcome it cannot establish that active self-calibration works on hardware.
- **Freezing order:**
  1. The researcher reviews this draft.
  2. The M2b posterior and scoring code is written and tested on synthetic data only, and its runtime is measured; the number of seeds is then fixed in §4.
  3. `prereg_hash_real_sel_v1.json` stores this file, the code and the input files.
  4. The evaluation is run once.
- Data label of inputs: REAL_HARDWARE_COMMANDED_SINGLE_JOINT (servo ID 1, supine, PWM 265, PV 30, 2026-12-11).
- The v5 offline study is independent and unchanged.

## 0. Disclosure: everything seen before drafting
| Item | Source |
|---|---|
| REAL-v1 R1–R3 | M2 replay on pool C1 / test C2. EIG was practically worse than max_step; uniform had the lowest AULC |
| REAL-v1 exploratory E1–E5 | Includes leave-one-family-out **within C1** for M1, M2 and M2a (not M2b, no selection) |
| REAL-v2 H1–H3 | On C3 |
| Integrity and leakage audit | `results/run_real_v2_verification/` |
| Post-hoc robustness | `results/run_real_v2_posthoc_robustness/` |

- **No selection replay** has been run with M2b, with cross-session test sets, or with family-held-out test sets.
- C3 was used once, as the REAL-v2 test set, for a different question. No model form or parameter was tuned on it.

## 1. Data and splits
**Inputs** (all hashed at freezing):
- D0
- C1 (with the pulse60 re-record)
- C2 (with the sine110 re-record)
- C3

**Primary split: leave-one-family-out, cross-session.** For each family f ∈ {step, sine, triangle, pulse}:

| Role | Content |
|---|---|
| Initial data | D0 |
| Candidate pool | the 9 C1 commands of the other three families. The response is revealed only after the command is picked |
| Primary test | the 3 C3 commands of family f |
| Secondary test | the 3 C2 commands of family f |

- **Budget:** 1–6 picks without replacement.
- **Floor:** test RMSE of the learner fitted on D0 + all 9 pool trials.

**Sensitivity splits (secondary, reported but not used for decisions):**
1. Pool = C2, test = C3, same leave-one-family-out folds.
2. Leave-one-amplitude-out: pool = C1 commands of the other two amplitudes (8 commands), test = C3 commands of the held-out amplitude (4 commands).
3. Budget 1–8, start without D0.

## 2. Learners and selectors
**Learners**
- **M2:** `m2_identification.fit_m2_v3` (unchanged).
- **M2b:** `m2_asym.fit_asym(·, 'M2b', explore_real_v1.starts_b(M2 θ))` (unchanged from REAL-v2).

**Selectors** (`selectors_v4` definitions):
- **fixed, random, uniform, max_step:** unchanged.
- **uncertainty, eig:**
  - Under **M2**: the existing v3 code.
  - Under **M2b**: new code `acquisition_m2b.py` with the same criteria and the same 32 posterior samples per step.
    - Laplace approximation in φ = (log τ, deadzone, log rate, bias) at the MAP delay and at neighbouring delays with profile weight ≥ 1e-3.
    - Gauss–Newton Hessian from finite-difference Jacobians of rollout residuals.
    - Prior: `WEAK_PRIOR` for (log τ, deadzone, log rate), and bias ~ N(0, 10²) ticks.
    - Delay weights ∝ exp(−ΔSSE / 2σ̂²).
  - Before freezing, this code must pass synthetic tests:
    1. With zero bias it ranks candidates consistently with the M2 scorer (Spearman ≥ 0.8 on a synthetic pool).
    2. Its 90 % posterior intervals cover the true synthetic parameters in ≥ 80 % of 50 synthetic datasets.
  - If either test fails, the design is revised **before** freezing and the change is recorded.
- Scoring uses candidate **commands only** (t, u, q0), never the hidden responses. Each learner scores with its own posterior.

## 3. Questions, metrics and decision rules
**Q1 — Does the learner change what is selected? (descriptive)**
Reported per fold:
- first pick of EIG and uncertainty under M2 vs M2b;
- Jaccard overlap of the picked sets at budgets 1–6;
- Spearman correlation of first-step EIG scores (M2 vs M2b);
- number of picked commands that contain a ≥ 0.6 s hold after a downward move.

There is no decision rule. "Different" is reported as observed.

**Q2 — Selection performance under M2b (primary)**
- AULC = mean primary-test RMSE (°) over budgets 1–6, averaged over the 4 folds.
- Comparisons: EIG − max_step, EIG − random, EIG − uncertainty.
- SESOI = 5 % of the comparator's mean AULC.
- Labels, computed on the seed distribution of the fold-averaged difference (2.5–97.5 % interval):
  - **practically better (EIG lower):** the whole interval lies below −SESOI.
  - **practically worse:** the whole interval lies above +SESOI.
  - **practically equivalent:** the whole interval lies inside ±SESOI.
  - **inconclusive:** otherwise.
- Also reported: the **number of folds (of 4)** in which the fold-level mean difference has the same sign as the overall mean.
- A label that holds in fewer than 3 of 4 folds is reported as "fold-inconsistent".
- **No p-values.**

**Q3 — Does the better model change the value of selection? (secondary, descriptive)**
- Per method: regret = AULC − floor, for each learner.
- Report regret(M2b) − regret(M2) and the AULC under each learner.
- No decision rule.

**Secondary metrics:** RMSE at budgets 1, 2 and 6; n_reach (first budget with RMSE ≤ 1.10 × floor); results on the secondary test (C2).

## 4. Replicates and runtime
- **Stochastic methods** (random, eig, uncertainty): seeds 0–S.
- **Deterministic methods** (fixed, uniform, max_step): run once and flagged "identical across seeds".
- **S:** 29 if the measured runtime of the full design is ≤ 12 h on the analysis PC with 6 workers. Otherwise the largest S + 1 ∈ {20, 10} that fits, fixed **before freezing** from a timing run on **synthetic** data.

## 5. What this pilot can and cannot support
**Can:**
- Describe whether M2b changes selection behaviour.
- Estimate effect sizes and variability to plan a hardware study.

**Cannot:**
- Establish generality, hardware-level replication or adaptation benefit. There are 4 folds from one joint, one posture and one day.
- Any EIG advantage is reported as "on this pilot pool", not as validation of active self-calibration.

## 6. Exploratory (labelled)
- A position-dependent bias model (the offset grows with position in the post-hoc analysis: r = 0.46, n = 18).
- The value of including a candidate's hold content in a model-free rule.

## 7. Before freezing (checklist)
- [ ] Researcher review of this draft and of the design document (`outputs/real_robot_gate2_2026-12-11/16_오프라인_실험선택_설계안_M2_vs_M2b_2026-12-11.md`).
- [ ] `acquisition_m2b.py` and `scripts/analyze_real_sel_v1.py` written; synthetic tests (§2) pass; timing run fixes S.
- [ ] `prereg_hash_real_sel_v1.json` written.
- [ ] Evaluation run once; results reported with the labels above.
