"""Phase 9 OFFLINE analysis that informs the next hardware studies (EXPLORATORY_POSTHOC, no new data).

Written 2026-12-12 by Claude Code (AI).  Reads only existing REAL recordings and frozen result files; writes only
results/run_p9_offline_2026-12-12/.  Nothing here is confirmatory: every number is hypothesis-generating and is used to
design (and size) experiments that would have to be pre-registered and approved separately.

A  mechanism decomposition of the settling error under a working hypothesis H_GF
   (servo = proportional position controller at standstill, PWM = -5 (q - u) [p5]; plus a constant load G and a
   Coulomb friction band F, both expressed in ticks of controller error):
       shortfall after BACKWARD moves  s_b = (G + F) / Kp      shortfall after FORWARD moves  s_f = (F - G) / Kp
   => G/Kp = (s_b - s_f) / 2,  F/Kp = (s_b + s_f) / 2.   (ID 1: backward = down; ID 3: backward = up.)
   H_GF is a model, not an established cause; alternatives are listed with their predictions in the JSON.
B  position dependence of the settling error (ID 1, C1-C4 holds).
C  compensation: (i) empirical counterfactual on held-out holds (C3, C4) with offsets learned on D0+C1+C2 holds;
   (ii) model-plant simulation of raw / static bias / direction feed-forward / preview / M2b inversion on the C4 targets,
   evaluated on plants M2b, M2a and M2 (robustness to model error); (iii) time-shift counterfactual on C4 tracking.
D  sinusoidal frequency response (gain, phase lag) from existing sine recordings.
E  dataset tally (recordings, valid samples, duration) of the analysed REAL sets.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import compensation as C  # noqa: E402
from maxe1lab.c4_commands import C4_NAMES, COMMANDS  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

OUT = ROOT / 'results' / 'run_p9_offline_2026-12-12'
RNG = np.random.default_rng(20261212)
KP_PWM_PER_TICK = 5.0          # p5: Present PWM = -5.000 x (q - u) at standstill (max residual 1e-14)
RATE = 469.0                   # tick/s implied by Profile Velocity 30
BAND = (1150.0, 1800.0)


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cluster_boot(df: pd.DataFrame, stat, n: int = 2000) -> list:
    recs = df.recording.unique()
    groups = {r: df[df.recording == r] for r in recs}
    vals = []
    for _ in range(n):
        pick = RNG.choice(recs, len(recs), replace=True)
        v = stat(pd.concat([groups[r] for r in pick]))
        if np.isfinite(v):
            vals.append(v)
    return [float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))]


def decompose(df: pd.DataFrame) -> dict:
    """df: recording, body ('backward'/'forward'), shortfall (ticks)."""
    def sb(d):
        return d[d.body == 'backward'].shortfall.mean()

    def sf(d):
        return d[d.body == 'forward'].shortfall.mean()
    out = {'n_backward': int((df.body == 'backward').sum()), 'n_forward': int((df.body == 'forward').sum()),
           'n_recordings': int(df.recording.nunique()),
           's_backward_ticks': float(sb(df)), 's_forward_ticks': float(sf(df)),
           'G_over_Kp_ticks': float((sb(df) - sf(df)) / 2), 'F_over_Kp_ticks': float((sb(df) + sf(df)) / 2)}
    if out['n_recordings'] >= 3:
        out['G_over_Kp_CI95'] = cluster_boot(df, lambda d: (sb(d) - sf(d)) / 2)
        out['F_over_Kp_CI95'] = cluster_boot(df, lambda d: (sb(d) + sf(d)) / 2)
    out['G_pwm_units'] = out['G_over_Kp_ticks'] * KP_PWM_PER_TICK
    out['F_pwm_units'] = out['F_over_Kp_ticks'] * KP_PWM_PER_TICK
    return out


def id1_body(rows: pd.DataFrame) -> pd.DataFrame:
    """ID 1: backward = down (decreasing ticks).  shortfall = distance left to the target in the move direction."""
    d = rows.copy()
    d['body'] = np.where(d.direction == 'down', 'backward', 'forward')
    d['shortfall'] = np.where(d.direction == 'down', d.err_ticks, -d.err_ticks)
    return d


def main() -> None:
    V2, C4R = _mod('analyze_real_v2'), _mod('analyze_c4r')
    params = json.loads((ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json').read_text(encoding='utf-8'))['fits']
    th = {'M2': C.m2_as_asym(params['M2']['theta']), 'M2a': list(params['M2a']['theta']),
          'M2b': list(params['M2b']['theta'])}

    # ---------------- data
    p5 = pd.read_csv(ROOT / 'results' / 'run_p5_explore_2026-12-11' / 'p5_holds.csv')
    p5 = p5.rename(columns={'target_ticks': 'level_ticks'})
    h = C4R.verify()
    after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    c4 = []
    log = []
    for s in C4R.SESSIONS:
        tr, lg = C4R.load_session(C4R.DATA / s, after)
        c4 += tr
        log += lg
    seen, used = set(), []
    for z in sorted(c4, key=lambda z: z['stamp']):
        k = (z['session'], z['command'], z['repeat'])
        if k not in seen:
            seen.add(k)
            used.append(z)
    c4h = pd.DataFrame(C4R.holds(used))
    c4h['set'] = 'C4R-' + c4h.session
    p4 = json.loads((ROOT / 'results' / 'run_p4_axis3_explore_2026-12-12' / 'p4_axis3.json').read_text(encoding='utf-8'))
    id3 = pd.DataFrame(p4['holds']).rename(columns={'direction': 'body', 'shortfall_ticks': 'shortfall'})

    # ---------------- A: decomposition
    allh = pd.concat([p5[['set', 'recording', 'direction', 'err_ticks', 'level_ticks']],
                      c4h[['set', 'recording', 'direction', 'err_ticks', 'level_ticks']]], ignore_index=True)
    A = {}
    for name, sets in (('ID1_D0+C1+C2 (11 Dec)', ['D0', 'C1', 'C2']), ('ID1_C3 (11 Dec)', ['C3']),
                       ('ID1_C4R_S1 (12 Dec)', ['C4R-S1']), ('ID1_C4R_S2 (12 Dec)', ['C4R-S2']),
                       ('ID1_all', ['D0', 'C1', 'C2', 'C3', 'C4R-S1', 'C4R-S2'])):
        A[name] = decompose(id1_body(allh[allh.set.isin(sets)]))
    A['ID3_left_shoulder (12 Dec, exploratory, 4 recordings)'] = decompose(id3)
    g, f = A['ID1_all']['G_over_Kp_ticks'], A['ID1_all']['F_over_Kp_ticks']
    pred = {
        'model': 'H_GF: proportional controller at standstill + constant load G (opposing BACKWARD motion) + Coulomb '
                 'friction F; parameters from ID1_all.  Load and friction are in ticks of controller error; their '
                 'relation to torque was not measured.',
        'goal_pwm_sweep': {
            'H_GF': f'backward moves need |PWM| > (G+F)*5 = {5 * (g + f):.0f} units to reach the target band; with '
                    f'Goal PWM below that a backward step stalls before the target, while forward moves (load-assisted, '
                    f'need (F-G)*5 = {5 * (f - g):.0f}) are unaffected down to very low Goal PWM. For Goal PWM >= '
                    f'{5 * (g + f) + 5:.0f} the settling errors are unchanged (the 265 limit is not binding at rest).',
            'friction_only': f'symmetric threshold about F*5 = {5 * (g + f) / 2:.0f}-ish in both directions; errors '
                             'symmetric in sign.',
            'pwm_limit_cause': 'errors would shrink when Goal PWM is RAISED and grow when lowered even above the hold '
                               'requirement; H_GF predicts no change above the threshold.'},
        'position_p_gain_halved_640_to_320': {
            'H_GF': f'both shortfalls double: backward {2 * (g + f):.1f}, forward {2 * (f - g):.1f} ticks.',
            'not_controller_related': 'no change.'},
        'added_mass_on_forearm': 'H_GF: G grows by the added load; s_b and -s_f grow by the same amount, F unchanged. '
                                 'Sign tells whether the load opposes backward motion as inferred.',
        'posture_with_load_reversed': f'H_GF: shortfalls swap: backward {f - g:.1f}, forward {g + f:.1f} ticks. '
                                      'Friction-only or servo-internal causes: no swap.',
        'gravity_angle_dependence': 'H_GF with gravity: G = G0 * sin(angle of the arm from vertical); G changes sign '
                                    'where the arm passes vertical, F stays constant.  Needs the arm angle at 1500 '
                                    'ticks (a photo; no motion).',
        'caveat_torque_off': 'With torque OFF the arm stays still (11/19 static log), although H_GF with G > F would '
                             'predict forward drift.  Back-driving friction of the gearbox is likely larger than '
                             'driving friction, so F is not one number; H_GF is a local working model only.'}
    # sign check of the inferred load
    A_note = ('G > 0 means a load that OPPOSES backward motion (pushes the arm forward).  In the supine posture '
              'gravity on an arm that points toward the feet or ceiling would pull it BACKWARD (toward the table) '
              'unless the arm is past vertical toward the head; the arm geometry at 1500 ticks therefore decides '
              'whether gravity can be the load.  Not determined from the data.')

    # ---------------- B: position dependence (ID 1)
    B = {}
    for d in ('down', 'up'):
        sub = allh[allh.direction == d]
        x, y = sub.level_ticks.to_numpy(float), sub.err_ticks.to_numpy(float)
        k, b0 = np.polyfit(x, y, 1)
        recs = sub.recording.unique()
        ks = []
        for _ in range(2000):
            pick = RNG.choice(recs, len(recs), replace=True)
            s2 = pd.concat([sub[sub.recording == r] for r in pick])
            if s2.level_ticks.nunique() > 1:
                ks.append(np.polyfit(s2.level_ticks, s2.err_ticks, 1)[0])
        B[d] = {'n': int(len(sub)), 'level_range_ticks': [float(x.min()), float(x.max())],
                'slope_ticks_per_100_ticks': float(k * 100),
                'slope_CI95_cluster': [float(np.percentile(ks, 2.5) * 100), float(np.percentile(ks, 97.5) * 100)],
                'r': float(np.corrcoef(x, y)[0, 1])}

    # ---------------- C(i): empirical counterfactual on held-out holds
    train = allh[allh.set.isin(['D0', 'C1', 'C2'])]
    c_dn = float(train[train.direction == 'down'].err_ticks.mean())
    c_up = float(train[train.direction == 'up'].err_ticks.mean())
    c_all = float(train.err_ticks.mean())
    Ci = {'offsets_from_D0_C1_C2': {'c_down': c_dn, 'c_up': c_up, 'c_static': c_all}}
    for name, sets in (('C3', ['C3']), ('C4R', ['C4R-S1', 'C4R-S2'])):
        te = allh[allh.set.isin(sets)]
        e = te.err_ticks.to_numpy(float)
        dn = (te.direction == 'down').to_numpy()
        res_dir = e - np.where(dn, c_dn, c_up)
        res_sta = e - c_all
        up_abs = np.abs(te[te.direction == 'up'].err_ticks.to_numpy(float))

        def summ(v):
            return {'mean_abs_ticks': float(np.mean(np.abs(v))), 'rms_ticks': float(np.sqrt(np.mean(v * v))),
                    'max_abs_ticks': float(np.max(np.abs(v)))}
        Ci[name] = {'n_holds': int(len(e)), 'raw': summ(e), 'static_bias': summ(res_sta),
                    'direction_ff': summ(res_dir),
                    'approach_from_below_estimate': {'mean_abs_ticks': float(up_abs.mean()), 'n_up_holds': int(len(up_abs)),
                                                     'note': 'if every target were reached by an upward final move, '
                                                             'the error distribution would be that of up-holds'},
                    'down_holds_raw_mean_abs': float(np.mean(np.abs(e[dn]))),
                    'down_holds_direction_ff_mean_abs': float(np.mean(np.abs(res_dir[dn])))}
    Ci['assumption'] = ('shifting the command by c shifts the held position by c (true for H_GF while the approach '
                        'direction is unchanged); not tested on hardware.')

    # ---------------- C(ii): model-plant simulation on the C4 targets (one recording per command, S1 r1)
    T0 = C4R.T_PRE
    sims = {}
    first = {}
    for z in used:
        if z['command'] in C4_NAMES:
            first.setdefault(z['command'], z)
    targets = [first[n] for n in C4_NAMES if n in first]
    comps = {}
    for z in targets:
        t, r, q0 = z['t'], z['u'], float(z['q'][0])
        n_prev = 1 + int(round(th['M2b'][1]))
        comps[z['command']] = {
            'raw': r, 'static_bias': C.static_bias(r, c_all), 'direction_ff': C.direction_ff(r, c_up, c_dn),
            'preview': C.preview(r, n_prev), 'preview+direction_ff': C.direction_ff(C.preview(r, n_prev), c_up, c_dn),
            'M2b_inverse': C.model_inverse(t, r, q0, th['M2b'], max_dev=25.0, band=BAND)}
    for plant in ('M2b', 'M2a', 'M2'):
        sims[plant] = {}
        for cname in comps[targets[0]['command']]:
            mets, safe = [], []
            for z in targets:
                u = comps[z['command']][cname]
                y = rollout_asym(z['t'], u, float(z['q'][0]), th[plant])
                m = C.tracking_metrics(z['t'], y, z['u'], T0)
                mets.append(m)
                if plant == 'M2b':
                    safe.append(C.safety_report(z['t'], u, z['u'], BAND, RATE))
            sims[plant][cname] = {
                'mean_rmse_deg': float(np.mean([m.rmse_deg for m in mets])),
                'mean_max_abs_deg': float(np.mean([m.max_abs_deg for m in mets])),
                'mean_hold_abs_ticks': float(np.mean([m.hold_abs_mean_ticks for m in mets if m.hold_abs_mean_ticks is not None])),
                'max_overshoot_ticks': float(np.max([m.overshoot_max_ticks for m in mets if m.overshoot_max_ticks is not None]))}
            if safe:
                sims[plant][cname]['safety'] = {
                    'all_inside_band': all(s['inside_band'] for s in safe),
                    'max_abs_dev_ticks': max(s['max_abs_dev_ticks'] for s in safe),
                    'max_extra_reversals': max(s['extra_reversals'] for s in safe)}
    Cii = {'targets': [z['command'] for z in targets], 'evaluated_from_s': T0, 'plants': sims,
           'note': 'MODEL PREDICTIONS ONLY.  The M2b plant is optimistic for M2b-based compensation (same model); '
                   'M2a and M2 plants show sensitivity to model error.  Tracking is measured against the TARGET.'}

    # ---------------- C(iii): measured C4 tracking and time-shift counterfactual
    Ciii = {}
    for z in used:
        if z['command'] not in C4_NAMES:
            continue
        t, u, q = z['t'], z['u'], z['q']
        m = t >= T0
        raw = float(np.sqrt(np.mean((q[m] - u[m]) ** 2)) * C.DEG_PER_TICK)
        best = (raw, 0.0)
        for L in np.arange(0.0, 0.301, 0.01):
            qs = np.interp(t[m] + L, t, q)
            ok = t[m] + L <= t[-1]
            v = float(np.sqrt(np.mean((qs[ok] - u[m][ok]) ** 2)) * C.DEG_PER_TICK)
            if v < best[0]:
                best = (v, float(L))
        Ciii.setdefault(z['command'], []).append({'session': z['session'], 'raw_rmse_deg': raw,
                                                 'shifted_rmse_deg': best[0], 'best_shift_s': best[1]})
    Ciii_sum = {k: {'raw_rmse_deg': float(np.mean([e['raw_rmse_deg'] for e in v])),
                    'shifted_rmse_deg': float(np.mean([e['shifted_rmse_deg'] for e in v])),
                    'best_shift_s': float(np.mean([e['best_shift_s'] for e in v]))} for k, v in Ciii.items()}
    Ciii_sum['_mean'] = {k: float(np.mean([v[k] for n, v in Ciii_sum.items() if not n.startswith('_')]))
                         for k in ('raw_rmse_deg', 'shifted_rmse_deg', 'best_shift_s')}
    Ciii_sum['_note'] = ('counterfactual: if the response were a pure time-shifted copy, a preview of that shift would '
                         'reach the shifted RMSE; rate limit and dead band make the real gain smaller.')

    # ---------------- D: sinusoidal frequency response
    D = []
    paths = V2.training_files()
    after2 = V2.verify()['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    _, c3log = V2.pick_c3(sorted(V2.C3_DIR.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after2)
    c3paths = [V2.C3_DIR / e['file'] for e in c3log if 'used_for' in e]
    early = [load_gate2_trial(p) for p in paths + c3paths]
    rec = [(z, None) for z in early] + [(z, COMMANDS[z['command']]) for z in used]
    for z, cmd in rec:
        name = z['command'] if cmd is not None else z['id']
        if 'sine' not in name or 'multi' in name:
            continue
        t, u, q = z['t'], z['u'], z['q']
        if cmd is not None:
            m = (t >= T0 + 0.5) & (t <= T0 + cmd.w_duration - 0.5)
        else:
            act = np.where(np.abs(u - u[0]) > 0)[0]
            m = np.zeros(len(t), bool)
            m[act[0]:act[-1] + 1] = True
        tt, uu, qq = t[m], u[m], q[m]
        grid = np.arange(tt[0], tt[-1], 0.05)
        ug = np.interp(grid, tt, uu) - np.mean(uu)
        spec = np.abs(np.fft.rfft(ug * np.hanning(len(ug))))
        freqs = np.fft.rfftfreq(len(ug), 0.05)
        f0 = float(freqs[1:][np.argmax(spec[1:])])
        cand = np.linspace(f0 * 0.9, f0 * 1.1, 81)

        def fit(x, f):
            X = np.c_[np.sin(2 * np.pi * f * tt), np.cos(2 * np.pi * f * tt), np.ones_like(tt)]
            c, *_ = np.linalg.lstsq(X, x, rcond=None)
            return c, float(1 - np.sum((x - X @ c) ** 2) / np.sum((x - x.mean()) ** 2))
        f0 = float(max(cand, key=lambda f: fit(uu, f)[1]))
        cu, r2u = fit(uu, f0)
        cq, r2q = fit(qq, f0)
        U, Q = complex(cu[0], cu[1]), complex(cq[0], cq[1])
        ph = float(np.degrees(np.angle(Q / U)))
        D.append({'recording': name, 'set': 'C4R-' + z['session'] if cmd is not None else 'C1-C3',
                  'freq_hz': f0, 'amp_ticks': abs(U), 'gain': abs(Q) / abs(U), 'phase_deg': ph,
                  'lag_s': float(-ph / 360 / f0), 'peak_velocity_demand_tick_s': float(2 * np.pi * f0 * abs(U)),
                  'r2_command_fit': r2u, 'r2_response_fit': r2q})

    # ---------------- E: dataset tally
    def tally(zs):
        return {'recordings': len(zs), 'valid_samples': int(sum(z['n_valid'] for z in zs)),
                'duration_s': float(sum(z['t'][-1] for z in zs)),
                'median_dt_ms': float(np.median(np.concatenate([np.diff(z['t']) for z in zs])) * 1000)}
    E = {'ID1_T (D0+C1+C2)': tally(early[:25]), 'ID1_C3': tally(early[25:]),
         'ID1_C4R (C4 + R, S1+S2)': tally(used),
         'ID1_C4R_excluded_attempts': sum(1 for e in log if 'excluded' in e),
         'ID3 (exploratory)': {'recordings_used': len(p4.get('recordings', [])), 'excluded': len(p4.get('excluded', []))}}
    tot = [E[k] for k in ('ID1_T (D0+C1+C2)', 'ID1_C3', 'ID1_C4R (C4 + R, S1+S2)')]
    E['ID1_total_analysed'] = {'recordings': sum(x['recordings'] for x in tot),
                               'valid_samples': sum(x['valid_samples'] for x in tot),
                               'duration_s': sum(x['duration_s'] for x in tot)}

    rep = {'label': 'EXPLORATORY_POSTHOC_OFFLINE (no new data; hypothesis-generating; not pre-registered)',
           'run_at': datetime.now().isoformat(timespec='seconds'),
           'A_decomposition_H_GF': A, 'A_sign_note': A_note, 'A_predictions_for_planned_tests': pred,
           'B_position_dependence_ID1': B, 'C_i_holds_counterfactual': Ci, 'C_ii_model_plant_simulation': Cii,
           'C_iii_time_shift_counterfactual_C4': Ciii_sum, 'D_sine_frequency_response': D, 'E_dataset_tally': E}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'p9_offline.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({'A': {k: {kk: (round(vv, 2) if isinstance(vv, float) else vv) for kk, vv in v.items()}
                            for k, v in A.items()}, 'B': B, 'Ci': Ci, 'Cii': {p: {c: {k: v for k, v in d.items()}
                                                                              for c, d in s.items()} for p, s in sims.items()},
                      'Ciii': Ciii_sum['_mean'], 'D': [{k: (round(v, 3) if isinstance(v, float) else v) for k, v in d.items()} for d in D],
                      'E': E}, indent=1, default=float))


if __name__ == '__main__':
    main()
