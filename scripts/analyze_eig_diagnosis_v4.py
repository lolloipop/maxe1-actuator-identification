"""Summarise the EXPLORATORY 2026-12-09 EIG diagnosis (seeds 0-29).  OFFLINE_SYNTHETIC.
Reads results/run_2026-12-09_eig_diagnosis/*.csv, the saved v3 curves and the 12-08 exploratory
heuristic curves; writes diagnosis_summary.json and a few summary CSVs to the same folder.
Correlations are reported as correlations; only the counterfactual interventions manipulate a cause."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from scipy import stats  # noqa: E402

D = ROOT / 'results/run_2026-12-09_eig_diagnosis'
V3 = ROOT / 'results/run_2026-12-06/v3_synthetic/curves_PER_SEED_SYNTHETIC.csv'
EXP = ROOT / 'results/run_2026-12-08_audit/exploratory_amplitude_baselines/curves_PER_SEED_EXPLORATORY_SYNTHETIC.csv'
SCORES = ['uncertainty', 'eig', 'ptp', 'max_step', 'total_variation', 'fisher_log_rate_at_map',
          'fisher_log_tau_at_map', 'fisher_log_rate_at_true', 'fisher_log_tau_at_true',
          'fisher_deadzone_at_true', 'eig_linearised_at_true', 'true_rate_saturated_frac',
          'map_rate_saturated_frac']


def boot(d, seed=20261209, n=10000):
    d = np.asarray(d, float)
    rng = np.random.default_rng(seed)
    m = d[rng.integers(0, len(d), (n, len(d)))].mean(axis=1)
    return [float(x) for x in np.quantile(m, [.025, .975])]


def main() -> None:
    cand = pd.read_csv(D / 'candidate_table_budget0_EXPLORATORY_SYNTHETIC.csv')
    state = pd.read_csv(D / 'posterior_state_budget0_EXPLORATORY_SYNTHETIC.csv')
    cf = pd.read_csv(D / 'counterfactual_trajectories_EXPLORATORY_SYNTHETIC.csv')
    sens = pd.read_csv(D / 'testset_parameter_sensitivity_SYNTHETIC.csv')
    rep: dict = {'label': 'EXPLORATORY_POST_HOC OFFLINE_SYNTHETIC; seeds 0-29 already analysed in v3'}

    # 1. posterior state at budget 0 and the first EIG pick
    st = {}
    for reg, s in state.groupby('regime'):
        st[reg] = {
            'eig_first_pick_counts': s.eig_first_saved.value_counts().to_dict(),
            'uncertainty_first_pick_counts': s.uncertainty_first_saved.value_counts().to_dict(),
            'true_rate_in_posterior95_frac': float(s.true_rate_in_95.mean()),
            'map_rate_median': float(s.map_rate.median()),
            'map_rate_by_eig_pick': s.groupby('eig_first_saved').map_rate.describe()[['count', 'min', '50%', 'max']].to_dict('index'),
            'post_rate_median_by_eig_pick': s.groupby('eig_first_saved').post_rate_median.median().to_dict(),
            'true_in_95_by_eig_pick': s.groupby('eig_first_saved').true_rate_in_95.mean().to_dict(),
            'post_frac_rate_below_true_by_eig_pick': s.groupby('eig_first_saved').post_frac_rate_below_true.mean().to_dict()}
    rep['posterior_state_budget0'] = st

    # 2. per-candidate means
    cand['rate_share_of_oat_trace'] = cand.trace_only_log_rate / (cand.trace_only_log_rate + cand.trace_only_log_tau
                                                                  + cand.trace_only_deadzone + cand.trace_only_delay)
    cols = ['uncertainty', 'eig', 'rate_share_of_oat_trace', 'eig_linearised_at_true', 'true_rate_saturated_frac',
            'map_rate_saturated_frac', 'onestep_heldout_rmse_deg', 'onestep_abs_log_rate_err',
            'onestep_abs_log_tau_err', 'onestep_abs_deadzone_err', 'onestep_delay_correct']
    pc = cand.groupby(['regime', 'candidate_id'])[cols].mean().round(5)
    pc.to_csv(D / 'summary_per_candidate_EXPLORATORY.csv')

    # 3. per-seed: realised one-step best, regret of each rule, rank correlations score vs benefit
    reg_rows, corr_rows = [], []
    for (seed, reg), s in cand.groupby(['seed', 'regime']):
        s = s.reset_index(drop=True)
        best = s.onestep_heldout_rmse_deg.min()
        pick = {'eig': s.eig.idxmax(), 'uncertainty': s.uncertainty.idxmax(),
                'eig_linearised_at_true(oracle)': s.eig_linearised_at_true.idxmax(),
                'max_step(step_160)': s.index[s.candidate_id.eq('step_160')][0],
                'max_amplitude(sine_160)': s.index[s.candidate_id.eq('sine_160')][0],
                'fisher_log_rate_at_true(oracle)': s.fisher_log_rate_at_true.idxmax()}
        reg_rows.append({'seed': seed, 'regime': reg, 'best_onestep_candidate': s.candidate_id[s.onestep_heldout_rmse_deg.idxmin()],
                         **{f'regret_{k}': float(s.onestep_heldout_rmse_deg[i] - best) for k, i in pick.items()},
                         **{f'pick_{k}': s.candidate_id[i] for k, i in pick.items()}})
        for sc in SCORES:
            r = stats.spearmanr(s[sc], -s.onestep_heldout_rmse_deg).statistic
            corr_rows.append({'seed': seed, 'regime': reg, 'score': sc, 'spearman_with_benefit': r})
    regret = pd.DataFrame(reg_rows)
    regret.to_csv(D / 'onestep_regret_PER_SEED_EXPLORATORY.csv', index=False)
    corr = pd.DataFrame(corr_rows)
    rep['onestep_regret_mean_deg'] = {reg: s.filter(like='regret_').mean().round(5).to_dict()
                                      for reg, s in regret.groupby('regime')}
    rep['onestep_best_candidate_counts'] = {reg: s.best_onestep_candidate.value_counts().to_dict()
                                            for reg, s in regret.groupby('regime')}
    rep['score_vs_onestep_benefit_spearman_median'] = {
        reg: s.groupby('score').spearman_with_benefit.median().round(3).sort_values(ascending=False).to_dict()
        for reg, s in corr.groupby('regime')}

    # 4. which parameter error goes with held-out error (correlational, across seed x candidate)
    pe = {}
    for reg, s in cand.groupby('regime'):
        X = s[['onestep_abs_log_rate_err', 'onestep_abs_log_tau_err', 'onestep_abs_deadzone_err']].copy()
        X['delay_wrong'] = 1 - s.onestep_delay_correct
        y = s.onestep_heldout_rmse_deg.to_numpy()
        Z = (X - X.mean()) / X.std(ddof=0).replace(0, 1)
        A = np.c_[np.ones(len(Z)), Z.to_numpy()]
        beta, *_ = np.linalg.lstsq(A, y, rcond=None)
        pe[reg] = {'standardised_ols_coef_deg': dict(zip(['intercept'] + list(X.columns), np.round(beta, 5).tolist())),
                   'spearman_each': {c: float(stats.spearmanr(X[c], y).statistic) for c in X.columns},
                   'n': int(len(y)), 'note': 'correlational only'}
    rep['parameter_error_vs_heldout_error'] = pe

    # 5. counterfactual interventions (causal within the simulator)
    v3 = pd.read_csv(V3)
    ex = pd.read_csv(EXP)
    au = lambda df: df[df.budget.between(1, 8)].groupby(['seed', 'regime']).heldout_rmse_deg.mean()  # noqa: E731
    eig = au(v3[v3.method.eq('eig')])
    mxs = au(ex[ex.method.eq('max_slew')])
    cfr = {}
    for arm, s in cf.groupby('arm'):
        a = au(s)
        for reg in ('A_scarce', 'B_v2D0'):
            x = a.xs(reg, level='regime')
            for ref_name, ref in (('eig_saved', eig), ('max_step_saved', mxs)):
                r = ref.xs(reg, level='regime').loc[x.index]
                d = (x - r).to_numpy()
                cfr[f'{arm} - {ref_name} [{reg}]'] = {
                    'n_seeds': int(len(d)), 'arm_mean_aulc': float(x.mean()), 'ref_mean_aulc': float(r.mean()),
                    'mean_diff_deg': float(d.mean()), 'boot95': boot(d), 'arm_lower': int((d < 0).sum()),
                    'tied': int((d == 0).sum()), 'arm_higher': int((d > 0).sum())}
    # subset: seeds where EIG originally chose sine_160
    for reg in ('A_scarce', 'B_v2D0'):
        sine_seeds = state[(state.regime == reg) & (state.eig_first_saved == 'sine_160')].seed.tolist()
        other = state[(state.regime == reg) & (state.eig_first_saved != 'sine_160')].seed.tolist()
        for name, seeds in (('eig_first_sine160_seeds', sine_seeds), ('eig_first_other_seeds', other)):
            if not seeds:
                continue
            e = eig.xs(reg, level='regime').loc[seeds]
            m = mxs.xs(reg, level='regime').loc[seeds]
            cfr[f'eig - max_step on {name} [{reg}]'] = {'n_seeds': len(seeds), 'mean_diff_deg': float((e - m).mean()),
                                                        'boot95': boot((e - m).to_numpy()) if len(seeds) > 1 else None,
                                                        'eig_mean': float(e.mean()), 'max_step_mean': float(m.mean())}
    rep['counterfactual_interventions'] = cfr

    # 6. test-set sensitivity
    rep['testset_sensitivity_mean_delta_deg'] = sens.groupby('perturbation').delta_deg.mean().round(4).to_dict()
    (D / 'diagnosis_summary.json').write_text(json.dumps(rep, indent=2, default=str) + '\n')
    print(json.dumps(rep, indent=1, default=str))


if __name__ == '__main__':
    main()
