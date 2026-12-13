"""OFFLINE_SYNTHETIC design check for P10 (written 2026-12-12 by Claude Code (AI)).  NOT ROBOT DATA.

Each scenario is a synthetic plant (`maxe1lab.p10_fastsim.Mech`): H_GF itself, H_GF with nuisance variation (noise,
sampling jitter and stalls, start uncertainty, session-to-session shifts, drift, extra latency), and plants built on
COMPETING mechanisms (symmetric or direction-dependent friction without a load, a constant torque offset, an elastic
element, load-dependent friction, PWM soft saturation, a slower rate limit, parameters other than the model's).
Every replicate runs the whole study in its frozen order through the same analysis functions as the real data.

For each hypothesis the scenario states what a CORRECT decision is (True / False), or None where the study is not
designed to decide.  Reported: rate of "supported" with a Wilson 95 % interval, rate of correct decisions, and the
rate of incomplete designs.  These rates describe the analysis on hand-chosen hypothetical plants; they are not
evidence about the robot's physics.

  py scripts/simulate_p10_power.py --reps 1000 --workers 7
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

NUIS = dict(noise_ticks=1.0, jitter_sd=0.0095, stall_p=0.002, session_G_sd=0.4, session_F_sd=0.3, start_spread=1.0,
            probe_shift_p=0.1)
STUDY_SEED = {'A1': 1, 'A2': 2, 'M': 3, 'V': 4, 'B': 5}


def scenarios():
    from maxe1lab.p10_fastsim import Mech
    import analyze_p10_mech as M
    H = Mech()
    T, F_ = True, False
    a1 = lambda b, c, a: {M.A1B: b, M.A1C: c, M.A1A: a}
    a2 = lambda b, a: {M.A2B: b, M.A2A: a}
    return {
        'A1': {
            'H_GF': (H, a1(T, T, T)),
            'H_GF+nuisance': (H.with_(**NUIS), a1(T, T, T)),
            'sym_friction_no_load': (H.with_(G0=0.0, F=4.2), a1(F_, F_, T)),
            'dir_friction_no_load': (H.with_(G0=0.0, F=4.15, F_asym=4.15), a1(T, T, T)),     # A1 cannot tell
            'torque_offset_no_gravity': (H.with_(G0=0.0, offset_c=4.5), a1(T, T, T)),          # A1 cannot tell
            'pwm_soft_saturation': (H.with_(soft_sat=True), a1(None, None, F_)),
            'load_dependent_friction': (H.with_(F=2.6, mu_load=0.3), a1(T, T, T))},
        'A2': {
            'gravity_20deg': (H, a2(T, T)),
            'gravity_30deg': (H.with_(theta1500_deg=30.0), a2(T, T)),
            'gravity_20deg+nuisance': (H.with_(**NUIS), a2(T, T)),
            'torque_offset_constant': (H.with_(G0=0.0, offset_c=4.5), a2(F_, T)),
            'elastic_element_centre_1500': (H.with_(G0=0.0, offset_c=4.5, spring_k=0.3), a2(F_, T)),
            'dir_friction_no_load': (H.with_(G0=0.0, F=4.15, F_asym=4.15), a2(F_, T)),
            'h_slope_0.5_per_100': (H.with_(F_per_100_ticks=0.5), a2(T, F_)),
            'load_dependent_friction': (H.with_(F=2.6, mu_load=0.3), a2(T, None))},
        'M': {
            'gravity_+1tick_at_40g': (H.with_(G_per_gram=0.025), {M.M1: T}),
            'gravity_+2.4ticks_at_40g': (H, {M.M1: T}),
            'gravity_+2.4+nuisance+drift': (H.with_(drift_G_per_run=0.05, **NUIS), {M.M1: T}),
            'torque_offset_no_mass_effect': (H.with_(G0=0.0, offset_c=4.5, G_per_gram=0.0), {M.M1: F_}),
            'dir_friction_no_mass_effect': (H.with_(G0=0.0, F=4.15, F_asym=4.15, G_per_gram=0.0), {M.M1: F_}),
            'drift_only_no_mass_effect': (H.with_(G_per_gram=0.0, drift_G_per_run=0.05), {M.M1: F_}),
            'load_dependent_friction': (H.with_(F=2.6, mu_load=0.3), {M.M1: T})},
        'V': {
            'H_GF': (H, {M.V1: T, M.V2: T}),
            'H_GF+nuisance': (H.with_(**NUIS), {M.V1: T, M.V2: T}),
            'rate_15pct_slower': (H.with_(rate_scale=0.85), {M.V1: F_, M.V2: T})},
        'B': {
            'H_GF': (H, {'P1': T, 'P2': T}),
            'H_GF+nuisance': (H.with_(**NUIS), {'P1': T, 'P2': T}),
            'extra_latency_50ms': (H.with_(latency_s=0.05), {'P1': None, 'P2': T}),
            'no_direction_offsets': (H.with_(G0=0.0, F=0.5, F_move_sd=0.3), {'P1': F_, 'P2': F_}),
            'sym_friction_no_load': (H.with_(G0=0.0, F=4.2), {'P1': None, 'P2': None}),
            'dir_friction_no_load': (H.with_(G0=0.0, F=4.15, F_asym=4.15), {'P1': None, 'P2': T}),
            'torque_offset_no_gravity': (H.with_(G0=0.0, offset_c=4.5), {'P1': None, 'P2': T}),
            'params_differ_G3_F5': (H.with_(G0=3.0, F=5.0), {'P1': None, 'P2': T}),
            'load_dependent_friction': (H.with_(F=2.6, mu_load=0.3), {'P1': None, 'P2': T})}}


def _decide(study, res):
    if not res.get('complete_design'):
        return None
    if study == 'B':
        out = {k: v['supported'] for k, v in res['primary'].items()}
        out.update({k: v['supported'] for k, v in res['secondary'].items()})
        out.update({k: v['non_inferior'] for k, v in res['non_inferiority'].items()})
        out.update(P1_robust=res['sensitivity']['P1_robust'], P2_robust=res['sensitivity']['P2_robust'],
                   P1_mean=res['primary']['P1']['mean'], P2_mean=res['primary']['P2']['mean'])
        return out
    import analyze_p10_mech as M
    return {k: bool(res[k]['supported']) for k in M.DECISIONS[study]}


def worker(task):
    study, name, r_chunk, seed, rerec = task
    from maxe1lab import p10_fastsim as S
    import analyze_p10_mech as M
    mech, _ = scenarios()[study][name]
    reps = S.simulate_study(mech, study, r_chunk, seed, max_rerecords=rerec)
    if study == 'B':
        import analyze_p10_b as B
        return [_decide(study, B.analyse(u, None)) for u in reps]      # model-prediction part (exploratory) skipped
    return [_decide(study, M.STUDIES[study](u)) for u in reps]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--reps', type=int, default=1000)
    ap.add_argument('--workers', type=int, default=7)
    ap.add_argument('--studies', nargs='*', default=['A1', 'A2', 'M', 'V', 'B'])
    ap.add_argument('--only', nargs='*', default=None, help='scenario names')
    ap.add_argument('--max-rerecords', type=int, default=1, help='re-records of a run excluded on dt CV')
    ap.add_argument('--out', type=Path, default=ROOT / 'results' / 'p10_power_synthetic_2026-12-12' /
                    'p10_power_v2.json')
    a = ap.parse_args()
    from maxe1lab.p10_analysis import wilson
    sc = scenarios()
    rep = {'label': 'OFFLINE_SYNTHETIC (hand-chosen hypothetical plants; NOT robot data, NOT evidence of a mechanism)',
           'reps': a.reps, 'started': datetime.now().isoformat(timespec='seconds'), 'results': {}}
    if a.out.exists():
        rep = json.loads(a.out.read_text(encoding='utf-8'))
    with Pool(a.workers) as pool:
        for st in a.studies:
            for j, (name, (mech, expect)) in enumerate(sc[st].items()):
                if a.only and name not in a.only:
                    continue
                t0 = time.time()
                chunks = [a.reps // a.workers + (1 if i < a.reps % a.workers else 0) for i in range(a.workers)]
                tasks = [(st, name, n, 1_000_000 * STUDY_SEED[st] + 1000 * j + i, a.max_rerecords)
                         for i, n in enumerate(chunks) if n]
                outs = [d for part in pool.map(worker, tasks) for d in part]
                done = [d for d in outs if d is not None]
                res = {'expected': dict(expect), 'plant': asdict(mech), 'n': len(outs), 'max_rerecords': a.max_rerecords,
                       'incomplete_rate': 1 - len(done) / len(outs), 'decisions': {}}
                keys = [k for k in (done[0] if done else {}) if not k.endswith('_mean')]
                for k in keys:
                    x = int(sum(bool(d[k]) for d in done))
                    e = expect.get(k)
                    res['decisions'][k] = {'supported_rate': x / len(done), 'wilson95': wilson(x, len(done)),
                                           'expected': e,
                                           'correct_rate': (sum(bool(d[k]) == e for d in done) / len(done))
                                           if e is not None else None}
                for k in [k for k in (done[0] if done else {}) if k.endswith('_mean')]:
                    res[f'{k}_average'] = float(np.mean([d[k] for d in done]))
                res['seconds'] = round(time.time() - t0, 1)
                rep['results'][f'{st}|{name}'] = res
                rep['updated'] = datetime.now().isoformat(timespec='seconds')
                a.out.parent.mkdir(parents=True, exist_ok=True)
                a.out.write_text(json.dumps(rep, indent=1, default=str) + '\n', encoding='utf-8')
                print(st, name, {k[:8]: round(v['supported_rate'], 3) for k, v in res['decisions'].items()},
                      'incomplete', round(res['incomplete_rate'], 3), f"{res['seconds']} s", flush=True)


if __name__ == '__main__':
    main()
