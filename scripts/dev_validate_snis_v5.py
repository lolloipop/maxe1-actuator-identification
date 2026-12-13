"""DEV-ONLY validation of the SNIS procedures (criteria fixed beforehand in
results/run_2026-12-10_v5_posterior/dev_validation_snis/ACCEPTANCE_CRITERIA_written_before_running.md).

OFFLINE_SYNTHETIC; dev seeds 5000-5002 only; never touches evaluation seeds; computes NO arm-vs-arm
performance comparison (only Monte Carlo stability / bias of each SNIS procedure and the sensitivity of
one arm's decisions to the SNIS random stream).

Usage (research_repo/):  py scripts/dev_validate_snis_v5.py --part v23   (V2, V3)
                          py scripts/dev_validate_snis_v5.py --part v4    (V4 / D3)
"""
from __future__ import annotations

import os

for _v in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ[_v] = '1'

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import sys  # noqa: E402
from concurrent.futures import ProcessPoolExecutor  # noqa: E402
from pathlib import Path  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab import posterior_v5 as P  # noqa: E402
from maxe1lab.acquisition_v3 import stable_rng  # noqa: E402
from maxe1lab.oracles_v4 import CONDITIONS  # noqa: E402

_s = importlib.util.spec_from_file_location('b5', ROOT / 'scripts/benchmark_v5_posterior.py')
B = importlib.util.module_from_spec(_s)
_s.loader.exec_module(B)

RUN = ROOT / 'results/run_2026-12-10_v5_posterior'
OUT = RUN / 'dev_validation_snis'
METHODS = ('defensive', 'adaptive1', 'adaptive2')
V23_CONDS = ('S0_nominal', 'S2_rate_low', 'S4_long_delay', 'N1_high_noise', 'X1_quantized_lownoise',
             'X3_second_order', 'X5_accel_limit')
V23_SEEDS = (5000, 5001)
SIZES = (1, 2, 4, 8)
R23 = 5
R4 = 3
V4_SEEDS = (5000, 5001, 5002)
NAMES = ('logtau', 'deadzone', 'lograte')


def _trial(cond, seed, cid):
    fam, amp = cid.rsplit('_', 1)
    return B.oracle(cond, seed, 'cand', fam, int(amp))


def training_sets() -> list[tuple]:
    """Training sets of 1, 2, 4, 8 trials from the DRAFT-1 dev eig_LL trajectories (picks only)."""
    sets = []
    for c in V23_CONDS:
        for s in V23_SEEDS:
            rows = json.loads((RUN / 'dev_smoke/parts' / f'{c}__{s}.json').read_text())['rows']
            picks = [r['candidate_id'] for r in sorted((r for r in rows if r['arm'] == 'eig_LL' and r['budget'] > 0),
                                                         key=lambda r: r['budget'])]
            for k in SIZES:
                sets.append((c, s, k, tuple(picks[:k - 1])))
    return sets


def _build(c, s, picks):
    cond = CONDITIONS[c]
    tr = [B.oracle(cond, s, 'init', 'step', 70)] + [_trial(cond, s, p) for p in picks]
    return tr, M.fit_m2_v3(tr)


def job_v23(args) -> list[dict]:
    c, s, k, picks = args
    tr, fit = _build(c, s, picks)
    ref = P.snis_posterior_adaptive(tr, fit, stable_rng('ref', c, s, k), n1=100_000, n2=100_000, stages=4,
                                    _retry=False)
    out = [{'condition': c, 'seed': s, 'n_trials': k, 'method': 'REFERENCE', 'stream': 0, 'ess': ref.ess,
            'stage1_ess': ref.stage1_ess, 'retried': False,
            **{f'mean_{n}': ref.mean[j] for j, n in enumerate(NAMES)},
            **{f'sd_{n}': float(np.sqrt(ref.cov[j, j])) for j, n in enumerate(NAMES)}}]
    for m in METHODS:
        for r in range(1, R23 + 1):
            p = P.posterior(tr, fit, stable_rng('v23', c, s, k, r), m)
            out.append({'condition': c, 'seed': s, 'n_trials': k, 'method': m, 'stream': r, 'ess': p.ess,
                        'stage1_ess': p.stage1_ess, 'retried': p.retried,
                        **{f'mean_{n}': p.mean[j] for j, n in enumerate(NAMES)},
                        **{f'sd_{n}': float(np.sqrt(p.cov[j, j])) for j, n in enumerate(NAMES)}})
    return out


