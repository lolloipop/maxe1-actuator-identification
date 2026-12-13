"""v4 SYNTHETIC model-mismatch benchmark (protocol: results/run_2026-12-09_v4_mismatch/
PREREGISTRATION_v4.md).  OFFLINE_SYNTHETIC; no hardware access; outputs labelled SYNTHETIC.

Every method in a (condition, pool, seed) cell shares: the oracle condition, the initial data
D0 = [step 70], the candidate pool, the per-candidate oracle noise (common random numbers),
the learner M2-v3 (unchanged), the budget (8, without replacement) and the held-out test set
(chirp / multi_step at 75 and 135, never in the pool).  Methods differ only in which approved
candidate they propose next.  Noise draws depend on (seed, phase, candidate) but NOT on the
condition, so cells with the same seed are paired across conditions.

Evaluation seeds 2000-2029 run only if the frozen SHA-256 hashes in prereg_hash_v4.txt match
the current files (protection against post-freeze changes).  Dev seeds 3000+ skip the check.

Usage (research_repo/):
  py scripts/benchmark_v4_mismatch.py --seeds 3000-3001 --dev          # smoke test (crash/time only)
  py scripts/benchmark_v4_mismatch.py --seeds 2000-2029 --workers 7     # confirmatory run
The run is resumable: finished cells are stored under parts/ and skipped on restart.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.models import metrics_deg  # noqa: E402
from maxe1lab.oracles_v4 import CONDITIONS, generate_v4  # noqa: E402
from maxe1lab.selectors_v4 import METHODS_V4, select_v4  # noqa: E402
from maxe1lab.synthetic import command  # noqa: E402

TAG = 'v4mm'
BUDGET = 8
OUT = ROOT / 'results/run_2026-12-09_v4_mismatch'
EVAL_SEEDS = range(2000, 2030)
FROZEN_FILES = ('results/run_2026-12-09_v4_mismatch/PREREGISTRATION_v4.md',
                'src/maxe1lab/oracles_v4.py', 'src/maxe1lab/selectors_v4.py',
                'src/maxe1lab/acquisition_v3.py', 'src/maxe1lab/m2_identification.py',
                'src/maxe1lab/acquisition_v2.py', 'src/maxe1lab/synthetic.py',
                'scripts/benchmark_v4_mismatch.py', 'scripts/analyze_v4_mismatch.py')
# (condition, pool) cells: all 12 conditions with the full pool are CONFIRMATORY;
# S0 with the capped pool is SECONDARY (motivated by the v3 result, see pre-registration).
CELLS = [(c, 'full') for c in CONDITIONS] + [('S0_nominal', 'capped')]
CAPPED_OUT = ('step_160', 'pulse_160')
TEST_SPEC = (('chirp', 75), ('chirp', 135), ('multi_step', 75), ('multi_step', 135))
PHASE_SEL = 'v4_A'          # posterior-sample RNG phase, identical across conditions


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_freeze() -> dict:
    rec = json.loads((OUT / 'prereg_hash_v4.json').read_text())
    bad = {f: (rec['files'].get(f), sha(ROOT / f)) for f in FROZEN_FILES if rec['files'].get(f) != sha(ROOT / f)}
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED after pre-registration: {bad}\n'
                         'Do not run evaluation seeds; document a deviation first.')
    return rec


def useed(seed: int, phase: str, cid: str) -> int:
    return int(hashlib.sha256(f'{TAG}|{seed}|{phase}|{cid}'.encode()).hexdigest()[:8], 16)


def pool(variant: str = 'full') -> list[dict]:
    t = np.arange(0, 3.201, .04)
    cands = [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': t, 'u': command(t, f, a), 'q0': 1503.,
              'human_approved': True} for f in ('step', 'sine', 'triangle', 'pulse') for a in (60, 110, 160)]
    if variant == 'capped':
        cands = [c for c in cands if c['id'] not in CAPPED_OUT]
    elif variant != 'full':
        raise ValueError(variant)
    return cands


def oracle(cond, seed: int, phase: str, family: str, amp: float) -> dict:
    return generate_v4(cond, family, amp, seed=useed(seed, phase, f'{family}_{int(amp)}'))


def rmse(theta, test) -> float:
    return float(np.mean([metrics_deg(M.predict(z, theta), z['q'])['rmse_deg'] for z in test]))


def param_err(theta, truth) -> dict:
    if truth is None:
        return {'abs_log_tau_err': np.nan, 'delay_correct': np.nan, 'abs_deadzone_err': np.nan,
                'abs_log_rate_err': np.nan}
    return {'abs_log_tau_err': abs(np.log(theta[0] / truth[0])), 'delay_correct': int(theta[1] == truth[1]),
            'abs_deadzone_err': abs(theta[2] - truth[2]), 'abs_log_rate_err': abs(np.log(theta[3] / truth[3]))}


def run_cell(args: tuple[str, str, int]) -> dict:
    cname, pvar, seed = args
    cond = CONDITIONS[cname]
    cands = pool(pvar)
    d0 = [oracle(cond, seed, 'init', 'step', 70)]
    test = [oracle(cond, seed, 'test', f, a) for f, a in TEST_SPEC]
    trial = {c['id']: oracle(cond, seed, 'cand', c['family'], c['amp']) for c in cands}
    t0 = time.time()
    fit0 = M.fit_m2_v3(d0)
    floor_fit = M.fit_m2_v3(d0 + [trial[c['id']] for c in cands])
    floor = rmse(floor_fit.theta, test)
    base = {'seed': seed, 'condition': cname, 'pool': pvar, 'floor_rmse_deg': floor,
            'floor_theta': json.dumps(floor_fit.theta)}
    rows = []
    for method in METHODS_V4:
        hist, used, fit = list(d0), [], fit0
        rows.append({**base, 'method': method, 'budget': 0, 'candidate_id': '', 'cand_rate_bound_frac': np.nan,
                     'heldout_rmse_deg': rmse(fit.theta, test), 'theta': json.dumps(fit.theta),
                     'sigma_hat': fit.sigma, **param_err(fit.theta, cond.m2_truth)})
        for step in range(BUDGET):
            prop, _ = select_v4(cands, fit, used, method=method, iteration=step, seed=seed, phase=PHASE_SEL)
            tr = trial[prop['id']]
            hist.append(tr)
            used.append(prop)
            fit = M.fit_m2_v3(hist)
            rows.append({**base, 'method': method, 'budget': step + 1, 'candidate_id': prop['id'],
                         'cand_rate_bound_frac': tr['rate_bound_frac'],
                         'heldout_rmse_deg': rmse(fit.theta, test), 'theta': json.dumps(fit.theta),
                         'sigma_hat': fit.sigma, **param_err(fit.theta, cond.m2_truth)})
    return {'cell': args, 'rows': rows, 'elapsed_s': time.time() - t0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', default='2000-2029')
    ap.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument('--dev', action='store_true', help='dev/smoke seeds (>=3000) only; no freeze check')
    ap.add_argument('--cells', default='all', help="'all' or comma list of condition:pool")
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split('-'))
    seeds = list(range(lo, hi + 1))
    if a.dev:
        if min(seeds) < 3000:
            raise SystemExit('--dev is only for seeds >= 3000')
        out = OUT / 'dev_smoke'
        freeze = None
    else:
        if not set(seeds) <= set(EVAL_SEEDS):
            raise SystemExit('confirmatory seeds are 2000-2029')
        freeze = verify_freeze()
        out = OUT / 'confirmatory'
    cells = CELLS if a.cells == 'all' else [tuple(x.split(':')) for x in a.cells.split(',')]
    parts = out / 'parts'
    parts.mkdir(parents=True, exist_ok=True)
    todo = [(c, p, s) for s in seeds for c, p in cells if not (parts / f'{c}__{p}__{s}.json').exists()]
    print(f'{len(todo)} cells to run ({len(cells) * len(seeds) - len(todo)} already done)', flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(run_cell, x) for x in todo]
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            c, p, s = r['cell']
            (parts / f'{c}__{p}__{s}.json').write_text(json.dumps(r['rows']))
            if i % 10 == 0 or i == len(todo):
                print(f'{i}/{len(todo)} cells, {time.time() - t0:.0f} s', flush=True)
    rows = []
    for c, p in cells:
        for s in seeds:
            rows += json.loads((parts / f'{c}__{p}__{s}.json').read_text())
    df = pd.DataFrame(rows)
    df['provenance'] = 'OFFLINE_SYNTHETIC'
    df['status'] = 'DEV_SMOKE' if a.dev else 'CONFIRMATORY_PREREGISTERED_v4'
    # hard fairness assertions
    picks = df[df.budget > 0]
    assert picks.groupby(['seed', 'condition', 'pool', 'method']).candidate_id.nunique().eq(BUDGET).all()
    b0 = df[df.budget.eq(0)].groupby(['seed', 'condition', 'pool']).heldout_rmse_deg.nunique()
    assert b0.eq(1).all(), 'budget-0 model differs between methods'
    assert df.groupby(['seed', 'condition', 'pool']).floor_rmse_deg.nunique().eq(1).all()
    n_nonfinite = int((~np.isfinite(df.heldout_rmse_deg)).sum())
    df.to_csv(out / 'curves_PER_SEED_SYNTHETIC.csv', index=False)
    meta = {'label': 'OFFLINE_SYNTHETIC; not MAX-E1 measurements', 'tag': TAG, 'seeds': [lo, hi],
            'cells': [list(c) for c in cells], 'methods': list(METHODS_V4), 'budget': BUDGET,
            'elapsed_s_this_invocation': round(time.time() - t0, 1), 'workers': a.workers,
            'fairness_assertions_passed': True, 'n_nonfinite_rmse': n_nonfinite,
            'freeze_record': freeze}
    (out / f'run_metadata_seeds_{lo}-{hi}.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps({k: v for k, v in meta.items() if k != 'freeze_record'}))


if __name__ == '__main__':
    main()
