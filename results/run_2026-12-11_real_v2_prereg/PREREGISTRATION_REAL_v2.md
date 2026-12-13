# Pre-registration REAL-v2 (FROZEN): does a direction-dependent M2 predict a new session better?

- Status: **FROZEN** on 2026-12-11. Written by Claude Code (AI). The researcher accepted the draft unchanged in chat ("ㅇㅇ동결헤"). There was no third-party review.
  - `prereg_hash_real_v2.json` holds the SHA-256 of this file, the code, the 25 training CSVs and their sidecars, the C3 order and the freeze time. Freezing first loaded every training file.
  - Self-registered: there is no external timestamp.
  - The draft is kept unchanged. This file differs only in this status block, the §6 checklist and §8.
- Data label: REAL_HARDWARE_COMMANDED_SINGLE_JOINT.
  - MAX-E1, servo ID 1 (right shoulder), robot lying on its back.
  - Goal PWM 265, Profile Velocity 30. Same code and limits as REAL-v1.
- The v5 offline study is independent and unchanged.

## 0. Disclosure: everything seen before drafting
All REAL-v1 data and results:

| Item | Where |
|---|---|
| Confirmatory R1–R3 | `results/run_2026-12-11_real_v1/` |
| Exploratory E1–E5 | `results/run_2026-12-11_real_v1_exploratory/` |
| Amendment 1 and the two exclusions/re-records | `results/run_2026-12-11_real_prereg/` |

In particular, the models tested here (M2a, M2b) were **designed after** seeing the asymmetric steady-state error. They were already evaluated on C2:

| Model | C2 mean RMSE |
|---|---|
| M2 | 0.414° |
| M2a | 0.289° |
| M2b | 0.272° |

That is why a fresh test set from a **new session** is required. REAL-v1 C2 cannot serve as the test.

## 1. Data
| Set | Content | Role |
|---|---|---|
| T (training) | REAL-v1 D0 + C1 (with the pulse60 re-record) + C2 (with the sine110 re-record): 25 trials, all from 2026-12-11 | Fit all models |
| **C3** | The same 12 G2-3 commands (4 families × 60/110/160 ticks, dir −1), recorded **after freezing**, **in a new session**: robot powered off and on again, recorded on a different day if possible | Held-out test |

**C3 conditions**
- Same posture and limits as REAL-v1.
- Start near 1500 for every command (window per command as in REAL-v1).
- `--out-dir data/real/gate2_incoming/c3/`, so C3 never mixes with REAL-v1 files.
- Logger unchanged (`time.monotonic`), to keep the procedure identical. Its 15.6 ms resolution is a known limitation.
- C3 order: `numpy.random.default_rng(202612112).permutation(12)` over the list sorted by (amplitude, family). It is written into the hash file at freezing.

**Exclusions:** identical to REAL-v1 §1:
- `stop_reason != plan_completed`
- torque off not confirmed
- valid samples < 95 %
- dt CV > 0.25
- time not strictly increasing

An excluded run is re-recorded **once** under a new approval; all attempts are reported. **After each run, the file is loaded immediately**, so an exclusion is found and re-recorded within the same session.

## 2. Models (code unchanged from REAL-v1 and the exploratory analysis; hashed at freezing)
- **M2:** `m2_identification.fit_m2_v3` (weak prior, delays 0–5).
- **M2b** (primary new model): `m2_asym.fit_asym(T, 'M2b', starts)`.
  - Symmetric deadzone + constant bias, least squares, bounded Powell.
  - The 3 starts are exactly `scripts/explore_real_v1.py::starts_b(M2 θ)`.
- **M2a** (secondary): `fit_asym(T, 'M2a', starts_a(M2 θ))`, asymmetric deadzone.
- **M1:** `models.fit_m1` (reference only).
- All fits use T only. No refit after C3 is seen.

