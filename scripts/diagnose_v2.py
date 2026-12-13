"""Reproducible diagnosis of the v2 acquisition benchmark from its saved outputs (SYNTHETIC)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
V2 = ROOT / 'results/v2_synthetic'
OUT = ROOT / 'results/run_2026-12-06/v2_diagnosis'


def main() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    a = pd.read_csv(V2 / 'acquisition_scores_SYNTHETIC.csv')
    s = pd.read_csv(V2 / 'selected_candidates_SYNTHETIC.csv').sort_values(['seed', 'phase', 'method', 'budget'])
    lc = pd.read_csv(V2 / 'learning_summary_95CI_SYNTHETIC.csv')
    prop = a[a.method.eq('proposed')]
    rhos = [g[['uncertainty', 'information_proxy']].corr(method='spearman').iloc[0, 1]
            for _, g in prop.groupby(['seed', 'phase', 'budget']) if len(g) > 2]
    ratio_cv = [float((g.uncertainty / g.information_proxy).std() / (g.uncertainty / g.information_proxy).mean())
                for _, g in prop.groupby(['seed', 'phase', 'budget']) if len(g) > 2]
    seqs = s.groupby(['phase', 'method', 'seed']).candidate_id.agg('>'.join)
    sets = s.groupby(['phase', 'method', 'seed']).candidate_id.agg(frozenset)
    res = {'label': 'diagnosis of saved OFFLINE_SYNTHETIC v2 results',
           'spearman_uncertainty_vs_sensitivity': {'n_tables': len(rhos), 'median': float(np.median(rhos)),
                                                   'min': float(np.min(rhos))},
           'uncertainty_over_sensitivity_ratio_cv_median': float(np.median(ratio_cv)),
           'distinct_selection_sequences_over_seeds': {f'{ph}/{m}': int(seqs[ph][m].nunique())
                                                       for ph in ('nominal', 'adaptation')
                                                       for m in ('proposed', 'disagreement', 'random')},
           'proposed_sequence_nominal': seqs['nominal']['proposed'].iloc[0],
           'same_final_set_proposed_vs_disagreement': {
               ph: float(np.mean([x == y for x, y in zip(sets[ph]['proposed'], sets[ph]['disagreement'])]))
               for ph in ('nominal', 'adaptation')},
           'nominal_mean_rmse_by_budget': lc[lc.budget.isin([0, 4, 8])].pivot(
               index='budget', columns='method', values='mean').round(4).to_dict()}
    (OUT / 'v2_diagnosis.json').write_text(json.dumps(res, indent=2) + '\n')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    axes[0].loglog(prop.information_proxy, prop.uncertainty, '.', ms=3, alpha=.4)
    axes[0].set(xlabel='v2 sensitivity proxy I', ylabel='v2 ensemble disagreement U',
                title=f'U vs I: Spearman median {np.median(rhos):.3f} ({len(rhos)} tables)')
    for m in ('fixed', 'random', 'uniform', 'disagreement', 'proposed'):
        z = lc[lc.method.eq(m)]
        axes[1].plot(z.budget, z['mean'], marker='.', label=m)
    axes[1].set(xlabel='Acquired experiments', ylabel='Held-out RMSE (deg)',
                title='v2 nominal: more data does not reduce error (M1 bias)')
    axes[1].legend(fontsize=8)
    for ax in axes:
        ax.grid(alpha=.25)
    fig.text(.5, .01, 'OFFLINE SYNTHETIC v2 results (saved 2026-11-29) - not MAX-E1', ha='center',
             fontsize=9, weight='bold')
    fig.tight_layout(rect=(0, .04, 1, 1))
    fig.savefig(OUT / 'v2_diagnosis_SYNTHETIC.png', dpi=200)
    plt.close(fig)
    print(json.dumps(res, indent=1))
    return res


if __name__ == '__main__':
    main()
