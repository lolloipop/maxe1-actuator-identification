# Publication and licence boundaries (updated 2026-12-13)

| Part | Licence | File |
|---|---|---|
| Code: `src/`, `scripts/`, `tests/`, `hardware_readonly/`, `hardware_write_approved/`, `simulation_mujoco_optional/`, `configs/` | MIT | `LICENSE` |
| Data, results, figures, docs: `data/real/`, `results/`, `figures/`, `docs/` | CC BY 4.0 | `LICENSE-DATA.md` |
| Manuscript: `paper/v1.3/` | All rights reserved (working manuscript, not peer reviewed) | `paper/NOTICE.md` |
| Dependencies | Their own licences (BSD, MIT, Apache-2.0, PSF-based) | `THIRD_PARTY_NOTICES.md` |

## Rules that still apply

1. **ROBOTIS originals are excluded.** ROBOTIS original `.tsk3` and `.mtn3` files, and files derived from them (`data/command_reference/`, `results/real/bravo_*`), stay out of any public copy. `.gitignore` and `scripts/make_public_release_2026_12_13.py` both exclude them.
2. **Raw data is never edited.** The raw CSV files are kept unchanged. Their SHA-256 manifest is `results/final_2026-12-13/raw_data_manifest_sha256.json`.
3. **Publish from the sanitised copy.** The public copy is built with `py scripts/make_public_release_2026_12_13.py --private-terms <file outside the repo>`. The script replaces local home paths, checks for secrets and private identifiers, and confirms that raw data and hash-referenced files are unchanged.
4. **AI assistance must be disclosed.** The code and drafts were generated with an AI coding assistant (Claude Code) under the researcher's direction. This is disclosed in `README.md` and in the manuscript.
5. **Publishing needs approval.** With the researcher's approval, the sanitised copy was published at <https://github.com/lolloipop/maxe1-actuator-identification> on 2026-12-13. It was uploaded as a private repository first and then made public. A Zenodo deposit needs a separate approval and has not been made.
6. **Claims stay within what was done.** No unexecuted experiment, unverified result or unpublished paper may be presented as completed. P10 is an unrun follow-up study; its pre-registration drafts remain DRAFT.

The earlier version of this file (before 2026-12-13) said that no licence had been chosen. That statement is superseded by the table above, which took effect when the repository was made public on 2026-12-13.
