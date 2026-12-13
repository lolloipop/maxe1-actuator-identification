# v5 execution environment and reproducibility (D4, approved 2026-12-10)

Applies to the v5 posterior-intervention benchmark (OFFLINE_SYNTHETIC). Recorded on the development machine on 2026-12-10. The runner also writes the same record into every `run_metadata_seeds_*.json` (`environment` key) at run time.

## 1. Recorded environment (development machine)
| Item | Value |
|---|---|
| OS | Windows-10-10.0.26300-SP0 (Windows 11 Pro build 26300), AMD64 |
| CPU | Intel64 Family 6 Model 140 Stepping 1 (GenuineIntel) |
| Python | CPython 3.11.4 |
| NumPy | 1.26.4 (BLAS: openblas64 0.3.23.dev, `DYNAMIC_ARCH=1`, `USE_OPENMP=` (pthreads), `MAX_THREADS=2`) |
| SciPy | 1.17.1 (bundles OpenBLAS 0.3.30) |
| pandas | 2.3.3 |
| threadpoolctl | installed; both OpenBLAS pools report `num_threads = 1` under the runner |
| Thread variables (set by the runner **before** importing NumPy, inherited by worker processes) | `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `NUMEXPR_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1` |
| Parallelism | `concurrent.futures.ProcessPoolExecutor` (spawn on Windows). Cells are independent and results are keyed by (condition, seed), so the worker count does not change results. |

## 2. Random number generation
- **Generator:** `numpy.random.default_rng` (PCG64) everywhere.
- **Selection and posterior streams:** `stable_rng(*key)` = `default_rng(int(sha256('|'.join(key))[:16], 16))` (`acquisition_v3.stable_rng`). Keys:
  - EIG/uncertainty posterior samples (v4 code): `('v3post', seed, 'v5_A', iteration)`;
  - common random numbers for the posterior-intervention arms: `('v5z', seed, phase, iteration)` and `('v5d', seed, phase, iteration)`;
  - SNIS: `('v5is', seed, phase, iteration)`, shared by all SNIS arms;
  - Laplace coverage draws: `('v5_cover', …)`.
- **Oracle noise:** `generate_v4(..., seed=int(sha256(f'v5pi|{seed}|{phase}|{candidate}')[:8], 16))`. It is independent of the condition, so seeds are paired across conditions.
- **Multivariate normal draws:**
  - The SNIS code added in DRAFT-2 (`adaptive1`) uses an explicit Cholesky factor (`_mvn_draw`).
  - The DRAFT-1 `defensive` path and `m2_identification.sample_posterior` (used by `eig_v4`/`uncertainty`) use `Generator.multivariate_normal` (SVD). The SVD result can depend on the BLAS/LAPACK build.
- **Monte Carlo permutation tests and bootstrap:** fixed keyed generators in `analyze_v4_mismatch.py` (frozen in v4, reused unchanged).

## 3. Code identity
SHA-256 of every file that can affect results is recorded at freeze in `prereg_hash_v5.json` (status `FROZEN`). The runner refuses evaluation seeds unless all of them match.

Draft records for reference:
- `prereg_hash_v5_DRAFT.json` (DRAFT-1);
- `prereg_hash_v5_DRAFT2.json` (DRAFT-2).

Neither draft record allows a run.

## 4. How to reproduce on another computer
1. Install Python 3.11 with NumPy 1.26.4, SciPy 1.17.1 and pandas 2.3.3. Use the same wheels if possible; record `pip freeze`.
2. From `research_repo/`, run `py -m pytest -q`. All tests must pass.
3. Run `py scripts/benchmark_v5_posterior.py --dev --seeds 5000-5000 --conditions S0_nominal --workers 1 --dev-tag repro`.
4. Compare `dev_smoke_repro/parts/S0_nominal__5000.json` with the development machine's copy. Expect identical picks and RMSE up to floating-point rounding.
5. Run the evaluation only from the frozen file set (hash check enforced).

## 5. Known limits to bit-for-bit reproducibility (stated in advance)
- **CPU-dependent kernels.** OpenBLAS is built with `DYNAMIC_ARCH`, so the kernel choice depends on the CPU. On a different CPU, low-order floating-point bits of linear algebra (Cholesky, slogdet, SVD in `multivariate_normal`) can differ.
- **Ties and categorical outcomes.** EIG argmax ties and fitter lattice ties are rare. Where they occur, a last-bit difference can change a categorical pick, and therefore a trajectory.
- **What reproduction means.** Expect identical results on the same machine and environment. On other machines, expect statistically equivalent results, not necessarily bit-identical ones. Any cross-machine rerun is reported as a replication, not as the confirmatory run.
- **Fixed thread counts.** The runner sets thread counts to 1, but OpenBLAS is also compiled with `MAX_THREADS=2`. threadpoolctl confirms 1 thread at run time.
