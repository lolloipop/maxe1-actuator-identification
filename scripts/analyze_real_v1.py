"""REAL-v1 analysis (PREREGISTRATION_REAL_v1.md): R1 model comparison, R2 known rate, R3 selection replay.

Written 2026-12-11 by Claude Code (AI).  Offline only - reads CSV files, never opens a port.

Modes
  --freeze                 write results/run_2026-12-11_real_prereg/prereg_hash_real_v1.json
                           (refuses if it exists).  Records SHA-256 of the pre-registration, this
                           script, the learner/selector code, D0 and C1 data, the C2 collection
                           permutation and the freeze time.
  (default, real data)     verifies every frozen hash, takes C2 = G2-3 files recorded AFTER the
                           freeze time, runs R1-R3 ONCE and writes results/run_2026-12-11_real_v1/.
  --fixture-dir DIR        SYNTHETIC test mode: DIR/D0, DIR/C1, DIR/C2 hold synthetic Gate 2 files.
                           No hash check; outputs are labelled SYNTHETIC_FIXTURE and go to --out.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from datetime import datetime
from multiprocessing import Pool
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import wilcoxon

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.models import fit_m1, metrics_deg, rollout  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402
from maxe1lab.selectors_v4 import METHODS_V4, select_v4  # noqa: E402

PREREG_DIR = ROOT / 'results' / 'run_2026-12-11_real_prereg'
PREREG = PREREG_DIR / 'PREREGISTRATION_REAL_v1.md'
HASHFILE = PREREG_DIR / 'prereg_hash_real_v1.json'
DATA = ROOT / 'data' / 'real' / 'gate2_incoming'
D0_NAME = 'gate2_G2-2_step30x3_dir-1_axis1_20261211_120600_REAL_HARDWARE_UNREVIEWED.csv'
FAMILIES, AMPS = ('step', 'sine', 'triangle', 'pulse'), (60, 110, 160)
POOL_IDS = [f'{f}_amp{a}_dir-1' for f in FAMILIES for a in AMPS]     # v4 pool order
BUDGET, SEEDS = 8, list(range(30))
KNOWN_RATE = 30 * 0.229 * 4096 / 60.0                                    # ~469 tick/s
RATE_BAND = (375.0, 563.0)
BOOT_N, BOOT_SEED, SESOI_FRAC = 10_000, 20261211, 0.05
CODE_FILES = ['scripts/analyze_real_v1.py', 'src/maxe1lab/real_trials.py', 'src/maxe1lab/m2_identification.py',
              'src/maxe1lab/models.py', 'src/maxe1lab/acquisition_v2.py', 'src/maxe1lab/acquisition_v3.py',
              'src/maxe1lab/selectors_v4.py']
STAMP = re.compile(r'_(\d{8}_\d{6})_')
# Amendment 1 (2026-12-11, before any real fit): implements the pre-registered "re-record once" rule for a
# C1 run that the frozen exclusion rules reject.  Re-recorded C1 runs go to DATA/c1_rerecord (never C2).
AMEND_DOC = PREREG_DIR / 'AMENDMENT_REAL_v1_01.md'
AMEND_HASH = PREREG_DIR / 'prereg_amend1_real_v1.json'
C1_RERECORD = DATA / 'c1_rerecord'
SELF = 'scripts/analyze_real_v1.py'


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def c2_order() -> list[str]:
    ids = sorted(POOL_IDS, key=lambda s: (int(s.split('_amp')[1].split('_')[0]), FAMILIES.index(s.split('_')[0])))
    perm = np.random.default_rng(20261211).permutation(len(ids))
    return [ids[i] for i in perm]


def c1_files() -> list[Path]:
    return sorted(p for p in DATA.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv') if p.name.split('_axis1_')[1][:15] < '20261211_140000')


def with_sidecar(csvs: list[Path]) -> dict:
    """Hash each CSV and its .summary.json (the sidecar decides exclusion, so it is frozen too)."""
    out = {}
    for c in csvs:
        for f in (c, c.with_suffix('.summary.json')):
            out[f.name] = sha(f)
    return out


def freeze() -> None:
    if HASHFILE.exists():
        raise SystemExit(f'{HASHFILE} exists; freezing twice is not allowed')
    if not PREREG.exists():
        raise SystemExit(f'{PREREG} missing (rename the reviewed draft first)')
    files = {'prereg': {PREREG.name: sha(PREREG)},
             'code': {f: sha(ROOT / f) for f in CODE_FILES},
             'D0': with_sidecar([DATA / D0_NAME]),
             'C1': with_sidecar(c1_files())}
    if len(files['C1']) != 24:
        raise SystemExit(f"expected 12 C1 CSV+summary pairs, found {len(files['C1'])} files")
    out = {'frozen_at_local': datetime.now().isoformat(timespec='seconds'),
           'c2_collection_order': c2_order(), 'files': files,
           'note': 'self-registered; no external timestamp. C2 = G2-3 files recorded after frozen_at_local.'}
    HASHFILE.write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({'frozen_at_local': out['frozen_at_local'], 'c2_collection_order': out['c2_collection_order']}, indent=2))


def verify() -> dict:
    if not HASHFILE.exists():
        raise SystemExit(f'{HASHFILE.name} missing: the pre-registration is not frozen; refusing to analyse')
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    amend = json.loads(AMEND_HASH.read_text(encoding='utf-8')) if AMEND_HASH.exists() else None
    bad = []
    for name, d in h['files'].items():
        for f, s in d.items():
            p = PREREG if name == 'prereg' else (ROOT / f if name == 'code' else DATA / f)
            if name == 'code' and f == SELF and amend is not None:
                if amend['code_before'][SELF] != s:     # the amendment must start from the frozen script
                    bad.append(f'{f} (amendment base)')
                s = amend['code_after'][SELF]
            if not p.exists() or sha(p) != s:
                bad.append(f)
    if amend is not None and (not AMEND_DOC.exists() or sha(AMEND_DOC) != amend['amendment_doc'][AMEND_DOC.name]):
        bad.append(AMEND_DOC.name)
    h['amendment_1'] = amend
    if bad:
        raise SystemExit(f'FROZEN FILES CHANGED OR MISSING: {bad}; refusing to analyse')
    return h


def freeze_amend1() -> None:
    h = json.loads(HASHFILE.read_text(encoding='utf-8'))
    if AMEND_HASH.exists():
        raise SystemExit(f'{AMEND_HASH.name} exists; freezing twice is not allowed')
    if (ROOT / 'results' / 'run_2026-12-11_real_v1').exists():
        raise SystemExit('results already exist; an amendment after analysis is not allowed')
    out = {'frozen_at_local': datetime.now().isoformat(timespec='seconds'),
           'code_before': {SELF: h['files']['code'][SELF]}, 'code_after': {SELF: sha(ROOT / SELF)},
           'amendment_doc': {AMEND_DOC.name: sha(AMEND_DOC)},
           'note': 'Written before any model was fitted to real data. Implements re-record-once for C1.'}
    AMEND_HASH.write_text(json.dumps(out, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(out, indent=2))


def _pid(p: Path) -> str:
    return p.name.split('gate2_G2-3_')[1].split('_axis1_')[0]


def check_attempts(c1_frozen: list[Path], c1_rerec: list[Path], c2_after: list[Path], c1_log: list) -> None:
    """Pre-registered limit: an excluded run is re-recorded once; nothing else may be re-recorded."""
    excluded = {_pid(Path(e['file'])) for e in c1_log if 'excluded' in e}
    ids = [_pid(p) for p in c1_rerec]
    if any(ids.count(i) > 1 for i in ids) or not set(ids) <= excluded:
        raise SystemExit(f'C1 re-records {ids} break the rule (allowed: one each for excluded {sorted(excluded)})')
    c2_ids = [_pid(p) for p in c2_after]
    if any(c2_ids.count(i) > 2 for i in c2_ids):
        raise SystemExit(f'more than one C2 re-record for some command: {c2_ids}')


def pick_c2(files: list[Path], after: str | None) -> tuple[dict, list]:
    """First non-excluded file per pool id (chronological); exclusions are logged, never dropped silently."""
    chosen, log = {}, []
    for p in sorted(files, key=lambda p: STAMP.search(p.name).group(1) if STAMP.search(p.name) else p.name):
        stamp = STAMP.search(p.name).group(1) if STAMP.search(p.name) else ''
        if after and stamp.replace('_', '') <= after:
            continue
        try:
            tr = load_gate2_trial(p)
        except ValueError as exc:
            log.append({'file': p.name, 'excluded': str(exc)})
            continue
        if tr['id'] in POOL_IDS and tr['id'] not in chosen:
            chosen[tr['id']] = tr
            log.append({'file': p.name, 'used_for': tr['id']})
    return chosen, log


def rmse_deg(pred, q) -> float:
    return float(metrics_deg(np.asarray(pred), np.asarray(q))['rmse_deg'])


def r1_r2(train: list, test: list) -> dict:
    th1 = fit_m1(train)
    f2 = M.fit_m2_v3(train)
    rows = []
    for z in test:
        rows.append({'id': z['id'],
                     'M0': rmse_deg(rollout(z['t'], z['u'], z['q'][0], 'M0'), z['q']),
                     'M1': rmse_deg(rollout(z['t'], z['u'], z['q'][0], 'M1', th1), z['q']),
                     'M2': rmse_deg(M.predict(z, f2.theta), z['q'])})
    df = pd.DataFrame(rows)
    rng = np.random.default_rng(BOOT_SEED)
    comp = {}
    for other in ('M1', 'M0'):
        d = (df.M2 - df[other]).to_numpy()
        idx = rng.integers(0, len(d), size=(BOOT_N, len(d)))
        boot = d[idx].mean(axis=1)
        p = float(wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
        comp[f'M2_minus_{other}'] = {'mean_deg': float(d.mean()), 'ci95': [float(np.percentile(boot, 2.5)),
                                     float(np.percentile(boot, 97.5))], 'p_raw': p, 'n_M2_better': int((d < 0).sum())}
    ps = sorted(comp.items(), key=lambda kv: kv[1]['p_raw'])
    for k, (_, c) in enumerate(ps):                         # Holm step-down over 2
        c['p_holm'] = min(1.0, max(cj['p_raw'] * (len(ps) - j) for j, (_, cj) in enumerate(ps[:k + 1])))
        c['verdict'] = ('M2 better' if c['mean_deg'] < 0 and c['ci95'][1] < 0 and c['p_holm'] < 0.05
                        else 'not supported')
    d_best = int(f2.theta[1])
    phi, cov = f2.laplace[d_best]
    se = float(np.sqrt(cov[2, 2]))
    r_map = float(f2.theta[3])
    ci = [float(np.exp(phi[2] - 1.96 * se)), float(np.exp(phi[2] + 1.96 * se))]
    r2 = {'known_rate_tick_s': KNOWN_RATE, 'map_rate_tick_s': r_map, 'band': list(RATE_BAND),
          'pass': RATE_BAND[0] <= r_map <= RATE_BAND[1], 'laplace95': ci,
          'laplace95_contains_known': ci[0] <= KNOWN_RATE <= ci[1], 'theta_M2': f2.theta, 'theta_M1': th1,
          'sigma_ticks': f2.sigma}
    return {'per_trial': rows, 'R1': comp, 'R2': r2}


def replay(args) -> list[dict]:
    method, seed, d0, cands, hidden, test = args
    fit = M.fit_m2_v3(d0)
    used, hist, out = [], list(d0), []
    for step in range(BUDGET):
        prop, _ = select_v4(cands, fit, used, method=method, iteration=step, seed=seed, phase='real_v1')
        used.append(prop)
        hist.append(hidden[prop['id']])
        fit = M.fit_m2_v3(hist)
        out.append({'method': method, 'seed': seed, 'budget': step + 1, 'pick': prop['id'],
                    'heldout_rmse_deg': float(np.mean([rmse_deg(M.predict(z, fit.theta), z['q']) for z in test])),
                    'theta': json.dumps(fit.theta)})
    return out


def r3(d0: list, c1: dict, test: list, seeds: list, workers: int) -> dict:
    cands = [{'id': i, 'family': i.split('_')[0], 'amp': int(i.split('_amp')[1].split('_')[0]),
              't': c1[i]['t'], 'u': c1[i]['u'], 'q0': float(c1[i]['q'][0]), 'human_approved': True}
             for i in POOL_IDS]            # commands, time grid and start state only; responses stay hidden
    floor_fit = M.fit_m2_v3(d0 + [c1[i] for i in POOL_IDS])
    floor = float(np.mean([rmse_deg(M.predict(z, floor_fit.theta), z['q']) for z in test]))
    jobs = [(m, s, d0, cands, c1, test) for m in METHODS_V4 for s in seeds]
    with Pool(workers) as pool:
        rows = [r for res in pool.map(replay, jobs) for r in res]
    df = pd.DataFrame(rows)
    aulc = df.groupby(['method', 'seed']).heldout_rmse_deg.mean().unstack(0)
    summ = {}
    for m in METHODS_V4:
        dm = df[df.method == m]
        by_b = dm.groupby('budget').heldout_rmse_deg.mean()
        reach = dm[dm.heldout_rmse_deg <= 1.10 * floor].groupby('seed').budget.min()
        summ[m] = {'aulc_mean_deg': float(aulc[m].mean()), 'aulc_p2.5': float(aulc[m].quantile(.025)),
                   'aulc_p97.5': float(aulc[m].quantile(.975)),
                   'identical_across_seeds': bool(aulc[m].nunique() == 1),
                   'rmse_deg_at_budget': {int(b): float(by_b[b]) for b in (1, 2, 8)},
                   'n_reach_1.10floor_mean': float(reach.reindex(seeds).fillna(BUDGET + 1).mean()),
                   'n_reach_never_frac': float(1 - len(reach) / len(seeds)),
                   'first_picks': dm[dm.budget == 1].pick.value_counts().to_dict()}
    comps = {}
    for other in ('max_step', 'random', 'uncertainty'):
        d = (aulc['eig'] - aulc[other]).to_numpy()
        ses = SESOI_FRAC * float(aulc[other].mean())
        lo, hi = float(np.percentile(d, 2.5)), float(np.percentile(d, 97.5))
        label = ('practically better (EIG lower)' if hi < -ses else 'practically worse (EIG higher)' if lo > ses
                 else 'practically equivalent' if -ses < lo and hi < ses else 'inconclusive')
        comps[f'eig_minus_{other}'] = {'mean_deg': float(d.mean()), 'interval_2.5_97.5': [lo, hi],
                                       'sesoi_deg': ses, 'label': label}
    return {'floor_rmse_deg': floor, 'methods': summ, 'comparisons': comps, 'rows': rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--freeze', action='store_true')
    ap.add_argument('--freeze-amend1', action='store_true')
    ap.add_argument('--fixture-dir', type=Path)
    ap.add_argument('--out', type=Path)
    ap.add_argument('--seeds', default='0-29')
    ap.add_argument('--workers', type=int, default=6)
    a = ap.parse_args()
    if a.freeze:
        freeze()
        return
    if a.freeze_amend1:
        freeze_amend1()
        return
    lo, hi = map(int, a.seeds.split('-'))
    seeds = list(range(lo, hi + 1))
    if a.fixture_dir:
        label = 'SYNTHETIC_FIXTURE'
        d0 = [load_gate2_trial(p) for p in sorted((a.fixture_dir / 'D0').glob('*.csv'))]
        c1, c1log = pick_c2(sorted((a.fixture_dir / 'C1').glob('*.csv')), None)
        c2, c2log = pick_c2(sorted((a.fixture_dir / 'C2').glob('*.csv')), None)
        out = a.out or (a.fixture_dir / 'out')
    else:
        if seeds != SEEDS:
            raise SystemExit('real mode uses the pre-registered seeds 0-29 only')
        label = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT'
        h = verify()
        d0 = [load_gate2_trial(DATA / D0_NAME)]
        frozen_c1 = [DATA / f for f in h['files']['C1'] if f.endswith('.csv')]
        rerec = sorted(C1_RERECORD.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv')) if h['amendment_1'] else []
        _, c1log = pick_c2(frozen_c1, None)
        c1, c1log_all = pick_c2(frozen_c1 + rerec, None)   # frozen file first; re-record only if it was excluded
        after = h['frozen_at_local'].replace('-', '').replace('T', '').replace(':', '')
        c2_files = sorted(DATA.glob('gate2_G2-3_*_REAL_HARDWARE_UNREVIEWED.csv'))
        c2, c2log = pick_c2(c2_files, after)
        check_attempts(frozen_c1, rerec, [p for p in c2_files if STAMP.search(p.name).group(1).replace('_', '') > after],
                       c1log)
        c1log = c1log_all
        out = ROOT / 'results' / 'run_2026-12-11_real_v1'
        if out.exists():
            raise SystemExit(f'{out} exists: the confirmatory analysis runs once')
    missing = [i for i in POOL_IDS if i not in c1 or i not in c2]
    if missing:
        raise SystemExit(f'missing C1/C2 trials for {missing}; C1 log: {c1log}; C2 log: {c2log}')
    test = [c2[i] for i in POOL_IDS]
    res = r1_r2(d0 + [c1[i] for i in POOL_IDS], test)
    res3 = r3(d0, c1, test, seeds, a.workers)
    out.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(res3.pop('rows')).to_csv(out / 'r3_replay_rows.csv', index=False)
    report = {'label': label, 'run_at': datetime.now().isoformat(timespec='seconds'), 'c1_log': c1log, 'c2_log': c2log,
              'R1': res['R1'], 'R1_per_trial': res['per_trial'], 'R2': res['R2'], 'R3': res3}
    (out / 'real_v1_report.json').write_text(json.dumps(report, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({'label': label, 'R1': {k: v['verdict'] for k, v in res['R1'].items()},
                      'R2_pass': res['R2']['pass'], 'R2_map_rate': res['R2']['map_rate_tick_s'],
                      'R3': {k: v['label'] for k, v in res3['comparisons'].items()}}, indent=2))


if __name__ == '__main__':
    main()
