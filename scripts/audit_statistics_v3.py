"""Audit of the pre-registered v3 statistics (OFFLINE_SYNTHETIC), written 2026-12-08.

Recomputes, from the saved per-seed CSV only, how the primary p = 0.058 arises and how robust it is:
raw Wilcoxon p, Holm step, test variant (zero handling, exact vs normal approximation), effect sizes,
bootstrap CI sensitivity, and an exact sign-flip permutation test. Nothing here changes the
pre-registered verdict; sensitivity analyses are labelled as such.

Usage (from research_repo/): py scripts/audit_statistics_v3.py [--curves PATH] [--out DIR]
"""
from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
BASE = ('fixed', 'random', 'uniform', 'uncertainty')


def endpoint(cv: pd.DataFrame, regime: str, budgets) -> pd.DataFrame:
    z = cv[cv.regime.eq(regime) & cv.budget.isin(list(budgets))]
    return z.groupby(['seed', 'method']).heldout_rmse_deg.mean().unstack('method')


def holm(p: dict) -> dict:
    keys, out, run = sorted(p, key=p.get), {}, 0.0
    for i, k in enumerate(keys):
        run = max(run, min(1.0, (len(keys) - i) * p[k]))
        out[k] = {'raw': p[k], 'rank': i + 1, 'multiplier': len(keys) - i, 'adjusted': run}
    return out


def signflip(d: np.ndarray, exact_max: int = 16, n_mc: int = 200_000) -> tuple[float, str]:
    """Two-sided sign-flip permutation p for the mean paired difference (zeros are inert).
    Exact enumeration up to `exact_max` non-zero pairs, otherwise Monte Carlo (seed 20261208)."""
    nz = d[d != 0]
    if len(nz) == 0:
        return 1.0, 'no non-zero pairs'
    obs = abs(nz.sum())
    if len(nz) <= exact_max:
        signs = np.array(list(itertools.product((1, -1), repeat=len(nz))), dtype=np.int8)
        return float(np.mean(np.abs(signs @ nz) >= obs - 1e-15)), f'exact (2^{len(nz)})'
    rng = np.random.default_rng(20261208)
    signs = rng.choice(np.array([1, -1], dtype=np.int8), size=(n_mc, len(nz)))
    hits = int(np.sum(np.abs(signs @ nz) >= obs - 1e-15))
    return float((hits + 1) / (n_mc + 1)), f'Monte Carlo {n_mc}'


def rank_biserial(d: np.ndarray) -> float:
    nz = d[d != 0]
    r = stats.rankdata(np.abs(nz))
    wp, wm = r[nz > 0].sum(), r[nz < 0].sum()
    return float((wp - wm) / (wp + wm))     # negative = eig lower error


def bootstrap_ci(d: np.ndarray, seed: int, n: int = 5000) -> list[float]:
    rng = np.random.default_rng(seed)
    bs = rng.choice(d, (n, len(d)), replace=True).mean(axis=1)
    return [float(x) for x in np.quantile(bs, [.025, .975])]


