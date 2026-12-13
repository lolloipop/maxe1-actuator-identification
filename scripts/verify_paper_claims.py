"""Independently recompute every number quoted in RESEARCH_RESULTS_FOR_PAPER.md from the SAVED raw files.

Reads only CSV/JSON already on disk (no experiment is re-run, nothing is written except the report).
Deliberately does not import scripts/analyze_v3.py: per-seed endpoints, paired differences, Wilcoxon
(zero_method='zsplit', two-sided) and Holm adjustment are recomputed here from curves_PER_SEED_SYNTHETIC.csv.

Usage (from research_repo/):  py scripts/verify_paper_claims.py
Exit code 0 = every claim matched within its stated tolerance.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import spearmanr, wilcoxon  # noqa: F401  (spearmanr kept for users extending checks)

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'results/run_2026-12-06'
V3 = RUN / 'v3_synthetic'
checks: list[dict] = []


def check(section: str, claim: str, got, expected, tol: float = 0.0) -> None:
    if isinstance(expected, (int, float)) and not isinstance(expected, bool):
        ok = bool(abs(float(got) - float(expected)) <= tol)
    else:
        ok = got == expected
    checks.append({'section': section, 'claim': claim, 'expected': expected, 'recomputed': got,
                   'tolerance': tol, 'pass': ok})


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


# ---- §1 REAL_STATIC ---------------------------------------------------------------------------
real = ROOT / 'data/real/maxe1_axis1_20261119_001030.csv'
r = pd.read_csv(real, encoding='utf-8-sig')
check('1 REAL_STATIC', 'file sha256 prefix', sha(real)[:8], '5d76ca05')
check('1 REAL_STATIC', 'rows', len(r), 150)
check('1 REAL_STATIC', 'status ok rows', int(r.status.eq('ok').sum()), 150)
check('1 REAL_STATIC', 'duration s', round(float(r.elapsed_s.iloc[-1] - r.elapsed_s.iloc[0]), 3), 14.907)
dt = np.diff(r.elapsed_s.to_numpy()) * 1000
check('1 REAL_STATIC', 'mean interval ms', round(float(dt.mean()), 2), 100.05, 0.005)
check('1 REAL_STATIC', 'min/max interval ms', [round(float(dt.min())), round(float(dt.max()))], [78, 125])
check('1 REAL_STATIC', 'goal==present==1503 every row',
      bool(r.goal_position_raw.eq(1503).all() and r.present_position_raw.eq(1503).all()), True)
check('1 REAL_STATIC', 'velocity/pwm/load all zero',
      bool((r[['present_velocity_raw', 'present_pwm_raw', 'present_load_raw']] == 0).all().all()), True)
check('1 REAL_STATIC', 'voltage raw 112', bool(r.voltage_raw.eq(112).all()), True)

# ---- §2 E1 v2 fitter defect / §4 model comparison ----------------------------------------------
pt = pd.read_csv(RUN / 'model_comparison_v3/model_comparison_v3_PER_TRIAL_SYNTHETIC.csv')
ol = pt[pt.eval_mode.eq('open_loop')].groupby(['n_train_trials', 'model']).rmse_deg.agg(['mean', 'std', 'count'])
exp4 = {(9, 'M0'): 4.767, (9, 'M1'): .747, (9, 'M2_v2fit'): .630, (9, 'M2_v3fit'): .0661, (9, 'M2_trueparams'): .0655,
        (3, 'M1'): .781, (3, 'M2_v2fit'): .734, (3, 'M2_v3fit'): .392,
        (1, 'M1'): .895, (1, 'M2_v2fit'): .895, (1, 'M2_v3fit'): .516}
for (n, m), v in exp4.items():
    dec = 4 if v < .1 else 3
    check('4 M0/M1/M2', f'open-loop RMSE n={n} {m}', round(float(ol.loc[(n, m), 'mean']), dec), v, 0.5 * 10 ** -dec)
check('4 M0/M1/M2', 'test trials per cell', int(ol['count'].unique()[0]), 24)
fits = pd.read_csv(RUN / 'model_comparison_v3/model_comparison_v3_FITS_SYNTHETIC.csv')
v2th = fits[fits.n_train_trials.eq(9)].M2_v2fit_theta.map(json.loads)
check('2 E1', 'v2 fit: delay/deadzone/rate identical in all 6 seeds',
      sorted({tuple(t[1:]) for t in v2th}), [(1.0, 0.0132, 2710.7243)])
check('2 E1', 'v2 fit: tau range over 6 seeds', [min(t[0] for t in v2th), max(t[0] for t in v2th)], [0.3406, 0.3413])
# E1 training-set error: regenerate seed-0 training trials with the deterministic simulator (no fitting).
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.models import squared_error  # noqa: E402
from maxe1lab.synthetic import generate  # noqa: E402
tr0 = [generate(f, a, seed=500 + i) for i, (f, a) in
       enumerate((f, a) for f in ('step', 'sine', 'triangle') for a in (70, 110, 150))]
f0 = fits[fits.seed.eq(0) & fits.n_train_trials.eq(9)].iloc[0]
check('2 E1', 'training MSE (tick^2) v2 fit, seed 0 (saved 4-dp theta)',
      round(squared_error(tr0, 'M2', json.loads(f0.M2_v2fit_theta)), 1), 54.2, 0.15)
check('2 E1', 'training MSE (tick^2) true params, seed 0', round(squared_error(tr0, 'M2', [.21, 2, 5., 550.]), 2), 0.52,
      0.005)
for n, sd in ((9, .010), (3, .42), (1, .60)):
    check('4 M0/M1/M2', f'M2_v3fit sd n={n}', round(float(ol.loc[(n, 'M2_v3fit'), 'std']), 2 if n < 9 else 3), sd,
          0.005 if n < 9 else 0.0005)
os_ = pt[pt.eval_mode.eq('one_step') & pt.n_train_trials.eq(9)].groupby('model').rmse_deg.mean()
for m, v in (('M1', .2658), ('M2_v2fit', .2160), ('M2_v3fit', .0806), ('M2_trueparams', .0804)):
    check('4 M0/M1/M2', f'one-step RMSE n=9 {m}', round(float(os_[m]), 4), v, 5e-5)

# ---- §3 v2 reproduction + §2 E2/E3 diagnosis ---------------------------------------------------
rep = json.loads((RUN / 'v2_reproduction/REPRODUCTION_CHECK.json').read_text())
check('3 v2 reproduction', 'files reproduced within 1e-8',
      sum(f['reproduced'] for f in rep['files']), 10)
lc = pd.read_csv(ROOT / 'results/v2_synthetic/learning_curves_PER_SEED_SYNTHETIC.csv')
lm = lc.groupby(['method', 'budget']).heldout_rmse_deg.mean()
for (m, b), v in {('fixed', 0): .744, ('fixed', 8): .7491, ('proposed', 8): .7513, ('random', 8): .7614}.items():
    check('2/3 v2 nominal', f'{m} budget {b}', round(float(lm[(m, b)]), 4 if b else 3), v, 5e-5 if b else 5e-4)
sc = pd.read_csv(ROOT / 'results/v2_synthetic/acquisition_scores_SYNTHETIC.csv')
pr = sc[sc.method.eq('proposed')]
rhos = [g[['uncertainty', 'information_proxy']].corr(method='spearman').iloc[0, 1]
        for _, g in pr.groupby(['seed', 'phase', 'budget']) if len(g) > 2]
check('2 E2', 'Spearman(U,I) tables', len(rhos), 320)
check('2 E2', 'Spearman(U,I) median', round(float(np.median(rhos)), 3), 1.0)
sel2 = pd.read_csv(ROOT / 'results/v2_synthetic/selected_candidates_SYNTHETIC.csv')
seq = (sel2[sel2.phase.eq('nominal') & sel2.method.eq('proposed')].sort_values(['seed', 'budget'])
       .groupby('seed').candidate_id.agg('>'.join))
check('2 E2', 'distinct proposed sequences over 20 nominal seeds', [len(seq), int(seq.nunique())], [20, 1])

# ---- §5 v3 benchmark ---------------------------------------------------------------------------
cv = pd.read_csv(V3 / 'curves_PER_SEED_SYNTHETIC.csv')
check('5.1 design', 'evaluation seeds', sorted(cv.seed.unique().tolist()), list(range(30)))
check('5.1 design', 'provenance', sorted(cv.provenance.unique().tolist()), ['OFFLINE_SYNTHETIC'])
aulc = cv[cv.budget.between(1, 8)].groupby(['regime', 'method', 'seed']).heldout_rmse_deg.mean()
am = aulc.groupby(['regime', 'method']).mean()
exp_aulc = {'A_scarce': dict(fixed=.146, random=.129, uniform=.139, uncertainty=.0735, eig=.0705, v2_heuristic=.086),
            'B_v2D0': dict(fixed=.127, random=.128, uniform=.122, uncertainty=.0764, eig=.0704, v2_heuristic=.089),
            'C_adapt': dict(fixed=.092, random=.103, uniform=.089, uncertainty=.0693, eig=.0679, v2_heuristic=.071)}
for reg, d in exp_aulc.items():
    for m, v in d.items():
        dec = 4 if m in ('uncertainty', 'eig') else 3
        check('5.2 AULC', f'{reg} {m}', round(float(am[(reg, m)]), dec), v, 0.5 * 10 ** -dec)


def holm(p: dict) -> dict:
    keys, out, run = sorted(p, key=p.get), {}, 0.0
    for i, k in enumerate(keys):
        run = max(run, min(1.0, (len(keys) - i) * p[k]))
        out[k] = run
    return out


def paired(reg: str, budgets) -> dict:
    z = cv[cv.regime.eq(reg) & cv.budget.isin(budgets)].groupby(['seed', 'method']).heldout_rmse_deg.mean().unstack()
    raw, res = {}, {}
    for o in ('fixed', 'random', 'uniform', 'uncertainty'):
        d = (z['eig'] - z[o]).to_numpy()
        raw[o] = float(wilcoxon(d, zero_method='zsplit').pvalue) if np.any(d != 0) else 1.0
        res[o] = {'mean': float(d.mean()), 'better': int((d < 0).sum()), 'tied': int((d == 0).sum())}
    for o, p in holm(raw).items():
        res[o]['p_holm'] = p
    return res


P = paired('A_scarce', range(1, 9))
for o, (mean, better, tied, cmp_p) in {'fixed': (-.075, 30, 0, ('<', 1e-8)), 'random': (-.059, 26, 0, ('<', 1e-5)),
                                       'uniform': (-.069, 30, 0, ('<', 1e-8)),
                                       'uncertainty': (-.0030, 11, 14, ('~', .058))}.items():
    check('5.3 primary', f'eig-{o} mean diff', round(P[o]['mean'], 4 if o == 'uncertainty' else 3), mean,
          5e-5 if o == 'uncertainty' else 5e-4)
    check('5.3 primary', f'eig-{o} seeds better/tied', [P[o]['better'], P[o]['tied']], [better, tied])
    if cmp_p[0] == '<':
        check('5.3 primary', f'eig-{o} Holm p < {cmp_p[1]:g}', P[o]['p_holm'] < cmp_p[1], True)
    else:
        check('5.3 primary', f'eig-{o} Holm p', round(P[o]['p_holm'], 3), cmp_p[1], 5e-4)
check('5.3 primary', 'verdict vs uncertainty = no evidence (Holm p >= .05)', P['uncertainty']['p_holm'] >= .05, True)
for reg, mean, p in (('B_v2D0', -.0060, 2e-4), ('C_adapt', -.0014, 7e-5)):
    Q = paired(reg, range(1, 9))
    check('5.3 secondary', f'{reg} eig-uncertainty mean diff', round(Q['uncertainty']['mean'], 4), mean, 5e-5)
    check('5.3 secondary', f'{reg} eig-uncertainty Holm p (1 sig. fig.)', float(f"{Q['uncertainty']['p_holm']:.0e}"), p)
    check('5.3 secondary', f'{reg} eig better than fixed/random/uniform (Holm p<.05, mean<0)',
          all(Q[o]['p_holm'] < .05 and Q[o]['mean'] < 0 for o in ('fixed', 'random', 'uniform')), True)
B2 = paired('A_scarce', [2])
check('5.3 secondary', 'A b2 eig vs uncertainty tied in all seeds', B2['uncertainty']['tied'], 30)
check('5.3 secondary', 'A b2 eig-uniform mean diff', round(B2['uniform']['mean'], 4), -.0005, 5e-5)
B8 = paired('A_scarce', [8])
check('5.3 secondary', 'A b8 no Holm p<.05 vs any baseline', all(v['p_holm'] >= .05 for v in B8.values()), True)

bm = cv.groupby(['regime', 'method', 'budget']).heldout_rmse_deg.mean()
for m, v in (('eig', .108), ('uncertainty', .132), ('random', .303), ('fixed', .655), ('uniform', .655)):
    check('5.4 interpretation', f'A budget1 mean RMSE {m}', round(float(bm[('A_scarce', m, 1)]), 3), v, 5e-4)
late = bm.loc['A_scarce'].unstack('method').loc[3:]
det = late.drop(columns='random')
check('5.4 interpretation', 'A budget>=3: every non-random method mean in [0.0650, 0.0660]',
      bool(det.min().min() >= .065 and det.max().max() <= .066), True)
check('5.4 interpretation', 'A random mean RMSE b4 / b8', [round(float(late.loc[4, 'random']), 4),
                                                          round(float(late.loc[8, 'random']), 3)], [.0985, .070])
pe = cv.groupby(['regime', 'method', 'budget']).abs_log_rate_err.mean()
for (m, b), v in {('eig', 0): .669, ('eig', 1): .292, ('eig', 2): .008, ('fixed', 1): .670}.items():
    check('5.4 interpretation', f'A abs log-rate error {m} b{b}', round(float(pe[('A_scarce', m, b)]), 3), v, 5e-4)
sel = pd.read_csv(V3 / 'selected_candidates_SYNTHETIC.csv')
first = sel[sel.regime.eq('A_scarce') & sel.method.eq('eig') & sel.budget.eq(1)].candidate_id.value_counts().to_dict()
check('5.4 interpretation', 'A eig first pick counts', first, {'sine_160': 20, 'step_160': 10})
check('5.4 interpretation', 'fixed/uniform first pick is step_60',
      sorted(sel[sel.regime.eq('A_scarce') & sel.method.isin(['fixed', 'uniform']) & sel.budget.eq(1)]
             .candidate_id.unique().tolist()), ['step_60'])

# ---- §6 fairness (re-derived from raw rows) ----------------------------------------------------
b0 = cv[cv.budget.eq(0)].groupby(['regime', 'seed'])
check('6 fairness', 'budget-0 RMSE identical across methods (every regime/seed)',
      bool(b0.heldout_rmse_deg.nunique().eq(1).all()), True)
check('6 fairness', 'budget-0 theta string identical across methods', bool(b0.theta.nunique().eq(1).all()), True)
check('6 fairness', 'same n_train_trials per regime/budget',
      bool(cv.groupby(['regime', 'budget']).n_train_trials.nunique().eq(1).all()), True)
c = cv[cv.regime.eq('C_adapt')]
check('6 fairness', 'C: one pre-change model hash per seed', bool(c.groupby('seed').pre_model_hash.nunique().eq(1).all()), True)
cnt = sel.groupby(['regime', 'method', 'seed']).candidate_id.agg(['count', 'nunique'])
check('6 fairness', 'every run used 8 distinct candidates', bool((cnt['count'].eq(8) & cnt['nunique'].eq(8)).all()), True)
fr = json.loads((RUN / 'adaptation_fairness_report.json').read_text())
flat = json.dumps(fr)
check('6 fairness', 'saved fairness report: no failing check', '"pass": false' not in flat and '"pass": true' in flat, True)

# ---- pre-registration integrity ---------------------------------------------------------------
ph = (RUN / 'test_logs/prereg_hash.txt').read_text().split()
check('5.1 prereg', 'PREREGISTRATION_v3.md sha256 matches frozen hash', sha(V3 / 'PREREGISTRATION_v3.md'), ph[1])
check('5.1 prereg', 'benchmark_v3.py unchanged since freeze', sha(ROOT / 'scripts/benchmark_v3.py'), ph[7])

# ---- report ------------------------------------------------------------------------------------
n_fail = sum(not c['pass'] for c in checks)
for c_ in checks:
    print(('PASS ' if c_['pass'] else 'FAIL ') + f"[{c_['section']}] {c_['claim']}: recomputed={c_['recomputed']!r}"
          f" expected={c_['expected']!r}")
print(f'\n{len(checks) - n_fail}/{len(checks)} claims verified')
out = RUN / 'test_logs/verify_paper_claims_report.json'
out.write_text(json.dumps({'label': 'recomputation of RESEARCH_RESULTS_FOR_PAPER.md numbers from saved files',
                           'n_checks': len(checks), 'n_fail': n_fail, 'checks': checks}, indent=1, default=str) + '\n',
               encoding='utf-8')
sys.exit(1 if n_fail else 0)
