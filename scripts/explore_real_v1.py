"""EXPLORATORY analyses of REAL-v1 (PREREGISTRATION_REAL_v1 section 5).  Hypothesis-generating only.

Written 2026-12-11 by Claude Code (AI), after the confirmatory run (results/run_2026-12-11_real_v1).  Uses the same
trial selection as the confirmatory script (hash-verified, Amendment 1), never modifies data or frozen code.
  E1 steady-state error after command changes, by direction (descriptive)
  E2 direction-dependent M2 variants (M2a asymmetric deadzone, M2b deadzone+bias) vs M2 on C2
  E3 sigma floor and delay identifiability of the M2 fit on D0+C1
  E4 leave-one-family-out within C1 (M1, M2, M2a)
  E5 C1-vs-C2 repeatability of the same command (a floor for any model's prediction error)
Output: results/run_2026-12-11_real_v1_exploratory/ (refuses to overwrite).
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.m2_asym import fit_asym, rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, fit_m1, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

_spec = importlib.util.spec_from_file_location('analyze_real_v1', ROOT / 'scripts' / 'analyze_real_v1.py')
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)
OUT = ROOT / 'results' / 'run_2026-12-11_real_v1_exploratory'
FAMS = ('step', 'sine', 'triangle', 'pulse')


def rmse_deg(pred, q) -> float:
    e = (np.asarray(pred) - np.asarray(q)) * DEG_PER_TICK
    return float(np.sqrt(np.mean(e * e)))


def load_sets():
    h = A.verify()
    d0 = [load_gate2_trial(A.DATA / A.D0_NAME)]
    frozen = [A.DATA / f for f in h['files']['C1'] if f.endswith('.csv')]
    rerec = sorted(A.C1_RERECORD.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv'))
    c1, _ = A.pick_c2(frozen + rerec, None)
    after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    c2, _ = A.pick_c2(sorted(A.DATA.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after)
    return d0, c1, c2


def steady_state(trials: list, min_hold: float = 0.6) -> list:
    """For every constant-command segment of >= min_hold s that follows a command change, q - u at its end."""
    rows = []
    for tr in trials:
        t, u, q = tr['t'], tr['u'], tr['q']
        ch = np.r_[0, np.where(np.diff(u) != 0)[0] + 1, len(u)]
        for a, b in zip(ch[:-1], ch[1:]):
            if a == 0 or t[b - 1] - t[a] < min_hold:
                continue
            rows.append({'trial': tr['id'], 'direction': 'up' if u[a] > u[a - 1] else 'down',
                         'jump': float(u[a] - u[a - 1]), 'err_ticks': float(q[b - 1] - u[b - 1]),
                         'hold_s': float(t[b - 1] - t[a])})
    return rows


def summarize_ss(rows: list) -> dict:
    out = {}
    for d in ('up', 'down'):
        e = np.array([r['err_ticks'] for r in rows if r['direction'] == d])
        if len(e):
            out[d] = {'n': int(len(e)), 'mean': float(e.mean()), 'median': float(np.median(e)),
                      'min': float(e.min()), 'max': float(e.max())}
    return out


def paired(a: dict, b: dict, ids: list, seed: int = 20261211) -> dict:
    d = np.array([a[i] - b[i] for i in ids])
    rng = np.random.default_rng(seed)
    boot = d[rng.integers(0, len(d), (10_000, len(d)))].mean(axis=1)
    return {'mean_deg': float(d.mean()), 'ci95': [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
            'n_first_better': int((d < 0).sum()), 'n': int(len(d))}


def starts_a(th):
    return [[math.log(th[0]), th[2], th[2], math.log(th[3])], [math.log(0.05), 1.0, 7.0, math.log(469.0)],
            [math.log(0.2), 5.0, 5.0, math.log(1000.0)]]


def starts_b(th):
    return [[math.log(th[0]), th[2], math.log(th[3]), 0.0], [math.log(0.05), 4.0, math.log(469.0), -3.0],
            [math.log(0.05), 4.0, math.log(469.0), 3.0]]


def predictors(train: list) -> tuple[dict, dict]:
    th1 = fit_m1(train)
    f2 = M.fit_m2_v3(train)
    fa = fit_asym(train, 'M2a', starts_a(f2.theta))
    fb = fit_asym(train, 'M2b', starts_b(f2.theta))
    pred = {'M1': lambda z: rollout(z['t'], z['u'], z['q'][0], 'M1', th1),
            'M2': lambda z: M.predict(z, f2.theta),
            'M2a': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], fa.theta),
            'M2b': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], fb.theta)}
    info = {'M1': {'theta': th1}, 'M2': {'theta': f2.theta, 'sigma': f2.sigma},
            'M2a': {'theta': fa.theta, 'sigma': fa.sigma, 'sse_by_delay': fa.per_delay},
            'M2b': {'theta': fb.theta, 'sigma': fb.sigma, 'sse_by_delay': fb.per_delay}}
    return pred, info


def main() -> None:
    if OUT.exists():
        raise SystemExit(f'{OUT} exists; not overwriting')
    d0, c1, c2 = load_sets()
    ids = A.POOL_IDS
    train = d0 + [c1[i] for i in ids]
    rep = {'label': 'EXPLORATORY (REAL_HARDWARE_COMMANDED_SINGLE_JOINT); hypothesis-generating, not confirmatory',
           'run_at': datetime.now().isoformat(timespec='seconds')}

    ss = {'D0': steady_state(d0), 'C1': steady_state([c1[i] for i in ids]), 'C2': steady_state([c2[i] for i in ids])}
    rep['E1_steady_state_ticks'] = {k: summarize_ss(v) for k, v in ss.items()}
    rep['E1_rows'] = ss

    pred, info = predictors(train)
    per = {m: {i: rmse_deg(pred[m](c2[i]), c2[i]['q']) for i in ids} for m in pred}
    rep['E2_fits_on_D0_C1'] = info
    rep['E2_C2_rmse_deg_per_trial'] = per
    rep['E2_C2_mean_rmse_deg'] = {m: float(np.mean(list(v.values()))) for m, v in per.items()}
    rep['E2_paired'] = {'M2a_minus_M2': paired(per['M2a'], per['M2'], ids),
                        'M2b_minus_M2': paired(per['M2b'], per['M2'], ids),
                        'M2a_minus_M2b': paired(per['M2a'], per['M2b'], ids)}
    res = {m: np.concatenate([pred[m](c2[i]) - c2[i]['q'] for i in ids]) for m in ('M2', 'M2a', 'M2b')}
    rep['E2_C2_residual_ticks'] = {m: {'mean': float(r.mean()), 'sd': float(r.std())} for m, r in res.items()}

    f2 = M.fit_m2_v3(train)
    f03 = M.fit_m2_v3(train, sigma=0.3)
    rep['E3'] = {'sigma_hat_ticks': f2.sigma, 'sigma_floor': M.SIGMA_FLOOR,
                 'floor_active': bool(f2.sigma <= M.SIGMA_FLOOR + 1e-12),
                 'delay_weights': f2.delay_weights, 'objective_by_delay': {d: v[0] for d, v in f2.per_delay.items()},
                 'theta_sigma_hat': f2.theta, 'theta_sigma_fixed_0.3': f03.theta,
                 'delay_weights_sigma_fixed_0.3': f03.delay_weights,
                 'note': 'delay is in samples (median dt about 47 ms; PC clock resolution 15.6 ms)'}

    lofo = {}
    for fam in FAMS:
        held = [i for i in ids if i.startswith(fam + '_')]
        tr = d0 + [c1[i] for i in ids if i not in held]
        th1 = fit_m1(tr)
        f = M.fit_m2_v3(tr)
        fa = fit_asym(tr, 'M2a', starts_a(f.theta))
        lofo[fam] = {
            'M1': float(np.mean([rmse_deg(rollout(c1[i]['t'], c1[i]['u'], c1[i]['q'][0], 'M1', th1), c1[i]['q'])
                                 for i in held])),
            'M2': float(np.mean([rmse_deg(M.predict(c1[i], f.theta), c1[i]['q']) for i in held])),
            'M2a': float(np.mean([rmse_deg(rollout_asym(c1[i]['t'], c1[i]['u'], c1[i]['q'][0], fa.theta), c1[i]['q'])
                                  for i in held])),
            'theta_M2': f.theta, 'theta_M2a': fa.theta}
    rep['E4_lofo_C1_mean_rmse_deg'] = lofo

    rpt = {}
    for i in ids:
        a, b = c1[i], c2[i]
        tg = a['t'][a['t'] <= min(a['t'][-1], b['t'][-1])]
        qa = a['q'][:len(tg)] - a['q'][0]
        qb = np.interp(tg, b['t'], b['q'] - b['q'][0])
        rpt[i] = {'rmse_deg_relative_response': rmse_deg(qa, qb), 'start_C1': float(a['q'][0]),
                  'start_C2': float(b['q'][0])}
    rep['E5_repeatability'] = rpt
    rep['E5_mean_rmse_deg'] = float(np.mean([v['rmse_deg_relative_response'] for v in rpt.values()]))

    OUT.mkdir(parents=True)
    (OUT / 'exploratory_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({'E1': rep['E1_steady_state_ticks'], 'E2_mean': rep['E2_C2_mean_rmse_deg'],
                      'E2_paired': rep['E2_paired'], 'E5_mean': rep['E5_mean_rmse_deg']}, indent=2, default=float))


if __name__ == '__main__':
    main()
