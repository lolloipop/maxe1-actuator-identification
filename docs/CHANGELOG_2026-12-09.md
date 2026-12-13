# CHANGELOG 2026-12-09/10 — EIG failure diagnosis, pre-registered v4 mismatch benchmark (Claude Code, offline only)

No robot connection, COM-port access, packet transmission, torque/goal writes, firmware or task download.
`robot_source/`, `data/real/` and earlier `results/` folders unchanged (29/29 manifest hashes re-verified 2026-12-10).
New results only under `results/run_2026-12-09_eig_diagnosis/` and `results/run_2026-12-09_v4_mismatch/`;
reports under `../outputs/research_2026-12-09/`.

## Added (source)
- `src/maxe1lab/selection_diagnostics.py` — separates predictive variance, EIG, command magnitude and Fisher
  sensitivity (at MAP and at truth); one-at-a-time variance attribution; rate-limit activity flags.
- `src/maxe1lab/oracles_v4.py` — 12 SYNTHETIC servo conditions (S0 bit-identical to `synthetic.generate`).
- `src/maxe1lab/selectors_v4.py` — 7 selectors (v2/v3 code unchanged + `max_step`, `max_amplitude`).

## Changed (source)
- `src/maxe1lab/real_trials.py` — `PassiveTraceError`; `load_gate1_trial` refuses Gate 1a torque-OFF/hand-moved
  captures, Route A captures without `.summary.json`, and constant-command/moving-position captures;
  new `load_passive_trace` (label `REAL_PASSIVE_MANUAL_TORQUE_OFF`, no command channel). Existing tests unchanged and passing.

## Added (scripts)
- `scripts/diagnose_eig_selection_v4.py`, `scripts/analyze_eig_diagnosis_v4.py` — EXPLORATORY, seeds 0–29.
- `scripts/benchmark_v4_mismatch.py` (refuses evaluation seeds if frozen hashes differ; resumable),
  `scripts/analyze_v4_mismatch.py` — both FROZEN with the pre-registration.
- `scripts/verify_v4_confirmatory.py` — post-hoc verification (written before results were seen).
- `scripts/figure_v4_forest.py` — presentation only.
- `tests/test_v4_mismatch.py` — 22 tests (oracles, selectors, diagnostics, analysis functions, passive-trace guard, verifier).

## Pre-registration
- `results/run_2026-12-09_v4_mismatch/PREREGISTRATION_v4.md`, hashes `prereg_hash_v4.json`
  (frozen 2026-12-09T23:58:09+09:00). Deviations: `DEVIATIONS_v4.md` (1, presentation only).

## Runs
- Diagnosis: 30 seeds × 2 regimes, 620 s.
- Dev smoke: seeds 3000–3001 (crash/NaN/time only).
- Confirmatory: seeds 2000–2029 × 13 cells = 390 cells, 16,075 s; all fairness assertions passed; 0 non-finite.

## Findings (see outputs/research_2026-12-09/03_V4_CONFIRMATORY_RESULTS.md)
- F1 EIG − max_step: EIG lower error in S2, X3, X5; higher in S0, S1, S4, X1; no evidence in S3, S5, N1, X2, X4.
- F2 EIG − uncertainty: mostly < 5% differences in both directions.
- EIG never uniquely best; P1 mechanism prediction not supported; P2, P3 consistent.
- Tests: `py -m pytest -q` → 178 passed (`results/run_2026-12-09_v4_mismatch/test_logs/`).
