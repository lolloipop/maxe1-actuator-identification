# MAX-E1 actuator identification: code, raw data and analyses

This repository holds the data and code behind the working manuscript

> Y. Jeong, "Direction-Dependent Actuator Response in a Low-Cost Humanoid: A Pre-Registered System Identification Study on Real MAX-E1 Joints", working manuscript v1.3, December 2026. **Not submitted, not peer reviewed.** The PDF and LaTeX source are in [`paper/v1.3/`](paper/v1.3/).

**Status (2026-12-13):** research closed for this manuscript. No new experiments are planned in this repository version. The previous README (v2 prototype, superseded) is archived in [`docs/README_v2_archived_2026-12-13.md`](docs/README_v2_archived_2026-12-13.md).

## What was established, and on what evidence

| Claim | Evidence class |
|---|---|
| A four-parameter model with delay, dead band and rate limit (M2) predicts held-out commands far better than a first-order lag (C2: 0.414° vs 1.036° open-loop RMSE, 12/12) and recovers the configured rate limit (468.8 vs 469.0 ticks/s). | Real hardware, pre-registered (REAL-v1) |
| Direction-dependent settling error: 7–9 ticks short of the target after raising moves, ≤ 1 tick after lowering moves. | Real, found exploratorily, then confirmed (REAL-v2 H3, REAL-C4R H3) |
| A constant command offset model (M2b) reduces error on a new test set: C3 0.362° → 0.267° (12/12), i.e. 26.4 % vs M2 and 74.4 % vs the first-order lag. | Real, pre-registered (REAL-v2) |
| With parameters fixed, on 8 waveform shapes not used for fitting, recorded the next day: 0.473° → 0.273° (8/8, 42.3 % vs M2); reproduced in two sessions across a servo power cycle (18/18 recordings). | Real, pre-registered (REAL-C4R) |
| The mirror-mounted left shoulder (servo ID 3) shows the same error in body coordinates; the mirrored right-shoulder model reaches 0.270° vs 0.459° for M2 (4 recordings). | Real, exploratory |
| Shift-plus-band decomposition (c ≈ 4.5, h ≈ 3.9 ticks) consistent with a static load plus Coulomb-type friction. | Real + abstract MuJoCo, **working hypothesis only** (cause not tested) |
| Information-based experiment selection (EIG) was not better than simple rules on the real 12-command pool (ceiling effect). In earlier synthetic benchmarks it helped against fixed/random/uniform orders but lost to max-step. | Real (pre-registered replay) + offline synthetic |

**Not claimed:** autonomous self-calibration on hardware, sim-to-real transfer, a verified physical cause, any compensation result on hardware (an offline prediction of 4.46 → 1.02 ticks exists but was never tested), or generality beyond the joints, posture, PWM/velocity limits and two days studied. Pre-registrations were self-recorded with SHA-256 hashes, not filed with an external registry.

## Hardware and environment

- **Robot:** ROBOTIS ENGINEER Kit 1 MAX-E1, CM-550 controller, 2XL430-W250 servos. Servo ID 1 = right shoulder, ID 3 = left shoulder (mirror-mounted).
- **Communication:** Windows PC → USB → CM-550 (managed mode) → servo, DYNAMIXEL Protocol 2.0, 57,600 baud.
- **Posture:** robot supine; arms pointing toward the feet, raised about 20–30° above the table, no contact.
- **Limits written and read back before torque-on:** Goal PWM 265 (≈ 30 %), Profile Velocity 30 (≈ 469 ticks/s), Profile Acceleration 0. Commands limited to 1150–1800 ticks on ID 1 and 2300–2950 on ID 3.
- **Logging:** 23 columns per sample (12 servo registers, PC and servo timestamps, command, status). PC sampling median 47 ms (mean 20.0 Hz); servo clock 50 ms.
- **Software used for the final numbers:** Python 3.11.4, NumPy 1.26.4, SciPy 1.17.1, pandas 2.3.3, Matplotlib 3.10.9, MuJoCo 4.1.0 (optional, abstract hinge only), DYNAMIXEL SDK (hardware scripts only). Dependency ranges are in [`requirements.txt`](requirements.txt); MuJoCo is in [`requirements-mujoco-optional.txt`](requirements-mujoco-optional.txt).
- **LaTeX:** the paper uses IEEEtran and compiles with pdfLaTeX + BibTeX, Overleaf, or Tectonic.

## Data

All raw files are in [`data/real/`](data/real/). They are never modified, and synthetic data are never written there.

| Folder | Content |
|---|---|
| `data/real/maxe1_axis1_20261119_001030.csv` | First static read-only log (150 samples, 14.9 s, torque off) |
| `data/real/gate1_incoming/` | Torque-off read-only and hand-moved joint-finding logs |
| `data/real/gate2_incoming/` | 2026-12-11: hold, D0, C1, C2 (+ `c1_rerecord/`, `c3/`) |
| `data/real/c4r_incoming/S1`, `S2` | 2026-12-12: C4 and R, two sessions |
| `data/real/axis3_incoming/` | 2026-12-12: left shoulder (ID 3), exploratory |

Every torque-on CSV has a `.summary.json` sidecar with the approval phrase, limits, stop reason and torque-off confirmation.

**Counts (recomputed 2026-12-13):**

- 81 torque-on runs attempted, of which 76 are valid recordings: 12,039 samples, 598.1 s (ID 1: 72 recordings, 572.6 s; ID 3: 4 recordings, 25.5 s).
- Five runs were excluded by the pre-registered timestamp rules and kept in the archive.
- Details: `results/final_2026-12-13/final_quantification.json`.

