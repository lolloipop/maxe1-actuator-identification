"""v5 SYNTHETIC posterior-intervention benchmark (protocol DRAFT: results/run_2026-12-10_v5_posterior/
PREREGISTRATION_v5_DRAFT.md).  OFFLINE_SYNTHETIC; no hardware access; outputs labelled SYNTHETIC.

Hypotheses were formed AFTER seeing the v4 results (see the pre-registration).  This script tests them
on NEW seeds (noise tag 'v5pi'), with the v4 oracles, pool, D0, learner, budget and test set unchanged.

Arms (all share the oracle condition, D0, pool, per-candidate oracle noise, learner, budget, test set):
  eig_v4        unchanged v3/v4 EIG (posterior RNG phase 'v5_A')                         [reference]
  eig_LL/LW/CL/CW/IS  posterior-intervention EIG arms (maxe1lab.posterior_v5; common random numbers)
  uncertainty, max_step, max_amplitude    unchanged v4 baselines
  oracle_center ORACLE DIAGNOSTIC: EIG with the TRUE M2 parameters as centre (M2-class conditions only)
  oracle_first  ORACLE DIAGNOSTIC: first pick = best one-step VALIDATION RMSE (separate validation set,
                never the test set), then eig_v4 for steps 2..8
Per cell it also stores: the one-step table (test and validation RMSE after D0 + each candidate), and
the budget-0 posterior diagnostics (Laplace vs SNIS interval coverage of the true parameters).

Evaluation seeds 4000-4059 run only if results/run_2026-12-10_v5_posterior/prereg_hash_v5.json exists,
has status 'FROZEN', and every frozen file still matches.  A DRAFT hash record does NOT allow a run.
Dev seeds 5000+ skip the check and are for crash / NaN / runtime / ESS checks only.

Usage (research_repo/):
  py scripts/benchmark_v5_posterior.py --seeds 5000-5001 --dev
  py scripts/benchmark_v5_posterior.py --seeds 4000-4059 --workers 7      # only after freezing
"""
from __future__ import annotations

import os

# D4 (approved 2026-12-10): single-threaded BLAS/OpenMP in every process, set BEFORE numpy is imported.
# Worker processes (spawn on Windows) re-import this module, so they inherit the same settings.
THREAD_VARS = ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS',
               'VECLIB_MAXIMUM_THREADS')
for _v in THREAD_VARS:
    os.environ[_v] = '1'

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab import posterior_v5 as P  # noqa: E402
from maxe1lab.acquisition_v3 import stable_rng  # noqa: E402
from maxe1lab.models import metrics_deg  # noqa: E402
from maxe1lab.oracles_v4 import CONDITIONS, generate_v4  # noqa: E402
from maxe1lab.selectors_v4 import select_v4  # noqa: E402
from maxe1lab.synthetic import command  # noqa: E402

TAG = 'v5pi'
BUDGET = 8
OUT = ROOT / 'results/run_2026-12-10_v5_posterior'
EVAL_SEEDS = range(4000, 4060)
DEV_MIN = 5000
PHASE_SEL = 'v5_A'
ARMS = ('eig_v4', 'eig_LL', 'eig_LW', 'eig_CL', 'eig_CW', 'eig_IS', 'uncertainty', 'max_step',
        'max_amplitude', 'oracle_center', 'oracle_first')
M2_CLASS = tuple(c for c, v in CONDITIONS.items() if v.m2_truth is not None)
TEST_SPEC = (('chirp', 75), ('chirp', 135), ('multi_step', 75), ('multi_step', 135))   # = v4
VAL_SPEC = (('chirp', 100), ('chirp', 150), ('multi_step', 100), ('multi_step', 150))  # oracle_first only
COVER_DRAWS = 4000
FROZEN_FILES = ('results/run_2026-12-10_v5_posterior/PREREGISTRATION_v5.md',
                'src/maxe1lab/posterior_v5.py', 'scripts/benchmark_v5_posterior.py',
                'scripts/analyze_v5_posterior.py', 'src/maxe1lab/oracles_v4.py',
                'src/maxe1lab/selectors_v4.py', 'src/maxe1lab/acquisition_v3.py',
                'src/maxe1lab/m2_identification.py', 'src/maxe1lab/acquisition_v2.py',
                'src/maxe1lab/synthetic.py', 'scripts/analyze_v4_mismatch.py')