def job_v4(args) -> list[dict]:
    """eig_CW full trajectory and eig_CL first pick, for one (condition, seed, method, stream)."""
    c, s, m, r = args
    cond = CONDITIONS[c]
    cands = B.pool()
    d0 = [B.oracle(cond, s, 'init', 'step', 70)]
    test = [B.oracle(cond, s, 'test', f, a) for f, a in B.TEST_SPEC]
    trial = {x['id']: B.oracle(cond, s, 'cand', x['family'], x['amp']) for x in cands}
    fit0 = M.fit_m2_v3(d0)
    cl, _ = P.select_eig_arm('eig_CL', cands, fit0, d0, [], seed=s, phase=B.PHASE_SEL, iteration=0,
                             snis_method=m, snis_stream=r)
    hist, used, fit, rows = list(d0), [], fit0, []
    for step in range(B.BUDGET):
        prop, info = P.select_eig_arm('eig_CW', cands, fit, hist, used, seed=s, phase=B.PHASE_SEL,
                                      iteration=step, snis_method=m, snis_stream=r)
        hist.append(trial[prop['id']])
        used.append(prop)
        fit = M.fit_m2_v3(hist)
        rows.append({'condition': c, 'seed': s, 'method': m, 'stream': r, 'budget': step + 1,
                     'candidate_id': prop['id'], 'cl_first_pick': cl['id'], 'snis_ess': info['snis_ess'],
                     'heldout_rmse_deg': B.rmse(fit.theta, test)})
    return rows


def summarise_v23(df: pd.DataFrame) -> dict:
    ref = df[df.method == 'REFERENCE'].set_index(['condition', 'seed', 'n_trials'])
    res = {'reference_ess_min': float(ref.ess.min()),
           'reference_sets_usable': int((ref.ess >= 5000).sum()), 'n_sets': int(len(ref))}
    rows = []
    for m in METHODS:
        sub = df[df.method == m]
        g = sub.groupby(['condition', 'seed', 'n_trials'])
        for n in NAMES:
            mc_sd = g[f'mean_{n}'].std(ddof=1)
            avg = g[f'mean_{n}'].mean()
            sd_avg = g[f'sd_{n}'].mean()
            rsd = ref[f'sd_{n}'].reindex(mc_sd.index)
            usable = ref.ess.reindex(mc_sd.index) >= 5000
            for idx in mc_sd.index:
                rows.append({'method': m, 'coord': n, 'condition': idx[0], 'seed': idx[1], 'n_trials': idx[2],
                             'ref_usable': bool(usable[idx]), 'ref_sd': float(rsd[idx]),
                             'mc_sd_over_refsd': float(mc_sd[idx] / rsd[idx]),
                             'bias_over_refsd': float((avg[idx] - ref.loc[idx, f'mean_{n}']) / rsd[idx]),
                             'sd_ratio': float(sd_avg[idx] / rsd[idx])})
    t = pd.DataFrame(rows)
    t.to_csv(OUT / 'v23_per_set_SYNTHETIC_DEV.csv', index=False)
    summ = {}
    for m in METHODS:
        x = t[(t.method == m) & t.ref_usable]
        lr = x[x.coord == 'lograte']
        e = df[df.method == m]
        summ[m] = {
            'V2_lograte_mc_sd_over_refsd_median': float(lr.mc_sd_over_refsd.median()),
            'V2_lograte_mc_sd_over_refsd_p95': float(lr.mc_sd_over_refsd.quantile(.95)),
            'V2_pass': bool(lr.mc_sd_over_refsd.median() <= .05 and lr.mc_sd_over_refsd.quantile(.95) <= .10),
            'V3_frac_abs_bias_le_0.10': float((x.bias_over_refsd.abs() <= .10).mean()),
            'V3_frac_sd_ratio_in_0.9_1.1': float(x.sd_ratio.between(.9, 1.1).mean()),
            'V3_max_abs_bias_over_refsd': float(x.bias_over_refsd.abs().max()),
            'V3_pass': bool((x.bias_over_refsd.abs() <= .10).mean() >= .95 and x.sd_ratio.between(.9, 1.1).mean() >= .95),
            'ess_median': float(e.ess.median()), 'ess_min': float(e.ess.min()),
            'frac_ess_below_200': float((e.ess < 200).mean()), 'frac_retried': float(e.retried.mean()),
            'worst_sets_lograte_bias': lr.reindex(lr.bias_over_refsd.abs().sort_values(ascending=False).index)
            .head(5)[['condition', 'seed', 'n_trials', 'bias_over_refsd', 'sd_ratio', 'mc_sd_over_refsd']]
            .round(3).to_dict('records')}
    res['by_method'] = summ
    return res


