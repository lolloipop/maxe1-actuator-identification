# CHANGELOG 2026-12-13: research closure, final manuscript v1.3, portfolio

**Scope:**

- Close the MAX-E1 study around the hardware results already obtained.
- No new hypotheses, experiments or hardware commands.
- P10 stays a DRAFT and moves to future work.

## Unchanged (verified)

- **Raw data:** `data/real/` (178 files). The SHA-256 hashes match the 2026-12-11 frozen manifest for all 78 files it lists; the full manifest is now in `results/final_2026-12-13/raw_data_manifest_sha256.json`.
- **Frozen code:**
  - `analyze_real_v1.py`, `analyze_real_v2.py`, `analyze_c4r.py`
  - `explore_real_v1.py`, `posthoc_real_v2_robustness.py`
  - `models.py`, `m2_identification.py`, `m2_asym.py`, `real_trials.py`, `gate2_control.py`
  - `acquisition_v2.py`, `acquisition_v3.py`, `selectors_v4.py`
- **Frozen records:** the pre-registration documents and frozen result JSONs.
- **P10:** the pre-registration drafts in `results/run_2026-12-12_p10_prereg/` remain DRAFT, not frozen and not approved. `maxe1_p10_single_joint.py` was never run.

## Added

| File | Purpose | Label |
|---|---|---|
| `scripts/final_quantify_2026_12_13.py` | Read-only recount of every file in `data/real`; recomputes C3 and C4/R headline numbers with frozen parameters | DERIVED_FROM_REAL_HARDWARE_LOGS |
| `results/final_2026-12-13/final_quantification.json` | Output of the recount: 81 attempts, 76 valid, 12,039 samples, 598.1 s. Maximum difference from the frozen reports: 2.2e-16° (C3), 5.6e-17° (C4/R) | same |
| `scripts/make_final_figures_2026_12_13.py` | Paper and portfolio figures drawn from the raw CSVs; asserts agreement with the frozen per-command RMSEs (atol 1e-12) | same |
| `figures/final_2026-12-13/` | 5 figures (PDF, PNG and plotted-data CSV) | same |
| `scripts/make_raw_manifest_2026_12_13.py` | SHA-256 manifest of `data/real` and a `--check` mode | same |
| `results/final_2026-12-13/raw_data_manifest_sha256.json` | The manifest | same |
| `tests/test_raw_manifest_2026_12_13.py` | Regression tests: detects changed, missing and extra files; checks that the raw data match the manifest | offline |
| `paper/v1.3/` | Working manuscript v1.3: PDF, LaTeX, BibTeX, figures | DESIGN_ONLY document; numbers from real data |
| `docs/README_v2_archived_2026-12-13.md` | Copy of the superseded v2 README | archive |

## Changed

- **`README.md`:** rewritten for the final state. It now covers the evidence classes, hardware, data layout, code map, reproduction, safety, AI assistance and licence status.
- **`hardware_write_approved/README.md`:** the status table was stale; it said "NOT approved, NOT run" for scripts that were run. Each script now has two columns:
  - status when written
  - status as of 2026-12-13

  Recorded statuses:
  - gate2: run 2026-12-11
  - c4r: run 2026-12-12, 36 attempts
  - axis3: run 2026-12-12, 5 runs
  - p10: never run

## Corrections relative to manuscript v1.2

1. **Exclusion reason.** The logged reason for all five excluded runs is "time not strictly increasing among valid samples". The two first-day runs also exceed the sampling-interval CV of 0.25. v1.2 gave only the CV rule.
2. **Run-to-run variability.** In the Discussion, "0.21–0.24°" was changed to "0.22–0.24°" to match the frozen post hoc values (0.224–0.243°).
3. **DOIs.** They are now printed through the BibTeX `note` field, because IEEEtran ignores `doi`.
4. **New references, verified on Crossref:** Todorov et al. (MuJoCo, IROS 2012), Nosek et al. (PNAS 2018), Efron (Ann. Stat. 1979).

## Tests

`py -m pytest -q` on 2026-12-13: **474 passed**, 0 failed, 1 deprecation warning from a third-party plugin (14 min 46 s).

## Release preparation (2026-12-13, second pass)

No experiment, model, raw file or frozen analysis was changed in this pass. `make_raw_manifest_2026_12_13.py --check` still reports all 178 raw files unchanged.

### Added

| File | Purpose |
|---|---|
| `LICENSE` | MIT licence for the code (`src/`, `scripts/`, `tests/`, `hardware_readonly/`, `hardware_write_approved/`, `simulation_mujoco_optional/`, `configs/`) |
| `LICENSE-DATA.md` | CC BY 4.0 for `data/real/`, `results/`, `figures/`, `docs/` |
| `paper/NOTICE.md` | The manuscript is all rights reserved and is not covered by MIT or CC BY |
| `THIRD_PARTY_NOTICES.md` | Dependency licences, read from the installed package metadata; ROBOTIS exclusion; trademark note |
| `CITATION.cff` | Citation metadata (no e-mail address) |
| `scripts/make_public_release_2026_12_13.py` | Builds a sanitised copy outside the repository. It excludes caches, MP4 files and ROBOTIS-derived files, replaces local home paths, scans for secrets and for private terms listed in a file kept outside the repository, and confirms that `data/real/` is byte-identical |
| `tests/test_public_release_2026_12_13.py` | 6 regression tests for the release script |

