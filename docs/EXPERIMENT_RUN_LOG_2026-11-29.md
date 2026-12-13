# Executed benchmark log — November 29, 2026

All commands below were executed offline on a Linux container without a connected MAX-E1 robot. No actuator movement writes occurred.

| Command | Run status | Result |
|---|---|---|
| `python -m pytest -q` | PASS | 20 tests passed (legacy + v2 suite) |
| `python scripts/audit_v2.py` | PASS | 150 real static samples; 14.907s; 9.995Hz; dynamic_model_ready=false |
| `python scripts/benchmark_v2.py --seeds 20 --budget 8` | PASS | 20 paired seeds; five selection strategies; equal adaptation start; per-seed CSVs + 95% CIs |
| `python scripts/model_comparison_v2.py --seeds 6` | PASS | M0/M1/M2 open-loop and one-step synthetic metrics; 24 test trials |
| `python scripts/ablation_v2.py` | PASS | 10 seed acquisition component ablation; negative and redundant component effects retained |
| `python scripts/run_numerical_physics.py` | PASS | 401 time samples × 3 illustrative physical conditions, SciPy solve_ivp |
| `python scripts/make_figures_v2.py` | PASS | Vector flow diagrams + real sampling plots |
| `python -m compileall -q src scripts simulation_mujoco_optional` | PASS | Syntax compilation, not runtime test of every optional function |
| `ElementTree.parse(single_hinge XML)` | PASS | XML syntax only, not MuJoCo engine validity |
| `python -m pip install 'mujoco>=3.2,<5'` | FAILED | Local environment could not resolve pip package index hostname; MuJoCo library absent |

## Science interpretation

Full proposed acquisition does **not** beat fixed on nominal synthetic benchmark and does **not** beat plain disagreement on changed dynamics. Original v1 numbers are preserved separately, not overwritten as though directly comparable to the new protocol. No real model identification, hardware self-calibration, or MuJoCo engine run has been conducted.

See `results/v2_synthetic/benchmark_metadata.json` and `scripts/benchmark_v2.py` for exact seed and split logic. Seed-wise CSV outputs are preserved for independent re-analysis. To evaluate on real data, pass Gate1 dynamic logging first.
