"""v3 SYNTHETIC benchmark: identical M2-v3 learner for every selector; selectors differ only
in which approved candidate command they propose.  Protocol frozen in
results/run_2026-12-06/v3_synthetic/PREREGISTRATION_v3.md before evaluation seeds ran.

Regimes
  A  nominal, data-scarce:   D0 = [step amp 70]                         budget 8
  B  nominal, v2-equivalent: D0 = [step 70, sine 100, triangle 140]     budget 8
  C  adaptation: common pre-change fit on B's D0 + 3 common candidates, then the oracle
     changes; post-change refits use ONLY post-change trials + a prior centred on the
     common pre-change MAP.  Budget 0 = the common pre-change model for every method.
Held-out test: chirp and multi_step families (never in the pool), as in v2.
No hardware access.  Outputs are labelled SYNTHETIC.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.acquisition_v2 import select as select_v2  # noqa: E402
from maxe1lab.acquisition_v3 import METHODS_V3, prior_fit, select_v3  # noqa: E402
from maxe1lab.models import metrics_deg  # noqa: E402
from maxe1lab.synthetic import command, generate  # noqa: E402

TAG = 'v3eval'
BUDGET = 8
SECONDARY = ('v2_heuristic',)      # v2 'proposed' selector, exploratory only
ALL_METHODS = METHODS_V3 + SECONDARY
TRUE = {'nominal': [.21, 2, 5., 550.], 'changed': [.34, 3, 12., 360.]}


def useed(seed: int, phase: str, cid: str) -> int:
    return int(hashlib.sha256(f'{TAG}|{seed}|{phase}|{cid}'.encode()).hexdigest()[:8], 16)


def pool() -> list[dict]:
    t = np.arange(0, 3.201, .04)
    return [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': t, 'u': command(t, f, a), 'q0': 1503.,
             'human_approved': True} for f in ('step', 'sine', 'triangle', 'pulse') for a in (60, 110, 160)]


def oracle(seed, phase, cand, changed):
    return generate(cand['family'], cand['amp'], seed=useed(seed, phase, cand['id']), changed=changed)


def heldout(seed, changed):
    ph = 'test_changed' if changed else 'test_nominal'
    return [generate(f, a, seed=useed(seed, ph, f'{f}_{a}'), changed=changed)
            for f in ('chirp', 'multi_step') for a in (75, 135)]


def rmse(theta, test) -> float:
    return float(np.mean([metrics_deg(M.predict(z, theta), z['q'])['rmse_deg'] for z in test]))


def param_err(theta, cond) -> dict:
    tr = TRUE[cond]
    return {'abs_log_tau_err': abs(np.log(theta[0] / tr[0])), 'delay_correct': int(theta[1] == tr[1]),
            'abs_deadzone_err': abs(theta[2] - tr[2]), 'abs_log_rate_err': abs(np.log(theta[3] / tr[3]))}


def choose(method, cands, fit, history, used, step, seed, phase):
    if method == 'v2_heuristic':      # v2 selector (M1 ensemble scores) on the same pool
        return select_v2(cands, history, used, method='proposed', iteration=step, seed=seed)
    return select_v3(cands, fit, used, method=method, iteration=step, seed=seed, phase=phase)


def run_seed(seed: int) -> dict:
    cands = pool()
    rows, picks = [], []
    d0_b = [generate(f, a, seed=useed(seed, 'init', f'{f}_{a}')) for f, a in
            (('step', 70), ('sine', 100), ('triangle', 140))]
    regimes = {'A_scarce': d0_b[:1], 'B_v2D0': d0_b}
    test_n, test_c = heldout(seed, False), heldout(seed, True)
    for regime, d0 in regimes.items():
        fit0 = M.fit_m2_v3(d0)
        for method in ALL_METHODS:
            hist, used, fit = list(d0), [], fit0
            rows.append({'seed': seed, 'regime': regime, 'method': method, 'budget': 0,
                         'heldout_rmse_deg': rmse(fit.theta, test_n), **param_err(fit.theta, 'nominal'),
                         'theta': json.dumps(fit.theta), 'n_train_trials': len(hist)})
            for step in range(BUDGET):
                prop, meta = choose(method, cands, fit, hist, used, step, seed, regime)
                hist.append(oracle(seed, 'nominal', prop, False))
                used.append(prop)
                fit = M.fit_m2_v3(hist)
                rows.append({'seed': seed, 'regime': regime, 'method': method, 'budget': step + 1,
                             'heldout_rmse_deg': rmse(fit.theta, test_n), **param_err(fit.theta, 'nominal'),
                             'theta': json.dumps(fit.theta), 'n_train_trials': len(hist)})
                picks.append({'seed': seed, 'regime': regime, 'method': method, 'budget': step + 1,
                              'candidate_id': prop['id']})
    # Regime C: one COMMON pre-change model per seed, shared by every method
    common_pre = d0_b + [oracle(seed, 'common_pretrain', c, False) for c in (cands[0], cands[5], cands[10])]
    pre = M.fit_m2_v3(common_pre)
    prior = M.adaptation_prior(pre)
    pre_hash = hashlib.sha256(json.dumps(pre.theta).encode()).hexdigest()[:12]
    for method in ALL_METHODS:
        post, used, fit = [], [], prior_fit(pre, prior)
        rows.append({'seed': seed, 'regime': 'C_adapt', 'method': method, 'budget': 0,
                     'heldout_rmse_deg': rmse(pre.theta, test_c), **param_err(pre.theta, 'changed'),
                     'theta': json.dumps(pre.theta), 'n_train_trials': 0, 'pre_model_hash': pre_hash})
        for step in range(BUDGET):
            prop, meta = choose(method, cands, fit, common_pre + post, used, step, seed + 50000, 'C_adapt')
            post.append(oracle(seed, 'changed', prop, True))
            used.append(prop)
            fit = M.fit_m2_v3(post, prior=prior, sigma=pre.sigma)
            rows.append({'seed': seed, 'regime': 'C_adapt', 'method': method, 'budget': step + 1,
                         'heldout_rmse_deg': rmse(fit.theta, test_c), **param_err(fit.theta, 'changed'),
                         'theta': json.dumps(fit.theta), 'n_train_trials': len(post),
                         'pre_model_hash': pre_hash})
            picks.append({'seed': seed, 'regime': 'C_adapt', 'method': method, 'budget': step + 1,
                          'candidate_id': prop['id']})
    return {'rows': rows, 'picks': picks}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', type=str, default='0-29', help='e.g. 0-29 or 1000-1001 (dev)')
    ap.add_argument('--out', type=Path, default=ROOT / 'results/run_2026-12-06/v3_synthetic')
    ap.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 1))
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split('-'))
    seeds = list(range(lo, hi + 1))
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(run_seed, seeds))
    rows = pd.DataFrame([r for x in res for r in x['rows']])
    picks = pd.DataFrame([p for x in res for p in x['picks']])
    rows['provenance'] = 'OFFLINE_SYNTHETIC'
    rows.to_csv(a.out / 'curves_PER_SEED_SYNTHETIC.csv', index=False)
    picks.to_csv(a.out / 'selected_candidates_SYNTHETIC.csv', index=False)
    # hard fairness assertions
    assert picks.groupby(['seed', 'regime', 'method']).candidate_id.nunique().eq(BUDGET).all()
    b0 = rows[rows.budget.eq(0)].groupby(['seed', 'regime']).heldout_rmse_deg.nunique()
    assert b0.eq(1).all(), 'budget-0 model differs between methods'
    c = rows[rows.regime.eq('C_adapt')]
    assert c.groupby('seed').pre_model_hash.nunique().eq(1).all()
    meta = {'label': 'OFFLINE_SYNTHETIC; not MAX-E1 measurements', 'tag': TAG, 'seeds': seeds,
            'budget': BUDGET, 'methods_primary': list(METHODS_V3), 'methods_secondary': list(SECONDARY),
            'elapsed_s': round(time.time() - t0, 1), 'workers': a.workers,
            'fairness_assertions_passed': True}
    (a.out / f'run_metadata_seeds_{lo}-{hi}.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta, indent=2))


if __name__ == '__main__':
    main()
