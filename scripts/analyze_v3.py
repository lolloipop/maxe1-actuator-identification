"""Pre-registered analysis of the v3 benchmark (see PREREGISTRATION_v3.md). OFFLINE_SYNTHETIC."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import wilcoxon  # noqa: E402

from maxe1lab.statistics_v2 import summary_ci  # noqa: E402

D = ROOT / 'results/run_2026-12-06/v3_synthetic'
PRIMARY = ('fixed', 'random', 'uniform', 'uncertainty')


def endpoint(df: pd.DataFrame, regime: str, budgets) -> pd.DataFrame:
    z = df[df.regime.eq(regime) & df.budget.isin(budgets)]
    return z.groupby(['seed', 'method']).heldout_rmse_deg.mean().unstack('method')


def holm(p: dict) -> dict:
    keys = sorted(p, key=p.get)
    adj, running = {}, 0.0
    for i, k in enumerate(keys):
        running = max(running, min(1.0, (len(keys) - i) * p[k]))
        adj[k] = running
    return adj


def compare(piv: pd.DataFrame, target='eig', others=PRIMARY) -> dict:
    rng = np.random.default_rng(20261206)
    raw, res = {}, {}
    for o in others:
        d = (piv[target] - piv[o]).to_numpy()
        stat = wilcoxon(d, zero_method='zsplit') if np.any(d != 0) else None
        raw[o] = float(stat.pvalue) if stat is not None else 1.0
        bs = rng.choice(d, (5000, len(d)), replace=True).mean(axis=1)
        res[o] = {'mean_diff_deg': float(d.mean()), 'median_diff_deg': float(np.median(d)),
                  'ci95_deg': [float(x) for x in np.quantile(bs, [.025, .975])],
                  'n_seeds': int(len(d)), 'seeds_target_better': int((d < 0).sum()),
                  'seeds_tied': int((d == 0).sum()), 'wilcoxon_p_raw': raw[o]}
    adj = holm(raw)
    for o in others:
        r = res[o]
        r['wilcoxon_p_holm'] = adj[o]
        lo, hi = r['ci95_deg']
        r['verdict'] = ('eig better' if adj[o] < .05 and hi < 0 else
                        'eig worse' if adj[o] < .05 and lo > 0 else 'no evidence of a difference')
    return res


def main() -> None:
    df = pd.read_csv(D / 'curves_PER_SEED_SYNTHETIC.csv')
    report = {'label': 'OFFLINE_SYNTHETIC; pre-registered analysis', 'n_seeds': int(df.seed.nunique()),
              'direction': 'difference = eig minus baseline; negative = eig lower error'}
    report['PRIMARY_A_scarce_AULC_b1-8'] = compare(endpoint(df, 'A_scarce', range(1, 9)))
    report['secondary'] = {
        'A_scarce_budget2': compare(endpoint(df, 'A_scarce', [2])),
        'A_scarce_budget8': compare(endpoint(df, 'A_scarce', [8])),
        'B_v2D0_AULC_b1-8': compare(endpoint(df, 'B_v2D0', range(1, 9))),
        'C_adapt_AULC_b1-8': compare(endpoint(df, 'C_adapt', range(1, 9))),
    }
    report['exploratory_v2_heuristic_vs_eig'] = {
        r: compare(endpoint(df, r, range(1, 9)), others=('v2_heuristic',))
        for r in ('A_scarce', 'B_v2D0', 'C_adapt')}
    summ = summary_ci(df, 'heldout_rmse_deg', group=('regime', 'method', 'budget'))
    summ.to_csv(D / 'learning_curves_summary_95CI_SYNTHETIC.csv', index=False)
    pe = df.groupby(['regime', 'method', 'budget'])[['abs_log_tau_err', 'delay_correct', 'abs_deadzone_err',
                                                      'abs_log_rate_err']].mean().reset_index()
    pe.to_csv(D / 'parameter_recovery_mean_SYNTHETIC.csv', index=False)
    tbl = summ[summ.budget.isin([0, 1, 2, 4, 8])].pivot_table(index=['regime', 'budget'], columns='method',
                                                              values='mean')
    report['mean_rmse_table_deg'] = {f'{r}|b{b}': {m: round(v, 4) for m, v in row.items()}
                                     for (r, b), row in tbl.iterrows()}
    (D / 'statistics_v3.json').write_text(json.dumps(report, indent=2) + '\n')

    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    colors = {'fixed': '#888', 'random': '#c9a227', 'uniform': '#6a8', 'uncertainty': '#c76',
              'eig': '#2a5caa', 'v2_heuristic': '#a6a'}
    titles = {'A_scarce': 'A: nominal, D0 = 1 trial', 'B_v2D0': 'B: nominal, D0 = 3 trials (v2)',
              'C_adapt': 'C: after dynamics change (common start)'}
    fig, axes = plt.subplots(1, 3, figsize=(14, 4.4))
    for ax, reg in zip(axes, titles):
        for m, col in colors.items():
            s = summ[summ.regime.eq(reg) & summ.method.eq(m)]
            ax.plot(s.budget, s['mean'], marker='.', color=col, label=m, lw=2 if m == 'eig' else 1.2,
                    ls='--' if m == 'v2_heuristic' else '-')
            ax.fill_between(s.budget.to_numpy(), s.ci95_low.to_numpy(), s.ci95_high.to_numpy(), color=col, alpha=.10)
        ax.set_yscale('log')
        ax.set(title=titles[reg], xlabel='Acquired experiments', ylabel='Held-out open-loop RMSE (deg)')
        ax.axhline(0.7 * 360 / 4096, color='k', lw=.8, ls=':')
        ax.grid(alpha=.25)
    axes[0].legend(fontsize=8)
    fig.text(.5, .01, f'OFFLINE SYNTHETIC - not MAX-E1. {df.seed.nunique()} paired seeds, mean and 95% t-CI. '
             'Dotted line: measurement-noise level (0.7 tick).', ha='center', fontsize=9, weight='bold')
    fig.tight_layout(rect=(0, .04, 1, 1))
    fig.savefig(D / 'learning_curves_v3_SYNTHETIC.png', dpi=200)
    fig.savefig(D / 'learning_curves_v3_SYNTHETIC.svg')
    plt.close(fig)
    print(json.dumps({k: v for k, v in report.items() if k != 'mean_rmse_table_deg'}, indent=1)[:6000])


if __name__ == '__main__':
    main()