def environment() -> dict:
    """Execution environment record (D4)."""
    import platform
    import scipy
    env = {'python': platform.python_version(), 'implementation': platform.python_implementation(),
           'os': platform.platform(), 'machine': platform.machine(), 'processor': platform.processor(),
           'numpy': np.__version__, 'scipy': scipy.__version__, 'pandas': pd.__version__,
           'thread_env': {v: os.environ.get(v) for v in THREAD_VARS},
           'rng': 'numpy.random.default_rng (PCG64) seeded by int(sha256(key)[:16], 16) '
                  '(acquisition_v3.stable_rng); oracle noise seed int(sha256(tag|seed|phase|cid)[:8], 16)'}
    try:
        from threadpoolctl import threadpool_info
        env['threadpools'] = [{k: d.get(k) for k in ('internal_api', 'version', 'num_threads', 'threading_layer')}
                              for d in threadpool_info()]
    except ImportError:
        env['threadpools'] = 'threadpoolctl not installed'
    try:
        env['numpy_blas'] = {k: v for k, v in np.show_config(mode='dicts')['Build Dependencies'].items()
                             if k in ('blas', 'lapack')}
    except Exception as exc:  # noqa: BLE001
        env['numpy_blas'] = f'unavailable: {exc}'
    return env


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else 'MISSING'


def verify_freeze() -> dict:
    f = OUT / 'prereg_hash_v5.json'
    if not f.exists():
        raise SystemExit('No prereg_hash_v5.json: the v5 protocol is not frozen; evaluation seeds refused.')
    rec = json.loads(f.read_text())
    if rec.get('status') != 'FROZEN':
        raise SystemExit(f"prereg status is {rec.get('status')!r}, not 'FROZEN'; evaluation seeds refused.")
    bad = {k: (rec['files'].get(k), sha(ROOT / k)) for k in FROZEN_FILES if rec['files'].get(k) != sha(ROOT / k)}
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED after pre-registration: {bad}')
    return rec


def useed(seed: int, phase: str, cid: str) -> int:
    return int(hashlib.sha256(f'{TAG}|{seed}|{phase}|{cid}'.encode()).hexdigest()[:8], 16)


def pool() -> list[dict]:
    t = np.arange(0, 3.201, .04)
    return [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': t, 'u': command(t, f, a), 'q0': 1503.,
             'human_approved': True} for f in ('step', 'sine', 'triangle', 'pulse') for a in (60, 110, 160)]


def oracle(cond, seed: int, phase: str, family: str, amp: float) -> dict:
    return generate_v4(cond, family, amp, seed=useed(seed, phase, f'{family}_{int(amp)}'))


def rmse(theta, data) -> float:
    return float(np.mean([metrics_deg(M.predict(z, theta), z['q'])['rmse_deg'] for z in data]))


def _wquant(x: np.ndarray, w: np.ndarray, q) -> np.ndarray:
    o = np.argsort(x)
    c = np.cumsum(w[o])
    return np.interp(q, c / c[-1], x[o])


def posterior_diagnostics(fit: M.M2Fit, trials: list[dict], truth, seed: int,
                          method: str | None = None) -> dict:
    """Budget-0 posterior check. Uses the SAME SNIS stream as the arms at iteration 0.
    Truth is used ONLY here (diagnostic output), never passed to a deployable selector."""
    post = P.posterior(trials, fit, stable_rng('v5is', seed, PHASE_SEL, 0), method)
    z, u = P.crn_draws(seed, 'v5_cover', 0, k=COVER_DRAWS)
    lap = np.array([p for _, p in P.gaussian_arm_samples(fit, z, u, center='map', width='laplace')])
    out = {'snis_ess_b0': post.ess, 'snis_stage1_ess_b0': post.stage1_ess, 'snis_retried_b0': post.retried, 'map_delay': int(fit.theta[1]),
           'snis_delay_mode': max(post.delay_probs().items(), key=lambda kv: kv[1])[0]}
    names = ('logtau', 'deadzone', 'lograte')
    tphi = M.theta_to_phi(truth) if truth is not None else None
    for j, nm in enumerate(names):
        llo, lhi = np.quantile(lap[:, j], [0.025, 0.975])
        slo, shi = _wquant(post.phis[:, j], post.weights, [0.025, 0.975])
        out.update({f'map_{nm}': float(M.theta_to_phi(fit.theta)[j]), f'snis_mean_{nm}': float(post.mean[j]),
                    f'lap_sd_{nm}': float(lap[:, j].std()), f'snis_sd_{nm}': float(np.sqrt(post.cov[j, j])),
                    f'lap_lo_{nm}': float(llo), f'lap_hi_{nm}': float(lhi),
                    f'snis_lo_{nm}': float(slo), f'snis_hi_{nm}': float(shi)})
        if tphi is not None:
            out.update({f'true_{nm}': float(tphi[j]),
                        f'lap_cover_{nm}': int(llo <= tphi[j] <= lhi),
                        f'snis_cover_{nm}': int(slo <= tphi[j] <= shi)})
    if truth is not None:
        out['true_delay'] = int(truth[1])
        out['snis_p_true_delay'] = float(post.delay_probs().get(int(truth[1]), 0.0))
    return out


