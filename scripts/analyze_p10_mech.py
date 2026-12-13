"""Confirmatory analysis of the P10 mechanism studies on servo ID 1.  Written 2026-12-12 by Claude Code (AI).
DRAFT until frozen (`--freeze`); the REAL analysis verifies the hashes and runs once per study.

  A1  Goal PWM sweep        primary H-A1b, H-A1c; secondary H-A1a
  A2  position range        primary H-A2b;        secondary H-A2a
  M   added mass            primary H-M1;         secondary estimate of the change of h
  V   Profile Velocity      primary H-V1;         secondary H-V2

c and h are PHENOMENOLOGICAL components of the settling error in encoder ticks (p10_analysis docstring): they are
not measured gravity torques or friction forces.  A supported prediction is consistent with the working model H_GF;
it does not prove it.  Pre-registration: results/run_2026-12-12_p10_prereg/PREREGISTRATION_P10_MECH.md

  py scripts/analyze_p10_mech.py --freeze
  py scripts/analyze_p10_mech.py --study A1            (REAL, once per study)
  py scripts/analyze_p10_mech.py --study A1 --fixture-dir DIR --out DIR/out
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import p10_analysis as A  # noqa: E402
from maxe1lab import p10_commands as P  # noqa: E402

PREREG_DIR = ROOT / 'results' / 'run_2026-12-12_p10_prereg'
PREREG = PREREG_DIR / 'PREREGISTRATION_P10_MECH.md'
HASHFILE = PREREG_DIR / 'prereg_hash_p10_mech.json'
DATA = ROOT / 'data' / 'real' / 'p10_incoming'
CODE_FILES = ['scripts/analyze_p10_mech.py', 'src/maxe1lab/p10_analysis.py', 'src/maxe1lab/p10_commands.py',
              'src/maxe1lab/compensation.py', 'src/maxe1lab/real_trials.py', 'src/maxe1lab/gate2_control.py',
              'hardware_write_approved/maxe1_p10_single_joint.py', 'scripts/run_p10_session.py']
COMPLETE_MAX_SHORTFALL = 15.0      # a 30-tick move "completed" if it ended <= 15 ticks short
STALL_MIN_SHORTFALL = 20.0         # ... "stalled" if it ended >= 20 ticks short
MIN_START_DISTANCE = 15.0          # a move counts only if the joint was >= 15 ticks from the new target when it jumped
A1B = 'H_A1b_raise_stalls_lower_unaffected [primary]'
A1C = 'H_A1c_threshold_in_40_50 [primary]'
A1A = 'H_A1a_offset_unchanged_far_above_threshold [secondary]'
A2B = 'H_A2b_c_larger_in_high_range [primary]'
A2A = 'H_A2a_h_same_in_both_ranges [secondary]'
M1 = 'H_M1_c_increases_with_mass [primary]'
V1 = 'H_V1_rate_follows_setting [primary]'
V2 = 'H_V2_static_offsets_unchanged [secondary]'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def freeze() -> None:
    if HASHFILE.exists():
        raise SystemExit('already frozen')
    h = {'frozen_at_local': datetime.now().isoformat(timespec='seconds'),
         'files': {'prereg': {PREREG.name: sha(PREREG)}, 'code': {f: sha(ROOT / f) for f in CODE_FILES}}}
    HASHFILE.write_text(json.dumps(h, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(h, indent=2))


def verify() -> dict:
    if not HASHFILE.exists():
        raise SystemExit('P10 mechanism studies are not frozen; refusing to analyse real data')
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    bad = [f for g, d in h['files'].items() for f, s in d.items() if sha(PREREG if g == 'prereg' else ROOT / f) != s]
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED: {bad}; refusing to analyse')
    return h


# ------------------------------------------------------------------------------------------------------------ A1
def _a1_row(pwm, session, file, h, pw, source) -> dict:
    return {'pwm': int(pwm), 'session': session, 'file': file, 'move': h['move'], 'shortfall': h['shortfall'],
            'informative': h['start_distance'] >= MIN_START_DISTANCE, 'source': source,
            'pwm_at_eval': float(pw[h['end_index']]) if pw is not None else np.nan}


def _slot(session, label, repeat) -> tuple:
    return (session, label, int(repeat) if repeat is not None else None)


def _a1_moves(used, stopped=(), all_attempts=False) -> tuple[pd.DataFrame, list[dict]]:
    """Moves of the A1 runs.  STOPPED RUNS ARE NOT DISCARDED: whether a move is made depends on direction and PWM, so
    a run that stopped (safety rule or operator) still carries results.  From a stopped run every move whose hold ended
    before the stop counts like a move of a completed run; the move in progress at the stop is listed separately
    (`in_progress_at_stop`), never counted as completed or stalled.
    Primary: one recording per slot (session, PWM, repeat) -- the first completed one if there is one, otherwise the
    stopped one.  all_attempts=True (sensitivity): every completed and stopped attempt of every slot."""
    rows, in_progress = [], []
    done_slots = {_slot(z['session'], z['label'], z['repeat']) for z in used}
    for z in used:
        for h in A.holds(z, 1.0):
            rows.append(_a1_row(z['condition']['goal_pwm'], z['session'], z['file'], h, z.get('pwm'), 'completed_run'))
    first_stop: dict = {}
    for s in sorted(stopped, key=lambda r: r.get('stamp') or ''):
        if s.get('experiment') != 'A1' or not s.get('condition'):
            continue
        slot = _slot(s['session'], s['label'], s['repeat'])
        if not all_attempts and (slot in done_slots or slot in first_stop):
            continue
        first_stop.setdefault(slot, s)
        last = s.get('last_time_s')
        for h in s.get('holds_before_stop', []):
            if h['hold_s'] < 1.0:
                continue
            if last is not None and h['end_s'] >= last:
                in_progress.append({'file': s['file'], 'stop_reason': s['stop_reason'], 'pwm': s['condition']['goal_pwm'],
                                    'move': h['move'], 'shortfall_at_stop': h['shortfall']})
                continue
            rows.append(_a1_row(s['condition']['goal_pwm'], s['session'], s['file'], h, None, 'stopped_run'))
    return pd.DataFrame(rows), in_progress


def _a1_summary(d: pd.DataFrame) -> dict:
    out = {}
    for pwm, g in d.groupby('pwm'):
        inf = g[g.informative]
        res = {}
        for mv in ('raise', 'lower'):
            s = inf[inf.move == mv].shortfall.to_numpy()
            done, stall = int((s <= COMPLETE_MAX_SHORTFALL).sum()), int((s >= STALL_MIN_SHORTFALL).sum())
            res[mv] = {'n': int(len(s)), 'completed': done, 'stalled': stall,
                       'completed_fraction': done / len(s) if len(s) else None,
                       'completed_fraction_wilson95': A.wilson(done, len(s)),
                       'stalled_fraction': stall / len(s) if len(s) else None,
                       'shortfall_mean_all': float(s.mean()) if len(s) else None,
                       'shortfall_completed_mean': float(s[s <= COMPLETE_MAX_SHORTFALL].mean()) if done else None,
                       'shortfall_all': s.tolist()}
        res['n_not_informative'] = int((~g.informative).sum())
        rr = inf[inf.move == 'raise']
        res['raise_completed_fraction_by_recording'] = {           # moves of one run are not independent
            f: float((x.shortfall <= COMPLETE_MAX_SHORTFALL).mean()) for f, x in rr.groupby('file')}
        res['pwm_at_eval_mean_abs'] = float(np.nanmean(np.abs(g.pwm_at_eval))) if g.pwm_at_eval.notna().any() else None
        out[int(pwm)] = res
    return out


def _a1_slots(used, stopped) -> set:
    return ({_slot(z['session'], z['label'], z['repeat']) for z in used}
            | {_slot(s['session'], s['label'], s['repeat']) for s in stopped
               if s.get('experiment') == 'A1' and s.get('condition')})


def study_a1(used, stopped=()) -> dict:
    """Moves are counted when informative (>= 15 ticks to go when the target jumped).  A stalled move is a RESULT
    (the joint did not make the move with that Goal PWM), not a missing value; stopped runs: see _a1_moves."""
    d, in_progress = _a1_moves(used, stopped)
    need = set(P.A1_PWM_ORDER)
    n_needed = 2 * len(P.A1_PWM_ORDER)
    slots = _a1_slots(used, stopped)
    if d.empty or len(slots) != n_needed or not need <= set(d.pwm):
        return {'complete_design': False, 'n_slots_with_a_recording': len(slots), 'n_slots_needed': n_needed,
                'per_pwm': _a1_summary(d) if not d.empty else {}, 'in_progress_at_stop': in_progress}
    out = _a1_decide(d)
    out['in_progress_at_stop'] = in_progress
    out['n_moves_from_stopped_runs'] = int((d.source == 'stopped_run').sum())
    if any(s.get('experiment') == 'A1' for s in stopped):
        da, _ = _a1_moves(used, stopped, all_attempts=True)
        alt = _a1_decide(da)
        out['sensitivity_all_attempts'] = {
            k: alt[k]['supported'] for k in (A1B, A1C, A1A) if k in alt} if alt.get('complete_design') else alt
    return out


def _a1_decide(d: pd.DataFrame) -> dict:
    summ = _a1_summary(d)
    if any(summ[p][mv]['n'] == 0 for p in (25, 35, 265) for mv in ('raise', 'lower')):
        return {'complete_design': False, 'per_pwm': summ, 'note': 'no informative raise or lower move at a key PWM'}
    levels = sorted(summ)
    ref_r = summ[265]['raise']['shortfall_completed_mean']
    ref_l = summ[265]['lower']['shortfall_mean_all']
    hb = {}
    for p in (25, 35):
        lo = summ[p]['lower']
        hb[p] = {'raise_stalled_fraction': summ[p]['raise']['stalled_fraction'],
                 'lower_completed_fraction': lo['completed_fraction'],
                 'lower_mean_shortfall_minus_265': lo['shortfall_mean_all'] - ref_l}
    hb['supported'] = bool(all(hb[p]['raise_stalled_fraction'] >= 0.8 and hb[p]['lower_completed_fraction'] == 1.0
                               and abs(hb[p]['lower_mean_shortfall_minus_265']) <= 3.0 for p in (25, 35)))
    frac = {p: summ[p]['raise']['completed_fraction'] for p in levels}
    above = [p for p in levels if all(frac[q] is not None and frac[q] >= 0.5 for q in levels if q >= p)]
    thr = min(above) if above else None
    hc = {'raise_completed_fraction_by_pwm': frac, 'lowest_pwm_from_which_all_complete_at_least_half': thr,
          'supported': bool(thr in (40, 45, 50) and frac[25] < 0.5 and frac[35] < 0.5)}
    ha = {p: (abs(summ[p]['raise']['shortfall_completed_mean'] - ref_r)
              if summ[p]['raise']['shortfall_completed_mean'] is not None and ref_r is not None else None)
          for p in (60, 120)}
    h_a = {'abs_diff_from_265_ticks': ha, 'supported': bool(all(v is not None and v <= 2.0 for v in ha.values()))}
    per_session = {s: _a1_summary(d[d.session == s]) for s in sorted(d.session.unique())}
    return {'complete_design': True, 'per_pwm': summ, A1B: hb, A1C: hc, A1A: h_a,
            'per_session_raise_completed_fraction': {s: {p: v['raise']['completed_fraction'] for p, v in x.items()}
                                                     for s, x in per_session.items()},
            'reading': 'A1 separates (i) a PWM-limit cause (offsets would change at 60-120: H-A1a) and (ii) symmetric '
                       'friction without a direction-independent component (raising would still work at 25-35: H-A1b, '
                       'H-A1c).  It does NOT separate gravity from a constant torque offset or from strongly '
                       'direction-dependent friction: all three predict the same A1 result (synthetic check); M and A2 '
                       'are the tests that separate them.'}


# ------------------------------------------------------------------------------------------------- A2, M (c and h)
def rows_by_level(used, min_hold=1.0) -> pd.DataFrame:
    rows = []
    for z in used:
        for h in A.holds(z, min_hold):
            rows.append({'file': z['file'], 'command': z['command'], 'mass_g': z['condition']['mass_g'], **h})
    return pd.DataFrame(rows)


def ch_by_level(df: pd.DataFrame) -> pd.DataFrame:
    """Per recording and nominal level: c and h from the raise/lower hold pair at that level."""
    out = []
    for (f, L), g in df.groupby(['file', 'level_nominal']):
        sr, sl = g[g.move == 'raise'].shortfall, g[g.move == 'lower'].shortfall
        if len(sr) and len(sl):
            out.append({'file': f, 'command': g.command.iloc[0], 'level': L, 'mass_g': g.mass_g.iloc[0],
                        'c': (sr.mean() - sl.mean()) / 2, 'h': (sr.mean() + sl.mean()) / 2,
                        's_raise': sr.mean(), 's_lower': sl.mean()})
    return pd.DataFrame(out)


def welch_diff(a, b) -> dict:
    """mean(a) - mean(b) with a Welch t 95 % CI (one value per recording)."""
    from scipy.stats import t as tdist
    a, b = np.asarray(a, float), np.asarray(b, float)
    va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
    se = float(np.sqrt(va + vb))
    d = float(a.mean() - b.mean())
    if se == 0:
        return {'diff': d, 'se': 0.0, 'df': None, 'ci95': [d, d], 'n': [int(len(a)), int(len(b))]}
    df = float((va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1)))
    h = float(tdist.ppf(0.975, df)) * se
    return {'diff': d, 'se': se, 'df': df, 'ci95': [d - h, d + h], 'n': [int(len(a)), int(len(b))]}


def study_a2(used) -> dict:
    """Unit: the recording.  c and h of a recording = means over its 5 levels.  High range minus low range, Welch."""
    d = ch_by_level(rows_by_level(used))
    if d.empty:
        return {'complete_design': False}
    per_run = d.groupby('file').agg(command=('command', 'first'), c=('c', 'mean'), h=('h', 'mean'),
                                    n_levels=('level', 'size'), mean_level=('level', 'mean')).reset_index()
    per_run['range'] = np.where(per_run.mean_level > 1500, 'hi', 'lo')
    counts = per_run.command.value_counts().to_dict()
    complete = all(counts.get(c, 0) == P.A2_ORDER.count(c) for c in set(P.A2_ORDER)) and (per_run.n_levels == 5).all()
    if not complete:
        return {'complete_design': False, 'runs_per_command': counts}
    hi, lo = per_run[per_run.range == 'hi'], per_run[per_run.range == 'lo']
    c, h = welch_diff(hi.c, lo.c), welch_diff(hi.h, lo.h)
    return {'complete_design': True, 'per_recording': per_run.to_dict('records'),
            'per_level': d.groupby('level')[['c', 'h', 's_raise', 's_lower']].mean().reset_index().to_dict('records'),
            'centre_distance_ticks': float(hi.mean_level.mean() - lo.mean_level.mean()),
            A2B: {'c_hi_minus_lo': c, 'supported': bool(c['ci95'][0] > 0)},
            A2A: {'h_hi_minus_lo': h, 'margin_ticks': 1.0,
                  'supported': bool(-1.0 <= h['ci95'][0] and h['ci95'][1] <= 1.0)},
            'secondary_within_recording_slopes_per_100_ticks': {
                'c': A.within_slope(d.level / 100, d.c, d.file), 'h': A.within_slope(d.level / 100, d.h, d.file)},
            'reading': 'gravity (cos of the elevation) predicts c larger in the high range (arm nearer horizontal); a '
                       'constant torque offset predicts no change; an elastic element predicts a change that depends '
                       'on where it is centred; load-dependent friction predicts h changing together with c'}


def study_m(used) -> dict:
    """Unit: the recording (c, h = means over its 3 levels).  OLS on mass over 12 recordings (ABCCBA twice)."""
    d = ch_by_level(rows_by_level(used))
    if d.empty or set(d.mass_g) != set(P.M_ORDER) or d.file.nunique() != len(P.M_ORDER):
        return {'complete_design': False}
    per_run = d.groupby('file').agg(mass_g=('mass_g', 'first'), c=('c', 'mean'), h=('h', 'mean')).reset_index()
    c, h = A.ols_slope(per_run.mass_g, per_run.c), A.ols_slope(per_run.mass_g, per_run.h)
    by = per_run.groupby('mass_g')[['c', 'h']].mean()
    return {'complete_design': True, 'per_recording': per_run.to_dict('records'),
            'by_mass': by.reset_index().to_dict('records'),
            M1: {'c_slope_per_gram': c, 'monotonic_means': bool(by.c[0] < by.c[20] < by.c[40]),
                 'supported': bool(c['ci95'][0] > 0)},
            'secondary_h_change_with_mass': {
                'h_slope_per_gram': h, 'h_change_at_40g': {'estimate': 40 * h['slope'],
                                                           'ci95': [40 * h['ci95'][0], 40 * h['ci95'][1]]},
                'note': 'estimate only, no decision (low power for equivalence; load-dependent friction is plausible '
                        'in a geared servo)'},
            'reading': 'only a load that scales with mass (gravity) predicts c growing with mass; a torque offset or '
                       'an elastic element does not'}


def study_v(used) -> dict:
    out = {}
    for v in sorted({z['condition']['profile_velocity'] for z in used}):
        zs = [z for z in used if z['condition']['profile_velocity'] == v]
        steps = [z for z in zs if z['command'] == 'V_steps']
        rates = sum((A.move_rate(z, 100.0) for z in steps), [])
        peaks = sum((A.max_slope(z, 100.0) for z in steps), [])
        dec = A.decompose(sum((A.holds(z, 1.0) for z in steps), []))
        out[v] = {'n_runs': len(zs), 'configured_rate_tick_s': 469.0 * v / 30, 'median_measured_rate_tick_s':
                  float(np.median(rates)) if rates else None, 'n_moves_rated': len(rates),
                  'median_largest_two_sample_rate_tick_s (descriptive)': float(np.median(peaks)) if peaks else None,
                  'decomposition': dec}
    if set(out) != set(P.V_ORDER) or len(used) != 2 * len(P.V_ORDER):
        return {'complete_design': False, 'per_velocity': out}
    if any(out[v]['median_measured_rate_tick_s'] is None for v in (15, 30)):
        return {'complete_design': False, 'per_velocity': out, 'note': 'no rated 120-tick move at v = 15 or 30'}
    h1 = {v: out[v]['median_measured_rate_tick_s'] / out[v]['configured_rate_tick_s'] for v in (15, 30)}
    h2 = {v: {k: abs(out[v]['decomposition'][k] - out[30]['decomposition'][k]) for k in ('s_raise', 's_lower')}
          for v in (15, 45)}
    return {'complete_design': True, 'per_velocity': out,
            V1: {'ratio_measured_to_configured': h1, 'supported': bool(all(0.9 <= r <= 1.1 for r in h1.values()))},
            V2: {'abs_diff_from_v30_ticks': h2,
                 'supported': bool(all(x <= 1.5 for d_ in h2.values() for x in d_.values()))}}


STUDIES = {'A1': study_a1, 'A2': study_a2, 'M': study_m, 'V': study_v}
DECISIONS = {'A1': [A1B, A1C, A1A], 'A2': [A2B, A2A], 'M': [M1], 'V': [V1, V2]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--freeze', action='store_true')
    ap.add_argument('--study', choices=list(STUDIES))
    ap.add_argument('--fixture-dir', type=Path)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    if a.freeze:
        freeze()
        return
    if not a.study:
        raise SystemExit('give --study')
    if a.fixture_dir:
        label, after, base, out = 'SYNTHETIC_FIXTURE', None, a.fixture_dir / a.study, a.out or (a.fixture_dir / 'out')
    else:
        h = verify()
        label, base, out = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT', DATA / a.study, ROOT / 'results' / f'run_p10_{a.study}'
        after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
        if out.exists():
            raise SystemExit(f'{out} exists: the confirmatory analysis runs once')
    used, log = A.load_folder(base, after)
    used = [z for z in used if z['experiment'] == a.study]
    stopped = [s for s in A.load_stopped(base, after) if s.get('experiment') == a.study]
    rep = {'label': label, 'study': a.study, 'run_at': datetime.now().isoformat(timespec='seconds'), 'log': log,
           'stopped_runs': stopped, 'n_used': len(used),
           **(study_a1(used, stopped) if a.study == 'A1' else STUDIES[a.study](used))}
    out.mkdir(parents=True, exist_ok=True)
    (out / f'p10_{a.study}_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({k: v for k, v in rep.items() if k.startswith('H_') or k in ('label', 'n_used', 'complete_design')},
                     indent=1, default=float))


if __name__ == '__main__':
    main()
