"""Analysis of the v5 posterior-intervention benchmark (protocol: PREREGISTRATION_v5).  OFFLINE_SYNTHETIC.

Confirmatory families (each Holm-corrected within itself; alpha 0.05 two-sided):
  F1 (H1, posterior too narrow)  8 M2-class conditions.  Budget-0 coverage of the TRUE log-rate by the
      Laplace vs the SNIS 95% interval, exact McNemar on discordant seeds.
  F2 (H2, centre bias)            8 M2-class conditions.  d = |SNIS mean - true| - |MAP - true| in
      log-rate at budget 0, sign-flip permutation test of the mean.
  F3 (H3, first pick)             12 conditions.  Among seeds where eig_CW and eig_LL pick DIFFERENT first
      experiments, count seeds where CW's pick has the lower one-step test RMSE; exact two-sided sign
      test (H0: P = 0.5).  Threshold-free (DRAFT-2).  NOTE: these are exactly the seeds with a non-zero
      F4 difference, so F3 (how often) and F4 (how much) are not independent.
      The DRAFT-1 'good first pick' (<= 1.05 x best) indicator is EXPLORATORY only (no independent
      justification for 1.05).
  F4 (H4 / H5, RMSE)              12 conditions.  eig_CW - eig_LL, budget-1 held-out RMSE (primary
      endpoint); H4 is read on the 8 M2-class conditions, H5 on X2-X5.
  F5 (H6, practical size)         12 conditions.  eig_CW - max_step, AULC (budget 1-8), SESOI 5 %.
Everything else is SECONDARY (descriptive, unadjusted) and labelled so.
Dev mode (--stage dev_smoke) runs the code path and prints ONLY structure / NaN / ESS counts.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/run_2026-12-10_v5_posterior'
_spec = importlib.util.spec_from_file_location('a4', ROOT / 'scripts/analyze_v4_mismatch.py')
A4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A4)          # frozen v4 helpers reused unchanged (perm test, bootstrap, Holm)

M2_CLASS = ('S0_nominal', 'S1_rate_inactive', 'S2_rate_low', 'S3_slow_tau', 'S4_long_delay',
            'S5_large_deadzone', 'N1_high_noise', 'X1_quantized_lownoise')
MISMATCH = ('X2_backlash', 'X3_second_order', 'X4_asymmetric_load', 'X5_accel_limit')
GOOD_FRAC = 1.05
GOOD_FRAC_SENS = (1.02, 1.10)
SESOI = 0.05
SESOI_SENS = (0.025, 0.05, 0.10)
ESS_MIN = 200.0
LOW_ESS_MAX_FRAC = 0.10
TICK_DEG = 360.0 / 4096.0
NOISE_TICK = 0.7
SECONDARY_PAIRS = (('eig_LW', 'eig_LL'), ('eig_CL', 'eig_LL'), ('eig_IS', 'eig_CW'), ('eig_LL', 'eig_v4'),
                   ('oracle_center', 'eig_LL'), ('oracle_first', 'eig_v4'), ('eig_CW', 'uncertainty'),
                   ('eig_CW', 'max_amplitude'), ('eig_v4', 'max_step'), ('eig_CW', 'eig_v4'))


def mcnemar(a: np.ndarray, b: np.ndarray) -> dict:
    """Exact McNemar: a, b are 0/1 per seed. Positive direction = b better (b=1, a=0)."""
    a, b = np.asarray(a, int), np.asarray(b, int)
    n01, n10 = int(((a == 0) & (b == 1)).sum()), int(((a == 1) & (b == 0)).sum())
    p = float(stats.binomtest(n01, n01 + n10).pvalue) if n01 + n10 else 1.0
    return {'b_only': n01, 'a_only': n10, 'both': int(((a == 1) & (b == 1)).sum()),
            'neither': int(((a == 0) & (b == 0)).sum()), 'p_raw': p}


def cp(k: int, n: int) -> tuple[float, float]:
    ci = stats.binomtest(k, n).proportion_ci(method='exact')
    return float(ci.low), float(ci.high)


def _holm_verdict(rows: dict, pkey: str = 'p_raw') -> None:
    adj = A4.holm({c: r[pkey] for c, r in rows.items()})
    for c, r in rows.items():
        r['p_holm'] = adj[c]


def endpoints(df: pd.DataFrame) -> pd.DataFrame:
    z = df[df.budget > 0]
    g = z.groupby(['condition', 'seed', 'arm'])
    out = g.heldout_rmse_deg.mean().rename('aulc').to_frame()
    for b in (1, 2, 8):
        out[f'rmse_b{b}'] = z[z.budget.eq(b)].set_index(['condition', 'seed', 'arm']).heldout_rmse_deg
    floor = df.groupby(['condition', 'seed']).floor_rmse_deg.first()

    def n_reach(sub: pd.DataFrame) -> int:
        c, s, _ = sub.name
        ok = sub.sort_values('budget').heldout_rmse_deg.to_numpy() <= A4.THRESH * floor.loc[(c, s)]
        return next((b for b in range(1, len(ok) + 1) if ok[b - 1:].all()), A4.CENSORED)
    out['n_reach'] = g[['budget', 'heldout_rmse_deg']].apply(n_reach)
    return out.reset_index()


def f1_calibration(diag: pd.DataFrame) -> list[dict]:
    rows = {}
    for c in M2_CLASS:
        d = diag[diag.condition == c]
        if d.empty:
            continue
        r = {'family': 'F1', 'hypothesis': 'H1', 'condition': c, 'n': len(d),
             'lap_cover': int(d.lap_cover_lograte.sum()), 'snis_cover': int(d.snis_cover_lograte.sum()),
             'lap_cover_cp95': cp(int(d.lap_cover_lograte.sum()), len(d)),
             'snis_cover_cp95': cp(int(d.snis_cover_lograte.sum()), len(d)),
             'lap_sd_lograte_median': float(d.lap_sd_lograte.median()),
             'snis_sd_lograte_median': float(d.snis_sd_lograte.median()),
             **mcnemar(d.lap_cover_lograte, d.snis_cover_lograte)}
        rows[c] = r
    _holm_verdict(rows)
    for r in rows.values():
        r['verdict'] = ('SNIS covers truth more often (H1 supported here)'
                        if r['p_holm'] < .05 and r['b_only'] > r['a_only'] else
                        'Laplace covers more often (H1 contradicted here)'
                        if r['p_holm'] < .05 else 'no evidence of a coverage difference')
    return list(rows.values())


def f2_center(diag: pd.DataFrame) -> list[dict]:
    rows = {}
    for c in M2_CLASS:
        d = diag[diag.condition == c]
        if d.empty:
            continue
        e_map = (d.map_lograte - d.true_lograte).to_numpy()
        e_snis = (d.snis_mean_lograte - d.true_lograte).to_numpy()
        x = np.abs(e_snis) - np.abs(e_map)
        lo, hi = A4.boot_ci(x, ('v5F2', c))
        rows[c] = {'family': 'F2', 'hypothesis': 'H2', 'condition': c, 'n': len(x),
                   'map_signed_bias_lograte': float(e_map.mean()), 'snis_signed_bias_lograte': float(e_snis.mean()),
                   'map_bias_ratio': float(np.exp(e_map.mean())), 'snis_bias_ratio': float(np.exp(e_snis.mean())),
                   'mean_diff_abs_err': float(x.mean()), 'ci95_lo': lo, 'ci95_hi': hi,
                   'snis_closer': int((x < 0).sum()), 'ties': int((x == 0).sum()), 'map_closer': int((x > 0).sum()),
                   'p_raw': A4.perm_test_mean(x, ('v5F2', c))}
    _holm_verdict(rows)
    for r in rows.values():
        r['verdict'] = ('SNIS centre closer to truth (H2 supported here)' if r['p_holm'] < .05 and r['ci95_hi'] < 0
                        else 'MAP closer (H2 contradicted here)' if r['p_holm'] < .05 and r['ci95_lo'] > 0
                        else 'no evidence of a difference')
    return list(rows.values())


def good_first(df: pd.DataFrame, one: pd.DataFrame, frac: float) -> pd.DataFrame:
    best = one.groupby(['condition', 'seed']).test_rmse_deg.min().rename('best')
    t = one.merge(best.reset_index(), on=['condition', 'seed'])
    t['good'] = (t.test_rmse_deg <= frac * t.best).astype(int)
    p = df[df.budget.eq(1)][['condition', 'seed', 'arm', 'candidate_id']]
    return p.merge(t[['condition', 'seed', 'candidate_id', 'good', 'test_rmse_deg', 'best']],
                   on=['condition', 'seed', 'candidate_id'])


def f3_first_pick(df: pd.DataFrame, one: pd.DataFrame) -> list[dict]:
    rows = {}
    for c in sorted(df.condition.unique()):
        ids = df[df.budget.eq(1) & df.condition.eq(c)].pivot(index='seed', columns='arm', values='candidate_id')
        o = one[one.condition == c].set_index(['seed', 'candidate_id']).test_rmse_deg
        r_cw = np.array([o.loc[(sd, ids.loc[sd, 'eig_CW'])] for sd in ids.index])
        r_ll = np.array([o.loc[(sd, ids.loc[sd, 'eig_LL'])] for sd in ids.index])
        changed = (ids.eig_CW != ids.eig_LL).to_numpy()
        k = int((changed & (r_cw < r_ll)).sum())
        n = int((changed & (r_cw != r_ll)).sum())
        p = float(stats.binomtest(k, n).pvalue) if n else 1.0
        rows[c] = {'family': 'F3', 'hypothesis': 'H3', 'condition': c, 'n_seeds': len(ids),
                   'first_pick_changed': int(changed.sum()), 'changed_cp95': cp(int(changed.sum()), len(ids)),
                   'discordant_with_rmse_difference': n, 'cw_pick_better': k, 'll_pick_better': n - k,
                   'discordant_ties_excluded': int(changed.sum()) - n,
                   'frac_cw_better_cp95': cp(k, n) if n else (np.nan, np.nan), 'p_raw': p}
    _holm_verdict(rows)
    for r in rows.values():
        r['verdict'] = ('CW changes the first pick toward a better experiment (H3 supported here)'
                        if r['p_holm'] < .05 and r['cw_pick_better'] > r['ll_pick_better'] else
                        'CW changes the first pick toward a WORSE experiment' if r['p_holm'] < .05
                        else 'no evidence of a directional change')
    return list(rows.values())


def exploratory_good_pick(df: pd.DataFrame, one: pd.DataFrame) -> pd.DataFrame:
    """EXPLORATORY (DRAFT-1 indicator): good = one-step test RMSE <= frac x best of 12; exact best = 1.00."""
    out = []
    for f in (1.00, 1.02, GOOD_FRAC, 1.10):
        g = good_first(df, one, f)
        for c in sorted(g.condition.unique()):
            piv = g[g.condition == c].pivot(index='seed', columns='arm', values='good')
            out.append({'threshold': f, 'condition': c, 'good_LL': int(piv.eig_LL.sum()),
                        'good_CW': int(piv.eig_CW.sum()), **mcnemar(piv.eig_LL, piv.eig_CW),
                        'status': 'EXPLORATORY_UNADJUSTED'})
    return pd.DataFrame(out)


def paired_family(ep: pd.DataFrame, fam: str, hyp: str, a: str, b: str, endpoint: str) -> list[dict]:
    rows = {}
    for c in sorted(ep.condition.unique()):
        piv = ep[ep.condition == c].pivot(index='seed', columns='arm', values=endpoint)
        r = A4.pair_stats(piv, a, b, ('v5', fam, c, endpoint))
        r.update({'family': fam, 'hypothesis': hyp, 'condition': c, 'endpoint': endpoint,
                  'subset': 'M2_class' if c in M2_CLASS else 'mismatch',
                  'sensitivity_p_raw': A4.sensitivity_tests((piv[a] - piv[b]).to_numpy()), 'p_raw': r['p_perm_raw']})
        rows[c] = r
    _holm_verdict(rows)
    for r in rows.values():
        r['verdict'] = ('target lower error' if r['p_holm'] < .05 and r['ci95_hi'] < 0 else
                        'target higher error' if r['p_holm'] < .05 and r['ci95_lo'] > 0 else
                        'no evidence of a difference')
        r['practical'] = A4.practical_label(r, SESOI)
        r['practically_superior'] = bool(r['verdict'] == 'target lower error'
                                         and r['ci95_hi'] < -SESOI * r['comparator_mean'])
        r['h6_label'] = ('practically superior' if r['practically_superior'] else
                         'statistically superior (practical size unconfirmed)' if r['verdict'] == 'target lower error'
                         else 'significantly inferior' if r['verdict'] == 'target higher error'
                         else r['practical'] if r['practical'] == 'practically equivalent' else 'undetermined')
        r['practical_sensitivity'] = {f'{f:.3f}': A4.practical_label(r, f) for f in SESOI_SENS}
        d = r['mean_diff']
        r['units'] = {'deg': d, 'ticks': d / TICK_DEG, 'noise_sd_units': d / (NOISE_TICK * TICK_DEG)}
    return list(rows.values())


def h6_category(f5: list[dict]) -> tuple[str, int, int]:
    nps = sum(bool(r['practically_superior']) for r in f5)
    nsw = sum(r['verdict'] == 'target higher error' for r in f5)
    if len(f5) < 8:
        return 'INCONCLUSIVE (fewer than 8 interpretable conditions)', nps, nsw
    cat = ('FULL SUCCESS' if nps >= 6 and nsw == 0 else 'PARTIAL SUCCESS' if nps >= 1 and nsw == 0 else
           'MIXED (not supported as a general claim)' if nps >= 1 else 'FAILURE')
    return cat, nps, nsw


def tick_tier(d_deg: float) -> str:
    t = abs(d_deg) / TICK_DEG
    return '< 0.1 tick' if t < .1 else '0.1-1 tick' if t < 1 else '>= 1 tick'


def esscheck_b0(diag: pd.DataFrame) -> pd.DataFrame:
    r = diag.groupby('condition').agg(n=('snis_ess_b0', 'size'), ess_b0_min=('snis_ess_b0', 'min'),
                                      low_frac_b0=('snis_ess_b0', lambda x: float((x < ESS_MIN).mean())))
    r['b0_interpretable'] = r.low_frac_b0 <= LOW_ESS_MAX_FRAC
    return r.reset_index()


def esscheck(df: pd.DataFrame) -> pd.DataFrame:
    s = df[(df.budget > 0) & df.arm.isin(['eig_LW', 'eig_CL', 'eig_CW', 'eig_IS'])]
    r = s.groupby('condition').agg(steps=('snis_ess', 'size'), ess_min=('snis_ess', 'min'),
                                   ess_median=('snis_ess', 'median'),
                                   low_frac=('snis_low_ess', 'mean'), retried_frac=('snis_retried', 'mean'))
    r['snis_interpretable'] = r.low_frac <= LOW_ESS_MAX_FRAC
    return r.reset_index()


def secondary(ep: pd.DataFrame) -> pd.DataFrame:
    out = []
    for c, sub in ep.groupby('condition'):
        for endpoint in ('rmse_b1', 'aulc', 'rmse_b8', 'n_reach'):   # n_reach = data-collection cost
            piv = sub.pivot(index='seed', columns='arm', values=endpoint)
            for a, b in SECONDARY_PAIRS:
                if a in piv and b in piv:
                    out.append({'condition': c, 'endpoint': endpoint,
                                **A4.pair_stats(piv, a, b, ('v5sec', c, a, b, endpoint)),
                                'status': 'SECONDARY_DESCRIPTIVE_UNADJUSTED'})
        piv = sub.pivot(index='seed', columns='arm', values='rmse_b1')
        inter = (piv.eig_CW - piv.eig_LW - piv.eig_CL + piv.eig_LL).to_numpy()
        lo, hi = A4.boot_ci(inter, ('v5int', c))
        out.append({'condition': c, 'endpoint': 'rmse_b1', 'target': '2x2 interaction CW-LW-CL+LL',
                    'comparator': '', 'mean_diff': float(inter.mean()), 'ci95_lo': lo, 'ci95_hi': hi,
                    'status': 'SECONDARY_DESCRIPTIVE_UNADJUSTED'})
    return pd.DataFrame(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--stage', default='confirmatory', choices=('confirmatory', 'dev_smoke'))
    a = ap.parse_args()
    d = OUT / a.stage
    df = pd.read_csv(d / 'curves_PER_SEED_SYNTHETIC.csv')
    one = pd.read_csv(d / 'one_step_table_SYNTHETIC.csv')
    diag = pd.read_csv(d / 'posterior_diagnostics_b0_SYNTHETIC.csv')
    out = d / 'analysis'
    out.mkdir(exist_ok=True)
    ep = endpoints(df)
    ess = esscheck(df)
    ess0 = esscheck_b0(diag)
    bad_steps = set(ess.loc[~ess.snis_interpretable, 'condition'])
    bad_b0 = set(ess0.loc[~ess0.b0_interpretable, 'condition'])
    res = {'F1': f1_calibration(diag), 'F2': f2_center(diag), 'F3': f3_first_pick(df, one),
           'F4': paired_family(ep, 'F4', 'H4 (M2-class) / H5 (mismatch)', 'eig_CW', 'eig_LL', 'rmse_b1'),
           'F5': paired_family(ep, 'F5', 'H6', 'eig_CW', 'max_step', 'aulc')}
    # ESS rule (pre-specified): verdicts of non-interpretable conditions are reported but not counted
    for fam, bad in (('F1', bad_b0), ('F2', bad_b0), ('F3', bad_steps), ('F4', bad_steps), ('F5', bad_steps)):
        for r in res[fam]:
            r['snis_interpretable'] = r['condition'] not in bad
            if not r['snis_interpretable']:
                r['verdict_as_computed'] = r['verdict']
                r['verdict'] = 'not interpretable (SNIS ESS rule)'
    res['family_status'] = {fam: ('inconclusive (>1/3 conditions not interpretable)'
                                  if sum(not r['snis_interpretable'] for r in res[fam]) > len(res[fam]) / 3
                                  else 'evaluable') for fam in ('F1', 'F2', 'F3', 'F4', 'F5')}
    for fam in ('F4', 'F5'):
        for r in res[fam]:
            r['tick_tier'] = tick_tier(r['mean_diff'])
    f5 = [r for r in res['F5'] if r['snis_interpretable']]
    cat, nps, nsw = h6_category(f5)
    res['H6_overall'] = {'rule': 'FULL: >=6/12 practically superior and 0 significantly worse; PARTIAL: 1-5 '
                                 'practically superior and 0 significantly worse; MIXED: >=1 practically '
                                 'superior and >=1 significantly worse; FAILURE: 0 practically superior',
                         'n_evaluable': len(f5), 'n_practically_superior': nps, 'n_significantly_worse': nsw,
                         'n_practically_equivalent': sum(r['practical'] == 'practically equivalent' for r in f5),
                         'category': cat, 'supported': cat in ('FULL SUCCESS', 'PARTIAL SUCCESS'),
                         'family_status': res['family_status']['F5']}
    allp = {(fam, r['condition']): r['p_raw'] for fam in ('F1', 'F2', 'F3', 'F4', 'F5') for r in res[fam]}
    gh = A4.holm(allp)
    res['sensitivity_global_holm'] = [{'family': k[0], 'condition': k[1], 'p_raw': allp[k], 'p_holm_global': v,
                                       'significant_global': v < .05} for k, v in gh.items()]
    for h, sub in (('H4_overall', 'M2_class'), ('H5_overall', 'mismatch')):
        rr = [r for r in res['F4'] if r['subset'] == sub and r['snis_interpretable']]
        ns = sum(r['verdict'] == 'target lower error' for r in rr)
        nc = sum(r['verdict'] == 'target higher error' for r in rr)
        res[h] = {'rule': 'supported iff >=1 condition supported AND none contradicted', 'n_conditions': len(rr),
                  'n_supported': ns, 'n_contradicted': nc, 'n_null': len(rr) - ns - nc,
                  'supported': ns >= 1 and nc == 0 and res['family_status']['F4'] == 'evaluable'}
    chain = []
    for c in M2_CLASS:
        f1 = next((r for r in res['F1'] if r['condition'] == c), None)
        f2 = next((r for r in res['F2'] if r['condition'] == c), None)
        f3 = next((r for r in res['F3'] if r['condition'] == c), None)
        f4 = next((r for r in res['F4'] if r['condition'] == c), None)
        if None in (f1, f2, f3, f4):
            continue
        if not (f1['snis_interpretable'] and f3['snis_interpretable']):
            chain.append({'condition': c, 'mechanism_established': None, 'note': 'not interpretable (ESS)'})
            continue
        post_err = 'H1 supported' in f1['verdict'] or 'H2 supported' in f2['verdict']
        chain.append({'condition': c, 'posterior_error': post_err, 'first_pick': 'H3 supported' in f3['verdict'],
                      'rmse_direction_consistent': f4['mean_diff'] < 0,
                      'mechanism_established': post_err and 'H3 supported' in f3['verdict'] and f4['mean_diff'] < 0})
    res['mechanism_chain'] = chain
    flags = []
    for c, sub in ep.groupby('condition'):
        piv = sub.pivot(index='seed', columns='arm', values='rmse_b1')
        r = A4.pair_stats(piv, 'eig_LL', 'eig_v4', ('v5eq', c))
        if abs(r['mean_diff']) > SESOI * r['comparator_mean'] and (r['ci95_lo'] > 0 or r['ci95_hi'] < 0):
            flags.append(c)
    res['reference_equivalence_flagged_conditions'] = flags
    m2 = [r['mean_diff'] for r in res['F4'] if r['subset'] == 'M2_class']
    mm = [r['mean_diff'] for r in res['F4'] if r['subset'] == 'mismatch']
    res['H5_descriptive_contrast'] = {'mean_F4_diff_M2_class': float(np.mean(m2)) if m2 else None,
                                      'mean_F4_diff_mismatch': float(np.mean(mm)) if mm else None,
                                      'status': 'DESCRIPTIVE (conditions are not exchangeable)'}
    res['snis_validity'] = ess.to_dict('records')
    res['snis_validity_b0'] = ess0.to_dict('records')
    ep.to_csv(out / 'endpoints_PER_SEED_SYNTHETIC.csv', index=False)
    ess.to_csv(out / 'snis_ess_check_SYNTHETIC.csv', index=False)
    ess0.to_csv(out / 'snis_ess_check_b0_SYNTHETIC.csv', index=False)
    exploratory_good_pick(df, one).to_csv(out / 'EXPLORATORY_good_first_pick_SYNTHETIC.csv', index=False)
    for k in ('F1', 'F2', 'F3', 'F4', 'F5'):
        pd.json_normalize(res[k]).to_csv(out / f'confirmatory_{k}_SYNTHETIC.csv', index=False)
    secondary(ep).to_csv(out / 'secondary_UNADJUSTED_SYNTHETIC.csv', index=False)
    df[df.budget.eq(1)].groupby(['condition', 'arm']).candidate_id.value_counts().rename('n_seeds') \
        .reset_index().to_csv(out / 'first_pick_counts_SYNTHETIC.csv', index=False)
    res['label'] = f'OFFLINE_SYNTHETIC v5 {a.stage}'
    res['direction'] = 'difference = target minus comparator; negative = target lower error'
    (out / 'analysis_v5.json').write_text(json.dumps(res, indent=2, default=float) + '\n')
    if a.stage == 'dev_smoke':
        print(json.dumps({'DEV_ONLY_structure_check': True, 'rows': len(df), 'one_step_rows': len(one),
                          'diag_rows': len(diag), 'nonfinite_rmse': int((~np.isfinite(df.heldout_rmse_deg)).sum()),
                          'families_computed': [k for k in ('F1', 'F2', 'F3', 'F4', 'F5') if res[k]],
                          'ess_min': float(ess.ess_min.min()), 'low_ess_frac_max': float(ess.low_frac.max())}))
        return
    for k in ('F1', 'F2', 'F3', 'F4', 'F5'):
        print(k, pd.DataFrame(res[k])[['condition', 'p_raw', 'p_holm', 'verdict']].to_string(index=False))


if __name__ == '__main__':
    main()