## 3. Hypotheses and decision rules
**H1 (primary): M2b predicts C3 better than M2.**
- Metric: open-loop rollout RMSE in degrees on each of the 12 C3 trials. Paired difference M2b − M2.
- Report: mean, bootstrap 95 % CI (10 000 resamples, seed 202612112), and a two-sided Wilcoxon signed-rank test (`zero_method='zsplit'`).
- **Supported** only if all three hold:
  - mean < 0
  - the CI excludes 0
  - Holm-adjusted p < 0.05 (Holm over H1 and H2)
- **Practical relevance** (reported separately): the mean improvement is at least **10 % of M2's mean C3 RMSE**.
- If H1 is supported but this bar is not met, the result is labelled "statistically supported, below practical threshold".

**H2 (secondary): M2a predicts C3 better than M2.** Same metric, rule and Holm family as H1.

**H3 (replication of the asymmetry, descriptive with a decision rule).**
- On C3, take the steady-state error q − u at the end of every constant-command hold of ≥ 0.6 s that follows a command change (as in E1).
- Compute mean(after down) − mean(after up), with a bootstrap 95 % CI over holds (seed 202612112).
- **Replicated** if the CI lies entirely above **3 ticks**.
- REAL-v1 values for reference:

  | Set | Down − up (ticks) |
  |---|---|
  | C1 | 7.1 |
  | C2 | 7.9 |

**Not claimed under any outcome:**
- the physical cause of the asymmetry (gravity, friction, servo controller);
- generality to other joints, postures, limits or robots.

## 4. Caveats stated before data
- C3 tests transfer **across sessions on one joint**. The 12 trials are commands, not independent hardware replications.
- REAL-v1 run-to-run variability between C1 and C2 was 0.224° RMSE. Improvements smaller than this are hard to separate from session variability, which is one reason the 10 % practical bar exists.
- τ is not identifiable at this sampling rate (REAL-v1 E3). It is reported as "< about 0.05 s", not as a value.

## 5. Exploratory (labelled, cannot support claims)
- C3 vs C1/C2 repeatability.
- Session drift of the asymmetry (C1 7.2 → C2 8.3 → C3 ?).
- Whether the bias depends on start position.

## 6. Before freezing (checklist)
- [x] Researcher accepted the draft (2026-12-11).
- [x] `scripts/analyze_real_v2.py` written and tested on synthetic fixtures only (`tests/test_analyze_real_v2.py`). Full suite: 286 passed.
- [x] `prereg_hash_real_v2.json` written.
- [ ] C3 collection (new session, each step approved separately), then the analysis, run once.

## 7. Physical actions this plan will need (each needs separate approval at the time)
1. Power on and a READ-only pre-check.
2. If the controller is in IDLE after the power cycle, the CM-550 Manage-mode write (ID 200, address 21 := 2), as on 2026-12-11.
3. 12 G2-3 runs on ID 1, plus at most one re-record per excluded run.

## 8. Implementation details fixed at freezing (from `scripts/analyze_real_v2.py`)
- **T:** the 25 REAL-v1 files actually used by the REAL-v1 analysis:
  - D0
  - C1 with the `c1_rerecord/` pulse60 replacing the excluded run
  - C2 with the first valid run per command after the v1 freeze
- **C3:** files in `data/real/gate2_incoming/c3/` whose filename time is after `frozen_at_local`.
  - For each command, the first non-excluded file is used.
  - More than 2 attempts for any command makes the script refuse.
- **Fitting:** M2b and M2a starts come from `explore_real_v1.starts_b` / `starts_a`, applied to the M2 MAP θ fitted on T.
- **Statistics:**
  - One bootstrap stream, `default_rng(202612112)`, used for H1 then H2.
  - Holm step-down over H1 and H2.
  - Practical threshold = 0.10 × mean M2 RMSE on C3.
- **H3:**
  - Holds are found by `explore_real_v1.steady_state` (constant command ≥ 0.6 s after a change).
  - Bootstrap resamples down and up holds separately, with `default_rng(202612113)`.
  - "Not evaluable" if either group is empty.
- **Output:** `results/run_real_v2/`. The script refuses to run if that folder exists.
