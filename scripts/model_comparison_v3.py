"""M0/M1/M2 re-check (OFFLINE_SYNTHETIC).  Same seeds/splits as model_comparison_v2 for the
9-trial setting, plus 1- and 3-trial training sets.  Compares:
  M0, M1 (fit_m1), M2_v2fit (models.fit_m2, the v2 fitter), M2_v3fit (fit_m2_v3),
  M2_trueparams (oracle parameters; a reference floor available ONLY in simulation).
Open-loop rollout from the measured first sample and teacher-forced one-step are reported
separately.  Not MAX-E1 data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.models import fit_m1, fit_m2, metrics_deg, rollout  # noqa: E402
from maxe1lab.synthetic import generate  # noqa: E402
from model_comparison_v2 import one_step  # noqa: E402  (v2 teacher-forced predictor, unchanged)

TRUE = [.21, 2, 5., 550.]


def main(out: Path, seeds: int) -> pd.DataFrame:
    out.mkdir(parents=True, exist_ok=True)
    rows, fits = [], []
    for seed in range(seeds):
        training = [generate(f, a, seed=500 + seed * 100 + i) for i, (f, a) in
                    enumerate((f, a) for f in ('step', 'sine', 'triangle') for a in (70, 110, 150))]
        testing = [generate(f, a, seed=90000 + seed * 100 + i) for i, (f, a) in
                   enumerate((f, a) for f in ('chirp', 'multi_step') for a in (75, 135))]
        for n_train in (1, 3, 9):
            tr = training[::9 // n_train][:n_train] if n_train < 9 else training
            v3 = M.fit_m2_v3(tr)
            params = {'M0': [], 'M1': fit_m1(tr), 'M2_v2fit': fit_m2(tr, maxiter=12),
                      'M2_v3fit': v3.theta, 'M2_trueparams': TRUE}
            fits.append({'seed': seed, 'n_train_trials': n_train,
                         **{f'{k}_theta': json.dumps([round(float(x), 4) for x in v]) for k, v in params.items()}})
            for z in testing:
                for m, th in params.items():
                    kind = 'M2' if m.startswith('M2') else m
                    for mode, pred in (('one_step', one_step(z, kind, th)),
                                       ('open_loop', rollout(z['t'], z['u'], z['q'][0], kind, th))):
                        rows.append({'seed': seed, 'n_train_trials': n_train, 'heldout_family': z['family'],
                                     'amplitude_ticks': int(np.ptp(z['u'])), 'model': m, 'eval_mode': mode,
                                     'origin': 'OFFLINE_SYNTHETIC', **metrics_deg(pred, z['q'])})
    df = pd.DataFrame(rows)
    df.to_csv(out / 'model_comparison_v3_PER_TRIAL_SYNTHETIC.csv', index=False)
    pd.DataFrame(fits).to_csv(out / 'model_comparison_v3_FITS_SYNTHETIC.csv', index=False)
    agg = (df.groupby(['n_train_trials', 'model', 'eval_mode'])
             .agg(mean_rmse_deg=('rmse_deg', 'mean'), sd_rmse_deg=('rmse_deg', 'std'),
                  n_test_trials=('rmse_deg', 'size')).reset_index())
    agg.to_csv(out / 'model_comparison_v3_SUMMARY_SYNTHETIC.csv', index=False)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    models = ['M0', 'M1', 'M2_v2fit', 'M2_v3fit', 'M2_trueparams']
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.2), sharey=True)
    for ax, n in zip(axes, (1, 3, 9)):
        z = agg[(agg.n_train_trials == n) & (agg.eval_mode == 'open_loop')].set_index('model').loc[models]
        ax.bar(range(len(models)), z.mean_rmse_deg, color=['#999', '#6a8', '#c76', '#36a', '#222'])
        ax.set_xticks(range(len(models)), [m.replace('_', '\n') for m in models], fontsize=8)
        ax.set_yscale('log')
        ax.set_title(f'{n} training trial(s)')
        ax.grid(axis='y', alpha=.25)
    axes[0].set_ylabel('Held-out open-loop RMSE (deg, log scale)')
    fig.suptitle('M0/M1/M2 on unseen command families (synthetic)')
    fig.text(.5, .01, 'OFFLINE SYNTHETIC - not MAX-E1. M2_trueparams is a simulation-only reference floor.',
             ha='center', fontsize=9, weight='bold')
    fig.tight_layout(rect=(0, .04, 1, 1))
    fig.savefig(out / 'M0_M1_M2_v3_SYNTHETIC.png', dpi=200)
    fig.savefig(out / 'M0_M1_M2_v3_SYNTHETIC.svg')
    plt.close(fig)
    print(agg.round(4).to_string(index=False))
    return agg


if __name__ == '__main__':
    pa = argparse.ArgumentParser()
    pa.add_argument('--seeds', type=int, default=6)
    pa.add_argument('--out', type=Path, default=ROOT / 'results/run_2026-12-06/model_comparison_v3')
    a = pa.parse_args()
    main(a.out, a.seeds)
