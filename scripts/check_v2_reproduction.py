"""Compare a fresh re-run of the v2 experiments with the saved v2 results (numeric tolerance).
Byte identity is not expected across OSes (line endings / float formatting)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
NEW = ROOT / 'results/run_2026-12-06/v2_reproduction'
OLD = ROOT / 'results'
PAIRS = [
    ('benchmark/learning_curves_PER_SEED_SYNTHETIC.csv', 'v2_synthetic/learning_curves_PER_SEED_SYNTHETIC.csv'),
    ('benchmark/adaptation_curves_PER_SEED_SYNTHETIC.csv', 'v2_synthetic/adaptation_curves_PER_SEED_SYNTHETIC.csv'),
    ('benchmark/selected_candidates_SYNTHETIC.csv', 'v2_synthetic/selected_candidates_SYNTHETIC.csv'),
    ('benchmark/acquisition_scores_SYNTHETIC.csv', 'v2_synthetic/acquisition_scores_SYNTHETIC.csv'),
    ('model_comparison/model_comparison_PER_TRIAL_SYNTHETIC.csv', 'v2_synthetic/model_comparison_PER_TRIAL_SYNTHETIC.csv'),
    ('model_comparison/fit_parameters_PER_SEED_SYNTHETIC.csv', 'v2_synthetic/fit_parameters_PER_SEED_SYNTHETIC.csv'),
    ('ablation/acquisition_ablation_PER_SEED_SYNTHETIC.csv', 'v2_synthetic/acquisition_ablation_PER_SEED_SYNTHETIC.csv'),
    ('numerical_physics/physics_nominal.csv', 'v2_numerical_physics/physics_nominal.csv'),
    ('numerical_physics/physics_higher_inertia.csv', 'v2_numerical_physics/physics_higher_inertia.csv'),
    ('numerical_physics/physics_higher_friction.csv', 'v2_numerical_physics/physics_higher_friction.csv'),
]


def main() -> int:
    out = []
    for new, old in PAIRS:
        a, b = pd.read_csv(NEW / new), pd.read_csv(OLD / old)
        num = a.select_dtypes('number').columns
        txt = [c for c in a.columns if c not in num]
        same = a.shape == b.shape and list(a.columns) == list(b.columns)
        diff = float(np.nanmax(np.abs(a[num].to_numpy() - b[num].to_numpy()))) if same and len(num) else None
        text_equal = bool(same and all((a[c].astype(str) == b[c].astype(str)).all() for c in txt))
        out.append({'file': old, 'same_shape_and_columns': same, 'text_columns_equal': text_equal,
                    'max_abs_numeric_diff': diff,
                    'reproduced': bool(same and text_equal and (diff is None or diff < 1e-8))})
    rep = {'all_reproduced': all(r['reproduced'] for r in out), 'tolerance': 1e-8, 'files': out}
    (NEW / 'REPRODUCTION_CHECK.json').write_text(json.dumps(rep, indent=2) + '\n')
    print(json.dumps(rep, indent=1))
    return 0 if rep['all_reproduced'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