def analyse(piv: pd.DataFrame, others=BASE) -> dict:
    res, raw = {}, {}
    for o in others:
        d = (piv['eig'] - piv[o]).to_numpy()
        nz = d[d != 0]
        variants = {}
        for zm in (('zsplit', 'wilcox', 'pratt') if len(nz) else ()):
            try:
                variants[f'wilcoxon_{zm}'] = float(stats.wilcoxon(d, zero_method=zm).pvalue)
            except ValueError as e:
                variants[f'wilcoxon_{zm}'] = f'n/a ({e})'
        if len(nz):
            variants['wilcoxon_wilcox_exact'] = float(stats.wilcoxon(nz, method='exact').pvalue)
        variants['sign_test_binomial'] = float(stats.binomtest(int((nz < 0).sum()), len(nz)).pvalue) if len(nz) else 1.0
        variants['paired_t'] = float(stats.ttest_1samp(d, 0).pvalue) if np.any(d != 0) else 1.0
        p_perm, how = signflip(d)
        variants['signflip_permutation_mean'] = p_perm
        variants['signflip_permutation_method'] = how
        raw[o] = float(stats.wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
        sd = float(np.std(d, ddof=1))
        res[o] = {
            'n_pairs': int(len(d)), 'n_eig_better': int((d < 0).sum()), 'n_tied': int((d == 0).sum()),
            'n_eig_worse': int((d > 0).sum()),
            'mean_diff_deg': float(d.mean()), 'median_diff_deg': float(np.median(d)), 'sd_diff_deg': sd,
            'cohens_dz': float(d.mean() / sd) if sd > 0 else None,
            'rank_biserial_nonzero_pairs': rank_biserial(d) if len(nz) else None,
            'relative_change_of_mean_pct': float(100 * d.mean() / piv[o].mean()),
            'mean_diff_in_noise_units': float(d.mean() / (0.7 * 360 / 4096)),
            'bootstrap95_seed20261206': bootstrap_ci(d, 20261206),
            'bootstrap95_seed1': bootstrap_ci(d, 1), 'bootstrap95_seed2': bootstrap_ci(d, 2),
            'p_variants_raw_SENSITIVITY_ONLY': variants,
        }
    h = holm(raw)
    for o in others:
        res[o]['preregistered_test'] = {'test': 'scipy.stats.wilcoxon, two-sided, zero_method=zsplit '
                                                '(zero handling NOT specified in the pre-registration)',
                                        **h[o]}
        lo, hi = res[o]['bootstrap95_seed20261206']
        res[o]['preregistered_verdict'] = ('eig better' if h[o]['adjusted'] < .05 and hi < 0 else
                                           'eig worse' if h[o]['adjusted'] < .05 and lo > 0 else
                                           'no evidence of a difference')
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--curves', type=Path,
                    default=ROOT / 'results/run_2026-12-06/v3_synthetic/curves_PER_SEED_SYNTHETIC.csv')
    ap.add_argument('--picks', type=Path,
                    default=ROOT / 'results/run_2026-12-06/v3_synthetic/selected_candidates_SYNTHETIC.csv')
    ap.add_argument('--out', type=Path, default=ROOT / 'results/run_2026-12-08_audit/statistics')
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    cv = pd.read_csv(a.curves)
    sel = pd.read_csv(a.picks)
    rep = {'label': 'OFFLINE_SYNTHETIC statistics audit (2026-12-08); verdicts follow the pre-registered rule',
           'source_csv': str(a.curves.relative_to(ROOT)), 'n_seeds': int(cv.seed.nunique()),
           'unit_of_analysis': 'one number per seed (mean held-out RMSE over budgets); methods paired within seed',
           'PRIMARY_A_scarce_AULC_b1-8': analyse(endpoint(cv, 'A_scarce', range(1, 9)))}
    rep['secondary_not_multiplicity_controlled_across_endpoints'] = {
        'A_scarce_budget2': analyse(endpoint(cv, 'A_scarce', [2])),
        'A_scarce_budget8': analyse(endpoint(cv, 'A_scarce', [8])),
        'B_v2D0_AULC_b1-8': analyse(endpoint(cv, 'B_v2D0', range(1, 9))),
        'C_adapt_AULC_b1-8': analyse(endpoint(cv, 'C_adapt', range(1, 9)))}
    # why are 14 seeds tied between eig and uncertainty?
    seq = sel.sort_values('budget').groupby(['regime', 'method', 'seed']).candidate_id.agg('>'.join)
    same = {r: int(sum(seq[(r, 'eig', s)] == seq[(r, 'uncertainty', s)] for s in cv.seed.unique()))
            for r in ('A_scarce', 'B_v2D0', 'C_adapt')}
    rep['eig_vs_uncertainty_identical_selection_sequences'] = same
    rep['eig_vs_uncertainty_identical_first_pick'] = {
        r: int(sum(seq[(r, 'eig', s)].split('>')[0] == seq[(r, 'uncertainty', s)].split('>')[0]
                   for s in cv.seed.unique())) for r in ('A_scarce', 'B_v2D0', 'C_adapt')}
    (a.out / 'statistics_audit_v3.json').write_text(json.dumps(rep, indent=1) + '\n')
    p = rep['PRIMARY_A_scarce_AULC_b1-8']
    rows = []
    for o, r in p.items():
        rows.append({'comparison': f'eig - {o}', 'n_better/tied/worse': f"{r['n_eig_better']}/{r['n_tied']}/{r['n_eig_worse']}",
                     'mean_diff_deg': round(r['mean_diff_deg'], 5), 'median_diff_deg': round(r['median_diff_deg'], 5),
                     'cohens_dz': None if r['cohens_dz'] is None else round(r['cohens_dz'], 3),
                     'rank_biserial': None if r['rank_biserial_nonzero_pairs'] is None else round(r['rank_biserial_nonzero_pairs'], 3),
                     'rel_change_pct': round(r['relative_change_of_mean_pct'], 2),
                     'boot95': [round(x, 5) for x in r['bootstrap95_seed20261206']],
                     'p_raw_zsplit': f"{r['preregistered_test']['raw']:.3g}",
                     'holm_rank_x_mult': f"{r['preregistered_test']['rank']}x{r['preregistered_test']['multiplier']}",
                     'p_holm': f"{r['preregistered_test']['adjusted']:.3g}",
                     'verdict': r['preregistered_verdict']})
    tab = pd.DataFrame(rows)
    tab.to_csv(a.out / 'primary_endpoint_table_SYNTHETIC.csv', index=False)
    print(tab.to_string(index=False))
    print('\nSENSITIVITY (raw, unadjusted) p for eig - uncertainty:')
    print(json.dumps(p['uncertainty']['p_variants_raw_SENSITIVITY_ONLY'], indent=1))
    print('identical eig/uncertainty selection sequences:', same)


if __name__ == '__main__':
    main()