def lap_sd(fit: M.M2Fit) -> float:
    d = int(fit.theta[1])
    return float(np.sqrt(fit.laplace[d][1][2, 2])) if d in fit.laplace else float('nan')


def choose(arm: str, cands, fit, hist, used, step, seed, truth, first_oracle_id, method=None):
    if arm in ('eig_v4', 'uncertainty', 'max_step', 'max_amplitude'):
        meth = 'eig' if arm == 'eig_v4' else arm
        return select_v4(cands, fit, used, method=meth, iteration=step, seed=seed, phase=PHASE_SEL)[0], {}
    if arm in P.DEPLOYABLE_EIG_ARMS:
        kw = {} if method is None else {'snis_method': method}
        c, info = P.select_eig_arm(arm, cands, fit, hist, used, seed=seed, phase=PHASE_SEL, iteration=step, **kw)
        return c, {k: info[k] for k in info if k.startswith('snis_')}
    if arm == 'oracle_center':
        return P.select_oracle_center(cands, fit, used, truth, seed=seed, phase=PHASE_SEL, iteration=step), {}
    if arm == 'oracle_first':
        if step == 0:
            return next(c for c in cands if c['id'] == first_oracle_id), {}
        return select_v4(cands, fit, used, method='eig', iteration=step, seed=seed, phase=PHASE_SEL)[0], {}
    raise ValueError(arm)


