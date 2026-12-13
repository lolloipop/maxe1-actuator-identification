# run_2026-12-06 — audit, v2 reproduction and v3 benchmark

Everything in this folder is **OFFLINE_SYNTHETIC** (toy servo simulator) or SCIPY_NUMERICAL, except the
test logs, which also re-audit the single REAL_STATIC CSV. **No MAX-E1 motion data is used anywhere here.**
Code authored by Claude Code (AI) on 2026-12-06; the researcher has not yet confirmed authorship wording.

| Path | Content | Produced by |
|---|---|---|
| `v2_reproduction/` | Fresh re-run of the four v2 experiments + `REPRODUCTION_CHECK.json` (10/10 within 1e-8) | v2 scripts called with `out=` here; `scripts/check_v2_reproduction.py` |
| `v2_diagnosis/` | Why v2 "active" selection was data-independent (U and I rank-identical) | `scripts/diagnose_v2.py` |
| `model_comparison_v3/` | M0 / M1 / M2(v2 fit) / M2(v3 fit) / M2(true params), 1/3/9 training trials, 6 seeds | `scripts/model_comparison_v3.py` |
| `v3_dev_smoke/` | **Development seeds 1000–1001** used while debugging. Not evaluation data. | `scripts/benchmark_v3.py --seeds 1000-1001` |
| `v3_synthetic/` | Pre-registration, 30 evaluation seeds (0–29), per-seed curves, selections, statistics, figures, AULC table | `scripts/benchmark_v3.py --seeds 0-29`, `scripts/analyze_v3.py` |
| `adaptation_fairness_report.json` | 13/13 fairness checks (same pre-change model and budget for every method) | `scripts/verify_adaptation_fairness.py` |
| `test_logs/` | Full pytest log (134 passed), audit log, pre-registration hash, post-pre-registration code-change check | — |

## Disclosure
- Pre-registration frozen 2026-12-06T18:33:54+09:00 (`test_logs/prereg_hash.txt`).
- After freezing, two files changed: `m2_identification._groups` gained an `initial='q0'` option and
  `acquisition_v3.candidate_scores` now calls it with `initial='q0'`, so candidate scoring can never read a
  hidden response (frozen vs current hashes: `test_logs/prereg_hash.txt` vs `test_logs/post_prereg_code_change_check.log`;
  `scripts/benchmark_v3.py` unchanged). Neither file changed after the evaluation run (re-checked 2026-12-07). Benchmark candidates had no `q` field, so behaviour was unchanged; seed 0 was recomputed with the
  new code: identical parameters in all 162 rows, max RMSE difference 9.7e-17 (CSV float round-trip).
  See `test_logs/post_prereg_code_change_check.log` (its "DIFFERENT" line comes from an exact-zero comparison).
- Summary for the paper: `../../../RESEARCH_RESULTS_FOR_PAPER.md`.
