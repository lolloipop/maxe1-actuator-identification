"""POST-HOC robustness of the REAL-v2 H1 result (dependence, start position, run-to-run variability).

Written 2026-12-11 by Claude Code (AI) at the researcher's request.  Re-analyses the frozen REAL-v2 per-trial
RMSEs and the raw C1/C2/C3 files; fits NO new model and changes no frozen output.  Labelled POST-HOC: these
numbers qualify the interpretation of H1, they do not replace the pre-registered test.
Output: results/run_real_v2_posthoc_robustness/ (refuses to overwrite).
"""
from __future__ import annotations

import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.models import DEG_PER_TICK  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402

OUT = ROOT / 'results' / 'run_real_v2_posthoc_robustness'
SEED = 20261211


def _mod(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def rel_rmse_deg(a: dict, b: dict) -> float:
    tg = a['t'][a['t'] <= min(a['t'][-1], b['t'][-1])]
    qa = a['q'][:len(tg)] - a['q'][0]
    qb = np.interp(tg, b['t'], b['q'] - b['q'][0])
    return float(np.sqrt(np.mean(((qa - qb) * DEG_PER_TICK) ** 2)))


def holds(trials: list, set_name: str, min_hold: float = 0.6) -> list:
    rows = []
    for tr in trials:
        t, u, q = tr['t'], tr['u'], tr['q']
        ch = np.r_[0, np.where(np.diff(u) != 0)[0] + 1, len(u)]
        for a, b in zip(ch[:-1], ch[1:]):
            if a == 0 or t[b - 1] - t[a] < min_hold:
                continue
            rows.append({'set': set_name, 'trial': tr['id'], 'direction': 'up' if u[a] > u[a - 1] else 'down',
                         'target': float(u[b - 1]), 'err_ticks': float(q[b - 1] - u[b - 1])})
    return rows


def main() -> None:
    if OUT.exists():
        raise SystemExit(f'{OUT} exists; not overwriting')
    V1, V2 = _mod('analyze_real_v1'), _mod('analyze_real_v2')
    h1, h2 = V1.verify(), V2.verify()
    rep2 = json.loads((ROOT / 'results' / 'run_real_v2' / 'real_v2_report.json').read_text(encoding='utf-8'))
    ids = V1.POOL_IDS
    per = rep2['per_trial_rmse_deg']
    d = np.array([per['M2b'][i] - per['M2'][i] for i in ids])
    fam = np.array([i.split('_')[0] for i in ids])
    amp = np.array([int(i.split('_amp')[1].split('_')[0]) for i in ids])
    rng = np.random.default_rng(SEED)
    out = {'label': 'POST-HOC robustness (REAL_HARDWARE_COMMANDED_SINGLE_JOINT); not a pre-registered test',
           'run_at': datetime.now().isoformat(timespec='seconds'), 'H1_mean_deg': float(d.mean())}
    # 1. dependence: resample whole waveform families (4 clusters of 3 trials) and amplitudes (3 clusters of 4)
    for key, lab in (('family', fam), ('amplitude', amp)):
        groups = sorted(set(lab.tolist()))
        gm = {g: d[lab == g] for g in groups}
        boot = []
        for _ in range(10_000):
            pick = rng.choice(len(groups), len(groups), replace=True)
            boot.append(np.concatenate([gm[groups[k]] for k in pick]).mean())
        out[f'cluster_bootstrap_by_{key}'] = {
            'ci95': [float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))],
            'group_means_deg': {str(g): float(gm[g].mean()) for g in groups},
            'all_group_means_negative': bool(all(gm[g].mean() < 0 for g in groups)),
            'leave_one_group_out_mean_deg': {str(g): float(d[lab != g].mean()) for g in groups}}
    out['leave_one_trial_out_mean_range_deg'] = [float(min(np.delete(d, k).mean() for k in range(len(d)))),
                                                 float(max(np.delete(d, k).mean() for k in range(len(d))))]
    out['relative_improvement_per_trial'] = {i: float(-(per['M2b'][i] - per['M2'][i]) / per['M2'][i]) for i in ids}
    # 2. run-to-run variability: same command recorded in C1, C2, C3
    frozen = [V1.DATA / f for f in h1['files']['C1'] if f.endswith('.csv')]
    rerec = sorted(V1.C1_RERECORD.glob('*.csv'))
    c1, _ = V1.pick_c2(frozen + rerec, None)
    after1 = h1['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    c2, _ = V1.pick_c2(sorted(V1.DATA.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after1)
    after2 = h2['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    c3, _ = V2.pick_c3(sorted(V2.C3_DIR.glob('*.csv')), after2)
    rr = {}
    for a, b, A, B in (('C1', 'C2', c1, c2), ('C2', 'C3', c2, c3), ('C1', 'C3', c1, c3)):
        v = {i: rel_rmse_deg(A[i], B[i]) for i in ids}
        rr[f'{a}_vs_{b}'] = {'mean_deg': float(np.mean(list(v.values()))), 'per_command': v}
    out['repeatability_relative_response_rmse'] = rr
    out['start_positions'] = {s: {i: float(T[i]['q'][0]) for i in ids} for s, T in (('C1', c1), ('C2', c2), ('C3', c3))}
    # 3. does the downward offset depend on position?  (start position differs between sets)
    hr = holds([c1[i] for i in ids], 'C1') + holds([c2[i] for i in ids], 'C2') + holds([c3[i] for i in ids], 'C3')
    dn = [r for r in hr if r['direction'] == 'down']
    x, y = np.array([r['target'] for r in dn]), np.array([r['err_ticks'] for r in dn])
    slope = float(np.polyfit(x, y, 1)[0]) if x.std() > 0 else None
    out['down_offset_vs_target_position'] = {
        'n_holds': int(len(dn)), 'target_range': [float(x.min()), float(x.max())],
        'pearson_r': float(np.corrcoef(x, y)[0, 1]) if x.std() > 0 and y.std() > 0 else None,
        'slope_ticks_per_100_ticks': None if slope is None else 100 * slope,
        'by_set_mean_ticks': {s: float(np.mean([r['err_ticks'] for r in dn if r['set'] == s])) for s in ('C1', 'C2', 'C3')},
        'rows': hr}
    # 4. cross-session consistency of the improvement (C2 numbers from the EXPLORATORY run: fit on D0+C1)
    exp = json.loads((ROOT / 'results' / 'run_2026-12-11_real_v1_exploratory' / 'exploratory_report.json')
                     .read_text(encoding='utf-8'))
    pe = exp['E2_C2_rmse_deg_per_trial']
    dc2 = np.array([pe['M2b'][i] - pe['M2'][i] for i in ids])
    out['improvement_C2_exploratory_vs_C3_confirmatory'] = {
        'C2_mean_deg': float(dc2.mean()), 'C3_mean_deg': float(d.mean()),
        'per_command_corr': float(np.corrcoef(dc2, d)[0, 1]),
        'same_sign_commands': int(np.sum(np.sign(dc2) == np.sign(d)))}
    OUT.mkdir(parents=True)
    (OUT / 'posthoc_robustness.json').write_text(json.dumps(out, indent=2, default=float) + '\n', encoding='utf-8')
    show = {k: v for k, v in out.items() if k not in ('relative_improvement_per_trial', 'start_positions')}
    show['repeatability_relative_response_rmse'] = {k: v['mean_deg'] for k, v in rr.items()}
    show['down_offset_vs_target_position'] = {k: v for k, v in out['down_offset_vs_target_position'].items()
                                              if k != 'rows'}
    print(json.dumps(show, indent=2, default=float))


if __name__ == '__main__':
    main()