### Changed

- **`.gitignore`:** rewritten. It now covers caches, virtual environments, secrets, OS files, LaTeX build files, MP4 files, the optional MuJoCo results, `private_robot_trials/` and the ROBOTIS-derived paths.
- **`PUBLICATION_AND_LICENSE.md`:** rewritten around the licence table. The licences take effect only when the researcher approves a release.
- **`README.md`:** licence table, release command, test duration.
- **`paper/v1.3/`:** final-review edits to the manuscript.
  - It states that all results concern open-loop prediction, not control.
  - It states the research question explicitly.
  - It narrows the novelty claim to measuring the offset, modelling it and confirming it.
  - It removes one unverified claim ("rare in robot system identification").
  - It labels future work as not carried out.
  - The numbers are unchanged. The paper is still 8 pages.

### Known limitations of the public copy

- `scripts/analyze_real.py` draws the Bravo 109H command heat map from `data/command_reference/`. That folder holds ROBOTIS-derived files and is excluded, so this one script does not run in the public copy. No test and no headline number depends on it.
- Four log files had local paths replaced by `<WORKSPACE>` or `<HOME>`:
  - three pytest logs
  - `results/run_2026-12-09_eig_diagnosis/analysis_stdout.log`

  Their hashes differ from the private originals, as recorded in `release_report.json`. No file under `data/real/` was altered.

### Tests (second pass)

- `tests/test_public_release_2026_12_13.py`: 6 passed. `tests/test_raw_manifest_2026_12_13.py`: 2 passed.
- Full suite inside the sanitised public copy, run with `py -m pytest -q -p no:cacheprovider`: **479 passed, 2 skipped**, 1 third-party deprecation warning (11 min 58 s).
  - The two skipped tests compare against the official `robot_source/` folder. That folder sits outside this repository and is not part of the copy.
  - The repository and the copy both collect 481 tests.

### Private GitHub repository (2026-12-13, approved by the researcher)

- The sanitised copy was pushed as one commit to the **private** repository `lolloipop/maxe1-actuator-identification` (branch `main`, 1,167 files). It has not been made public, and nothing was deposited on Zenodo.
- **Added `.gitattributes` (`* -text`).** The 178 raw files use CRLF line endings, so Git's default `core.autocrlf=true` on this machine would have changed their bytes and broken the SHA-256 manifest. A fresh clone with `autocrlf=true` passed `make_raw_manifest_2026_12_13.py --check` and was byte-identical to the local copy.
- **`.github/workflows/tests.yml` is excluded from the public copy.** Pushing workflow files needs an extra token scope, and the old CI file installs an incomplete set of dependencies.
  - The exclusion is a new rule in `make_public_release_2026_12_13.py`, with a regression test added.
  - The workflow file stays in this repository.
- These CHANGELOG lines were written after the push, so the private repository does not contain them yet.

### Public release on GitHub (2026-12-13, approved by the researcher)

- The repository `lolloipop/maxe1-actuator-identification` was switched from private to **public**. Nothing was deposited on Zenodo.
- These files now point to the public URL instead of saying "on request" or "in preparation":
  - `README.md`
  - `PUBLICATION_AND_LICENSE.md`
  - `CITATION.cff` (`repository-code`)
  - the data-availability sentence of the manuscript (`paper/v1.3/main.tex` and its PDF; still 8 pages)
- No numbers were changed.

### Portfolio figures (2026-12-13, final portfolio revision)

- **Added `scripts/make_portfolio_figures_2026_12_13.py`.** It redraws portfolio Figures 4–7 from the existing plot-data CSVs in `figures/final_2026-12-13/` and writes `figures/final_2026-12-13/portfolio/fig_p_*.pdf|png`.
  - Before saving, it checks that the plotted C3 and C4 means match `final_quantification.json` within 1e-12, and that the counts are 12/12 (C3), 8/8 (C4) and 18/18 (R).
  - It reads only existing derived CSVs. Raw CSVs, frozen analysis scripts and result JSONs were not changed. No model was refitted.
- **Added `tests/test_portfolio_figures_2026_12_13.py`** (2 passed). It checks the means, the 74.4 % and 42.3 % reductions and R 18/18, and that the check rejects altered values.
- Command ranges quoted in the portfolio (ID 1: 1205–1669 ticks over 72 valid runs; ID 3: 2519–2739 ticks over 4 valid runs) were computed read-only from the raw CSVs.
- The manuscript was not changed: its experiment table already lists the hold test (1 run, 100 samples) and the totals 81 / 76 / 12 039.
- Pushed to the public repository on 2026-12-13 with the researcher's approval (script, test and this CHANGELOG only; the generated portfolio figures are not part of the repository).
