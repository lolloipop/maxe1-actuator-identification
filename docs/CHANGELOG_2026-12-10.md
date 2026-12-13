# CHANGELOG 2026-12-10 — v5 posterior-intervention DESIGN (no evaluation seeds run)

All new work is OFFLINE_SYNTHETIC or offline tooling. No hardware access, no COM port, no packets.
Existing code, real data, v4 results and v4 frozen files are unchanged (v4 hash check: 9/9 match).

## New files
- `src/maxe1lab/posterior_v5.py` — SNIS posterior (defensive mixture proposal), CRN Gaussian arms
  (LL/LW/CL/CW), SNIS resampling arm (IS), oracle_center diagnostic. Deployable selector takes no truth.
- `scripts/benchmark_v5_posterior.py` — v5 runner; refuses evaluation seeds unless
  `prereg_hash_v5.json` has status FROZEN and all frozen files match. Dev seeds >= 5000.
- `scripts/analyze_v5_posterior.py` — F1–F5 confirmatory families, overall rules, SNIS validity,
  secondary analyses; dev mode prints structure only. Reuses frozen v4 helpers unchanged.
- `src/maxe1lab/gate1a_qc.py`, `scripts/gate1a_qc.py` — Gate 1a QC for torque-OFF passive captures
  (sidecar torque check, interval CV/gaps, rest noise/quantisation, hand speed, clock drift).
  Existing `gate1_validate.py` unchanged.
- Tests: `tests/test_v5_posterior.py` (11), `tests/test_v5_runner.py` (7), `tests/test_gate1a_qc.py` (6,
  synthetic fixtures in tmp dirs), `tests/test_hardware_readonly_static.py` (4, AST read-only allow-list).
- `results/run_2026-12-10_v5_posterior/`: `PREREGISTRATION_v5_DRAFT.md`, `prereg_hash_v5_DRAFT.json`
  (status DRAFT, not a freeze), `dev_smoke/` (seeds 5000–5001; structure/ESS only),
  `test_logs/pytest_full_2026-12-10.txt`.

## Commands run
- `py -m pytest -q tests/test_v5_posterior.py` → 11 passed
- `py scripts/benchmark_v5_posterior.py --dev --seeds 5000-5000 --conditions S0_nominal --workers 1`
- `py scripts/benchmark_v5_posterior.py --dev --seeds 5000-5001 --workers 7` → 24 cells, 0 NaN, fairness OK
- `py scripts/analyze_v5_posterior.py --stage dev_smoke` → structure check only
- dev-only SNIS Monte Carlo stability check → `dev_smoke/snis_mc_stability_DEV.txt`
- `py -m pytest -q` → 211 passed

## Open (before freeze): decisions D1–D5 in outputs/research_2026-12-10_v5/06_*.md

---
# Addendum (same day): D1–D5 decisions — DRAFT-2 work (still no evaluation seeds)

## Code changes (draft; DRAFT-1 versions kept as `results/run_2026-12-10_v5_posterior/*_DRAFT1_snapshot.py.txt`)
- `posterior_v5.py`: added `snis_posterior_adaptive` (stage-1 defensive mixture + adapted per-delay
  Gaussians, balance-heuristic pooling), `posterior()` dispatcher with methods `defensive` (DRAFT-1,
  unchanged), `adaptive1` (approved D2, default), `adaptive2` (alternative, information only);
  Cholesky-based draws in the new path; `select_eig_arm(snis_method=, snis_stream=)` for dev checks only.
  Covariance rule (+(1+1/ESS_d) Monte Carlo term, ADAPT_INFLATE 2.0) chosen on exact Gaussian toys only.
- `benchmark_v5_posterior.py`: thread variables forced to 1 before NumPy import (D4); environment
  record in metadata; dev-only `--dev-tag` / `--snis-method` (refused for evaluation seeds); method passed
  to workers explicitly.
- `analyze_v5_posterior.py`: H3 primary = threshold-free sign test on discordant first picks; 1.05
  'good first pick' demoted to EXPLORATORY; H6 four-category rule; ESS non-interpretability handling
  (step, budget-0, family level); global-Holm sensitivity; tick tiers.
- New: `scripts/dev_validate_snis_v5.py`, `tests/test_v5_analysis_rules.py`, extra toy tests in
  `tests/test_v5_posterior.py`, `results/.../REPRODUCIBILITY_v5.md`, `PLANNING_MDE_from_v4_proxy.csv`,
  `dev_validation_snis/ACCEPTANCE_CRITERIA_written_before_running.md` (fixed before running).
- `dev_smoke/analysis/` (DRAFT-1 dev structure check) was regenerated once by the revised analysis
  script (dev structure output only; no evaluation data).

## Incident: interrupted / slowed dev run (recorded per researcher request)
- 05:51 the adaptive1 dev smoke (and a chained adaptive2 smoke) were started with a shell `&` inside a
  tool call instead of the managed background mechanism (operator error by Claude Code).
- 14/24 cells finished by 05:58. The remaining 7 running cells were then slowed by ~15x (cell elapsed
  ~3,000 s vs ~200 s; cause not established - plausibly OS throttling of detached processes). At 06:48
  I wrongly judged them "hung" from the part count and at ~06:49 force-stopped the 8 Python processes
  (all verified by command line and start time to be this dev run). In fact those 7 cells had completed
  at 06:47:58–06:48:51, so 21/24 cells existed when stopped.
- Stopping the first process let the chained command start the adaptive2 smoke at 06:49:31; it was
  force-stopped within ~1 min and its partial folder `dev_smoke_adaptive2/` was deleted without
  inspecting its contents (dev output only, at most a few seconds of work; fully regenerated).
- Clean rerun under the managed background task: adaptive1 resumed and ran only the 3 missing cells
  (resume logic), adaptive2 ran all 24 cells.
- Integrity check (`dev_validation_snis/rerun_integrity_check.txt`): both smokes have 24/24 expected
  parts, no missing, no unexpected, no duplicates, 2,304 rows each; recomputing a slowed cell
  (S3_slow_tau 5001) and a restart cell (X5_accel_limit 5001) reproduced the stored rows and one-step
  tables exactly.
