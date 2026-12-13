"""C4/R analysis (results/run_2026-12-12_c4r_prereg/PREREGISTRATION_C4R*.md): fixed models on unseen waveforms (C4)
and repeated recordings over two sessions (R).

Written 2026-12-11 by Claude Code (AI).  Offline only - reads CSV/JSON files, never opens a port.
Models are NOT refitted: the parameters are the ones in results/run_real_v2/real_v2_report.json (fitted on the 25
REAL-v1 training trials).  The C3 numbers are only quoted for context.

Modes
  --freeze             after the researcher has accepted the draft and saved it as PREREGISTRATION_C4R.md: writes
                       prereg_hash_c4r.json (refuses if it exists) with SHA-256 of the pre-registration, the code, the
                       parameter source and the freeze time.
  (default, real)      verifies the hashes; uses files in data/real/c4r_incoming/S1, S2 recorded after the freeze;
                       runs once -> results/run_c4r/ (refuses if it exists).
  --fixture-dir DIR    SYNTHETIC test mode: DIR/S1, DIR/S2 hold synthetic captures; no hash check.
Unit of analysis
  C4: the command (8), each averaged over its valid recordings (normally one per session).
  R : the recording (3 commands x 3 repeats x 2 sessions), summarised per session; samples are never treated as
      independent observations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.c4_commands import C4_NAMES, HOME, R_NAMES, START_WINDOW, T_PRE  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

PREREG_DIR = ROOT / 'results' / 'run_2026-12-12_c4r_prereg'
PREREG = PREREG_DIR / 'PREREGISTRATION_C4R.md'
HASHFILE = PREREG_DIR / 'prereg_hash_c4r.json'
PARAMS = ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json'
DATA = ROOT / 'data' / 'real' / 'c4r_incoming'
OUT_REAL = ROOT / 'results' / 'run_c4r'
SESSIONS = ('S1', 'S2')
MODELS = ('M1', 'M2', 'M2a', 'M2b')
SEED, BOOT_N, PRACTICAL_FRAC, H3_MIN_TICKS, MIN_C4_COMMANDS = 20261212, 10_000, 0.10, 3.0, 6
CODE_FILES = ['scripts/analyze_c4r.py', 'src/maxe1lab/c4_commands.py', 'src/maxe1lab/gate2_control.py',
              'hardware_write_approved/maxe1_c4r_single_joint.py', 'src/maxe1lab/models.py',
              'src/maxe1lab/m2_identification.py', 'src/maxe1lab/m2_asym.py', 'src/maxe1lab/real_trials.py']


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def predictors(fits: dict) -> dict:
    th1, t2, ta, tb = fits['M1'], fits['M2']['theta'], fits['M2a']['theta'], fits['M2b']['theta']
    return {'M1': lambda z: rollout(z['t'], z['u'], z['q'][0], 'M1', th1),
            'M2': lambda z: M.predict(z, t2),
            'M2a': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], ta),
            'M2b': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], tb)}


def window_metrics(pred, z: dict) -> dict:
    """Open-loop rollout over the WHOLE command sequence (from q0); errors on the waveform window t >= T_PRE."""
    m = z['t'] >= T_PRE
    e = (np.asarray(pred, float)[m] - z['q'][m]) * DEG_PER_TICK
    return {'rmse': float(np.sqrt(np.mean(e * e))), 'mae': float(np.mean(np.abs(e))), 'max_abs': float(np.max(np.abs(e))),
            'n_window': int(m.sum())}


def load_session(folder: Path, after: str | None) -> tuple[list, list]:
    """Valid recordings and a log of every attempt (with the exclusion reason)."""
    trials, log = [], []
    for p in sorted(folder.glob('c4r_*.csv')):
        stamp = p.name.split('_axis1_')[1][:15].replace('_', '')
        if after is not None and stamp <= after:
            log.append({'file': p.name, 'skipped': 'recorded before the freeze'})
            continue
        side = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
        try:
            z = load_gate2_trial(p)
            start = side.get('start_position')
            if start is None or abs(start - HOME) > START_WINDOW:
                raise ValueError(f'start position {start} outside {HOME}+-{START_WINDOW}')
            probe = side.get('start_probe')
            if probe is None or abs(start - probe) > 3:
                raise ValueError(f'start moved between probe ({probe}) and run ({start}) by more than 3 ticks')
        except ValueError as exc:
            log.append({'file': p.name, 'excluded': str(exc)})
            continue
        z.update(session=side.get('session'), repeat=side.get('repeat'), command=side['plan']['name'],
                 start=start, stamp=stamp, file=p.name,
                 controller_voltage_0p1v=(side.get('preflight_values') or {}).get('controller_voltage_0p1v'))
        trials.append(z)
        log.append({'file': p.name, 'used': f"{z['command']} {z['session']} r{z['repeat']}"})
    return trials, log


def holds(trials: list, min_hold: float = 0.6) -> list:
    """Same definition as explore_real_v1.steady_state (q - u at the end of every constant-command segment of
    >= min_hold s that follows a command change), restricted to segments that START inside the evaluated window."""
    rows = []
    for z in trials:
        t, u, q = z['t'], z['u'], z['q']
        ch = np.r_[0, np.where(np.diff(u) != 0)[0] + 1, len(u)]
        for a, b in zip(ch[:-1], ch[1:]):
            if a == 0 or t[a] < T_PRE or t[b - 1] - t[a] < min_hold:
                continue
            rows.append({'recording': z['file'], 'session': z['session'], 'command': z['command'],
                         'direction': 'up' if u[a] > u[a - 1] else 'down', 'jump': float(u[a] - u[a - 1]),
                         'level_ticks': float(u[b - 1]), 'err_ticks': float(q[b - 1] - u[b - 1]),
                         'hold_s': float(t[b - 1] - t[a])})
    return rows


def paired_test(per_cmd: dict, names: list, rng) -> dict:
    res = {}
    m2_mean = float(np.mean([per_cmd['M2'][n] for n in names]))
    for key, new in (('H1_M2b_minus_M2', 'M2b'), ('H2_M2a_minus_M2', 'M2a')):
        d = np.array([per_cmd[new][n] - per_cmd['M2'][n] for n in names])
        boot = d[rng.integers(0, len(d), (BOOT_N, len(d)))].mean(axis=1)
        p = float(wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
        res[key] = {'mean_deg': float(d.mean()), 'ci95': [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
                    'p_raw': p, 'n_new_better': int((d < 0).sum()), 'n': len(d),
                    'practical_threshold_deg': PRACTICAL_FRAC * m2_mean, 'per_command': dict(zip(names, d.tolist()))}
    ps = sorted(res.values(), key=lambda c: c['p_raw'])
    for k, c in enumerate(ps):
        c['p_holm'] = min(1.0, max(cj['p_raw'] * (len(ps) - j) for j, cj in enumerate(ps[:k + 1])))
    for c in res.values():
        stat = c['mean_deg'] < 0 and c['ci95'][1] < 0 and c['p_holm'] < 0.05
        practical = -c['mean_deg'] >= c['practical_threshold_deg']
        c['verdict'] = ('supported' if stat and practical else
                        'statistically supported, below practical threshold' if stat else 'not supported')
    return res


def h3_clustered(rows: list, rng) -> dict:
    """Down - up settling error; bootstrap over RECORDINGS (holds of one recording are not independent)."""
    recs = sorted({r['recording'] for r in rows})
    dn = [r['err_ticks'] for r in rows if r['direction'] == 'down']
    up = [r['err_ticks'] for r in rows if r['direction'] == 'up']
    if not dn or not up:
        return {'n_down': len(dn), 'n_up': len(up), 'verdict': 'not evaluable'}
    by = {k: ([r['err_ticks'] for r in rows if r['recording'] == k and r['direction'] == 'down'],
              [r['err_ticks'] for r in rows if r['recording'] == k and r['direction'] == 'up']) for k in recs}
    boot = []
    for _ in range(BOOT_N):
        pick = rng.choice(len(recs), len(recs), replace=True)
        d = sum((by[recs[i]][0] for i in pick), [])
        u = sum((by[recs[i]][1] for i in pick), [])
        if d and u:
            boot.append(np.mean(d) - np.mean(u))
    lo, hi = float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    return {'n_down': len(dn), 'n_up': len(up), 'n_recordings': len(recs), 'mean_down': float(np.mean(dn)),
            'mean_up': float(np.mean(up)), 'diff_ticks': float(np.mean(dn) - np.mean(up)), 'ci95': [lo, hi],
            'threshold_ticks': H3_MIN_TICKS, 'verdict': 'replicated' if lo > H3_MIN_TICKS else 'not replicated'}


def settled_mask(t: np.ndarray, u: np.ndarray, settle_s: float = 0.3) -> np.ndarray:
    """True where the command has been constant for at least settle_s (insensitive to sampling phase)."""
    last = np.zeros(len(u))
    for k in range(1, len(u)):
        last[k] = t[k] if u[k] != u[k - 1] else last[k - 1]
    return (t - last) >= settle_s


def rel_rmse_deg(a: dict, b: dict, settled_only: bool = False) -> float:
    """RMSE between two recordings of the same command on the evaluated window (b interpolated onto a's grid).
    The full-window value also contains the effect of the two recordings being sampled at different instants
    (during a 470 tick/s move, 20 ms of phase is about 9 ticks); settled_only=True keeps only samples where the
    command has been constant >= 0.3 s in both recordings, which removes that effect."""
    ma = (a['t'] >= T_PRE) & (a['t'] <= b['t'][-1])
    if settled_only:
        sb = settled_mask(b['t'], b['u']).astype(float)
        ma &= settled_mask(a['t'], a['u']) & (np.interp(a['t'], b['t'], sb) == 1.0)
    if not ma.any():
        return float('nan')
    qb = np.interp(a['t'][ma], b['t'], b['q'])
    return float(np.sqrt(np.mean(((a['q'][ma] - qb) * DEG_PER_TICK) ** 2)))


def reproducibility(rtrials: list, per_rec: dict) -> dict:
    out = {'per_session': {}, 'pairs': {'within_session': [], 'between_session': []}}
    d_all = []
    for s in SESSIONS:
        ts = [z for z in rtrials if z['session'] == s]
        d = np.array([per_rec['M2b'][z['file']]['rmse'] - per_rec['M2'][z['file']]['rmse'] for z in ts])
        d_all += [(s, z['command'], x) for z, x in zip(ts, d)]
        out['per_session'][s] = {
            'n_recordings': len(ts),
            'mean_rmse_deg': {m: float(np.mean([per_rec[m][z['file']]['rmse'] for z in ts])) if ts else None for m in MODELS},
            'mean_d_M2b_minus_M2_deg': float(d.mean()) if len(d) else None,
            'n_M2b_better': int((d < 0).sum())}
    for i, a in enumerate(rtrials):
        for b in rtrials[i + 1:]:
            if a['command'] != b['command']:
                continue
            key = 'within_session' if a['session'] == b['session'] else 'between_session'
            out['pairs'][key].append({'command': a['command'], 'a': a['file'], 'b': b['file'], 'rmse_deg': rel_rmse_deg(a, b),
                                      'settled_rmse_deg': rel_rmse_deg(a, b, settled_only=True)})
    mean = lambda k, f: (float(np.nanmean([p[f] for p in out['pairs'][k]])) if out['pairs'][k] else None)
    out['repeat_rmse_deg'] = {'within_session_mean': mean('within_session', 'rmse_deg'),
                              'between_session_mean': mean('between_session', 'rmse_deg'),
                              'within_session_settled_mean': mean('within_session', 'settled_rmse_deg'),
                              'between_session_settled_mean': mean('between_session', 'settled_rmse_deg'),
                              'note': 'full-window values include sampling-phase differences between recordings; '
                                      'settled values compare only samples >= 0.3 s after a command change'}
    if out['repeat_rmse_deg']['within_session_settled_mean'] is not None:
        out['settled_per_recording_spread_deg'] = out['repeat_rmse_deg']['within_session_settled_mean'] / np.sqrt(2)
    if d_all:
        dd = np.array([x for _, _, x in d_all])
        cell = {}
        for s, c, x in d_all:
            cell.setdefault((s, c), []).append(x)
        resid = np.concatenate([np.asarray(v) - np.mean(v) for v in cell.values()])
        sd_rep = float(np.sqrt(np.sum(resid ** 2) / max(len(resid) - len(cell), 1)))
        sm = [out['per_session'][s]['mean_d_M2b_minus_M2_deg'] for s in SESSIONS
              if out['per_session'][s]['mean_d_M2b_minus_M2_deg'] is not None]
        out['improvement'] = {
            'mean_of_session_means_deg': float(np.mean(sm)), 'session_means_deg': sm,
            'between_session_difference_deg': float(sm[0] - sm[1]) if len(sm) == 2 else None,
            'sd_between_repeats_deg': sd_rep,
            'effect_size_mean_over_sd_repeats': float(np.mean(sm) / sd_rep) if sd_rep > 0 else None,
            'fraction_recordings_M2b_better': float(np.mean(dd < 0))}
        both_neg = len(sm) == 2 and all(x < 0 for x in sm)
        out['R1_verdict'] = ('reproduced' if both_neg and np.mean(dd < 0) >= 0.8 else 'not reproduced')
    return out


def level_decomposition(rows: list) -> dict:
    """EXPLORATORY (Phase 5).  For every command level reached from BOTH directions (stair_mixed: +50, 0, -50 relative
    to HOME): mean = (e_down + e_up)/2 (a direction-independent, load-like part) and half_diff = (e_down - e_up)/2
    (a direction-dependent, hysteresis-like part).  Descriptive only; it does not identify a physical cause."""
    out = {}
    for lv in sorted({r['level_ticks'] for r in rows}):
        dn = [r['err_ticks'] for r in rows if r['level_ticks'] == lv and r['direction'] == 'down']
        up = [r['err_ticks'] for r in rows if r['level_ticks'] == lv and r['direction'] == 'up']
        if dn and up:
            out[str(int(lv))] = {'n_down': len(dn), 'n_up': len(up), 'e_down': float(np.mean(dn)), 'e_up': float(np.mean(up)),
                                 'mean_ticks': float((np.mean(dn) + np.mean(up)) / 2),
                                 'half_diff_ticks': float((np.mean(dn) - np.mean(up)) / 2)}
    return {'label': 'EXPLORATORY, descriptive', 'levels': out}


def analyse(trials: list, fits: dict, c3_mean: dict | None) -> dict:
    pred = predictors(fits)
    per_rec = {m: {z['file']: window_metrics(pred[m](z), z) for z in trials} for m in MODELS}
    c4 = [z for z in trials if z['command'] in C4_NAMES]
    rr = [z for z in trials if z['command'] in R_NAMES]
    present = [n for n in C4_NAMES if any(z['command'] == n for z in c4)]
    per_cmd = {m: {n: float(np.mean([per_rec[m][z['file']]['rmse'] for z in c4 if z['command'] == n])) for n in present}
               for m in MODELS}
    rng = np.random.default_rng(SEED)
    rep = {'per_recording': per_rec,
           'covariates': [{k: z.get(k) for k in ('file', 'command', 'session', 'repeat', 'start', 'stamp',
                                                  'controller_voltage_0p1v', 'dt_mean_s', 'dt_cv', 'n_valid')}
                          for z in trials],
           'C4': {'commands_present': present, 'per_command_rmse_deg': per_cmd,
                  'mean_rmse_deg': {m: float(np.mean(list(per_cmd[m].values()))) if present else None for m in MODELS},
                  'mean_mae_deg': {m: float(np.mean([per_rec[m][z['file']]['mae'] for z in c4])) if c4 else None
                                   for m in MODELS},
                  'worst_max_abs_deg': {m: float(max(per_rec[m][z['file']]['max_abs'] for z in c4)) if c4 else None
                                        for m in MODELS},
                  'C3_mean_rmse_deg_for_context': c3_mean}}
    if len(present) >= MIN_C4_COMMANDS:
        rep['C4']['H1_H2'] = paired_test(per_cmd, present, rng)
    else:
        rep['C4']['H1_H2'] = {'verdict': f'not evaluable: {len(present)} < {MIN_C4_COMMANDS} commands with a valid recording'}
    rep['C4']['H3'] = h3_clustered(holds(c4), rng)
    rep['C4']['exploratory_level_decomposition'] = level_decomposition(holds(c4))
    rep['R'] = reproducibility(rr, per_rec) if rr else {'verdict': 'no R recordings'}
    rep['R']['H3_by_session'] = {s: h3_clustered(holds([z for z in rr if z['session'] == s]), rng) for s in SESSIONS}
    return rep


def freeze() -> None:
    if HASHFILE.exists():
        raise SystemExit(f'{HASHFILE.name} exists; freezing twice is not allowed')
    if not PREREG.exists():
        raise SystemExit(f'{PREREG.name} missing: the accepted draft must be saved under that name first')
    out = {'frozen_at_local': datetime.now().isoformat(timespec='seconds'),
           'files': {'prereg': {PREREG.name: sha(PREREG)}, 'code': {f: sha(ROOT / f) for f in CODE_FILES},
                     'params': {str(PARAMS.relative_to(ROOT)).replace('\\', '/'): sha(PARAMS)}},
           'note': 'self-registered (no external timestamp); C4/R = files in data/real/c4r_incoming/S1,S2 recorded after '
                   'frozen_at_local.'}
    HASHFILE.write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'frozen_at_local': out['frozen_at_local'], 'n_code_files': len(CODE_FILES)}, indent=2))


def verify() -> dict:
    if not HASHFILE.exists():
        raise SystemExit(f'{HASHFILE.name} missing: C4/R is not frozen; refusing to analyse real data')
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    bad = [f for g, d in h['files'].items() for f, s in d.items()
           if sha(PREREG if g == 'prereg' else ROOT / f) != s]
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED: {bad}; refusing to analyse')
    return h


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--freeze', action='store_true')
    ap.add_argument('--fixture-dir', type=Path)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    if a.freeze:
        freeze()
        return
    params = json.loads(PARAMS.read_text(encoding='utf-8'))
    if a.fixture_dir:
        label, after, base, out = 'SYNTHETIC_FIXTURE', None, a.fixture_dir, a.out or (a.fixture_dir / 'out')
    else:
        h = verify()
        label, base, out = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT', DATA, OUT_REAL
        after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
        if out.exists():
            raise SystemExit(f'{out} exists: the confirmatory analysis runs once')
    trials, log = [], []
    for s in SESSIONS:
        t, lg = load_session(base / s, after)
        trials += t
        log += lg
    # the first valid recording per (session, command, repeat) is used; later attempts are logged, not used
    seen, used = set(), []
    for z in sorted(trials, key=lambda z: z['stamp']):
        key = (z['session'], z['command'], z['repeat'])
        if key not in seen:
            seen.add(key)
            used.append(z)
    rep = {'label': label, 'run_at': datetime.now().isoformat(timespec='seconds'),
           'params_source': str(PARAMS.relative_to(ROOT)), 'log': log, 'n_used': len(used),
           **analyse(used, params['fits'], params['mean_rmse_deg'])}
    out.mkdir(parents=True, exist_ok=True)
    (out / 'c4r_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    c4 = rep['C4']
    print(json.dumps({'label': label, 'n_used': len(used), 'C4_mean_rmse_deg': c4['mean_rmse_deg'],
                      'H1': (c4['H1_H2'].get('H1_M2b_minus_M2') or c4['H1_H2']).get('verdict'),
                      'H3_C4': c4['H3'].get('verdict'), 'R1': rep['R'].get('R1_verdict')}, indent=2, default=float))


if __name__ == '__main__':
    main()
