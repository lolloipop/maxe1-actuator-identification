# MAX-E1 Active Self-Calibration — reproducible research prototype v2

**Project status: ongoing; real robot telemetry validated only in STATIC read-only operation.** This repository does not claim real-world active learning improvement or a calibrated digital twin. Substantial code development and manuscript drafting were AI-assisted; users must verify and understand all results before representing independent contribution.

**Research question:** Under identical safe candidate experiment budgets, can uncertainty-aware acquisition reduce held-out actuator prediction error compared to fixed, random, or coverage-based selection? Can acquisition improve recalibration after controlled dynamics changes?

## Evidence levels

| Status | What has been done |
|---|---|
| REAL HARDWARE | USB / Protocol 2.0 communication to CM-550; actuator ID 1 static log, 150 recorded successful reads, 14.907s; no dynamic identification possible |
| OFFLINE EXECUTED | 20-seed shared-history synthetic benchmark, 6-seed M0–M2 model comparison, 10-seed acquisition ablation, strict CSV audit, 20 new unit tests |
| NUMERICAL PHYSICS EXECUTED | 1-DOF mass/inertia/friction model using SciPy solve_ivp; three abstract conditions |
| GATE 1 LOGGING — OFFLINE ONLY (2026-12-02) | Route A single-READ snapshot logger and Route B MAXE1-LOG/0 USB receiver + validator, tested on synthetic fixtures only; hardware scripts not yet run; workbench task UNVERIFIED. See `docs/GATE1_CHANGELOG_2026-12-02.md` |
| OFFLINE AUDIT + v3 (2026-12-06) | v2 reproduced (10/10 files); v2 M2 fitter found defective and replaced by `m2_identification.fit_m2_v3`; pre-registered 30-seed v3 benchmark (EIG vs fixed/random/uniform/uncertainty) — synthetic only. See `docs/CHANGELOG_2026-12-06.md` and `results/run_2026-12-06/README.md` |
| MUJOCO SOURCE ONLY | MJCF XML + Python runner; engine not installed/tested in authoring environment |
| HARDWARE / FUTURE | Dynamic joint telemetry, physical joint ID map and safe limits, calibrated actuator model, field Active/Fixed/Random comparisons, sim-to-real/RL |

## Quick start (Windows PowerShell or Linux)

```shell
python -m pip install -r requirements.txt
python -m pytest -q
python scripts/audit_v2.py
python scripts/benchmark_v2.py --seeds 20 --budget 8
python scripts/model_comparison_v2.py --seeds 6
python scripts/ablation_v2.py
python scripts/run_numerical_physics.py
python scripts/make_figures_v2.py
```

All commands above are **offline only** and never call the robot controller. Re-run with the same seeds to reproduce saved CSVs and plots. Running on Windows uses `py` in place of `python`.

Optional abstract MuJoCo: `python -m pip install -r requirements-mujoco-optional.txt` then `python simulation_mujoco_optional/run_mujoco_v2.py` (unexecuted in preparation environment).

## Directory layout

```
src/maxe1lab/{models,synthetic,active,acquisition_v2,statistics_v2,
              data_quality_v2,drift_v2,closed_loop_safety,physics_v2}.py
hardware_readonly/                 # original SDK read-only probes; NO motor writes
scripts/{audit_v2,benchmark_v2,model_comparison_v2,ablation_v2,
        run_numerical_physics,make_figures_v2}.py
tests/                             # offline unit tests
simulation_mujoco_optional/        # unexecuted abstract MJCF source
results/v2_real/                   # actual static trace audit
results/v2_synthetic/              # simulated runs, per seed + uncertainty summaries
results/v2_numerical_physics/      # executed SciPy toy physics runs
data/real/                         # original user-collected CSV, never modified
data/command_reference/            # official target keyframes, NOT real responses
figures/v2/                       # vector and publication-ready raster diagrams
docs/                             # algorithms, corrections, safety, provenance
```

## Real data facts

The measured file `maxe1_axis1_20261119_001030.csv` contains 150 `status=ok` rows, duration 14.907 s, mean Δt=100.047 ms (approximately 9.995 Hz), with Goal and Present both constant at 1503 ticks. Read-only torque status was 0. `status=ok` for 150 recorded samples is not a comprehensive USB packet-loss rate because the count of nonrecorded attempts is unknown. This dataset is **not dynamically identifying** and is NOT fed to v2 synthetic selection as real actuator dynamics training.

## Core experiment protocol

Each synthetic seed begins with the **same initial nominal data across methods**. Candidate commands are approved offline, and candidate hidden responses are unavailable to the selector. Candidate selection is without replacement. Candidates are step/sine/triangle/pulse with three amplitudes; frozen out-of-pool **chirp and multi-step** sequences form held-out test families. Each method gets 8 acquisitions, an identical oracle for each candidate per seed, and the same training procedure. Adaptation **starts from one common nominal pretrained history/model within each seed** for all methods, not each method's previous unique nominal history. `budget=0` exactly matches for all adaptation groups. All results below are synthetic and cannot be asserted for the real robot.

## Key results — synthetic only

20 independent simulator seeds, budget 8: **nominal** RMSE (deg) fixed 0.7491, random 0.7614, uniform 0.7542, disagreement 0.7513, proposed 0.7513; **shifted condition** RMSE fixed 0.9746, random 0.9818, uniform 0.9609, disagreement 0.9385, proposed 0.9402. The proposed heuristic did **not** beat every baseline, nor does it outperform plain disagreement in these conditions.

6 seed model study: held-out-family mean **open-loop** RMSE M0 4.7668 deg, M1 0.7469 deg, M2 0.6305 deg. One-step errors are reported separately: M1 0.2658, M2 0.2160 deg. No real data was used.

10-seed ablation: removing sensitivity, diversity, or cost from proposed policy gives almost identical final error, suggesting correlated criteria/uninformative candidate pool. A more discriminating future candidate design is necessary. **Do not tune after viewing test scores and present improvements as pre-registered.**

## Safety / privacy / publication

- **NO motor write, torque enable, firmware update, or task download in these new scripts.** `closed_loop_safety.py` is an offline *candidate proposal checker*, not a certified robot safety device or E-stop.
- Never use task `MAXE1_Research_USB_Print_Test.tsk3` directly: uncompiled/unverified and only an attempted single IMU print block.
- Real dynamic logging while iPhone app controls the robot has previously failed with `There is no status packet!` for servo ID1. This is an open blocker.
- Not a submission-ready, peer-reviewed, or published paper. No github repository has been created on user's account.
- Robotics original files under preserved archive are included as analysis/recovery evidence; check manufacturer licensing before publicly reposting.

Start with `docs/IMPORTANT_V2_CORRECTIONS.md`, `docs/MATH_AND_PROTOCOL_V2.md`, and the top-level `PORTFOLIO_CONTENT_GUIDE.md` in the package.
