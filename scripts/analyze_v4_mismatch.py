"""Pre-registered analysis of the v4 mismatch benchmark (PREREGISTRATION_v4.md, frozen with
this file).  OFFLINE_SYNTHETIC.  Writes only to results/run_2026-12-09_v4_mismatch/<stage>/analysis/.

Unit of analysis: seed (n = 30).  Paired difference d_s = target_s - comparator_s (negative =
target has lower held-out error).

Confirmatory families (two-sided, Holm within each family):
  F1  EIG - max_step     AULC, one test per condition (12 conditions, full pool)
  F2  EIG - uncertainty  AULC, one test per condition (12 conditions, full pool)
Test: paired sign-flip permutation test of the mean difference (exact when <= 16 non-zero
differences, otherwise 200,000 Monte-Carlo sign vectors, RNG 20261210).  Zero differences are
kept; a sign flip leaves them at 0, so they neither help nor hurt (no tie-handling choice).
CI: percentile seed-bootstrap of the mean difference, 10,000 resamples, RNG derived from
(20261209, condition, pool, pair).  Verdict: 'target lower error' iff Holm p < 0.05 and CI < 0;
'target higher error' iff Holm p < 0.05 and CI > 0; otherwise 'no evidence of a difference'.
Practical importance (SESOI = 5% of the comparator's mean AULC): 'practically relevant' iff
|mean| >= SESOI; 'practically equivalent' iff the whole CI lies within +/- SESOI; else
'inconclusive about practical size'.  Labels at 2.5% and 10% are reported as sensitivity.

Everything else is SECONDARY / descriptive (unadjusted, labelled as such): all 21 method
pairs per cell, budget-1/2/8 RMSE, experiments-to-threshold (cost), difference-in-differences
mechanism contrasts vs S0, the capped-pool cell, and alternative tests (Wilcoxon zsplit/pratt/
wilcox, sign test, paired t) for F1/F2 that never change the verdict.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import itertools
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

OUT = ROOT / 'results/run_2026-12-09_v4_mismatch'
METHODS = ('fixed', 'random', 'uniform', 'uncertainty', 'eig', 'max_step', 'max_amplitude')
SESOI = 0.05
SESOI_SENS = (0.025, 0.05, 0.10)
THRESH = 1.10            # experiments-to-threshold: RMSE <= 1.10 x floor from budget b onward
CENSORED = 9             # never reached within budget 8
N_BOOT = 10_000
N_PERM_MC = 200_000
EXACT_MAX = 16
MECH_CONTRASTS = ('S1_rate_inactive', 'S2_rate_low', 'S3_slow_tau')   # pre-registered predictions


def _rng(*parts) -> np.random.Generator:
    return np.random.default_rng(int(hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16], 16))


@functools.lru_cache(maxsize=None)
def _sign_matrix(n: int) -> np.ndarray:
    bits = (np.arange(2 ** n)[:, None] >> np.arange(n)) & 1
    return (1.0 - 2.0 * bits).astype(np.float64)


def perm_test_mean(d: np.ndarray, seed_parts=('perm',)) -> float:
    """Two-sided paired sign-flip permutation p-value for the mean difference."""
    d = np.asarray(d, float)
    nz = d[d != 0]
    if len(nz) == 0:
        return 1.0
    obs = abs(nz.sum())
    if len(nz) <= EXACT_MAX:
        sums = np.abs(_sign_matrix(len(nz)) @ nz)
        return float(np.mean(sums >= obs - 1e-12))
    rng = _rng(20261210, *seed_parts)
    signs = rng.choice((-1.0, 1.0), size=(N_PERM_MC, len(nz)))
    sums = np.abs(signs @ nz)
    return float((np.sum(sums >= obs - 1e-12) + 1) / (N_PERM_MC + 1))


def boot_ci(d: np.ndarray, seed_parts) -> tuple[float, float]:
    d = np.asarray(d, float)
    rng = _rng(20261209, *seed_parts)
    idx = rng.integers(0, len(d), size=(N_BOOT, len(d)))
    m = d[idx].mean(axis=1)
    lo, hi = np.quantile(m, [0.025, 0.975])
    return float(lo), float(hi)


def holm(p: dict) -> dict:
    keys = sorted(p, key=lambda k: (p[k], str(k)))
    adj, running = {}, 0.0
    for i, k in enumerate(keys):
        running = max(running, min(1.0, (len(keys) - i) * p[k]))
        adj[k] = running
    return adj


def per_seed_endpoints(df: pd.DataFrame) -> pd.DataFrame:
    """One row per (condition, pool, seed, method): AULC, budget-1/2/8 RMSE, experiments-to-threshold."""
    z = df[df.budget > 0]
    g = z.groupby(['condition', 'pool', 'seed', 'method'])
    out = g.heldout_rmse_deg.mean().rename('aulc').to_frame()
    for b in (1, 2, 8):
        out[f'rmse_b{b}'] = z[z.budget.eq(b)].set_index(['condition', 'pool', 'seed', 'method']).heldout_rmse_deg
    floor = df.groupby(['condition', 'pool', 'seed']).floor_rmse_deg.first()

    def n_reach(sub: pd.DataFrame) -> int:
        c, p, s, _ = sub.name
        ok = (sub.sort_values('budget').heldout_rmse_deg.to_numpy() <= THRESH * floor.loc[(c, p, s)])
        for b in range(1, len(ok) + 1):
            if ok[b - 1:].all():
                return b
        return CENSORED
    out['n_reach'] = g[['budget', 'heldout_rmse_deg']].apply(n_reach)
    out['floor_rmse_deg'] = [floor.loc[i[:3]] for i in out.index]
    return out.reset_index()


def pair_stats(piv: pd.DataFrame, a: str, b: str, parts) -> dict:
    d = (piv[a] - piv[b]).to_numpy()
    lo, hi = boot_ci(d, parts)
    comp_mean = float(piv[b].mean())
    sd = d.std(ddof=1)
    return {'target': a, 'comparator': b, 'n': int(len(d)), 'mean_diff': float(d.mean()),
            'median_diff': float(np.median(d)), 'ci95_lo': lo, 'ci95_hi': hi,
            'rel_diff_pct': float(100 * d.mean() / comp_mean) if comp_mean else np.nan,
            'target_mean': float(piv[a].mean()), 'comparator_mean': comp_mean,
            'wins_target_lower': int((d < 0).sum()), 'ties': int((d == 0).sum()), 'losses': int((d > 0).sum()),
            'prob_superiority': float(((d < 0).sum() + 0.5 * (d == 0).sum()) / len(d)),
            'cohen_dz': float(d.mean() / sd) if sd > 0 else np.nan,
            'p_perm_raw': perm_test_mean(d, parts)}


def practical_label(r: dict, frac: float) -> str:
    s = frac * r['comparator_mean']
    if abs(r['mean_diff']) >= s:
        return 'practically relevant'
    if -s < r['ci95_lo'] and r['ci95_hi'] < s:
        return 'practically equivalent'
    return 'inconclusive about practical size'


def sensitivity_tests(d: np.ndarray) -> dict:
    out = {}
    for zm in ('zsplit', 'pratt', 'wilcox'):
        try:
            out[f'wilcoxon_{zm}'] = float(stats.wilcoxon(d, zero_method=zm).pvalue) if np.any(d != 0) else 1.0
        except ValueError:
            out[f'wilcoxon_{zm}'] = np.nan
    k, n = int((d < 0).sum()), int((d != 0).sum())
    out['sign_test'] = float(stats.binomtest(k, n).pvalue) if n else 1.0
    out['paired_t'] = float(stats.ttest_1samp(d, 0.0).pvalue) if np.std(d) > 0 else 1.0
    return out


def confirmatory(ep: pd.DataFrame, conditions: list[str]) -> list[dict]:
    res = []
    for fam, comp in (('F1', 'max_step'), ('F2', 'uncertainty')):
        rows = {}
        for c in conditions:
            piv = ep[(ep.condition == c) & (ep.pool == 'full')].pivot(index='seed', columns='method', values='aulc')
            r = pair_stats(piv, 'eig', comp, (c, 'full', f'eig-{comp}', 'aulc'))
            r.update({'family': fam, 'condition': c, 'endpoint': 'AULC_b1-8',
                      'sensitivity_p_raw': sensitivity_tests((piv['eig'] - piv[comp]).to_numpy())})
            rows[c] = r
        adj = holm({c: r['p_perm_raw'] for c, r in rows.items()})
        for c, r in rows.items():
            r['p_holm'] = adj[c]
            r['verdict'] = ('target lower error' if adj[c] < .05 and r['ci95_hi'] < 0 else
                            'target higher error' if adj[c] < .05 and r['ci95_lo'] > 0 else
                            'no evidence of a difference')
            r['practical'] = practical_label(r, SESOI)
            r['practical_sensitivity'] = {f'{f:.3f}': practical_label(r, f) for f in SESOI_SENS}
            res.append(r)
    return res


def secondary_pairs(ep: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (c, p), sub in ep.groupby(['condition', 'pool']):
        for endpoint in ('aulc', 'rmse_b1', 'rmse_b2', 'rmse_b8', 'n_reach'):
            piv = sub.pivot(index='seed', columns='method', values=endpoint)
            for a, b in itertools.combinations(METHODS, 2):
                r = pair_stats(piv, a, b, (c, p, f'{a}-{b}', endpoint))
                out.append({'condition': c, 'pool': p, 'endpoint': endpoint, **r,
                            'status': 'SECONDARY_DESCRIPTIVE_UNADJUSTED'})
    return pd.DataFrame(out)


def method_summary(ep: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for (c, p, m), sub in ep.groupby(['condition', 'pool', 'method']):
        x = sub.aulc.to_numpy()
        h = stats.t.ppf(.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
        rows.append({'condition': c, 'pool': p, 'method': m, 'n': len(x), 'aulc_mean': x.mean(),
                     'aulc_ci_lo': x.mean() - h, 'aulc_ci_hi': x.mean() + h,
                     'rmse_b1_mean': sub.rmse_b1.mean(), 'rmse_b2_mean': sub.rmse_b2.mean(),
                     'rmse_b8_mean': sub.rmse_b8.mean(), 'n_reach_mean': sub.n_reach.mean(),
                     'n_reach_censored': int((sub.n_reach == CENSORED).sum()),
                     'floor_mean': sub.floor_rmse_deg.mean()})
    s = pd.DataFrame(rows)
    s['rank_aulc'] = s.groupby(['condition', 'pool']).aulc_mean.rank(method='min')
    return s


def mechanism(ep: pd.DataFrame) -> list[dict]:
    """Difference-in-differences of (EIG - max_step) AULC between a condition and S0, paired by seed."""
    full = ep[ep.pool == 'full']

    def dd(c):
        piv = full[full.condition == c].pivot(index='seed', columns='method', values='aulc')
        return (piv['eig'] - piv['max_step'])
    base = dd('S0_nominal')
    res = []
    for c in sorted(set(full.condition) - {'S0_nominal'}):
        x = (dd(c) - base).dropna().to_numpy()
        lo, hi = boot_ci(x, ('did', c))
        res.append({'condition': c, 'did_mean': float(x.mean()), 'ci95_lo': lo, 'ci95_hi': hi,
                    'eig_minus_maxstep_in_condition': float(dd(c).mean()),
                    'eig_minus_maxstep_in_S0': float(base.mean()),
                    'preregistered_prediction': c in MECH_CONTRASTS,
                    'status': 'SECONDARY (mechanism contrast)'})
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stage', default='confirmatory', choices=('confirmatory', 'dev_smoke'))
    a = ap.parse_args()
    d = OUT / a.stage
    df = pd.read_csv(d / 'curves_PER_SEED_SYNTHETIC.csv')
    out = d / 'analysis'
    out.mkdir(exist_ok=True)
    ep = per_seed_endpoints(df)
    ep.to_csv(out / 'endpoints_PER_SEED_SYNTHETIC.csv', index=False)
    conds = [c for c in df.condition.unique() if ((df.condition == c) & (df.pool == 'full')).any()]
    conf = confirmatory(ep, conds)
    pd.json_normalize(conf).to_csv(out / 'confirmatory_F1_F2_SYNTHETIC.csv', index=False)
    summ = method_summary(ep)
    summ.to_csv(out / 'method_summary_SYNTHETIC.csv', index=False)
    sec = secondary_pairs(ep)
    sec.to_csv(out / 'secondary_all_pairs_UNADJUSTED_SYNTHETIC.csv', index=False)
    mech = mechanism(ep) if 'S0_nominal' in conds else []
    pd.DataFrame(mech).to_csv(out / 'mechanism_did_SYNTHETIC.csv', index=False)
    picks = df[df.budget.eq(1)].groupby(['condition', 'pool', 'method']).candidate_id.value_counts()
    picks.rename('n_seeds').reset_index().to_csv(out / 'first_pick_counts_SYNTHETIC.csv', index=False)
    report = {'label': f'OFFLINE_SYNTHETIC v4 {a.stage}', 'n_seeds': int(df.seed.nunique()),
              'direction': 'difference = EIG minus comparator; negative = EIG lower held-out error',
              'confirmatory': conf, 'mechanism_did': mech}
    (out / 'analysis_v4.json').write_text(json.dumps(report, indent=2, default=float) + '\n')
    cols = ['family', 'condition', 'mean_diff', 'ci95_lo', 'ci95_hi', 'rel_diff_pct', 'wins_target_lower',
            'ties', 'losses', 'p_perm_raw', 'p_holm', 'verdict', 'practical']
    print(pd.DataFrame(conf)[cols].to_string(index=False))


if __name__ == '__main__':
    main()
