# CHANGELOG 2026-12-08 — audit (Claude Code, offline only)

No robot connection, COM-port access, packet transmission, torque/goal writes, firmware or task download.
`robot_source/`, `data/real/` and `results/run_2026-12-06/` unchanged. New results only under
`results/run_2026-12-08_audit/`; audit documents under `../outputs/audit_2026-12-08/`.

## Added (scripts)
- `scripts/audit_statistics_v3.py` — Holm steps, effect sizes, bootstrap sensitivity, test-variant sensitivity
  (explicitly not used to change the pre-registered verdict), tie analysis.
- `scripts/reproduce_figure2_v3.py` — Figure 2 from per-seed CSV; numeric and pixel comparison with the saved
  figure; paper version and supplementary Figure S1.
- `scripts/compare_rerun_v3.py` — full 30-seed re-run vs saved results.
- `scripts/exploratory_amplitude_baselines.py`, `scripts/analyze_exploratory_baselines.py` — EXPLORATORY
  post-hoc model-free heuristics (largest amplitude first, largest step first).
- `tests/test_audit_2026_12_08.py` (7 tests).

## Changed
- `scripts/make_gate1_synthetic_fixture.py`: write with `newline="\r\n"` so the committed fixture is
  byte-identical on every OS (independent Linux run had failed the determinism test). Fixture unchanged.

## Findings
- Full re-run of seeds 0–29 with the final code: identical to the saved run (max difference 0.0).
- Primary p = 0.058 is the raw p (Holm multiplier 1); zero handling (`zsplit`) was not pre-registered and the
  result is sensitive to it; verdict kept as pre-registered ("no evidence of a difference").
- EXPLORATORY: "largest step first" beat EIG in regimes A and B; the gap comes from seeds where EIG first chose
  the 160-tick sine.