def summarise_v4(df: pd.DataFrame) -> dict:
    res = {}
    for m in METHODS:
        x = df[df.method == m]
        b1 = x[x.budget == 1]
        g = b1.groupby(['condition', 'seed'])
        cw_agree = g.candidate_id.nunique().eq(1)
        cl_agree = g.cl_first_pick.nunique().eq(1)
        aulc = x.groupby(['condition', 'seed', 'stream']).heldout_rmse_deg.mean()
        a = aulc.groupby(['condition', 'seed'])
        rel = (a.std(ddof=1) / a.mean())
        b8 = x[x.budget == 8].groupby(['condition', 'seed']).heldout_rmse_deg
        b1r = g.heldout_rmse_deg
        res[m] = {'n_cells': int(len(cw_agree)),
                  'V4_cw_first_pick_agreement': float(cw_agree.mean()),
                  'V4_cl_first_pick_agreement': float(cl_agree.mean()),
                  'cells_cw_first_pick_disagree': [list(i) for i in cw_agree[~cw_agree].index],
                  'cells_cl_first_pick_disagree': [list(i) for i in cl_agree[~cl_agree].index],
                  'V4_aulc_across_stream_sd_rel_median': float(rel.median()),
                  'V4_aulc_across_stream_sd_rel_max': float(rel.max()),
                  'rmse_b1_across_stream_range_deg_max': float((b1r.max() - b1r.min()).max()),
                  'rmse_b8_across_stream_range_deg_max': float((b8.max() - b8.min()).max()),
                  'all_8_picks_identical_frac': float(x.groupby(['condition', 'seed', 'stream']).candidate_id
                                                      .apply(tuple).groupby(['condition', 'seed']).nunique()
                                                      .eq(1).mean()),
                  'V4_pass': bool(cw_agree.mean() >= .9 and cl_agree.mean() >= .9 and rel.median() <= .01)}
    return res


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--part', choices=('v23', 'v4'), required=True)
    ap.add_argument('--workers', type=int, default=7)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.part == 'v23':
        jobs, fn, name = training_sets(), job_v23, 'v23_raw_SYNTHETIC_DEV.csv'
    else:
        jobs = [(c, s, m, r) for c in CONDITIONS for s in V4_SEEDS for m in METHODS for r in range(1, R4 + 1)]
        fn, name = job_v4, 'v4_raw_SYNTHETIC_DEV.csv'
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        rows = [r for res in ex.map(fn, jobs) for r in res]
    df = pd.DataFrame(rows)
    df['provenance'] = 'OFFLINE_SYNTHETIC'
    df['status'] = 'DEV_VALIDATION_ONLY'
    df.to_csv(OUT / name, index=False)
    summ = summarise_v23(df) if a.part == 'v23' else summarise_v4(df)
    summ['label'] = 'DEV ONLY (seeds 5000-5002); OFFLINE_SYNTHETIC; no arm comparison'
    (OUT / f'summary_{a.part}.json').write_text(json.dumps(summ, indent=2, default=float) + '\n')
    print(json.dumps(summ, indent=1, default=float))


if __name__ == '__main__':
    main()
