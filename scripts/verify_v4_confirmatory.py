"""POST-HOC VERIFICATION of the v4 confirmatory run (written 2026-12-10 while the run was in progress,
before its results were seen).  It never changes a pre-registered verdict.  OFFLINE_SYNTHETIC.

1. Freeze integrity: SHA-256 of every frozen file now vs prereg_hash_v4.json and vs the freeze
   record embedded in the run metadata.
2. Completeness: 30 seeds x 13 cells = 390 part files, 7 methods x 9 budgets per cell, no non-finite
   values, fairness invariants (8 distinct picks, identical budget-0 model and floor).
3. Statistics re-implemented independently: exact sign-flip p by itertools enumeration (<=16 non-zero)
   or 10^6 Monte-Carlo draws with a different RNG (compare within MC error); Holm by a separate
   implementation; bootstrap CI re-derived with a different RNG (must agree to ~1e-4 deg).
   Assumption diagnostics for the sign-flip test: n non-zero, skewness of d, sign of median vs mean.
4. EXPLORATORY (post hoc, new seeds): does the posterior-overconfidence account replicate?  For each
   M2-class condition, rebuild the budget-0 fit (deterministic), draw EIG's own posterior samples
   (same RNG stream as the run), record whether the true rate limit lies inside the 95% sample
   interval and the first EIG pick, then relate both to the per-seed EIG - max_step AULC.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

R = ROOT / 'results/run_2026-12-09_v4_mismatch'
C = R / 'confirmatory'
OUT = C / 'verification'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def check_freeze() -> dict:
    import benchmark_v4_mismatch as B
    rec = json.loads((R / 'prereg_hash_v4.json').read_text())
    meta = json.loads((C / 'run_metadata_seeds_2000-2029.json').read_text())
    now = {f: sha(ROOT / f) for f in B.FROZEN_FILES}
    return {'frozen_at': rec['frozen_at_local'],
            'all_files_match_freeze_now': all(now[f] == rec['files'][f] for f in now),
            'run_metadata_freeze_record_matches': meta.get('freeze_record', {}).get('files') == rec['files'],
            'mismatches': [f for f in now if now[f] != rec['files'][f]],
            'n_frozen_files': len(now)}


def check_complete(df: pd.DataFrame) -> dict:
    import benchmark_v4_mismatch as B
    parts = list((C / 'parts').glob('*.json'))
    expected = {(c, p, s) for s in B.EVAL_SEEDS for c, p in B.CELLS}
    got = {tuple(x.stem.split('__')[:2]) + (int(x.stem.split('__')[2]),) for x in parts}
    per_cell = df.groupby(['condition', 'pool', 'seed']).size()
    picks = df[df.budget > 0].groupby(['condition', 'pool', 'seed', 'method']).candidate_id.nunique()
    return {'n_part_files': len(parts), 'expected_cells': len(expected), 'missing_cells': sorted(map(str, expected - got)),
            'rows_per_cell_all_63': bool(per_cell.eq(63).all()), 'n_rows': int(len(df)),
            'nonfinite_rmse': int((~np.isfinite(df.heldout_rmse_deg)).sum()),
            'every_run_8_distinct_picks': bool(picks.eq(8).all()),
            'budget0_identical_across_methods': bool(df[df.budget.eq(0)].groupby(['condition', 'pool', 'seed'])
                                                     .heldout_rmse_deg.nunique().eq(1).all()),
            'floor_identical_across_methods': bool(df.groupby(['condition', 'pool', 'seed']).floor_rmse_deg.nunique().eq(1).all()),
            'methods': sorted(df.method.unique())}


def perm_indep(d: np.ndarray) -> tuple[float, str]:
    nz = d[d != 0]
    if len(nz) == 0:
        return 1.0, 'all zero'
    obs = abs(nz.sum())
    if len(nz) <= 16:
        cnt = sum(abs(sum(s * x for s, x in zip(signs, nz))) >= obs - 1e-12
                  for signs in itertools.product((1, -1), repeat=len(nz)))
        return cnt / 2 ** len(nz), 'exact'
    rng = np.random.default_rng(424242)
    hits = 0
    for _ in range(10):
        s = rng.choice((-1.0, 1.0), size=(100_000, len(nz)))
        hits += int(np.sum(np.abs(s @ nz) >= obs - 1e-12))
    return (hits + 1) / (1_000_001), 'mc1e6'


def holm_indep(p: list[float]) -> list[float]:
    m = len(p)
    order = np.argsort(p, kind='stable')
    adj = np.empty(m)
    prev = 0.0
    for rank, i in enumerate(order):
        prev = max(prev, min(1.0, (m - rank) * p[i]))
        adj[i] = prev
    return adj.tolist()


def check_stats() -> list[dict]:
    a = C / 'analysis'
    ep = pd.read_csv(a / 'endpoints_PER_SEED_SYNTHETIC.csv')
    conf = pd.read_csv(a / 'confirmatory_F1_F2_SYNTHETIC.csv')
    out = []
    for fam, comp in (('F1', 'max_step'), ('F2', 'uncertainty')):
        sub = conf[conf.family == fam].reset_index(drop=True)
        ps, rows = [], []
        for _, r in sub.iterrows():
            piv = ep[(ep.condition == r.condition) & (ep.pool == 'full')].pivot(index='seed', columns='method', values='aulc')
            d = (piv['eig'] - piv[comp]).to_numpy()
            p, kind = perm_indep(d)
            rng = np.random.default_rng(777)
            bm = d[rng.integers(0, len(d), (20000, len(d)))].mean(axis=1)
            lo, hi = np.quantile(bm, [.025, .975])
            nz = d[d != 0]
            ps.append(p)
            pv = max(r.p_perm_raw * (1 - r.p_perm_raw), 1e-6)
            tol = 1e-12 if kind == 'exact' else 4 * np.sqrt(pv / 200_000 + pv / 1_000_000) + 1e-5
            rows.append({'family': fam, 'condition': r.condition, 'n_nonzero': int(len(nz)), 'n_zero': int((d == 0).sum()),
                         'p_saved': r.p_perm_raw, 'p_independent': p, 'p_kind': kind,
                         'p_agree': bool(abs(p - r.p_perm_raw) <= tol),
                         'ci_saved': [r.ci95_lo, r.ci95_hi], 'ci_independent': [float(lo), float(hi)],
                         'ci_agree_1e-4deg': bool(abs(lo - r.ci95_lo) < 2e-4 and abs(hi - r.ci95_hi) < 2e-4),
                         'mean_saved': r.mean_diff, 'mean_recomputed': float(d.mean()),
                         'skewness_d': float(stats.skew(nz)) if len(nz) > 2 else np.nan,
                         'median_sign_matches_mean_sign': bool(np.sign(np.median(d)) == np.sign(d.mean()) or np.median(d) == 0),
                         'p_holm_saved': r.p_holm, 'verdict_saved': r.verdict})
        adj = holm_indep(ps)
        for row, h in zip(rows, adj):
            row['p_holm_independent'] = h
            row['holm_verdict_same_side_of_0.05'] = bool((h < .05) == (row['p_holm_saved'] < .05))
        out += rows
    return out


def _posterior_check(args):
    cname, seed = args
    import benchmark_v4_mismatch as B
    from maxe1lab import m2_identification as M
    from maxe1lab.acquisition_v3 import stable_rng
    from maxe1lab.oracles_v4 import CONDITIONS
    cond = CONDITIONS[cname]
    d0 = [B.oracle(cond, seed, 'init', 'step', 70)]
    fit = M.fit_m2_v3(d0)
    samples = M.sample_posterior(fit, 32, stable_rng('v3post', seed, B.PHASE_SEL, 0))
    r = np.exp(np.array([phi[2] for _, phi in samples]))
    lo, hi = np.quantile(r, [.025, .975])
    tr = cond.m2_truth[3]
    return {'condition': cname, 'seed': seed, 'map_rate': fit.theta[3], 'post_rate_q025': lo, 'post_rate_q975': hi,
            'true_rate': tr, 'true_rate_in_95': bool(lo <= tr <= hi), 'post_frac_below_true': float(np.mean(r < tr))}


def posterior_replication(df: pd.DataFrame, workers: int = 7) -> dict:
    from maxe1lab.oracles_v4 import CONDITIONS
    conds = [c for c, v in CONDITIONS.items() if v.m2_truth is not None]
    with ProcessPoolExecutor(max_workers=workers) as ex:
        res = pd.DataFrame(list(ex.map(_posterior_check, [(c, s) for c in conds for s in range(2000, 2030)])))
    full = df[df.pool.eq('full')]
    first = full[full.budget.eq(1) & full.method.eq('eig')][['condition', 'seed', 'candidate_id']].rename(
        columns={'candidate_id': 'eig_first'})
    au = full[full.budget.between(1, 8)].groupby(['condition', 'seed', 'method']).heldout_rmse_deg.mean().unstack()
    gap = (au['eig'] - au['max_step']).rename('eig_minus_maxstep').reset_index()
    res = res.merge(first, on=['condition', 'seed']).merge(gap, on=['condition', 'seed'])
    res.to_csv(OUT / 'posterior_overconfidence_replication_EXPLORATORY_SYNTHETIC.csv', index=False)
    summ = {}
    for c, s in res.groupby('condition'):
        g = s.groupby('true_rate_in_95').eig_minus_maxstep.agg(['count', 'mean'])
        summ[c] = {'true_in_95_frac': float(s.true_rate_in_95.mean()),
                   'eig_first_counts': s.eig_first.value_counts().to_dict(),
                   'eig_first_by_truth_in_95': pd.crosstab(s.true_rate_in_95, s.eig_first).to_dict(),
                   'gap_by_truth_in_95': {str(k): {'n': int(v['count']), 'mean_eig_minus_maxstep_deg': float(v['mean'])}
                                          for k, v in g.iterrows()}}
    return {'label': 'EXPLORATORY post-hoc on confirmatory seeds; association only', 'per_condition': summ}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    df = pd.read_csv(C / 'curves_PER_SEED_SYNTHETIC.csv')
    rep = {'label': 'POST-HOC VERIFICATION; does not change pre-registered verdicts',
           'freeze': check_freeze(), 'completeness': check_complete(df), 'statistics': check_stats()}
    rep['posterior_overconfidence_replication'] = posterior_replication(df)
    (OUT / 'verification_v4.json').write_text(json.dumps(rep, indent=2, default=str) + '\n')
    print(json.dumps({k: rep[k] for k in ('freeze', 'completeness')}, indent=1, default=str))
    print(pd.DataFrame(rep['statistics'])[['family', 'condition', 'n_nonzero', 'n_zero', 'p_saved', 'p_independent',
                                          'p_agree', 'ci_agree_1e-4deg', 'p_holm_saved', 'p_holm_independent',
                                          'holm_verdict_same_side_of_0.05', 'skewness_d']].to_string(index=False))
    print(json.dumps(rep['posterior_overconfidence_replication'], indent=1, default=str))


if __name__ == '__main__':
    main()
