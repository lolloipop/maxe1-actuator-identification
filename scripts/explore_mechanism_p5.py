"""Phase 5 EXPLORATORY look at the direction-dependent settling error in the existing REAL data (no new data).

Written 2026-12-11 by Claude Code (AI).  Offline only.  Not pre-registered; hypothesis-generating only.
Present PWM / Present Load are the servo's reported duty / load registers: they are NOT measured torque, current or
energy, and correlations here do not establish a cause.
Holds: same definition as explore_real_v1.steady_state (constant command >= 0.6 s after a change), on the 37 used
recordings (D0, C1, C2, C3).  Output: results/run_p5_explore_2026-12-11/p5_holds.json and .csv
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

OUT = ROOT / 'results' / 'run_p5_explore_2026-12-11'


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def main() -> None:
    V1, V2 = _mod('analyze_real_v1'), _mod('analyze_real_v2')
    h2 = V2.verify()
    paths = V2.training_files()
    after2 = h2['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    _, c3log = V2.pick_c3(sorted(V2.C3_DIR.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after2)
    paths += [V2.C3_DIR / e['file'] for e in c3log if 'used_for' in e]
    rows = []
    for p in paths:
        z = load_gate2_trial(p)
        df = pd.read_csv(p, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        ok = df[df.status == 'ok']
        pwm = ok.present_pwm_raw.astype(float).to_numpy()
        load = ok.present_load_raw.astype(float).to_numpy()
        vel = ok.present_velocity_raw.astype(float).to_numpy()
        stamp = p.name.split('_axis1_')[1][:15]
        s = 'C3' if p.parent.name == 'c3' else ('D0' if p.name == V1.D0_NAME else
                                                ('C1' if p.parent.name == 'c1_rerecord' or stamp < '20261211_140000'
                                                 else 'C2'))
        t, u, q = z['t'], z['u'], z['q']
        ch = np.r_[0, np.where(np.diff(u) != 0)[0] + 1, len(u)]
        for a, b in zip(ch[:-1], ch[1:]):
            if a == 0 or t[b - 1] - t[a] < 0.6:
                continue
            seg = slice(a, b)
            rows.append({'set': s, 'recording': p.name, 'command': z['id'],
                         'direction': 'up' if u[a] > u[a - 1] else 'down', 'jump_ticks': float(u[a] - u[a - 1]),
                         'target_ticks': float(u[b - 1]), 'start_ticks': float(q[0]), 'hold_s': float(t[b - 1] - t[a]),
                         'err_ticks': float(q[b - 1] - u[b - 1]),
                         'pwm_end_raw': float(pwm[b - 1]), 'pwm_mean_last_0p3s_raw': float(pwm[seg][t[seg] >= t[b - 1] - 0.3].mean()),
                         'load_end_raw': float(load[b - 1]), 'vel_end_raw': float(vel[b - 1]),
                         'max_abs_pwm_in_move_raw': float(np.max(np.abs(pwm[max(a - 1, 0):min(a + 10, b)])))})
    d = pd.DataFrame(rows)

    def corr(x, y):
        return float(np.corrcoef(x, y)[0, 1]) if len(x) > 2 and np.std(x) > 0 and np.std(y) > 0 else None

    summ = {'label': 'EXPLORATORY (not pre-registered); Present PWM/Load are register values, not torque/current',
            'n_holds': int(len(d)), 'n_recordings': int(d.recording.nunique())}
    for dirn, g in d.groupby('direction'):
        summ[dirn] = {'n': int(len(g)), 'err_mean_ticks': float(g.err_ticks.mean()), 'err_sd_ticks': float(g.err_ticks.std()),
                      'corr_err_target': corr(g.target_ticks, g.err_ticks),
                      'corr_err_abs_jump': corr(g.jump_ticks.abs(), g.err_ticks),
                      'corr_err_pwm_end': corr(g.pwm_end_raw, g.err_ticks),
                      'pwm_end_mean_raw': float(g.pwm_end_raw.mean()), 'load_end_mean_raw': float(g.load_end_raw.mean()),
                      'vel_end_nonzero_fraction': float((g.vel_end_raw != 0).mean()),
                      'err_by_abs_jump': {str(int(k)): float(v) for k, v in g.groupby(g.jump_ticks.abs()).err_ticks.mean().items()},
                      'err_by_set': {k: float(v) for k, v in g.groupby('set').err_ticks.mean().items()}}
    k, b = np.polyfit(d.err_ticks, d.pwm_end_raw, 1)
    summ['pwm_end_vs_settling_error'] = {
        'slope_pwm_units_per_tick': float(k), 'intercept': float(b),
        'max_abs_residual': float(np.max(np.abs(d.pwm_end_raw - (k * d.err_ticks + b)))),
        'reading': 'At standstill Present PWM = slope x (q - u) exactly: the servo behaves as a proportional position '
                   'controller at rest (no integral action visible), so the settling error equals the holding PWM divided '
                   'by |slope|.  PWM is therefore a re-expression of the error, not independent evidence about its cause.  '
                   'The Position P/I gain registers were not read (a read-only check could confirm them).',
        'implication': 'The joint needs about -38 PWM units to hold after downward moves and about 0 after upward moves. '
                       'A load that depends only on position (e.g. gravity at a fixed posture) would need the same holding '
                       'effort from either side; a direction-dependent effort is what hysteresis-type effects (friction, '
                       'backlash) would produce.  Not tested: a hypothesis for C4 stair_mixed and a posture change.'}
    summ['pwm_end_vs_direction_note'] = ('If the held position needs a sustained PWM in one direction only (e.g. against '
                                         'gravity), pwm_end should differ in sign/magnitude between directions; this is a '
                                         'descriptive check, not a test of the cause.')
    OUT.mkdir(parents=True, exist_ok=True)
    d.to_csv(OUT / 'p5_holds.csv', index=False)
    (OUT / 'p5_holds.json').write_text(json.dumps(summ, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps(summ, indent=2, default=float))


if __name__ == '__main__':
    main()
