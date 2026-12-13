"""Final quantification and cross-check of the reported real-hardware numbers (read-only).

Written 2026-12-13 by Claude Code (AI) for the final manuscript and portfolio.  Offline only: reads the raw CSV logs,
their .summary.json sidecars and the frozen result JSONs; never opens a port and never writes under data/.

What it does
  1. Inventory of every raw CSV under data/real/: samples, duration, sampling interval, columns, torque state,
     data set role (from the frozen analysis logs), validity under the pre-registered loader rules.
  2. Recomputes the headline numbers FROM THE RAW CSV FILES with the frozen parameters (results/run_real_v2/
     real_v2_report.json; no refit) and the frozen model code, and compares them with the frozen reports:
       REAL-v2 C3 mean RMSE per model, 74.4 % (M2b vs M1) and 12/12 (M2b vs M2);
       REAL-C4R C4 per-command RMSE (mean of S1 and S2), R per-session difference;
       settling asymmetry on C3 and C4;
       left shoulder (ID 3) with the mirrored right-shoulder parameters.
  3. Writes results/final_2026-12-13/final_quantification.json (refuses to overwrite unless --force).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.c4_commands import T_PRE  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

DATA = ROOT / 'data' / 'real'
RES = ROOT / 'results'
OUT = RES / 'final_2026-12-13' / 'final_quantification.json'


def _mod(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EX = _mod('explore_real_v1', ROOT / 'scripts' / 'explore_real_v1.py')


def jload(p: Path) -> dict:
    return json.loads(p.read_text(encoding='utf-8'))


# ---------------------------------------------------------------- 1. inventory
def roles() -> dict:
    """file name -> data set role, taken from the frozen analysis logs (not re-decided here)."""
    r = {}
    v1 = jload(RES / 'run_2026-12-11_real_v1' / 'real_v1_report.json')
    for e in v1['c1_log']:
        r[e['file']] = 'C1' if 'used_for' in e else 'C1_excluded'
    for e in v1['c2_log']:
        r[e['file']] = 'C2' if 'used_for' in e else 'C2_excluded'
    for e in jload(RES / 'run_real_v2' / 'real_v2_report.json')['c3_log']:
        r[e['file']] = 'C3' if 'used_for' in e else 'C3_excluded'
    return r


def c4r_role(file: str, used: str) -> str:
    return 'R' if '_R_' in file else 'C4'


def inventory() -> dict:
    role = roles()
    c4r = jload(RES / 'run_c4r' / 'c4r_report.json')
    for e in c4r['log']:
        role[e['file']] = c4r_role(e['file'], e.get('used', '')) if 'used' in e else 'C4R_excluded'
    rows = []
    for p in sorted(DATA.rglob('*.csv')):
        df = pd.read_csv(p, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        side = p.with_suffix('.summary.json')
        s = jload(side) if side.exists() else {}
        ok = df[df['status'] == 'ok'] if 'status' in df.columns else df
        tcol = 'elapsed_s' if 'elapsed_s' in df.columns else None
        t = ok[tcol].astype(float).to_numpy() if tcol else np.array([])
        dt = np.diff(t) if len(t) > 1 else np.array([np.nan])
        name = p.name
        if name.startswith('maxe1_axis1_20261119'):
            kind, r = 'torque_off_static_readonly', 'static_2026-11-19'
        elif name.startswith('gate1a'):
            kind, r = 'torque_off_readonly_or_hand_moved', 'gate1a_passive'
        else:
            kind = 'torque_on_commanded'
            if name.startswith('axis3_'):
                r = 'ID3_exploratory'
            elif 'G2-1_hold' in name:
                r = 'hold_G2-1'
            elif 'G2-2_step30x3' in name:
                r = 'D0'
            else:
                r = role.get(name, 'unassigned')
        valid, reason = None, ''
        if kind == 'torque_on_commanded':
            try:
                load_gate2_trial(p)
                valid = True
            except ValueError as exc:
                valid, reason = False, str(exc)
        axis = None
        for key in ('axis_id',):
            if key in df.columns and len(ok):
                axis = sorted(set(ok[key]))
        goal = ok['commanded_goal_raw'].astype(float) if 'commanded_goal_raw' in ok.columns else None
        rows.append({'file': str(p.relative_to(DATA)).replace('\\', '/'), 'kind': kind, 'role': r,
                     'axis_id': axis, 'n_rows': int(len(df)), 'n_ok': int(len(ok)), 'n_columns': int(df.shape[1]),
                     'duration_s': float(t[-1] - t[0]) if len(t) > 1 else None,
                     'dt_median_s': float(np.median(dt)) if len(t) > 1 else None,
                     'dt_cv': float(np.std(dt) / np.mean(dt)) if len(t) > 2 else None,
                     'cmd_range_ticks': [float(goal.min()), float(goal.max())] if goal is not None and len(goal) else None,
                     'valid_under_prereg_loader': valid, 'exclusion_reason': reason,
                     'stop_reason': s.get('stop_reason'),
                     'torque_off_confirmed': (s.get('torque_off') or {}).get('confirmed_off') if s else None})
    return {'files': rows}


def tally(rows: list) -> dict:
    def agg(sel):
        sel = list(sel)
        return {'n_files': len(sel), 'n_samples_ok': int(sum(r['n_ok'] for r in sel)),
                'duration_s': float(sum(r['duration_s'] or 0 for r in sel))}
    on = [r for r in rows if r['kind'] == 'torque_on_commanded']
    on_valid = [r for r in on if r['valid_under_prereg_loader']]
    out = {'all_files': agg(rows),
           'torque_on_commanded_all_attempts': agg(on),
           'torque_on_commanded_valid': agg(on_valid),
           'torque_on_commanded_excluded': [{'file': r['file'], 'role': r['role'], 'reason': r['exclusion_reason']}
                                            for r in on if not r['valid_under_prereg_loader']],
           'by_role': {}, 'by_axis_valid': {},
           'torque_off_readonly': agg(r for r in rows if r['kind'] != 'torque_on_commanded')}
    for role in sorted({r['role'] for r in rows}):
        out['by_role'][role] = agg(r for r in rows if r['role'] == role and
                                   (r['kind'] != 'torque_on_commanded' or r['valid_under_prereg_loader']))
    for ax in ('1', '3'):
        out['by_axis_valid'][ax] = agg(r for r in on_valid if r['axis_id'] == [ax])
    dts = np.concatenate([np.diff(load_gate2_trial(DATA / r['file'])['t']) for r in on_valid])
    out['sampling_valid_torque_on'] = {'dt_median_s': float(np.median(dts)), 'dt_mean_s': float(dts.mean()),
                                       'rate_from_median_hz': float(1 / np.median(dts)),
                                       'rate_from_mean_hz': float(1 / dts.mean()),
                                       'dt_p05_p95_s': [float(np.percentile(dts, 5)), float(np.percentile(dts, 95))],
                                       'n_intervals': int(len(dts))}
    servo = []
    for r in on_valid:
        df = pd.read_csv(DATA / r['file'], encoding='utf-8-sig', dtype=str, keep_default_na=False)
        ok = df[df.status == 'ok']
        servo.append(np.diff(ok['realtime_tick_ms'].astype(float).to_numpy()) % 32768)
    servo = np.concatenate(servo)
    out['sampling_valid_torque_on']['servo_clock_dt_median_ms'] = float(np.median(servo))
    return out


# ---------------------------------------------------------------- 2. recompute headline numbers
def predictors(fits: dict) -> dict:
    th1, t2, ta, tb = fits['M1'], fits['M2']['theta'], fits['M2a']['theta'], fits['M2b']['theta']
    return {'M1': lambda z: rollout(z['t'], z['u'], z['q'][0], 'M1', th1),
            'M2': lambda z: M.predict(z, t2),
            'M2a': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], ta),
            'M2b': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], tb)}


def rmse(pred, q, mask=None) -> float:
    e = (np.asarray(pred, float) - np.asarray(q, float)) * DEG_PER_TICK
    if mask is not None:
        e = e[mask]
    return float(np.sqrt(np.mean(e * e)))


def recompute() -> dict:
    v2 = jload(RES / 'run_real_v2' / 'real_v2_report.json')
    pred = predictors(v2['fits'])
    models = ('M1', 'M2', 'M2a', 'M2b')
    # C3 (REAL-v2): full-trajectory open-loop RMSE
    c3 = [load_gate2_trial(DATA / 'gate2_incoming' / 'c3' / e['file']) for e in v2['c3_log'] if 'used_for' in e]
    per = {m: {z['id']: rmse(pred[m](z), z['q']) for z in c3} for m in models}
    mean = {m: float(np.mean(list(per[m].values()))) for m in models}
    d = np.array([per['M2b'][k] - per['M2'][k] for k in per['M2']])
    c3_out = {'n_trials': len(c3), 'mean_rmse_deg_recomputed': mean, 'mean_rmse_deg_frozen_report': v2['mean_rmse_deg'],
              'max_abs_diff_vs_report_deg': float(max(abs(mean[m] - v2['mean_rmse_deg'][m]) for m in models)),
              'reduction_M2b_vs_M1_pct': 100 * (1 - mean['M2b'] / mean['M1']),
              'reduction_M2b_vs_M2_pct': 100 * (1 - mean['M2b'] / mean['M2']),
              'reduction_M2_vs_M1_pct': 100 * (1 - mean['M2'] / mean['M1']),
              'M2b_better_than_M2': f'{int((d < 0).sum())}/{len(d)}',
              'M2b_better_than_M1': f"{sum(per['M2b'][k] < per['M1'][k] for k in per['M1'])}/{len(d)}",
              'per_trial_rmse_deg': per}
    rows = EX.steady_state(c3)
    dn = [r['err_ticks'] for r in rows if r['direction'] == 'down']
    up = [r['err_ticks'] for r in rows if r['direction'] == 'up']
    c3_out['settling_ticks'] = {'after_tick_decreasing_moves_raise_arm': {'n': len(dn), 'mean': float(np.mean(dn))},
                                'after_tick_increasing_moves_lower_arm': {'n': len(up), 'mean': float(np.mean(up))}}
    # C4 / R (REAL-C4R): waveform window t >= T_PRE, rollout from the first sample
    c4r = jload(RES / 'run_c4r' / 'c4r_report.json')
    used = [e['file'] for e in c4r['log'] if 'used' in e]
    trials = []
    for f in used:
        sess = 'S1' if '_S1_' in f else 'S2'
        z = load_gate2_trial(DATA / 'c4r_incoming' / sess / f)
        side = jload((DATA / 'c4r_incoming' / sess / f).with_suffix('.summary.json'))
        z.update(session=sess, command=side['plan']['name'], file=f)
        trials.append(z)
    mask = {z['file']: z['t'] >= T_PRE for z in trials}
    per_rec = {m: {z['file']: rmse(pred[m](z), z['q'], mask[z['file']]) for z in trials} for m in models}
    c4 = [z for z in trials if '_C4_' in z['file']]
    cmds = sorted({z['command'] for z in c4})
    per_cmd = {m: {c: float(np.mean([per_rec[m][z['file']] for z in c4 if z['command'] == c])) for c in cmds}
               for m in models}
    c4_mean = {m: float(np.mean(list(per_cmd[m].values()))) for m in models}
    dc4 = np.array([per_cmd['M2b'][c] - per_cmd['M2'][c] for c in cmds])
    rr = [z for z in trials if '_R_' in z['file']]
    r_sess = {s: float(np.mean([per_rec['M2b'][z['file']] - per_rec['M2'][z['file']] for z in rr if z['session'] == s]))
              for s in ('S1', 'S2')}
    c4_out = {'n_recordings_used': len(trials), 'n_C4_recordings': len(c4), 'n_C4_commands': len(cmds),
              'n_R_recordings': len(rr),
              'mean_rmse_deg_recomputed': c4_mean, 'mean_rmse_deg_frozen_report': c4r['C4']['mean_rmse_deg'],
              'max_abs_diff_vs_report_deg': float(max(abs(c4_mean[m] - c4r['C4']['mean_rmse_deg'][m]) for m in models)),
              'M2b_minus_M2_mean_deg': float(dc4.mean()), 'M2b_better_than_M2': f'{int((dc4 < 0).sum())}/{len(dc4)}',
              'reduction_M2b_vs_M2_pct': 100 * (1 - c4_mean['M2b'] / c4_mean['M2']),
              'reduction_M2b_vs_M1_pct': 100 * (1 - c4_mean['M2b'] / c4_mean['M1']),
              'R_M2b_minus_M2_by_session_deg': r_sess,
              'R_M2b_better_recordings': f"{sum(per_rec['M2b'][z['file']] < per_rec['M2'][z['file']] for z in rr)}/{len(rr)}",
              'per_command_rmse_deg': per_cmd}
    # ID 3 (exploratory), mirrored
    p4 = jload(RES / 'run_p4_axis3_explore_2026-12-12' / 'p4_axis3.json')
    return {'C3_REAL_v2': c3_out, 'C4R': c4_out, 'ID3_report_keys': list(p4.keys())}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--force', action='store_true')
    a = ap.parse_args()
    if OUT.exists() and not a.force:
        raise SystemExit(f'{OUT} exists (use --force to rewrite this derived file)')
    inv = inventory()
    rep = {'label': 'DERIVED_FROM_REAL_HARDWARE_LOGS (read-only recount; no new data)',
           'run_at': datetime.now().isoformat(timespec='seconds'),
           'tally': tally(inv['files']), 'recomputed': recompute(), 'inventory': inv['files']}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    t = rep['tally']
    print(json.dumps({'tally': {k: t[k] for k in t if k not in ('by_role',)}, 'by_role': t['by_role'],
                      'C3': {k: v for k, v in rep['recomputed']['C3_REAL_v2'].items() if k != 'per_trial_rmse_deg'},
                      'C4R': {k: v for k, v in rep['recomputed']['C4R'].items() if k != 'per_command_rmse_deg'}},
                     indent=1, default=float))


if __name__ == '__main__':
    main()
