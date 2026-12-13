# Licence for data, results, figures and documentation

Unless a file states otherwise, the following are licensed under the
**Creative Commons Attribution 4.0 International licence (CC BY 4.0)**,
https://creativecommons.org/licenses/by/4.0/ :

- `data/real/`: raw hardware recordings (CSV) and their sidecar summaries
- `results/`: analysis outputs, pre-registration documents, hash manifests, logs
- `figures/`: figures and the CSV files of plotted values
- `docs/`: protocol, changelog and method documents

Attribution: Y. Jeong, *MAX-E1 actuator identification: code, raw data and analyses*, 2026.

Notes

- The recordings contain servo register values, timestamps and commands only; they contain no personal data.
- Local home-directory paths that appeared in four log files were replaced by `<HOME>` in the public copy.
- Files derived from ROBOTIS original motion files (`data/command_reference/`, `results/real/bravo_*`) are **not** included and are not covered by this licence.
- Results labelled SYNTHETIC, NUMERICAL or MUJOCO are simulations, not hardware measurements.