**Integrity:** `results/final_2026-12-13/raw_data_manifest_sha256.json` lists the SHA-256 of all 178 files under `data/real/`. It matches the 2026-12-11 frozen manifest `results/run_real_v2_verification/manifest_sha256_all_gate2.json` for all 78 hashes listed there.

## Code map

| Part | Location |
|---|---|
| M1 | `src/maxe1lab/models.py` (`rollout`, `fit_m1`) |
| M2 (delay, dead band, rate limit; MAP fit) | `src/maxe1lab/m2_identification.py` (`rollout_batch`, `fit_m2_v3`) |
| M2a / M2b | `src/maxe1lab/m2_asym.py` (`rollout_asym`, `fit_asym`) |
| Trial loading and validity rules | `src/maxe1lab/real_trials.py` |
| Selection scores (uncertainty, EIG) | `src/maxe1lab/acquisition_v3.py` (`candidate_scores`) |
| Hardware control with software safety gate | `src/maxe1lab/gate2_control.py`, scripts in `hardware_write_approved/` (see its README) |
| Read-only hardware probes | `hardware_readonly/` |
| Confirmatory analyses (run once on hash-frozen code) | `scripts/analyze_real_v1.py`, `scripts/analyze_real_v2.py`, `scripts/analyze_c4r.py` |
| Exploratory / post hoc | `scripts/explore_real_v1.py`, `scripts/posthoc_real_v2_robustness.py`, `scripts/explore_axis3_p4.py`, `scripts/explore_physical_p9.py`, `simulation_mujoco_optional/p8_hinge_c4_mechanisms.py` |
| Final recount, figures, manifest | `scripts/final_quantify_2026_12_13.py`, `scripts/make_final_figures_2026_12_13.py`, `scripts/make_raw_manifest_2026_12_13.py` |
| Pre-registrations and frozen results | `results/run_2026-12-11_real_prereg/`, `results/run_2026-12-11_real_v2_prereg/`, `results/run_2026-12-12_c4r_prereg/`, `results/run_2026-12-11_real_v1/`, `results/run_real_v2/`, `results/run_c4r/` |
| Synthetic studies (not hardware evidence) | `results/run_2026-12-06/`, `results/run_2026-12-09_*`, `results/run_2026-12-10_v5_posterior/`, `results/v2_synthetic/` |

## Reproducing the numbers and figures (offline; never touches the robot)

Run from `research_repo/`. On Windows use `py` instead of `python`.

```shell
python -m pip install -r requirements.txt
python -m pytest -q                                          # offline unit and regression tests (about 15 min)
python scripts/make_raw_manifest_2026_12_13.py --check       # raw files unchanged?
python scripts/final_quantify_2026_12_13.py --force          # recount data, recompute C3 and C4/R headline numbers
python scripts/make_final_figures_2026_12_13.py              # paper/portfolio figures; asserts agreement with frozen reports
```

- `final_quantify_2026_12_13.py` writes `results/final_2026-12-13/final_quantification.json`. The recomputed mean RMSEs agree with the frozen reports to within 10⁻¹⁵°.
- Figures go to `figures/final_2026-12-13/` as PDF, PNG and the CSV of plotted values.
- The confirmatory scripts check the SHA-256 hashes of their pre-registration, code and training files before loading test data. They refuse to overwrite their frozen outputs, so their results are read from `results/` rather than regenerated.

## Safety

- No script in this repository moves the robot unless it is in `hardware_write_approved/` and is given the exact approval phrase for that single run.
- Every powered run in the data set was individually approved by the researcher, supervised at the power switch, and ended with a verified torque-off.
- The software checks are not a certified safety device.
- ID, baud, EEPROM, firmware and task-download operations are not implemented.

## Authorship and AI assistance

The analysis code, hardware scripts, figure scripts and document drafts were generated with Claude Code (Anthropic), an AI coding assistant. The researcher did the following:

- set up and positioned the robot
- identified joints by hand
- approved each analysis plan before it was frozen
- approved and supervised each hardware run
- checked motion directions visually
- reviewed the results

See the manuscript's Acknowledgment and [`PUBLICATION_AND_LICENSE.md`](PUBLICATION_AND_LICENSE.md).

## Licence and publication

| Part | Licence |
|---|---|
| Code | MIT ([`LICENSE`](LICENSE)) |
| Data, results, figures, docs | CC BY 4.0 ([`LICENSE-DATA.md`](LICENSE-DATA.md)) |
| Manuscript in `paper/` | All rights reserved ([`paper/NOTICE.md`](paper/NOTICE.md)) |

- Dependencies keep their own licences ([`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)).
- To cite the work, use [`CITATION.cff`](CITATION.cff).
- ROBOTIS original task and motion files, and files derived from them, are **not** part of the public copy (`data/command_reference/`, `results/real/bravo_*` and `robot_source/` stay private).
- The public copy is built with `scripts/make_public_release_2026_12_13.py`. The script anonymises local paths, excludes caches and ROBOTIS-derived files, and checks for secrets.
  Run it from outside the target folder: `python scripts/make_public_release_2026_12_13.py --private-terms <file outside the repo> [--dst <folder>] [--force]`. It writes `release_report.json` next to the copy and exits with an error if any check fails.
- Public repository: <https://github.com/lolloipop/maxe1-actuator-identification>. The researcher approved making it public on 2026-12-13. Nothing has been deposited on Zenodo.

## Changelog

The latest entry is [`docs/CHANGELOG_2026-12-13.md`](docs/CHANGELOG_2026-12-13.md); earlier entries are in `docs/CHANGELOG_*.md`.
