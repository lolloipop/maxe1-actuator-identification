"""Phase 7 EXPLORATORY / POST-HOC (not pre-registered): does re-calibrating on new data help?
Written 2026-12-12 by Claude Code (AI), AFTER the confirmatory C4/R analysis (results/run_c4r/) was run once.
Reads the C4/R recordings exactly as the frozen loader does (same exclusions, first valid recording per key).
Never modifies frozen files; writes only results/run_p7_explore_2026-12-12/.

A. Cross-session re-calibration: fit M2, M2a, M2b on one session's 17 recordings (same fitting code and starts as
   REAL-v2), predict the other session; compare with the fixed parameters fitted on the 12/11 REAL-v1 training set.
B. Online bias adaptation inside a session (M2b form, fixed tau/delay/dead-zone/rate): before run k the bias is
   the fixed bias + the mean of the per-run optimal bias offsets of runs 1..k-1 (fitted after each run).
Label: REAL_HARDWARE data, EXPLORATORY_POSTHOC analysis.  Not evidence of autonomous self-calibration.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import minimize_scalar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.m2_asym import fit_asym, rollout_asym  # noqa: E402

OUT = ROOT / 'results' / 'run_p7_explore_2026-12-12'


def _mod(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


A = _mod('analyze_c4r')
EX = _mod('explore_real_v1')


def load_used() -> dict:
    h = A.verify()
    after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    out = {}
    for s in A.SESSIONS:
        trials, _ = A.load_session(A.DATA / s, after)
        seen, used = set(), []
        for z in sorted(trials, key=lambda z: z['stamp']):
            key = (z['command'], z['repeat'])
            if key not in seen:
                seen.add(key)
                used.append(z)
        out[s] = used
    return out


def rmse_w(pred, z) -> float:
    return A.window_metrics(pred, z)['rmse']


def fit_all(train: list) -> dict:
    f2 = M.fit_m2_v3(train)
    fb = fit_asym(train, 'M2b', EX.starts_b(f2.theta))
    fa = fit_asym(train, 'M2a', EX.starts_a(f2.theta))
    return {'M2': list(f2.theta), 'M2a': list(fa.theta), 'M2b': list(fb.theta)}


def predict(model: str, theta, z):
    if model == 'M2':
        return M.predict(z, theta)
    return rollout_asym(z['t'], z['u'], z['q'][0], theta)


def cross_session(sess: dict, fixed: dict) -> dict:
    res = {}
    for train_s, test_s in (('S1', 'S2'), ('S2', 'S1')):
        t0 = time.time()
        fits = fit_all(sess[train_s])
        block = {'fit_seconds': round(time.time() - t0, 1), 'refit_theta': fits, 'models': {}}
        for m in ('M2', 'M2a', 'M2b'):
            fx = [rmse_w(predict(m, fixed[m], z), z) for z in sess[test_s]]
            rf = [rmse_w(predict(m, fits[m], z), z) for z in sess[test_s]]
            d = np.array(rf) - np.array(fx)
            block['models'][m] = {'fixed_mean_rmse_deg': float(np.mean(fx)), 'refit_mean_rmse_deg': float(np.mean(rf)),
                                  'mean_diff_deg': float(d.mean()), 'n_refit_better': int((d < 0).sum()),
                                  'n': len(d)}
        res[f'train_{train_s}_test_{test_s}'] = block
        print(train_s, '->', test_s, json.dumps(block['models'], default=float), flush=True)
    return res


def best_bias_offset(theta, z) -> float:
    def f(db):
        th = list(theta)
        th[5] = theta[5] + db
        y = rollout_asym(z['t'], z['u'], z['q'][0], th)
        return float(np.sum((y - z['q']) ** 2))
    return float(minimize_scalar(f, bounds=(-20, 20), method='bounded', options={'xatol': 0.01}).x)


def online_bias(sess: dict, fixed_b: list) -> dict:
    res = {}
    for s, runs in sess.items():
        runs = sorted(runs, key=lambda z: z['stamp'])
        offsets, rows = [], []
        for z in runs:
            db = float(np.mean(offsets)) if offsets else 0.0
            th = list(fixed_b)
            th[5] = fixed_b[5] + db
            r_fixed = rmse_w(predict('M2b', fixed_b, z), z)
            r_adapt = rmse_w(predict('M2b', th, z), z)
            rows.append({'file': z['file'], 'command': z['command'], 'bias_offset_used': db,
                         'rmse_fixed_deg': r_fixed, 'rmse_adapted_deg': r_adapt})
            offsets.append(best_bias_offset(fixed_b, z))
        d = np.array([r['rmse_adapted_deg'] - r['rmse_fixed_deg'] for r in rows[1:]])
        res[s] = {'runs': rows, 'per_run_best_offsets': offsets,
                  'mean_diff_deg_excl_first': float(d.mean()), 'n_adapted_better': int((d < 0).sum()), 'n': len(d)}
        print(s, 'online bias: mean diff', round(float(d.mean()), 4), 'better', int((d < 0).sum()), '/', len(d),
              'offsets', [round(o, 2) for o in offsets], flush=True)
    return res


def main() -> None:
    params = json.loads(A.PARAMS.read_text(encoding='utf-8'))['fits']
    fixed = {'M2': params['M2']['theta'], 'M2a': params['M2a']['theta'], 'M2b': params['M2b']['theta']}
    sess = load_used()
    print({s: len(v) for s, v in sess.items()}, flush=True)
    rep = {'label': 'REAL_HARDWARE data; EXPLORATORY_POSTHOC analysis (not pre-registered)',
           'note': 'Run after the one confirmatory C4/R analysis. Not evidence of autonomous self-calibration.',
           'fixed_params_source': str(A.PARAMS.relative_to(ROOT)), 'fixed_theta': fixed,
           'n_used': {s: len(v) for s, v in sess.items()},
           'B_online_bias_M2b': online_bias(sess, fixed['M2b']),
           'A_cross_session_refit': cross_session(sess, fixed)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'p7_adaptation.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print('saved', OUT / 'p7_adaptation.json')


if __name__ == '__main__':
    main()
