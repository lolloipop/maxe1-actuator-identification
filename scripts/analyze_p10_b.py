"""Confirmatory analysis of P10-B: does direction-dependent compensation improve REAL tracking beyond temporal
(preview) compensation?  2 x 2 factorial on servo ID 1.  Written 2026-12-12 by Claude Code (AI).  DRAFT until frozen.

Pre-registration: results/run_2026-12-12_p10_prereg/PREREGISTRATION_P10_B.md
Conditions: B0 none, BP planned-trajectory preview (0.10 s), BD direction offsets (M2b), BPD both.
Every metric is against the UNCOMPENSATED target r; the command actually sent is never the reference.

Units:   RMSE / max error: the 8 targets (each the mean of its S1 and S2 recordings)
         steady-state (hold) error and overshoot: the 8 clusters (4 step targets x 2 sessions)
Primary family (Holm, 2): P1 RMSE BPD - BP; P2 hold |e| BPD - BP.  Secondary family (Holm, 4): S1 RMSE BP - B0,
S2 hold BD - B0, S3 RMSE BD - B0, S4 RMSE BPD - B0.  Non-inferiority N1-N4 (max error, overshoot).  Sensitivity:
the same decision rules on the 'waveform' and 'late' windows (P1) and with 0.06 s / 0.20 s hold guards (P2).

  py scripts/analyze_p10_b.py --freeze                       (after the researcher approved the pre-registration)
  py scripts/analyze_p10_b.py                                (REAL, once, after both sessions)
  py scripts/analyze_p10_b.py --fixture-dir DIR --out DIR/out   (SYNTHETIC test)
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
from maxe1lab import p10_analysis as A  # noqa: E402
from maxe1lab import p10_commands as P  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402

PREREG_DIR = ROOT / 'results' / 'run_2026-12-12_p10_prereg'
PREREG = PREREG_DIR / 'PREREGISTRATION_P10_B.md'
HASHFILE = PREREG_DIR / 'prereg_hash_p10_b.json'
DATA = ROOT / 'data' / 'real' / 'p10_incoming' / 'B'
OUT_REAL = ROOT / 'results' / 'run_p10_b'
PARAMS = ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json'
CODE_FILES = ['scripts/analyze_p10_b.py', 'src/maxe1lab/p10_analysis.py', 'src/maxe1lab/p10_commands.py',
              'src/maxe1lab/compensation.py', 'src/maxe1lab/real_trials.py', 'src/maxe1lab/gate2_control.py',
              'src/maxe1lab/m2_asym.py', 'hardware_write_approved/maxe1_p10_single_joint.py',
              'scripts/run_p10_session.py', 'results/run_real_v2/real_v2_report.json']
TARGETS = P.EXPERIMENTS['B']
STEP_TARGETS = list(P.B_STEP_TARGETS)
CONDS = list(P.B_CONDITIONS)
SESSIONS = ('S1', 'S2')
TICK_DEG = A.DEG_PER_TICK
PRIMARY = {'P1': ('rmse', 'BPD', 'BP', 0.05), 'P2': ('hold', 'BPD', 'BP', 1.0)}          # metric, a, b, threshold
SECONDARY = {'S1': ('rmse', 'BP', 'B0', 0.20), 'S2': ('hold', 'BD', 'B0', 1.0), 'S3': ('rmse', 'BD', 'B0', 0.05),
             'S4': ('rmse', 'BPD', 'B0', 0.20)}
NONINF = {'N1': ('max', 'BPD', 'BP'), 'N2': ('max', 'BPD', 'B0'), 'N3': ('overshoot', 'BPD', 'BP'),
          'N4': ('overshoot', 'BPD', 'B0')}
NI_MARGIN_TICKS = 2.0
GUARDS = {'primary': A.END_GUARD_S, 'guard_0.06': 0.06, 'guard_0.20': 0.20}
WINDOWS = ('primary', 'waveform', 'late')
SEED = 20261213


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
        raise SystemExit('P10-B is not frozen; refusing to analyse real data')
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    bad = [f for g, d in h['files'].items() for f, s in d.items() if sha(PREREG if g == 'prereg' else ROOT / f) != s]
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED: {bad}; refusing to analyse')
    return h


def holm(ps: dict) -> dict:
    keys = sorted(ps, key=ps.get)
    out, run = {}, 0.0
    for i, k in enumerate(keys):
        run = max(run, min(1.0, (len(keys) - i) * ps[k]))
        out[k] = run
    return out


def per_run(z: dict, theta) -> dict:
    m = {w: A.tracking(z, w) for w in WINDOWS}
    hs = A.holds(z)
    rec = {'rmse_deg': {w: m[w]['rmse_deg'] for w in WINDOWS}, 'max_abs_deg': m['primary']['max_abs_deg'],
           'overshoot_max_ticks': m['primary']['overshoot_max_ticks'],
           'holds': {g: [abs(h['err_q_minus_r']) for h in A.holds(z, 0.6, gs)] for g, gs in GUARDS.items()},
           'settle_s': [h['settle_s'] for h in hs], **A.command_side_effects(z)}
    if theta is not None:
        pred = rollout_asym(z['t'], z['u'], float(z['q'][0]), theta)
        w = A.window_mask(z)
        rec['model_pred_rmse_deg'] = float(np.sqrt(np.mean((pred[w] - z['q'][w]) ** 2)) * TICK_DEG)
    return rec


def _paired_holds(ha, hb) -> np.ndarray:
    n = min(len(ha), len(hb))
    return np.subtract(ha[:n], hb[:n])


def unit_diffs(per: dict, metric: str, a: str, b: str, window='primary', guard='primary') -> list[float]:
    """Paired differences a - b on the pre-registered units (see module docstring)."""
    if metric == 'hold':
        return [float(np.mean(_paired_holds(per[(t, a, s)]['holds'][guard], per[(t, b, s)]['holds'][guard])))
                for t in STEP_TARGETS for s in SESSIONS]
    if metric == 'overshoot':
        return [(per[(t, a, s)]['overshoot_max_ticks'] or 0.0) - (per[(t, b, s)]['overshoot_max_ticks'] or 0.0)
                for t in STEP_TARGETS for s in SESSIONS]
    get = {'rmse': lambda r: r['rmse_deg'][window], 'max': lambda r: r['max_abs_deg']}[metric]
    return [float(np.mean([get(per[(t, a, s)]) - get(per[(t, b, s)]) for s in SESSIONS])) for t in TARGETS]


def one_sided(d: list[float], seed: int) -> dict:
    d = np.asarray(d, float)
    p = float(wilcoxon(d, alternative='less').pvalue) if np.any(d != 0) else 1.0
    return {'diffs': d.tolist(), 'mean': float(d.mean()), 'ci95': A.bootstrap_mean_ci(d, seed=seed),
            'n_negative': int((d < 0).sum()), 'n': int(len(d)), 'p_wilcoxon_less': p}


def family(per: dict, spec: dict, seed: int, window='primary', guard='primary') -> dict:
    res = {}
    for i, (k, (metric, a, b, thr)) in enumerate(spec.items()):
        r = one_sided(unit_diffs(per, metric, a, b, window, guard), seed + i)
        r.update(contrast=f'{a} - {b}', metric=metric, unit='target' if metric == 'rmse' else 'step target x session',
                 threshold=-thr, threshold_unit='deg' if metric == 'rmse' else 'ticks')
        res[k] = r
    adj = holm({k: v['p_wilcoxon_less'] for k, v in res.items()})
    for k, r in res.items():
        r['p_holm'] = adj[k]
        r['supported'] = bool(r['p_holm'] < 0.05 and r['ci95'][1] < 0 and r['mean'] <= r['threshold'])
    return res


def analyse(used: list[dict], theta) -> dict:
    per = {(z['command'], z['label'], z['session']): per_run(z, theta) for z in used}
    complete = all((t, c, s) in per for t in TARGETS for c in CONDS for s in SESSIONS)
    rep = {'complete_design': complete, 'n_used': len(used)}
    if not complete:
        rep['note'] = 'design incomplete: no hypothesis evaluated'
        rep['per_recording'] = {'|'.join(k): {kk: vv for kk, vv in v.items() if kk != 'holds'} for k, v in per.items()}
        return rep
    rep['primary'] = family(per, PRIMARY, SEED)
    rep['secondary'] = family(per, SECONDARY, SEED + 10)
    ni = {}
    for i, (k, (metric, a, b)) in enumerate(NONINF.items()):
        d = unit_diffs(per, metric, a, b)
        d_ticks = [x / TICK_DEG for x in d] if metric == 'max' else d
        ci = A.bootstrap_mean_ci(d_ticks, seed=SEED + 20 + i)
        ni[k] = {'contrast': f'{a} - {b}', 'metric': metric, 'mean_ticks': float(np.mean(d_ticks)), 'ci95_ticks': ci,
                 'margin_ticks': NI_MARGIN_TICKS, 'non_inferior': bool(ci[1] < NI_MARGIN_TICKS)}
    rep['non_inferiority'] = ni
    sens = {}
    for w in ('waveform', 'late'):
        f = family(per, {'P1': PRIMARY['P1']}, SEED + 30, window=w)['P1']
        sens[f'P1_window_{w}'] = {k: f[k] for k in ('mean', 'ci95', 'p_wilcoxon_less', 'supported')}
    for g in ('guard_0.06', 'guard_0.20'):
        f = family(per, {'P2': PRIMARY['P2']}, SEED + 40, guard=g)['P2']
        sens[f'P2_{g}'] = {k: f[k] for k in ('mean', 'ci95', 'p_wilcoxon_less', 'supported')}
    rep['sensitivity'] = {
        **sens, 'note': 'single-test decisions (no Holm); a primary decision is called robust only if every '
                        'sensitivity variant gives the same decision',
        'P1_robust': all(v['supported'] == rep['primary']['P1']['supported'] for k, v in sens.items() if k[:3] == 'P1_'),
        'P2_robust': all(v['supported'] == rep['primary']['P2']['supported'] for k, v in sens.items() if k[:3] == 'P2_')}

    def inter(metric):
        x = np.subtract(unit_diffs(per, metric, 'BPD', 'BP'), unit_diffs(per, metric, 'BD', 'B0'))
        return {'mean': float(x.mean()), 'ci95': A.bootstrap_mean_ci(x, seed=SEED + 50)}

    def by_session(s):
        return {'P1_BPD_minus_BP_rmse_deg': float(np.mean([per[(t, 'BPD', s)]['rmse_deg']['primary']
                                                           - per[(t, 'BP', s)]['rmse_deg']['primary'] for t in TARGETS])),
                'P2_BPD_minus_BP_hold_ticks': float(np.mean([np.mean(_paired_holds(
                    per[(t, 'BPD', s)]['holds']['primary'], per[(t, 'BP', s)]['holds']['primary']))
                    for t in STEP_TARGETS]))}

    def cmean(get, targets=TARGETS):
        return {c: float(np.mean([get(per[(t, c, s)]) for t in targets for s in SESSIONS])) for c in CONDS}

    def settle(c):
        v = [x for t in STEP_TARGETS for s in SESSIONS for x in per[(t, c, s)]['settle_s']]
        ok = [x for x in v if x is not None]
        return {'median_s': float(np.median(ok)) if ok else None, 'n_not_settled': len(v) - len(ok), 'n': len(v)}
    rep['descriptive'] = {
        'interaction_rmse_deg': inter('rmse'), 'interaction_hold_ticks': inter('hold'),
        'P2_by_target_session_mean': {
            t: float(np.mean([np.mean(_paired_holds(per[(t, 'BPD', s)]['holds']['primary'],
                                                    per[(t, 'BP', s)]['holds']['primary'])) for s in SESSIONS]))
            for t in STEP_TARGETS},
        'P2_unit_note': 'P2 uses (step target x session) clusters; the two sessions of one target share its shape, so '
                        'they are not fully independent.  The per-target means (sessions averaged) are shown so a '
                        'decision carried by one target is visible.',
        'by_session': {s: by_session(s) for s in SESSIONS},
        'mean_rmse_deg_by_condition': cmean(lambda r: r['rmse_deg']['primary']),
        'mean_hold_abs_ticks_by_condition': {c: float(np.mean([x for t in STEP_TARGETS for s in SESSIONS
                                                               for x in per[(t, c, s)]['holds']['primary']]))
                                             for c in CONDS},
        'settling_time_by_condition': {c: settle(c) for c in CONDS},
        'max_abs_u_minus_r_ticks_by_condition': {c: float(np.max([per[(t, c, s)]['max_abs_u_minus_r_ticks']
                                                                  for t in TARGETS for s in SESSIONS])) for c in CONDS},
        'extra_command_reversals_by_condition': {c: int(np.max([per[(t, c, s)]['extra_command_reversals']
                                                                for t in TARGETS for s in SESSIONS])) for c in CONDS},
        'hold_abs_pwm_mean_by_condition': cmean(lambda r: r['hold_abs_pwm_mean'] or 0.0, STEP_TARGETS),
        'note': 'PWM is not torque, current or energy'}
    if theta is not None:
        rep['exploratory_model_prediction'] = {
            'mean_model_prediction_rmse_deg_by_condition': cmean(lambda r: r['model_pred_rmse_deg']),
            'note': 'M2b rollout of the SENT command vs measured q: model prediction error, NOT control performance'}
    rep['per_recording'] = {'|'.join(k): {kk: vv for kk, vv in v.items() if kk != 'holds'} for k, v in per.items()}
    return rep


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--freeze', action='store_true')
    ap.add_argument('--fixture-dir', type=Path)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    if a.freeze:
        freeze()
        return
    theta = json.loads(PARAMS.read_text(encoding='utf-8'))['fits']['M2b']['theta']
    if a.fixture_dir:
        label, after, base, out = 'SYNTHETIC_FIXTURE', None, a.fixture_dir, a.out or (a.fixture_dir / 'out')
    else:
        h = verify()
        label, base, out = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT', DATA, OUT_REAL
        after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
        if out.exists():
            raise SystemExit(f'{out} exists: the confirmatory analysis runs once')
    used, log = A.load_folder(base, after)
    used = [z for z in used if z['experiment'] == 'B']
    rep = {'label': label, 'run_at': datetime.now().isoformat(timespec='seconds'), 'log': log,
           'stopped_runs': A.load_stopped(base, after), **analyse(used, theta)}
    out.mkdir(parents=True, exist_ok=True)
    (out / 'p10_b_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({k: rep.get(k) for k in ('label', 'n_used', 'complete_design')}, indent=1))
    for fam in ('primary', 'secondary'):
        for k, v in (rep.get(fam) or {}).items():
            print(fam, k, v['contrast'], v['metric'], json.dumps({kk: v[kk] for kk in ('mean', 'ci95', 'p_holm',
                                                                                     'supported')}, default=float))


if __name__ == '__main__':
    main()
