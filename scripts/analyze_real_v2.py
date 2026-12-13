"""REAL-v2 analysis (PREREGISTRATION_REAL_v2.md): H1 M2b vs M2, H2 M2a vs M2, H3 asymmetry replication on C3.

Written 2026-12-11 by Claude Code (AI).  Offline only - reads CSV files, never opens a port.
Modes
  --freeze             loads and checks every training file (must all pass the exclusion rules), then writes
                       prereg_hash_real_v2.json (refuses if it exists): SHA-256 of the pre-registration, code,
                       25 training CSVs + sidecars, the C3 order and the freeze time.
  (default, real)      verifies hashes; C3 = files in data/real/gate2_incoming/c3/ recorded after the freeze;
                       runs H1-H3 once -> results/run_real_v2/.
  --fixture-dir DIR    SYNTHETIC test mode: DIR/T and DIR/C3 hold synthetic Gate 2 files; no hash check.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from scipy.stats import wilcoxon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.m2_asym import fit_asym, rollout_asym  # noqa: E402
from maxe1lab.models import DEG_PER_TICK, fit_m1, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402


def _mod(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


V1 = _mod('analyze_real_v1')          # trial selection of REAL-v1 (hash-verified, Amendment 1)
EX = _mod('explore_real_v1')          # steady_state(), starts_a(), starts_b() exactly as in the exploration

PREREG_DIR = ROOT / 'results' / 'run_2026-12-11_real_v2_prereg'
PREREG = PREREG_DIR / 'PREREGISTRATION_REAL_v2.md'
HASHFILE = PREREG_DIR / 'prereg_hash_real_v2.json'
DATA = ROOT / 'data' / 'real' / 'gate2_incoming'
C3_DIR = DATA / 'c3'
OUT_REAL = ROOT / 'results' / 'run_real_v2'
POOL_IDS = V1.POOL_IDS
SEED = 202612112
BOOT_N, PRACTICAL_FRAC, H3_MIN_TICKS = 10_000, 0.10, 3.0
CODE_FILES = ['scripts/analyze_real_v2.py', 'scripts/analyze_real_v1.py', 'scripts/explore_real_v1.py',
              'src/maxe1lab/m2_asym.py', 'src/maxe1lab/m2_identification.py', 'src/maxe1lab/models.py',
              'src/maxe1lab/real_trials.py']


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def c3_order() -> list[str]:
    ids = sorted(POOL_IDS, key=lambda s: (int(s.split('_amp')[1].split('_')[0]), V1.FAMILIES.index(s.split('_')[0])))
    return [ids[i] for i in np.random.default_rng(SEED).permutation(len(ids))]


def training_files() -> list[Path]:
    """The 25 REAL-v1 trials actually used: D0, C1 (with re-record), C2 (first valid after the v1 freeze)."""
    h = V1.verify()
    frozen = [V1.DATA / f for f in h['files']['C1'] if f.endswith('.csv')]
    rerec = sorted(V1.C1_RERECORD.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv'))
    _, c1log = V1.pick_c2(frozen + rerec, None)
    after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
    _, c2log = V1.pick_c2(sorted(V1.DATA.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after)
    used = [e['file'] for e in c1log + c2log if 'used_for' in e]
    paths = [V1.DATA / V1.D0_NAME] + [(V1.C1_RERECORD / f) if (V1.C1_RERECORD / f).exists() else (V1.DATA / f)
                                      for f in used]
    if len(paths) != 25:
        raise SystemExit(f'expected 25 training trials, found {len(paths)}')
    return paths


def freeze() -> None:
    if HASHFILE.exists():
        raise SystemExit(f'{HASHFILE.name} exists; freezing twice is not allowed')
    if not PREREG.exists():
        raise SystemExit(f'{PREREG.name} missing (the reviewed draft must be saved as the frozen file first)')
    paths = training_files()
    for p in paths:                                  # lesson from REAL-v1: every training file must load
        load_gate2_trial(p)
    files = {}
    for p in paths:
        for f in (p, p.with_suffix('.summary.json')):
            files[str(f.relative_to(DATA)).replace('\\', '/')] = sha(f)
    out = {'frozen_at_local': datetime.now().isoformat(timespec='seconds'), 'c3_collection_order': c3_order(),
           'files': {'prereg': {PREREG.name: sha(PREREG)}, 'code': {f: sha(ROOT / f) for f in CODE_FILES},
                     'T': files},
           'note': 'self-registered; C3 = files in data/real/gate2_incoming/c3/ recorded after frozen_at_local.'}
    HASHFILE.write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'frozen_at_local': out['frozen_at_local'], 'c3_collection_order': out['c3_collection_order'],
                      'n_training_files': len(paths)}, indent=2))


def verify() -> dict:
    if not HASHFILE.exists():
        raise SystemExit(f'{HASHFILE.name} missing: REAL-v2 is not frozen; refusing to analyse')
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    bad = []
    for group, d in h['files'].items():
        for f, s in d.items():
            p = PREREG if group == 'prereg' else (ROOT / f if group == 'code' else DATA / f)
            if not p.exists() or sha(p) != s:
                bad.append(f)
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED OR MISSING: {bad}; refusing to analyse')
    return h


def pick_c3(files: list[Path], after: str | None) -> tuple[dict, list]:
    ids = [p.name.split('gate2_G2-3_')[1].split('_axis1_')[0] for p in files]
    if any(ids.count(i) > 2 for i in ids):
        raise SystemExit(f'more than one re-record for some C3 command: {ids}')
    return V1.pick_c2(files, after)


def rmse_deg(pred, q) -> float:
    e = (np.asarray(pred) - np.asarray(q)) * DEG_PER_TICK
    return float(np.sqrt(np.mean(e * e)))


def fit_all(train: list) -> tuple[dict, dict]:
    th1 = fit_m1(train)
    f2 = M.fit_m2_v3(train)
    fb = fit_asym(train, 'M2b', EX.starts_b(f2.theta))
    fa = fit_asym(train, 'M2a', EX.starts_a(f2.theta))
    pred = {'M1': lambda z: rollout(z['t'], z['u'], z['q'][0], 'M1', th1),
            'M2': lambda z: M.predict(z, f2.theta),
            'M2b': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], fb.theta),
            'M2a': lambda z: rollout_asym(z['t'], z['u'], z['q'][0], fa.theta)}
    info = {'M1': th1, 'M2': {'theta': f2.theta, 'sigma': f2.sigma}, 'M2b': {'theta': fb.theta, 'sigma': fb.sigma},
            'M2a': {'theta': fa.theta, 'sigma': fa.sigma}}
    return pred, info


def hypotheses(per: dict, ids: list) -> dict:
    rng = np.random.default_rng(SEED)
    m2_mean = float(np.mean([per['M2'][i] for i in ids]))
    res = {}
    for name, new in (('H1_M2b_minus_M2', 'M2b'), ('H2_M2a_minus_M2', 'M2a')):
        d = np.array([per[new][i] - per['M2'][i] for i in ids])
        boot = d[rng.integers(0, len(d), (BOOT_N, len(d)))].mean(axis=1)
        p = float(wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
        res[name] = {'mean_deg': float(d.mean()), 'ci95': [float(np.percentile(boot, 2.5)),
                     float(np.percentile(boot, 97.5))], 'p_raw': p, 'n_new_better': int((d < 0).sum()), 'n': len(d),
                     'practical_threshold_deg': PRACTICAL_FRAC * m2_mean}
    ps = sorted(res.values(), key=lambda c: c['p_raw'])
    for k, c in enumerate(ps):                                     # Holm step-down over H1, H2
        c['p_holm'] = min(1.0, max(cj['p_raw'] * (len(ps) - j) for j, cj in enumerate(ps[:k + 1])))
    for c in res.values():
        stat = c['mean_deg'] < 0 and c['ci95'][1] < 0 and c['p_holm'] < 0.05
        practical = -c['mean_deg'] >= c['practical_threshold_deg']
        c['verdict'] = ('supported' if stat and practical else
                        'statistically supported, below practical threshold' if stat else 'not supported')
    return res


def h3(trials: list) -> dict:
    rows = EX.steady_state(trials)
    dn = np.array([r['err_ticks'] for r in rows if r['direction'] == 'down'])
    up = np.array([r['err_ticks'] for r in rows if r['direction'] == 'up'])
    if len(dn) == 0 or len(up) == 0:
        return {'n_down': int(len(dn)), 'n_up': int(len(up)), 'verdict': 'not evaluable'}
    rng = np.random.default_rng(SEED + 1)
    boot = (dn[rng.integers(0, len(dn), (BOOT_N, len(dn)))].mean(axis=1)
            - up[rng.integers(0, len(up), (BOOT_N, len(up)))].mean(axis=1))
    lo, hi = float(np.percentile(boot, 2.5)), float(np.percentile(boot, 97.5))
    return {'n_down': int(len(dn)), 'n_up': int(len(up)), 'mean_down': float(dn.mean()), 'mean_up': float(up.mean()),
            'diff_ticks': float(dn.mean() - up.mean()), 'ci95': [lo, hi], 'threshold_ticks': H3_MIN_TICKS,
            'verdict': 'replicated' if lo > H3_MIN_TICKS else 'not replicated', 'rows': rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--freeze', action='store_true')
    ap.add_argument('--fixture-dir', type=Path)
    ap.add_argument('--out', type=Path)
    a = ap.parse_args()
    if a.freeze:
        freeze()
        return
    if a.fixture_dir:
        label = 'SYNTHETIC_FIXTURE'
        train = [load_gate2_trial(p) for p in sorted((a.fixture_dir / 'T').glob('*.csv'))]
        c3, c3log = pick_c3(sorted((a.fixture_dir / 'C3').glob('*.csv')), None)
        out = a.out or (a.fixture_dir / 'out')
    else:
        label = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT'
        h = verify()
        train = [load_gate2_trial(DATA / f) for f in h['files']['T'] if f.endswith('.csv')]
        after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
        c3, c3log = pick_c3(sorted(C3_DIR.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')), after)
        out = OUT_REAL
        if out.exists():
            raise SystemExit(f'{out} exists: the confirmatory analysis runs once')
    missing = [i for i in POOL_IDS if i not in c3]
    if missing:
        raise SystemExit(f'missing C3 trials for {missing}; C3 log: {c3log}')
    test = [c3[i] for i in POOL_IDS]
    pred, info = fit_all(train)
    per = {m: {z['id']: rmse_deg(pred[m](z), z['q']) for z in test} for m in pred}
    rep = {'label': label, 'run_at': datetime.now().isoformat(timespec='seconds'), 'n_train': len(train),
           'c3_log': c3log, 'fits': info, 'per_trial_rmse_deg': per,
           'mean_rmse_deg': {m: float(np.mean(list(v.values()))) for m, v in per.items()},
           'H1_H2': hypotheses(per, POOL_IDS), 'H3': h3(test)}
    out.mkdir(parents=True, exist_ok=True)
    (out / 'real_v2_report.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({'label': label, 'mean_rmse_deg': rep['mean_rmse_deg'],
                      'H1': rep['H1_H2']['H1_M2b_minus_M2']['verdict'], 'H2': rep['H1_H2']['H2_M2a_minus_M2']['verdict'],
                      'H3': rep['H3']['verdict']}, indent=2))


if __name__ == '__main__':
    main()