def run_cell(args: tuple) -> dict:
    cname, seed = args[0], args[1]
    method = args[2] if len(args) > 2 else None        # dev-only override; None = pre-registered
    cond = CONDITIONS[cname]
    truth = cond.m2_truth
    cands = pool()
    d0 = [oracle(cond, seed, 'init', 'step', 70)]
    test = [oracle(cond, seed, 'test', f, a) for f, a in TEST_SPEC]
    val = [oracle(cond, seed, 'oracle_val', f, a) for f, a in VAL_SPEC]
    trial = {c['id']: oracle(cond, seed, 'cand', c['family'], c['amp']) for c in cands}
    t0 = time.time()
    fit0 = M.fit_m2_v3(d0)
    floor_fit = M.fit_m2_v3(d0 + [trial[c['id']] for c in cands])
    one = []
    for c in cands:
        f1 = M.fit_m2_v3(d0 + [trial[c['id']]])
        one.append({'seed': seed, 'condition': cname, 'candidate_id': c['id'],
                    'test_rmse_deg': rmse(f1.theta, test), 'val_rmse_deg': rmse(f1.theta, val)})
    first_oracle_id = min(one, key=lambda r: (r['val_rmse_deg'], r['candidate_id']))['candidate_id']
    diag = {'seed': seed, 'condition': cname, 'm2_class': truth is not None,
            **posterior_diagnostics(fit0, d0, truth, seed, method)}
    base = {'seed': seed, 'condition': cname, 'floor_rmse_deg': rmse(floor_fit.theta, test)}
    rows = []
    for arm in ARMS:
        if arm == 'oracle_center' and truth is None:
            continue
        hist, used, fit = list(d0), [], fit0
        rows.append({**base, 'arm': arm, 'budget': 0, 'candidate_id': '', 'heldout_rmse_deg': rmse(fit.theta, test),
                     'theta': json.dumps(fit.theta), 'sigma_hat': fit.sigma})
        for step in range(BUDGET):
            prop, info = choose(arm, cands, fit, hist, used, step, seed, truth, first_oracle_id, method)
            hist.append(trial[prop['id']])
            used.append(prop)
            fit = M.fit_m2_v3(hist)
            rows.append({**base, 'arm': arm, 'budget': step + 1, 'candidate_id': prop['id'],
                         'heldout_rmse_deg': rmse(fit.theta, test), 'theta': json.dumps(fit.theta),
                         'sigma_hat': fit.sigma, 'lap_sd_lograte_mapdelay': lap_sd(fit), **info})
    return {'cell': (cname, seed), 'rows': rows, 'one_step': one, 'diag': diag, 'elapsed_s': time.time() - t0}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', default='4000-4059')
    ap.add_argument('--workers', type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument('--dev', action='store_true', help='dev seeds (>=5000) only; no freeze check')
    ap.add_argument('--conditions', default='all')
    ap.add_argument('--dev-tag', default='', help='dev only: output folder dev_smoke_<tag>')
    ap.add_argument('--snis-method', default=None, choices=('defensive', 'adaptive1', 'adaptive2'),
                    help='dev only: override the pre-registered SNIS method for comparison')
    a = ap.parse_args()
    if not a.dev and (a.dev_tag or a.snis_method):
        raise SystemExit('--dev-tag/--snis-method are dev-only; evaluation uses the pre-registered method')
    lo, hi = map(int, a.seeds.split('-'))
    seeds = list(range(lo, hi + 1))
    if a.dev:
        if min(seeds) < DEV_MIN:
            raise SystemExit('--dev is only for seeds >= 5000')
        out, freeze = OUT / ('dev_smoke' + (f'_{a.dev_tag}' if a.dev_tag else '')), None
    else:
        if not set(seeds) <= set(EVAL_SEEDS):
            raise SystemExit('confirmatory seeds are 4000-4059')
        freeze = verify_freeze()
        out = OUT / 'confirmatory'
    conds = list(CONDITIONS) if a.conditions == 'all' else a.conditions.split(',')
    parts = out / 'parts'
    parts.mkdir(parents=True, exist_ok=True)
    todo = [(c, s) for s in seeds for c in conds if not (parts / f'{c}__{s}.json').exists()]
    print(f'{len(todo)} cells to run ({len(conds) * len(seeds) - len(todo)} already done)', flush=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        futs = [ex.submit(run_cell, (*x, a.snis_method)) for x in todo]
        for i, f in enumerate(as_completed(futs), 1):
            r = f.result()
            c, s = r['cell']
            (parts / f'{c}__{s}.json').write_text(json.dumps(
                {'rows': r['rows'], 'one_step': r['one_step'], 'diag': r['diag'], 'elapsed_s': r['elapsed_s']}))
            if i % 6 == 0 or i == len(todo):
                print(f'{i}/{len(todo)} cells, {time.time() - t0:.0f} s', flush=True)
    rows, one, diag, el = [], [], [], []
    for c in conds:
        for s in seeds:
            r = json.loads((parts / f'{c}__{s}.json').read_text())
            rows += r['rows']
            one += r['one_step']
            diag.append(r['diag'])
            el.append(r['elapsed_s'])
    df, one_df, diag_df = pd.DataFrame(rows), pd.DataFrame(one), pd.DataFrame(diag)
    status = 'DEV_SMOKE' if a.dev else 'CONFIRMATORY_PREREGISTERED_v5'
    for d in (df, one_df, diag_df):
        d['provenance'] = 'OFFLINE_SYNTHETIC'
        d['status'] = status
    picks = df[df.budget > 0]
    assert picks.groupby(['seed', 'condition', 'arm']).candidate_id.nunique().eq(BUDGET).all()
    assert df[df.budget.eq(0)].groupby(['seed', 'condition']).heldout_rmse_deg.nunique().eq(1).all()
    assert df.groupby(['seed', 'condition']).floor_rmse_deg.nunique().eq(1).all()
    snis = picks[picks.arm.isin([x for x in P.DEPLOYABLE_EIG_ARMS if x != 'eig_LL'])]
    df.to_csv(out / 'curves_PER_SEED_SYNTHETIC.csv', index=False)
    one_df.to_csv(out / 'one_step_table_SYNTHETIC.csv', index=False)
    diag_df.to_csv(out / 'posterior_diagnostics_b0_SYNTHETIC.csv', index=False)
    meta = {'label': 'OFFLINE_SYNTHETIC; not MAX-E1 measurements', 'tag': TAG, 'seeds': [lo, hi],
            'conditions': conds, 'arms': list(ARMS), 'budget': BUDGET, 'workers': a.workers,
            'elapsed_s_this_invocation': round(time.time() - t0, 1),
            'cell_elapsed_s': {'median': float(np.median(el)), 'max': float(np.max(el))},
            'fairness_assertions_passed': True,
            'n_nonfinite_rmse': int((~np.isfinite(df.heldout_rmse_deg)).sum()),
            'snis_steps': int(len(snis)), 'snis_low_ess_frac': float(snis.snis_low_ess.mean()) if len(snis) else None,
            'snis_ess_min': float(snis.snis_ess.min()) if len(snis) else None,
            'snis_method': a.snis_method or P.SNIS_METHOD,
            'environment': environment(), 'freeze_record': freeze}
    (out / f'run_metadata_seeds_{lo}-{hi}.json').write_text(json.dumps(meta, indent=2, default=str) + '\n')
    print(json.dumps({k: v for k, v in meta.items() if k != 'freeze_record'}, default=str))


if __name__ == '__main__':
    main()
