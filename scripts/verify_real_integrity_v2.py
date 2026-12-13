"""Read-only integrity and leakage audit of the REAL-v1/v2 Gate 2 data (no port, no writes to data).

Written 2026-12-11 by Claude Code (AI) at the researcher's request, after REAL-v2.  Reads raw CSVs, summaries,
session logs and frozen hash files; writes only results/run_real_v2_verification/.
Part A  per-file integrity: provenance, timestamps (PC and servo clocks), commands vs plan, Goal/Present, writes,
        torque, PWM, temperature, voltage, actual motion, velocity-register consistency, session-log presence.
Part B  leakage: was anything fitted or tuned on C3?  (times, file sets, frozen hashes, deterministic refit on T.)
These checks establish internal consistency and provenance; they cannot by themselves rule out every form of
fabrication.  The researcher's direct observation of the motions is separate evidence.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.gate2_control import pool_plan, step_plan  # noqa: E402

DATA = ROOT / 'data' / 'real' / 'gate2_incoming'
LOGS = WS / 'outputs' / 'real_robot_gate2_2026-12-11' / 'session_logs'
OUT = ROOT / 'results' / 'run_real_v2_verification'
TICK_S_PER_VEL_UNIT = 0.229 * 4096 / 60.0          # 1 velocity unit = 0.229 rpm


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def plan_for(name: str):
    if name.startswith('step30x3'):
        return step_plan(30, 3, -1)
    fam, amp = name.split('_amp')
    return pool_plan(fam, int(amp.split('_')[0]), -1)


def stamp_dt(name: str) -> datetime:
    s = name.split('_axis1_')[1][:15]
    return datetime.strptime(s, '%Y%m%d_%H%M%S')


def audit_file(p: Path, logs_text: str) -> dict:
    s = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
    df = pd.read_csv(p, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    ok = df[df.status == 'ok']
    num = lambda c: ok[c].astype(float).to_numpy()  # noqa: E731
    t, u, q, g = num('elapsed_s'), num('commanded_goal_raw'), num('present_position_raw'), num('goal_position_raw')
    name = s['plan']['name']
    r = {'file': p.name, 'set_dir': p.parent.name, 'plan': name, 'sha256': sha(p),
         'sha256_summary': sha(p.with_suffix('.summary.json'))}
    # provenance
    r['provenance_ok'] = (s.get('provenance') == 'REAL_HARDWARE_UNREVIEWED' and s.get('csv') == p.name
                          and name in p.name and 'REAL_HARDWARE' in p.name)
    exp_phrase = ('G2-2-STEP30-ID1' if name.startswith('step30') else
                  f"G2-3-{name.split('_')[0].upper()}-{name.split('_amp')[1].split('_')[0]}-ID1")
    r['approve_phrase_ok'] = s.get('approve_phrase') == exp_phrase
    r['in_session_log'] = p.name in logs_text
    # rows and times
    r['rows'], r['ok_rows'], r['summary_samples'] = int(len(df)), int(len(ok)), s.get('samples')
    r['rows_match_summary'] = s.get('samples') == len(df) and s.get('ok_samples') == len(ok)
    wall = pd.to_datetime(df.wall_time)
    st = stamp_dt(p.name)
    r['stamp'] = st.isoformat()
    r['first_wall_minus_stamp_s'] = float((wall.iloc[0] - pd.Timestamp(st)).total_seconds())
    r['summary_time_minus_last_wall_s'] = float((pd.Timestamp(s['time']) - wall.iloc[-1]).total_seconds())
    r['file_mtime'] = datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec='seconds')
    dt = np.diff(t)
    r['elapsed_strictly_increasing'] = bool(np.all(dt > 0))
    r['dt_median_s'], r['dt_cv'], r['dt_max_s'] = float(np.median(dt)), float(dt.std() / dt.mean()), float(dt.max())
    r['n_duplicate_timestamps'] = int((dt <= 0).sum())
    servo = num('tick_unwrapped_ms')
    A = np.vstack([t * 1000, np.ones_like(t)]).T
    coef, *_ = np.linalg.lstsq(A, servo, rcond=None)
    r['servo_clock_slope_ms_per_pc_ms'] = float(coef[0])
    r['servo_clock_resid_max_ms'] = float(np.max(np.abs(A @ coef - servo)))
    # commands: recompute from the plan and the logged PC time
    plan = plan_for(name)
    start = float(s['start_position'])
    u_plan = np.array([round(start + plan.offset(float(x))) for x in t])
    r['command_matches_plan_frac'] = float(np.mean(np.abs(u_plan - u) <= 1))
    r['command_range_ticks'] = float(u.max() - u.min())
    # writes and Goal register
    w = s.get('writes', [])
    w116 = [x for x in w if x['addr'] == 116]
    r['writes_all_ok'] = all(x['ok'] for x in w)
    r['n_goal_writes'], r['n_command_sent_rows'] = len(w116), int((df.command_sent == '1').sum())
    r['torque_on_then_off'] = (any(x['addr'] == 64 and x['value'] == 1 for x in w)
                               and w[-1]['addr'] == 64 and w[-1]['value'] == 0)
    r['goal_register_equals_command_frac'] = float(np.mean(g == u))
    # motion and physics
    r['present_range_ticks'] = float(q.max() - q.min())
    r['motion_ratio'] = r['present_range_ticks'] / max(r['command_range_ticks'], 1.0)
    r['corr_command_present'] = float(np.corrcoef(u, q)[0, 1]) if u.std() > 0 and q.std() > 0 else None
    v = num('present_velocity_raw') * TICK_S_PER_VEL_UNIT
    dq = np.gradient(q, t)
    r['corr_velocity_register_vs_dq'] = float(np.corrcoef(v, dq)[0, 1]) if v.std() > 0 else None
    r['max_abs_velocity_units'] = float(np.abs(num('present_velocity_raw')).max())
    pwm = num('present_pwm_raw')
    r['max_abs_pwm_raw'], r['pwm_cap_raw'] = float(np.abs(pwm).max()), s['config']['goal_pwm']
    r['nonzero_pwm_frac'] = float(np.mean(pwm != 0))
    r['temp_c_min_max'] = [float(num('temperature_raw').min()), float(num('temperature_raw').max())]
    r['volt_min_max'] = [float(num('voltage_raw').min()) / 10, float(num('voltage_raw').max()) / 10]
    r['moving_frac'] = float(np.mean(num('moving') != 0))
    r['torque_off_confirmed'] = bool((s.get('torque_off') or {}).get('confirmed_off'))
    r['preflight_torque_off_and_others_off'] = (s['preflight_values']['torque_enable'] == 0 and
                                               all(v == 0 for v in s['preflight_values']['others_torque'].values()))
    r['stop_reason'] = s.get('stop_reason')
    return r


def files_by_set() -> dict:
    g = lambda pat, d=DATA: sorted(d.glob(pat))  # noqa: E731
    all3 = g('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')
    return {'D0': g('gate2_G2-2_*_REAL_HARDWARE_UNREVIEWED.csv'),
            'C1': [p for p in all3 if p.name.split('_axis1_')[1][:15] < '20261211_140000'] +
                  g('*.csv', DATA / 'c1_rerecord'),
            'C2': [p for p in all3 if p.name.split('_axis1_')[1][:15] > '20261211_142000'],
            'C3': g('*.csv', DATA / 'c3')}


def leakage(sets: dict, audits: dict) -> dict:
    v1, v2 = _mod('analyze_real_v1'), _mod('analyze_real_v2')
    h1, h2 = v1.verify(), v2.verify()                       # raise if anything frozen changed
    rep = json.loads((ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json').read_text(encoding='utf-8'))
    exp = json.loads((ROOT / 'results' / 'run_2026-12-11_real_v1_exploratory' / 'exploratory_report.json')
                     .read_text(encoding='utf-8'))
    frz2 = datetime.fromisoformat(h2['frozen_at_local'])
    c3 = audits['C3']
    t_names = [f for f in h2['files']['T'] if f.endswith('.csv')]
    out = {'v1_hashes_verified': True, 'v2_hashes_verified': True,
           'v2_frozen_at': h2['frozen_at_local'], 'v2_report_run_at': rep['run_at'],
           'exploratory_run_at': exp['run_at'],
           'c3_first_stamp': min(a['stamp'] for a in c3), 'c3_last_stamp': max(a['stamp'] for a in c3),
           'c3_all_after_v2_freeze_by_name': all(datetime.fromisoformat(a['stamp']) > frz2 for a in c3),
           'c3_all_after_v2_freeze_by_mtime': all(datetime.fromisoformat(a['file_mtime']) > frz2 for a in c3),
           'c3_files_in_training_set': [n for n in t_names if n.startswith('c3/') or
                                        n in {a['file'] for a in c3}],
           'n_training_files': len(t_names),
           'm2_asym_hash_frozen_equals_current': h2['files']['code']['src/maxe1lab/m2_asym.py'] ==
           sha(ROOT / 'src' / 'maxe1lab' / 'm2_asym.py'),
           'm2b_form_chosen_before_c3': datetime.fromisoformat(exp['run_at']) < datetime.fromisoformat(
               min(a['stamp'] for a in c3)),
           'c3_order_matches_frozen': [a['plan'] for a in sorted(c3, key=lambda a: a['stamp'])] ==
           h2['c3_collection_order'],
           'c2_order': [a['plan'] for a in sorted(audits['C2'], key=lambda a: a['stamp'])],
           'c2_frozen_order': h1['c2_collection_order']}
    # deterministic refit on T only must reproduce the reported parameters
    from maxe1lab.real_trials import load_gate2_trial
    train = [load_gate2_trial(DATA / f) for f in t_names]
    _, info = v2.fit_all(train)
    out['refit_on_T_reproduces_report'] = {
        m: bool(np.allclose(np.asarray(info[m]['theta'] if isinstance(info[m], dict) else info[m], float),
                            np.asarray(rep['fits'][m]['theta'] if isinstance(rep['fits'][m], dict)
                                       else rep['fits'][m], float), rtol=1e-9, atol=1e-9))
        for m in ('M1', 'M2', 'M2a', 'M2b')}
    return out


def main() -> None:
    if OUT.exists():
        raise SystemExit(f'{OUT} exists; not overwriting')
    logs_text = '\n'.join(p.read_text(encoding='utf-8', errors='replace') for p in LOGS.glob('*.txt'))
    sets = files_by_set()
    audits = {k: [audit_file(p, logs_text) for p in v] for k, v in sets.items()}
    rep = {'label': 'AUDIT of REAL_HARDWARE_COMMANDED_SINGLE_JOINT data (read-only)',
           'run_at': datetime.now().isoformat(timespec='seconds'), 'n_files': {k: len(v) for k, v in audits.items()},
           'files': audits, 'leakage': leakage(sets, audits)}
    OUT.mkdir(parents=True)
    (OUT / 'integrity_leakage_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n',
                                                        encoding='utf-8')
    rows = [dict(set=k, **{c: a[c] for c in a if not isinstance(a[c], (list, dict))}) for k, v in audits.items()
            for a in v]
    pd.DataFrame(rows).to_csv(OUT / 'integrity_per_file.csv', index=False)
    manifest = {f"{a['set_dir']}/{a['file']}": {'csv': a['sha256'], 'summary': a['sha256_summary']}
                for v in audits.values() for a in v}
    (OUT / 'manifest_sha256_all_gate2.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(rep['leakage'], indent=2, default=float))


if __name__ == '__main__':
    main()
