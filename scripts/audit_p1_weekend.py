"""Phase 1 audit (2026-12-11, weekend plan): recount and reproduce every REAL result from the raw CSVs.

Written by Claude Code (AI).  Offline only - reads CSV/JSON files, never opens a port, never writes under data/.
The frozen analysis code is imported read-only (analyze_real_v1/v2, explore_real_v1, models, m2_identification,
m2_asym, real_trials) and is not modified.  Hashes of the frozen REAL-v1 / REAL-v2 files are verified first
(V1.verify / V2.verify refuse if anything changed).

What it does
  A. Inventory of every Gate 2 capture: rows, valid rows, exclusion status (frozen rules of real_trials.load_gate2_trial),
     duration, sampling interval statistics, set membership (D0 / C1 / C1 re-record / C2 / C3 / unused attempts).
  B. Reproduction WITHOUT refitting: the parameters stored in results/run_real_v2/real_v2_report.json are rolled out
     on C3 with the frozen rollout functions; per-trial RMSE must equal the stored values.
  C. Breakdown (descriptive): RMSE / MAE / max |error| per model x waveform x amplitude on C3; in-sample errors on
     the training sessions C1, C2 (labelled in-sample); direction-dependent settling error per set.
  D. Leakage checks: C3 files disjoint from training files, recorded after the REAL-v2 freeze.
  E. Run-to-run variability vs model error (EXPLORATORY): repeat-recording RMSE and the implied per-recording
     noise floor, compared with each model's C3 error.
  F. Sampling (EXPLORATORY, for Phase 6): interval distribution and its relation to the 15.625 ms Windows timer tick.
  --refit  (slow) also re-runs the frozen fits on the 25 training trials and compares parameters and C3 RMSE with the
           stored report (checks that the fit itself is reproducible).
Output: results/run_p1_audit_2026-12-11/p1_audit.json (+ inventory CSV).  Label: REAL data, POST-HOC AUDIT.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

DATA = ROOT / 'data' / 'real' / 'gate2_incoming'
STATIC_CSV = ROOT / 'data' / 'real' / 'maxe1_axis1_20261119_001030.csv'
REPORT_V2 = ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json'
POSTHOC = ROOT / 'results' / 'run_real_v2_posthoc_robustness' / 'posthoc_robustness.json'
OUT = ROOT / 'results' / 'run_p1_audit_2026-12-11'
TIMER_TICK_S = 0.015625
PAPER = {'M1': 1.043, 'M2': 0.362, 'M2a': 0.270, 'M2b': 0.267}   # values printed in the manuscript (deg)


def _mod(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def errors_deg(pred, q) -> dict:
    e = (np.asarray(pred, float) - np.asarray(q, float)) * DEG_PER_TICK
    return {'rmse': float(np.sqrt(np.mean(e * e))), 'mae': float(np.mean(np.abs(e))), 'max_abs': float(np.max(np.abs(e)))}


def predictors(fits: dict) -> dict:
    th1 = fits['M1'] if not isinstance(fits['M1'], dict) else fits['M1']['theta']
    t2, tb, ta = fits['M2']['theta'], fits['M2b']['theta'], fits['M2a']['theta']
    return {'M1': lambda z: rollout(z['t'], z['u'], z['q'][0], 'M1', th1),
            'M2': lambda z: M.predict(z, t2),
            'M2a': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], ta),
            'M2b': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], tb)}


def settled_mask(t, u, settle_s: float = 0.3) -> np.ndarray:
    last = np.zeros(len(u))
    for k in range(1, len(u)):
        last[k] = t[k] if u[k] != u[k - 1] else last[k - 1]
    return (t - last) >= settle_s


def settled_repeat_rmse_deg(a: dict, b: dict) -> float:
    """RMSE between two recordings of the same command (positions relative to each start), using only samples where
    the command has been constant >= 0.3 s in both recordings (insensitive to sampling phase)."""
    m = settled_mask(a['t'], a['u']) & (a['t'] <= b['t'][-1])
    sb = np.interp(a['t'], b['t'], settled_mask(b['t'], b['u']).astype(float)) == 1.0
    m &= sb
    if not m.any():
        return float('nan')
    qa = a['q'][m] - a['q'][0]
    qb = np.interp(a['t'][m], b['t'], b['q'] - b['q'][0])
    return float(np.sqrt(np.mean(((qa - qb) * DEG_PER_TICK) ** 2)))


def window_settled_rmse(pred, z: dict) -> float:
    m = settled_mask(z['t'], z['u'])
    e = (np.asarray(pred)[m] - z['q'][m]) * DEG_PER_TICK
    return float(np.sqrt(np.mean(e * e)))


def inventory(sets: dict) -> list[dict]:
    """Every Gate 2 CSV, with the frozen exclusion verdict and sampling statistics."""
    member = {name: s for s, names in sets.items() for name in names}
    rows = []
    for p in sorted(DATA.rglob('gate2_*_REAL_HARDWARE_UNREVIEWED.csv')):
        df = pd.read_csv(p, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        side = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
        ok = df[df.status == 'ok']
        t = ok.elapsed_s.astype(float).to_numpy()
        dt = np.diff(t)
        try:
            load_gate2_trial(p)
            excl = ''
        except ValueError as exc:
            excl = str(exc)
        rows.append({'file': str(p.relative_to(DATA)).replace('\\', '/'), 'stage': (side.get('plan') or {}).get('stage'),
                     'command': (side.get('plan') or {}).get('name'), 'set': member.get(p.name, 'not used'),
                     'rows_total': int(len(df)), 'rows_valid': int(len(ok)), 'columns': int(df.shape[1]),
                     'stop_reason': side.get('stop_reason'),
                     'torque_off_confirmed': (side.get('torque_off') or {}).get('confirmed_off'),
                     'excluded_by_frozen_rules': excl,
                     'duration_s': float(t[-1] - t[0]) if len(t) > 1 else 0.0,
                     'dt_mean_ms': float(dt.mean() * 1e3) if len(dt) else None,
                     'dt_median_ms': float(np.median(dt) * 1e3) if len(dt) else None,
                     'dt_std_ms': float(dt.std() * 1e3) if len(dt) else None,
                     'goal_pwm': (side.get('config') or {}).get('goal_pwm'),
                     'profile_velocity': (side.get('config') or {}).get('profile_velocity'),
                     'start_position': side.get('start_position')})
    return rows


def summarize_inventory(rows: list[dict]) -> dict:
    df = pd.DataFrame(rows)
    used = df[df.set != 'not used']
    out = {'n_capture_files': int(len(df)), 'n_used_in_analyses': int(len(used)),
           'rows_total_all_files': int(df.rows_total.sum()), 'rows_valid_all_files': int(df.rows_valid.sum()),
           'rows_total_used': int(used.rows_total.sum()), 'rows_valid_used': int(used.rows_valid.sum()),
           'duration_s_all_files': float(df.duration_s.sum()), 'duration_s_used': float(used.duration_s.sum()),
           'columns_per_capture': sorted(set(int(c) for c in df['columns'])),
           'variables_used_by_models': ['elapsed_s (t)', 'commanded_goal_raw (u)', 'present_position_raw (q)'],
           'by_set': {}, 'excluded': [], 'not_used_but_valid': []}
    for s, g in df.groupby('set'):
        out['by_set'][s] = {'files': int(len(g)), 'rows_total': int(g.rows_total.sum()), 'rows_valid': int(g.rows_valid.sum()),
                            'duration_s': float(g.duration_s.sum())}
    for _, r in df.iterrows():
        if r.excluded_by_frozen_rules:
            out['excluded'].append({'file': r.file, 'reason': r.excluded_by_frozen_rules})
        elif r.set == 'not used':
            out['not_used_but_valid'].append({'file': r.file, 'stage': r.stage, 'command': r.command})
    return out


def sampling(trials: list[dict]) -> dict:
    dt = np.concatenate([np.diff(z['t']) for z in trials])
    q = np.round(dt / TIMER_TICK_S)
    resid = np.abs(dt - q * TIMER_TICK_S)
    vals, counts = np.unique(np.round(dt * 1e3, 1), return_counts=True)
    top = sorted(zip(counts.tolist(), vals.tolist()), reverse=True)[:6]
    return {'n_intervals': int(len(dt)), 'mean_ms': float(dt.mean() * 1e3), 'median_ms': float(np.median(dt) * 1e3),
            'std_ms': float(dt.std() * 1e3), 'min_ms': float(dt.min() * 1e3), 'max_ms': float(dt.max() * 1e3),
            'rate_hz_from_median': float(1 / np.median(dt)), 'rate_hz_from_mean': float(1 / dt.mean()),
            'fraction_within_1ms_of_15.625ms_multiple': float(np.mean(resid < 1e-3)),
            'most_common_intervals_ms': [{'ms': v, 'count': c} for c, v in top],
            'note': 'logger targets 50 ms (interval_s=0.05) with time.monotonic + time.sleep; on Windows both are tied '
                    'to the 15.625 ms system timer unless timeBeginPeriod is raised.'}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--refit', action='store_true', help='also re-run the frozen fits (slow)')
    ap.add_argument('--out', type=Path, default=OUT)
    a = ap.parse_args()
    V1, V2, EX = _mod('analyze_real_v1'), _mod('analyze_real_v2'), _mod('explore_real_v1')
    h1, h2 = V1.verify(), V2.verify()                       # refuses if any frozen file changed
    rep = json.loads(REPORT_V2.read_text(encoding='utf-8'))
    ids = V1.POOL_IDS

    # ---- sets exactly as the frozen analyses used them
    tpaths = V2.training_files()
    after2 = h2['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    c3, c3log = V2.pick_c3(sorted(V2.C3_DIR.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after2)
    c3files = [e['file'] for e in c3log if 'used_for' in e]
    d0 = [p for p in tpaths if p.name == V1.D0_NAME]
    c1 = [p for p in tpaths if p.name != V1.D0_NAME and (p.parent.name == 'c1_rerecord'
                                                           or p.name.split('_axis1_')[1][:15] < '20261211_140000')]
    c2 = [p for p in tpaths if p not in d0 and p not in c1]
    sets = {'D0 (training)': [p.name for p in d0], 'C1 (training)': [p.name for p in c1],
            'C2 (training)': [p.name for p in c2], 'C3 (test)': c3files}
    assert len(c1) == 12 and len(c2) == 12 and len(d0) == 1 and len(c3files) == 12

    inv = inventory(sets)
    inv_sum = summarize_inventory(inv)
    train = [load_gate2_trial(p) for p in tpaths]
    test = [c3[i] for i in ids]
    by_set_trials = {'C1': [load_gate2_trial(p) for p in c1], 'C2': [load_gate2_trial(p) for p in c2], 'C3': test}

    # ---- B. reproduction without refitting
    pred = predictors(rep['fits'])
    per = {m: {z['id']: errors_deg(pred[m](z), z['q']) for z in test} for m in pred}
    repro = {}
    for m in pred:
        diffs = [abs(per[m][i]['rmse'] - rep['per_trial_rmse_deg'][m][i]) for i in ids]
        mean = float(np.mean([per[m][i]['rmse'] for i in ids]))
        repro[m] = {'mean_rmse_deg_recomputed': mean, 'mean_rmse_deg_report': rep['mean_rmse_deg'][m],
                    'paper_value_deg': PAPER[m], 'max_abs_diff_per_trial_deg': float(max(diffs)),
                    'matches_report': bool(max(diffs) < 1e-9), 'matches_paper_3dp': bool(round(mean, 3) == PAPER[m])}
    m1, m2, mb = (repro[k]['mean_rmse_deg_recomputed'] for k in ('M1', 'M2', 'M2b'))
    derived = {'reduction_M2b_vs_M1_pct': 100 * (m1 - mb) / m1, 'reduction_M2b_vs_M2_pct': 100 * (m2 - mb) / m2,
               'mean_improvement_M2b_vs_M2_deg': m2 - mb,
               'n_commands_M2b_below_M2': int(sum(per['M2b'][i]['rmse'] < per['M2'][i]['rmse'] for i in ids))}

    # ---- C. breakdowns
    fam = {i: i.split('_')[0] for i in ids}
    amp = {i: int(i.split('_amp')[1].split('_')[0]) for i in ids}
    breakdown = {}
    for m in pred:
        breakdown[m] = {
            'by_waveform_rmse_deg': {f: float(np.mean([per[m][i]['rmse'] for i in ids if fam[i] == f])) for f in V1.FAMILIES},
            'by_amplitude_rmse_deg': {str(A): float(np.mean([per[m][i]['rmse'] for i in ids if amp[i] == A])) for A in V1.AMPS},
            'mean_mae_deg': float(np.mean([per[m][i]['mae'] for i in ids])),
            'mean_max_abs_deg': float(np.mean([per[m][i]['max_abs'] for i in ids])),
            'worst_max_abs_deg': float(max(per[m][i]['max_abs'] for i in ids))}
    per_session = {}
    for s, trs in by_set_trials.items():
        per_session[s] = {'role': 'held-out test' if s == 'C3' else 'in-sample (training data)',
                          'mean_rmse_deg': {m: float(np.mean([errors_deg(pred[m](z), z['q'])['rmse'] for z in trs]))
                                            for m in pred}}
    settling = {}
    for s, trs in by_set_trials.items():
        rows = EX.steady_state(trs)
        settling[s] = EX.summarize_ss(rows)

    # ---- D. leakage
    train_names = {p.name for p in tpaths}
    leak = {'c3_files_in_training': sorted(set(c3files) & train_names),
            'c3_all_recorded_after_v2_freeze': all(f.split('_axis1_')[1][:15].replace('_', '') > after2 for f in c3files),
            'v2_frozen_at_local': h2['frozen_at_local'],
            'frozen_hashes_verified': True}

    # ---- E. run-to-run variability vs model error (EXPLORATORY)
    ph = json.loads(POSTHOC.read_text(encoding='utf-8'))
    rr = {k: v['mean_deg'] for k, v in ph['repeatability_relative_response_rmse'].items()}
    by_id = {s: {z['id']: z for z in trs} for s, trs in by_set_trials.items()}
    settled = {}
    for x, y in (('C1', 'C2'), ('C2', 'C3'), ('C1', 'C3')):
        v = {i: settled_repeat_rmse_deg(by_id[x][i], by_id[y][i]) for i in ids}
        settled[f'{x}_vs_{y}'] = {'mean_deg': float(np.nanmean(list(v.values()))), 'per_command': v}
    s_mean = float(np.mean([v['mean_deg'] for v in settled.values()]))
    spread = s_mean / np.sqrt(2)
    variability = {
        'label': 'EXPLORATORY (not pre-registered)',
        'repeat_recording_rmse_deg_full_trajectory': rr,
        'repeat_recording_rmse_deg_settled_only': {k: v['mean_deg'] for k, v in settled.items()},
        'settled_only_per_command': {k: v['per_command'] for k, v in settled.items()},
        'implied_per_recording_spread_settled_deg': float(spread),
        'correction': 'An earlier version of this audit (same day) divided the FULL-trajectory value (0.22-0.24 deg) by '
                      'sqrt(2) and called it a noise floor (0.165 deg).  That is not valid: on SYNTHETIC fixtures with a '
                      'deterministic response and 0.06 deg noise the full-trajectory comparison gives 0.26 deg, because '
                      'two recordings are sampled at different instants and are compared during fast moves.  Only the '
                      'settled-only comparison (samples >= 0.3 s after a command change, positions relative to the start) '
                      'is used here.',
        'caveats': 'C1-C3 started at different positions (Section 7 of the paper); settled values relative to the start '
                   'still contain any position dependence of the settling error, so they are an upper bound on pure '
                   'repeat noise for this joint.',
        'model_settled_rmse_deg_on_C3': {m: float(np.mean([window_settled_rmse(pred[m](z), z) for z in test])) for m in pred},
        'note': 'The paired M2b-M2 difference is computed on the SAME recordings, so variation between recordings largely '
                'cancels in it; comparing the 0.096 deg improvement directly with the 0.22-0.24 deg full-trajectory '
                'recording-to-recording difference mixes two different quantities.'}


    # ---- F2. time base (EXPLORATORY, Phase 6): servo clock (realtime_tick, 1 ms) instead of the PC clock
    def device_time(z: dict, path: Path) -> dict:
        df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        ok = df[df.status == 'ok']
        td = ok.tick_unwrapped_ms.astype(float).to_numpy() / 1000.0
        assert len(td) == len(z['t'])
        return {**z, 't': td - td[0]}
    path_of = {p.name: p for p in tpaths}
    path_of.update({f: (V2.C3_DIR / f) for f in c3files})
    dev = {}
    for s_name, plist in (('C1', c1), ('C2', c2)):
        dev[s_name] = {}
        for p in plist:
            z = load_gate2_trial(p)
            dev[s_name][z['id']] = device_time(z, p)
    dev['C3'] = {}
    for f in c3files:
        z = load_gate2_trial(V2.C3_DIR / f)
        dev['C3'][z['id']] = device_time(z, V2.C3_DIR / f)
    PH = _mod('posthoc_real_v2_robustness')
    tb = {'label': 'EXPLORATORY (not pre-registered)',
          'repeat_rmse_full_trajectory_deg': {}, 'C3_model_rmse_deg_device_time_fixed_params': {}}
    for x, y in (('C1', 'C2'), ('C2', 'C3'), ('C1', 'C3')):
        tb['repeat_rmse_full_trajectory_deg'][f'{x}_vs_{y}'] = {
            'pc_clock': float(np.mean([PH.rel_rmse_deg(by_id[x][i], by_id[y][i]) for i in ids])),
            'servo_clock': float(np.mean([PH.rel_rmse_deg(dev[x][i], dev[y][i]) for i in ids]))}
    for m in pred:
        tb['C3_model_rmse_deg_device_time_fixed_params'][m] = {
            'pc_clock': repro[m]['mean_rmse_deg_recomputed'],
            'servo_clock': float(np.mean([errors_deg(pred[m](dev['C3'][i]), dev['C3'][i]['q'])['rmse'] for i in ids]))}
    def onset_aligned_rmse_deg(a: dict, b: dict) -> float:
        """Full-trajectory repeat RMSE after shifting b so that its first command change coincides with a's."""
        ka, kb = int(np.argmax(np.diff(a['u']) != 0)) + 1, int(np.argmax(np.diff(b['u']) != 0)) + 1
        shift = a['t'][ka] - b['t'][kb]
        bt = b['t'] + shift
        m = (a['t'] >= max(bt[0], 0.0)) & (a['t'] <= bt[-1])
        qa = a['q'][m] - a['q'][0]
        qb = np.interp(a['t'][m], bt, b['q'] - b['q'][0])
        return float(np.sqrt(np.mean(((qa - qb) * DEG_PER_TICK) ** 2)))
    onset = {}
    for x, y in (('C1', 'C2'), ('C2', 'C3'), ('C1', 'C3')):
        onset[f'{x}_vs_{y}'] = float(np.mean([onset_aligned_rmse_deg(by_id[x][i], by_id[y][i]) for i in ids]))
    lag = [by_id[s_][i]['t'][int(np.argmax(np.diff(by_id[s_][i]['u']) != 0)) + 1] for s_ in ('C1', 'C2', 'C3') for i in ids]
    tb['repeat_rmse_full_trajectory_onset_aligned_deg'] = onset
    tb['first_command_change_time_s'] = {'min': float(min(lag)), 'max': float(max(lag)), 'std': float(np.std(lag))}
    dts = np.concatenate([np.diff(z['t']) for d in dev.values() for z in d.values()])
    tb['servo_clock_intervals_ms'] = {'mean': float(dts.mean() * 1e3), 'median': float(np.median(dts) * 1e3),
                                      'std': float(dts.std() * 1e3), 'min': float(dts.min() * 1e3), 'max': float(dts.max() * 1e3)}
    tb['note'] = ('Parameters were fitted with PC-clock time and are NOT refitted; a servo-clock fit would be a new, '
                  'separate analysis.  realtime_tick is read in the same status packet as the position, so it timestamps '
                  'the sample more directly than the PC clock (15.625 ms resolution).')

    out = {'label': 'POST-HOC AUDIT of REAL_HARDWARE_COMMANDED_SINGLE_JOINT data (2026-12-11); no new data, no refit '
                    'unless --refit', 'run_at': datetime.now().isoformat(timespec='seconds'),
           'static_readonly_capture': {'file': STATIC_CSV.name, 'rows': int(len(pd.read_csv(STATIC_CSV))),
                                       'label': 'REAL_STATIC (torque off, not actuator-response data)'},
           'inventory_summary': inv_sum,
           'sampling_used_trials': sampling(train + test),
           'reproduction_without_refit': repro, 'derived_numbers': derived,
           'fitted_parameters_from_report': rep['fits'],
           'C3_breakdown': breakdown, 'per_session_rmse': per_session,
           'settling_error_ticks_by_set': settling, 'leakage': leak, 'variability_vs_model_error': variability,
           'time_base_sensitivity': tb}

    if a.refit:
        t0 = time.time()
        pred_r, info_r = V2.fit_all(train)
        per_r = {m: {z['id']: V2.rmse_deg(pred_r[m](z), z['q']) for z in test} for m in pred_r}
        out['refit_reproduction'] = {
            'seconds': time.time() - t0,
            'theta_refit': info_r,
            'max_abs_diff_c3_rmse_deg': {m: float(max(abs(per_r[m][i] - rep['per_trial_rmse_deg'][m][i]) for i in ids))
                                         for m in per_r},
            'mean_rmse_deg_refit': {m: float(np.mean(list(v.values()))) for m, v in per_r.items()}}

    a.out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(inv).to_csv(a.out / 'p1_inventory.csv', index=False, encoding='utf-8')
    name = 'p1_audit_refit.json' if a.refit else 'p1_audit.json'
    (a.out / name).write_text(json.dumps(out, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({k: out[k] for k in ('reproduction_without_refit', 'derived_numbers', 'leakage')}, indent=2,
                     default=float))


if __name__ == '__main__':
    main()
