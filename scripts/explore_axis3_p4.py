"""Phase 4 EXPLORATORY (not pre-registered): do the ID-1 models describe ID 3 (left shoulder, forward/backward)?
Written 2026-12-12 by Claude Code (AI).  Reads data/real/axis3_incoming (REAL, 2026-12-12, 5 runs, ID 3).

* Models M1/M2/M2a/M2b with the FIXED parameters of results/run_real_v2/real_v2_report.json (fitted on ID 1).
* ID 3 is mirrored (backward = +ticks; ID 1: backward = -ticks), so each recording is evaluated twice:
  'raw' (as recorded) and 'mirrored' (u, q -> -u, -q, i.e. backward = -ticks as on ID 1).
* Error window: the whole run (these runs have no pre-positioning segment).
* Holds: q - u at the end of every constant-command segment >= 0.6 s after a change, by body direction
  (backward / forward).
Label: REAL_HARDWARE data, EXPLORATORY analysis; n = 5 recordings, one session; not evidence of cross-joint transfer.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.models import DEG_PER_TICK  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

spec = importlib.util.spec_from_file_location('analyze_c4r', ROOT / 'scripts' / 'analyze_c4r.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

DATA = ROOT / 'data' / 'real' / 'axis3_incoming'
OUT = ROOT / 'results' / 'run_p4_axis3_explore_2026-12-12'
BACKWARD = +1


def holds(z) -> list:
    t, u, q = z['t'], z['u'], z['q']
    ch = np.r_[0, np.where(np.diff(u) != 0)[0] + 1, len(u)]
    rows = []
    for a, b in zip(ch[:-1], ch[1:]):
        if a == 0 or t[b - 1] - t[a] < 0.6:
            continue
        step = u[a] - u[a - 1]
        rows.append({'direction': 'backward' if np.sign(step) == BACKWARD else 'forward', 'jump': float(step),
                     'err_ticks': float(q[b - 1] - u[b - 1]),
                     'shortfall_ticks': float(-(q[b - 1] - u[b - 1]) * np.sign(step))})
    return rows


def main() -> None:
    params = json.loads(A.PARAMS.read_text(encoding='utf-8'))['fits']
    pred = A.predictors(params)
    rep = {'label': 'REAL_HARDWARE data (ID 3); EXPLORATORY analysis, not pre-registered',
           'params_source': str(A.PARAMS.relative_to(ROOT)), 'recordings': {}, 'holds': []}
    for p in sorted(DATA.glob('axis3_*.csv')):
        name = p.name.split('_axis3_')[0].replace('axis3_', '')
        try:
            z = load_gate2_trial(p)
        except ValueError as exc:               # same exclusion rules as the frozen loader
            rep.setdefault('excluded', []).append({'file': p.name, 'reason': str(exc)})
            continue
        entry = {'n_valid': int(z['n_valid'])}
        for view in ('raw', 'mirrored'):
            zz = dict(z) if view == 'raw' else {**z, 'u': -np.asarray(z['u'], float), 'q': -np.asarray(z['q'], float)}
            entry[view] = {}
            for m in A.MODELS:
                e = (np.asarray(pred[m](zz), float) - zz['q']) * DEG_PER_TICK
                entry[view][m] = float(np.sqrt(np.mean(e * e)))
        rep['recordings'][name] = entry
        for h in holds(z):
            rep['holds'].append({'recording': name, **h})
    print('excluded', rep.get('excluded'))
    moving = [k for k in rep['recordings'] if k != 'A3_hold5']
    rep['mean_rmse_deg_moving_runs'] = {v: {m: float(np.mean([rep['recordings'][k][v][m] for k in moving]))
                                            for m in A.MODELS} for v in ('raw', 'mirrored')}
    by = {d: [h['shortfall_ticks'] for h in rep['holds'] if h['direction'] == d] for d in ('backward', 'forward')}
    rep['shortfall_by_body_direction'] = {d: {'n': len(v), 'mean_ticks': float(np.mean(v)) if v else None,
                                              'values': v} for d, v in by.items()}
    rep['id1_reference'] = {'C4_mean_down_err_ticks(backward on ID 1)': 8.53, 'C4_mean_up_err_ticks(forward)': 0.93,
                            'note': 'ID 1 err = q - u; down = backward on ID 1, so +8.5 = stopped 8.5 ticks short'}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'p4_axis3.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    for k, v in rep['recordings'].items():
        print(k, {view: {m: round(x, 3) for m, x in v[view].items()} for view in ('raw', 'mirrored')})
    print('mean (moving runs)', json.dumps(rep['mean_rmse_deg_moving_runs'], default=lambda x: round(x, 3)))
    print('shortfall', {d: (x['n'], None if x['mean_ticks'] is None else round(x['mean_ticks'], 2))
                        for d, x in rep['shortfall_by_body_direction'].items()})


if __name__ == '__main__':
    main()
