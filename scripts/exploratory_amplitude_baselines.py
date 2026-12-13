"""EXPLORATORY, POST-HOC (added 2026-12-08, after the pre-registered v3 results were known).

Question: is EIG's advantage just "pick the most aggressive command first"?  Two model-free
heuristics are run through the IDENTICAL v3 benchmark loop (same seeds, initial data, pool,
oracle noise, learner, budget, test set) and compared with the saved EIG rows:
  largest_ptp : largest peak-to-peak command amplitude first (ties -> pool order)
  max_slew    : largest single-sample command change |u[k]-u[k-1]| first, then larger
                peak-to-peak (ties -> pool order)
These were NOT pre-registered; results are reported regardless of direction and must not be
presented as confirmatory.  OFFLINE_SYNTHETIC only; no hardware access.

Usage (from research_repo/): py scripts/exploratory_amplitude_baselines.py --seeds 0-29 --workers 7
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

NEW_METHODS = ('largest_ptp', 'max_slew')
OUT = ROOT / 'results/run_2026-12-08_audit/exploratory_amplitude_baselines'


def heuristic_pick(method: str, cands: list[dict], used: list[dict]) -> dict:
    seen = {c['id'] for c in used}
    rem = [c for c in cands if c['id'] not in seen]
    if not rem:
        raise ValueError('pool exhausted')
    if any(not c.get('human_approved', False) for c in rem):
        raise PermissionError('unapproved candidate')
    ptp = [float(np.ptp(c['u'])) for c in rem]
    slew = [float(np.max(np.abs(np.diff(c['u'])))) for c in rem]
    if method == 'largest_ptp':
        key = [(p, 0.0) for p in ptp]
    elif method == 'max_slew':
        key = list(zip(slew, ptp))
    else:
        raise ValueError(method)
    best = max(range(len(rem)), key=lambda i: (key[i], -i))     # ties -> earliest in pool order
    return rem[best]


def run_one(seed: int) -> dict:
    import benchmark_v3 as B
    orig_choose = B.choose

    def choose(method, cands, fit, history, used, step, seed_, phase):
        if method in NEW_METHODS:
            c = heuristic_pick(method, cands, used)
            return c, {'proposal_only': True, 'commands_sent': False, 'method': method}
        return orig_choose(method, cands, fit, history, used, step, seed_, phase)

    B.choose = choose
    B.ALL_METHODS = NEW_METHODS
    return B.run_seed(seed)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', default='0-29')
    ap.add_argument('--workers', type=int, default=7)
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split('-'))
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(run_one, range(lo, hi + 1)))
    rows = pd.DataFrame([r for x in res for r in x['rows']])
    rows['provenance'] = 'OFFLINE_SYNTHETIC'
    rows['status'] = 'EXPLORATORY_POST_HOC'
    picks = pd.DataFrame([p for x in res for p in x['picks']])
    rows.to_csv(OUT / 'curves_PER_SEED_EXPLORATORY_SYNTHETIC.csv', index=False)
    picks.to_csv(OUT / 'selected_candidates_EXPLORATORY_SYNTHETIC.csv', index=False)
    meta = {'label': 'EXPLORATORY_POST_HOC OFFLINE_SYNTHETIC', 'methods': list(NEW_METHODS),
            'seeds': [lo, hi], 'elapsed_s': round(time.time() - t0, 1)}
    (OUT / 'run_metadata.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta))


if __name__ == '__main__':
    main()
