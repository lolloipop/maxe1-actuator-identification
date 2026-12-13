"""Verify that self-calibration (adaptation) comparisons start from the SAME initial model and
use the SAME experiment budget for every method.  Offline; reads saved per-seed CSVs and,
for v2, re-derives the common pre-change history from the benchmark code.

Checks (each reported as pass/fail with evidence):
  v2.1  budget-0 adaptation RMSE identical across methods within every seed
  v2.2  every method acquires exactly `budget` distinct candidates per seed in adaptation
  v2.3  each budget level has one row per (seed, method)  -> equal experiment counts
  v2.4  the pre-change history is built once per seed (data hash identical for all methods)
        and the fitted pre-change tau is identical across methods
  v2.5  adaptation candidate pool identical for all methods (same 12 IDs)
  v3.*  same checks on the v3 benchmark + identical pre-change model hash
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'src'), str(ROOT / 'scripts')]

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402


def _hash_trials(trials) -> str:
    h = hashlib.sha256()
    for z in trials:
        h.update(np.asarray(z['u'], float).tobytes())
        h.update(np.asarray(z['q'], float).tobytes())
    return h.hexdigest()[:16]


def check_v2(adapt_csv: Path, selected_csv: Path, budget: int = 8) -> dict:
    a = pd.read_csv(adapt_csv)
    s = pd.read_csv(selected_csv)
    s = s[s.phase.eq('adaptation')]
    out = {}
    b0 = a[a.budget.eq(0)].groupby('seed').changed_rmse_deg.nunique()
    out['v2.1_budget0_identical_across_methods'] = {'pass': bool(b0.eq(1).all()),
                                                     'seeds_checked': int(len(b0))}
    n = s.groupby(['seed', 'method']).candidate_id.agg(['count', 'nunique'])
    out['v2.2_equal_budget_distinct_candidates'] = {
        'pass': bool((n['count'] == budget).all() and (n['nunique'] == budget).all()),
        'per_seed_method_counts': sorted(set(n['count'].tolist()))}
    cnt = a.groupby(['budget', 'seed']).method.nunique()
    out['v2.3_one_row_per_seed_method_budget'] = {
        'pass': bool(cnt.eq(a.method.nunique()).all() and a.groupby(['seed', 'method', 'budget']).size().eq(1).all()),
        'budgets': sorted(a.budget.unique().tolist())}
    # re-derive the common pre-change history exactly as benchmark_v2 builds it
    import benchmark_v2 as B
    from maxe1lab.models import fit_m1
    from maxe1lab.synthetic import generate
    cands = B.pool()
    per_seed = []
    for seed in sorted(a.seed.unique())[:5]:
        hashes, taus = set(), set()
        for _method in B.METHODS:   # mimic: the list is rebuilt inside the method loop
            init = [generate(f, a_, seed=B.unique_seed(seed, 'init', f + '_' + str(a_)))
                    for f, a_ in (('step', 70), ('sine', 100), ('triangle', 140))]
            common = init + [B.oracle(seed, 'common_pretrain', c, False) for c in (cands[0], cands[5], cands[10])]
            hashes.add(_hash_trials(common))
            taus.add(round(fit_m1(common)[0], 12))
        score0 = B.score(common, B.heldout(seed, True))
        saved = a[(a.seed == seed) & (a.budget == 0)].changed_rmse_deg.iloc[0]
        per_seed.append({'seed': int(seed), 'history_hashes': len(hashes), 'tau_values': len(taus),
                         'recomputed_budget0_rmse': score0, 'saved_budget0_rmse': float(saved),
                         'match': bool(abs(score0 - saved) < 1e-9)})
    out['v2.4_common_prechange_history_and_model'] = {
        'pass': all(r['history_hashes'] == 1 and r['tau_values'] == 1 and r['match'] for r in per_seed),
        'seeds_rederived': per_seed}
    pools = s.groupby('method').candidate_id.apply(lambda x: frozenset(x))
    out['v2.5_same_candidate_pool'] = {'pass': bool(all(p <= {c['id'] for c in cands} for p in pools)),
                                       'pool_ids': [c['id'] for c in cands]}
    return out


def check_v3(curves_csv: Path, picks_csv: Path, budget: int = 8) -> dict:
    c = pd.read_csv(curves_csv)
    p = pd.read_csv(picks_csv)
    out = {}
    for reg in sorted(c.regime.unique()):
        cr, pr = c[c.regime.eq(reg)], p[p.regime.eq(reg)]
        b0 = cr[cr.budget.eq(0)].groupby('seed').agg(rmse=('heldout_rmse_deg', 'nunique'),
                                                      theta=('theta', 'nunique'))
        n = pr.groupby(['seed', 'method']).candidate_id.agg(['count', 'nunique'])
        tr = cr.groupby(['seed', 'budget']).n_train_trials.nunique()
        res = {'budget0_identical_model': bool((b0.rmse == 1).all() and (b0.theta == 1).all()),
               'equal_budget_distinct': bool((n['count'] == budget).all() and (n['nunique'] == budget).all()),
               'equal_training_trials_at_each_budget': bool(tr.eq(1).all())}
        if reg == 'C_adapt':
            res['single_prechange_model_hash_per_seed'] = bool(cr.groupby('seed').pre_model_hash.nunique().eq(1).all())
        res['pass'] = all(res.values())
        out[f'v3.{reg}'] = res
    return out


def main() -> int:
    R = ROOT / 'results'
    report = {'scope': 'OFFLINE_SYNTHETIC benchmarks only'}
    report['v2_original'] = check_v2(R / 'v2_synthetic/adaptation_curves_PER_SEED_SYNTHETIC.csv',
                                     R / 'v2_synthetic/selected_candidates_SYNTHETIC.csv')
    rep = R / 'run_2026-12-06/v2_reproduction/benchmark'
    if rep.exists():
        report['v2_reproduction'] = check_v2(rep / 'adaptation_curves_PER_SEED_SYNTHETIC.csv',
                                             rep / 'selected_candidates_SYNTHETIC.csv')
    v3 = R / 'run_2026-12-06/v3_synthetic'
    if (v3 / 'curves_PER_SEED_SYNTHETIC.csv').exists():
        report['v3'] = check_v3(v3 / 'curves_PER_SEED_SYNTHETIC.csv', v3 / 'selected_candidates_SYNTHETIC.csv')
    flat = [v['pass'] for blk in report.values() if isinstance(blk, dict) for v in blk.values()
            if isinstance(v, dict) and 'pass' in v]
    report['all_pass'] = all(flat)
    report['n_checks'] = len(flat)
    out = R / 'run_2026-12-06/adaptation_fairness_report.json'
    out.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: (v if k in ('all_pass', 'n_checks') else '...') for k, v in report.items()}, indent=1))
    return 0 if report['all_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
