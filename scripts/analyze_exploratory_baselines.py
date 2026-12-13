"""Analyse the EXPLORATORY post-hoc amplitude heuristics against the saved pre-registered EIG rows.

Same unit of analysis and test as the pre-registered analysis (per-seed mean RMSE over budgets 1-8,
paired by seed, two-sided Wilcoxon zsplit, seed-bootstrap CI), but labelled EXPLORATORY_POST_HOC:
no confirmatory claim, no multiplicity control across these post-hoc comparisons.
Also checks that budget-0 rows equal the saved benchmark (same starting model -> fair comparison).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
SAVED = ROOT / 'results/run_2026-12-06/v3_synthetic/curves_PER_SEED_SYNTHETIC.csv'
EXPL = ROOT / 'results/run_2026-12-08_audit/exploratory_amplitude_baselines'


def main() -> None:
    sv = pd.read_csv(SAVED)
    ex = pd.read_csv(EXPL / 'curves_PER_SEED_EXPLORATORY_SYNTHETIC.csv')
    picks = pd.read_csv(EXPL / 'selected_candidates_EXPLORATORY_SYNTHETIC.csv')
    rep = {'label': 'EXPLORATORY_POST_HOC, OFFLINE_SYNTHETIC; not pre-registered, no confirmatory claim'}
    b0s = sv[sv.budget.eq(0) & sv.method.eq('eig')].set_index(['regime', 'seed']).heldout_rmse_deg
    b0e = ex[ex.budget.eq(0)].groupby(['regime', 'seed']).heldout_rmse_deg
    rep['budget0_identical_to_saved_benchmark'] = bool(
        b0e.nunique().eq(1).all() and np.allclose(b0e.first().sort_index(), b0s.sort_index(), rtol=0, atol=1e-12))
    rep['every_run_8_distinct_candidates'] = bool(
        picks.groupby(['regime', 'method', 'seed']).candidate_id.agg(lambda s: s.nunique() == len(s) == 8).all())
    both = pd.concat([sv, ex.drop(columns=['status'])])
    out = {}
    rows = []
    for reg in ('A_scarce', 'B_v2D0', 'C_adapt'):
        z = both[both.regime.eq(reg) & both.budget.between(1, 8)]
        piv = z.groupby(['seed', 'method']).heldout_rmse_deg.mean().unstack()
        b1 = both[both.regime.eq(reg) & both.budget.eq(1)].groupby('method').heldout_rmse_deg.mean()
        out[reg] = {'AULC_mean_deg': {m: float(piv[m].mean()) for m in piv.columns},
                    'budget1_mean_deg': {m: float(v) for m, v in b1.items()}}
        rng = np.random.default_rng(20261208)
        for h in ('largest_ptp', 'max_slew'):
            for ref in ('eig', 'uncertainty'):
                d = (piv[ref] - piv[h]).to_numpy()
                p = float(stats.wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
                bs = rng.choice(d, (5000, len(d)), replace=True).mean(axis=1)
                r = {'regime': reg, 'comparison': f'{ref} - {h}', 'mean_diff_deg': float(d.mean()),
                     'median_diff_deg': float(np.median(d)), 'n_ref_better': int((d < 0).sum()),
                     'n_tied': int((d == 0).sum()), 'n_ref_worse': int((d > 0).sum()),
                     'boot95_deg': [float(x) for x in np.quantile(bs, [.025, .975])],
                     'wilcoxon_zsplit_p_raw_unadjusted': p,
                     'heuristic_mean_AULC_deg': float(piv[h].mean()), 'ref_mean_AULC_deg': float(piv[ref].mean())}
                rows.append(r)
    rep['per_regime'] = out
    rep['paired_comparisons'] = rows
    first = picks[picks.budget.eq(1)].groupby(['regime', 'method']).candidate_id.agg(lambda s: s.value_counts().to_dict())
    rep['first_pick_counts'] = {f'{r}/{m}': v for (r, m), v in first.items()}
    (EXPL / 'exploratory_analysis.json').write_text(json.dumps(rep, indent=1) + '\n')
    t = pd.DataFrame(rows)
    t.to_csv(EXPL / 'exploratory_paired_comparisons_SYNTHETIC.csv', index=False)
    print(json.dumps({k: rep[k] for k in ('budget0_identical_to_saved_benchmark', 'every_run_8_distinct_candidates')}))
    with pd.option_context('display.width', 200):
        print(t[['regime', 'comparison', 'heuristic_mean_AULC_deg', 'ref_mean_AULC_deg', 'mean_diff_deg',
                 'n_ref_better', 'n_tied', 'n_ref_worse', 'boot95_deg', 'wilcoxon_zsplit_p_raw_unadjusted']].to_string(index=False))
    for reg, v in out.items():
        print(reg, 'budget1:', {m: round(x, 4) for m, x in v['budget1_mean_deg'].items()})


if __name__ == '__main__':
    main()
