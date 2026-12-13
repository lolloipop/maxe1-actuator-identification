"""Reproduce Figure 2 (v3 learning curves, OFFLINE_SYNTHETIC) from the per-seed CSV, 2026-12-08.

1. Recomputes mean and 95% Student-t CI per (regime, method, budget) with its own code and
   compares them with the saved summary CSV and statistics_v3.json.
2. Redraws the figure with the plotting code of scripts/analyze_v3.py (copied verbatim below) and
   compares pixels with the saved learning_curves_v3_SYNTHETIC.png.
3. Draws a paper version (primary pre-registered methods; v2 heuristic dashed) and, separately,
   a supplementary version that overlays the EXPLORATORY post-hoc amplitude heuristics if their
   CSV exists.  No number is typed in by hand: everything comes from the CSVs.

Usage (from research_repo/): py scripts/reproduce_figure2_v3.py [--curves PATH]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / 'results/run_2026-12-06/v3_synthetic'
OUT = ROOT / 'results/run_2026-12-08_audit/figure2'
EXPL = ROOT / 'results/run_2026-12-08_audit/exploratory_amplitude_baselines/curves_PER_SEED_EXPLORATORY_SYNTHETIC.csv'
NOISE_DEG = 0.7 * 360 / 4096
TITLES = {'A_scarce': 'A: nominal, D0 = 1 trial', 'B_v2D0': 'B: nominal, D0 = 3 trials (v2)',
          'C_adapt': 'C: after dynamics change (common start)'}


def summarise(cv: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (r, m, b), g in cv.groupby(['regime', 'method', 'budget']):
        v = g.heldout_rmse_deg.to_numpy(float)
        n, mu, sd = len(v), float(v.mean()), float(v.std(ddof=1))
        half = float(stats.t.ppf(.975, n - 1) * sd / np.sqrt(n))
        rows.append({'regime': r, 'method': m, 'budget': int(b), 'n_seeds': n, 'mean': mu, 'sd': sd,
                     'ci95_low': mu - half, 'ci95_high': mu + half})
    return pd.DataFrame(rows)


def draw_original(summ: pd.DataFrame, n_seeds: int, path: Path) -> None:
    """Verbatim copy of the plotting block in scripts/analyze_v3.py (2026-12-06)."""
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colors = {'fixed': '#888', 'random': '#c9a227', 'uniform': '#6a8', 'uncertainty': '#c76',
              'eig': '#2a5caa', 'v2_heuristic': '#a6a'}
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.4))
    for ax, reg in zip(axes, TITLES):
        for m, col in colors.items():
            s = summ[summ.regime.eq(reg) & summ.method.eq(m)]
            ax.plot(s.budget, s['mean'], marker='.', color=col, label=m, lw=2 if m == 'eig' else 1.2,
                    ls='--' if m == 'v2_heuristic' else '-')
            ax.fill_between(s.budget.to_numpy(), s.ci95_low.to_numpy(), s.ci95_high.to_numpy(), color=col, alpha=.10)
        ax.set_yscale('log')
        ax.set(title=TITLES[reg], xlabel='Acquired experiments', ylabel='Held-out open-loop RMSE (deg)')
        ax.axhline(0.7 * 360 / 4096, color='k', lw=.8, ls=':')
        ax.grid(alpha=.25)
    axes[0].legend(fontsize=8)
    fig.text(.5, .01, f'OFFLINE SYNTHETIC - not MAX-E1. {n_seeds} paired seeds, mean and 95% t-CI. '
             'Dotted line: measurement-noise level (0.7 tick).', ha='center', fontsize=9, weight='bold')
    fig.tight_layout(rect=(0, .04, 1, 1))
    fig.savefig(path, dpi=200)
    plt.close(fig)


def draw_paper(summ: pd.DataFrame, n_seeds: int, stem: Path, extra: pd.DataFrame | None = None) -> None:
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    style = {'fixed': ('Fixed', '#7f7f7f', '-', 1.3), 'random': ('Random', '#c9a227', '-', 1.3),
             'uniform': ('Uniform (coverage)', '#3a9a6a', '-', 1.3),
             'uncertainty': ('Uncertainty (trace)', '#c7643c', '-', 1.6),
             'eig': ('EIG (Gaussian approx.)', '#1f4e9c', '-', 2.4),
             'v2_heuristic': ('v2 heuristic (exploratory)', '#9a5aa6', '--', 1.1)}
    if extra is not None:
        style.update({'largest_ptp': ('Largest amplitude first (post hoc)', '#000000', ':', 1.6),
                      'max_slew': ('Largest step first (post hoc)', '#555555', '-.', 1.6)})
        summ = pd.concat([summ, extra])
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.6), sharey=True)
    for ax, reg in zip(axes, TITLES):
        for m, (lab, col, ls, lw) in style.items():
            s = summ[summ.regime.eq(reg) & summ.method.eq(m)].sort_values('budget')
            if s.empty:
                continue
            ax.plot(s.budget, s['mean'], color=col, ls=ls, lw=lw, marker='o', ms=2.5, label=lab)
            lo = np.clip(s.ci95_low.to_numpy(), 1e-3, None)      # log axis: clip non-positive bounds
            ax.fill_between(s.budget.to_numpy(), lo, s.ci95_high.to_numpy(), color=col, alpha=.08, lw=0)
        ax.axhline(NOISE_DEG, color='k', lw=.8, ls=':')
        ax.set_yscale('log')
        ax.set_title(TITLES[reg], fontsize=10)
        ax.set_xlabel('Additional experiments (budget)')
        ax.grid(alpha=.25, which='both')
    axes[0].set_ylabel('Held-out open-loop RMSE (deg, log scale)')
    axes[0].legend(fontsize=7.5, loc='upper right')
    fig.text(.5, .005, f'OFFLINE_SYNTHETIC toy servo (same structure as the learner), not MAX-E1 data. '
             f'{n_seeds} paired seeds; line = mean, band = 95% Student-t CI; dotted = noise sd (0.7 tick).',
             ha='center', fontsize=8.5)
    fig.tight_layout(rect=(0, .04, 1, 1))
    for ext in ('png', 'svg', 'pdf'):
        fig.savefig(stem.with_suffix('.' + ext), dpi=300 if ext == 'png' else None)
    plt.close(fig)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--curves', type=Path, default=SAVED / 'curves_PER_SEED_SYNTHETIC.csv')
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    cv = pd.read_csv(a.curves)
    summ = summarise(cv)
    summ.to_csv(OUT / 'figure2_values_mean_95tCI_SYNTHETIC.csv', index=False)
    rep = {'label': 'Figure 2 reproduction, OFFLINE_SYNTHETIC', 'source_csv': str(a.curves.relative_to(ROOT)),
           'n_seeds': int(cv.seed.nunique()), 'ci_method': 'mean +/- t(0.975, n-1) * sd / sqrt(n) over seeds'}
    old = pd.read_csv(SAVED / 'learning_curves_summary_95CI_SYNTHETIC.csv')
    mg = summ.merge(old, on=['regime', 'method', 'budget'], suffixes=('', '_saved'))
    rep['rows_compared_with_saved_summary'] = int(len(mg))
    rep['max_abs_diff_vs_saved_summary'] = float(max((mg[c] - mg[c + '_saved']).abs().max()
                                                     for c in ('mean', 'ci95_low', 'ci95_high')))
    st = json.loads((SAVED / 'statistics_v3.json').read_text())['mean_rmse_table_deg']
    diffs = [abs(round(float(summ[(summ.regime == k.split('|')[0]) & (summ.method == m) &
                                  (summ.budget == int(k.split('|b')[1]))]['mean'].iloc[0]), 4) - v)
             for k, row in st.items() for m, v in row.items()]
    rep['statistics_json_table_cells_checked'] = len(diffs)
    rep['statistics_json_table_max_abs_diff_4dp'] = float(max(diffs))
    rep['ci_lower_bounds_nonpositive_on_log_axis'] = int((summ.ci95_low <= 0).sum())
    # exact replica of the saved PNG
    replica = OUT / 'learning_curves_v3_SYNTHETIC_REPLICA.png'
    draw_original(summ, cv.seed.nunique(), replica)
    import matplotlib.image as mpimg
    A, B = mpimg.imread(SAVED / 'learning_curves_v3_SYNTHETIC.png'), mpimg.imread(replica)
    rep['replica_png_shape_equal'] = A.shape == B.shape
    rep['replica_png_max_pixel_diff'] = float(np.abs(A - B).max()) if A.shape == B.shape else None
    draw_paper(summ, cv.seed.nunique(), OUT / 'Figure2_learning_curves_v3_SYNTHETIC')
    if EXPL.exists():
        ex = summarise(pd.read_csv(EXPL))
        draw_paper(summ, cv.seed.nunique(), OUT / 'FigureS1_with_posthoc_amplitude_baselines_SYNTHETIC', ex)
        rep['supplementary_figure'] = 'FigureS1_with_posthoc_amplitude_baselines_SYNTHETIC (EXPLORATORY_POST_HOC)'
    (OUT / 'figure2_reproduction_report.json').write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps(rep, indent=1))


if __name__ == '__main__':
    main()
