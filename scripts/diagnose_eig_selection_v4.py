"""EXPLORATORY diagnosis (2026-12-09): why does EIG pick the 160-tick sine, and why does the
model-free 'max-step' rule beat it in the v3 benchmark?  OFFLINE_SYNTHETIC; no hardware.

Uses the already-analysed evaluation seeds 0-29 of the v3 benchmark (so everything here is
post hoc / exploratory and is NOT used as confirmatory evidence).  Re-creates exactly the
budget-0 state of regimes A_scarce and B_v2D0 and, for each of the 12 candidates, records:
  * the two selection scores (uncertainty, EIG) with the benchmark's own RNG stream
    (the script asserts that its EIG argmax equals the saved benchmark pick),
  * one-at-a-time attribution of predictive variance to log tau / deadzone / log rate / delay,
  * command magnitude features, Fisher diagonal at the MAP and at the TRUE parameters,
  * oracle-linearised EIG (posterior covariance, but Jacobian at the truth),
  * fraction of samples where the TRUE rate limit / deadzone is active,
  * the realised one-step outcome: refit on D0 + that candidate's oracle trial (same noise as
    the benchmark) -> held-out RMSE and parameter errors.
Counterfactual interventions (full 8-step trajectories, same seeds/noise/learner/test):
  * eig_first_step160      : EIG, but the first pick is forced to step_160
  * maxstep_first_sine160  : max-step order, but the first pick is forced to sine_160
  * eig_first_sine160      : EIG, but the first pick is forced to sine_160 (seeds where EIG
                             originally chose something else)
Test-set sensitivity: RMSE change when only one true parameter is perturbed.

Usage (research_repo/): py scripts/diagnose_eig_selection_v4.py --seeds 0-29 --workers 7
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import benchmark_v3 as B  # noqa: E402
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab import selection_diagnostics as SD  # noqa: E402
from maxe1lab.acquisition_v3 import select_v3, stable_rng  # noqa: E402

OUT = ROOT / 'results/run_2026-12-09_eig_diagnosis'
SAVED = ROOT / 'results/run_2026-12-06/v3_synthetic/selected_candidates_SYNTHETIC.csv'
TRUE_N = B.TRUE['nominal']
REGIMES = ('A_scarce', 'B_v2D0')


def max_step_order(cands: list[dict]) -> list[dict]:
    """Same rule as the 12-08 exploratory 'max_slew' heuristic: max |du| then ptp, ties pool order."""
    key = [(SD.command_features(c)['max_step'], SD.command_features(c)['ptp']) for c in cands]
    return [cands[i] for i in sorted(range(len(cands)), key=lambda i: (-key[i][0], -key[i][1], i))]


def d0_for(seed: int, regime: str) -> list[dict]:
    d0_b = [B.generate(f, a, seed=B.useed(seed, 'init', f'{f}_{a}')) for f, a in
            (('step', 70), ('sine', 100), ('triangle', 140))]
    return d0_b[:1] if regime == 'A_scarce' else d0_b


def trajectory(seed: int, regime: str, policy: str, forced_first: str, cands, test) -> list[dict]:
    hist = list(d0_for(seed, regime))
    fit = M.fit_m2_v3(hist)
    used: list[dict] = []
    order = max_step_order(cands)
    rows = []
    for step in range(B.BUDGET):
        if step == 0:
            prop = next(c for c in cands if c['id'] == forced_first)
        elif policy == 'eig':
            prop, _ = select_v3(cands, fit, used, method='eig', iteration=step, seed=seed, phase=regime)
        else:
            seen = {c['id'] for c in used}
            prop = next(c for c in order if c['id'] not in seen)
        hist.append(B.oracle(seed, 'nominal', prop, False))
        used.append(prop)
        fit = M.fit_m2_v3(hist)
        rows.append({'seed': seed, 'regime': regime, 'budget': step + 1, 'candidate_id': prop['id'],
                     'heldout_rmse_deg': B.rmse(fit.theta, test), **B.param_err(fit.theta, 'nominal'),
                     'theta': json.dumps(fit.theta)})
    return rows


def run_seed(seed: int) -> dict:
    cands = B.pool()
    test = B.heldout(seed, False)
    saved = pd.read_csv(SAVED)
    cand_rows, state_rows, cf_rows = [], [], []
    for regime in REGIMES:
        d0 = d0_for(seed, regime)
        fit0 = M.fit_m2_v3(d0)
        rng = stable_rng('v3post', seed, regime, 0)          # identical stream to the benchmark
        samples = M.sample_posterior(fit0, 32, rng)
        eig_saved = saved[(saved.seed == seed) & (saved.regime == regime) & (saved.method == 'eig')
                          & (saved.budget == 1)].candidate_id.iloc[0]
        unc_saved = saved[(saved.seed == seed) & (saved.regime == regime) & (saved.method == 'uncertainty')
                          & (saved.budget == 1)].candidate_id.iloc[0]
        state_rows.append({'seed': seed, 'regime': regime, 'map_tau': fit0.theta[0], 'map_delay': fit0.theta[1],
                           'map_deadzone': fit0.theta[2], 'map_rate': fit0.theta[3], 'sigma': fit0.sigma,
                           'eig_first_saved': eig_saved, 'uncertainty_first_saved': unc_saved,
                           'baseline_rmse_deg': B.rmse(fit0.theta, test),
                           **SD.posterior_rate_summary(samples, TRUE_N[3])})
        for c in cands:
            dec = SD.score_decomposition(fit0, c, samples)
            fm = {k + '_at_map': v for k, v in SD.fisher_diag(c, fit0.theta, fit0.sigma).items()}
            ft = {k + '_at_true': v for k, v in SD.fisher_diag(c, TRUE_N, 0.7).items()}
            flags = SD.rollout_flags(c['t'], c['u'], c['q0'], TRUE_N)
            flags_map = SD.rollout_flags(c['t'], c['u'], c['q0'], fit0.theta)
            fit1 = M.fit_m2_v3(d0 + [B.oracle(seed, 'nominal', c, False)])
            cand_rows.append({
                'seed': seed, 'regime': regime, 'candidate_id': c['id'], **dec,
                **SD.command_features(c), **fm, **ft,
                'eig_linearised_at_true': SD.linearized_eig(fit0, c, TRUE_N),
                'true_rate_saturated_frac': flags['rate_saturated_frac'],
                'true_deadzone_frac': flags['deadzone_frac'],
                'map_rate_saturated_frac': flags_map['rate_saturated_frac'],
                'onestep_heldout_rmse_deg': B.rmse(fit1.theta, test),
                **{'onestep_' + k: v for k, v in B.param_err(fit1.theta, 'nominal').items()},
                'onestep_theta': json.dumps(fit1.theta)})
        # sanity: our EIG argmax == the saved benchmark pick
        tab = [r for r in cand_rows if r['regime'] == regime]
        mine = tab[int(np.argmax([r['eig'] for r in tab]))]['candidate_id']
        assert mine == eig_saved, (seed, regime, mine, eig_saved)
        # counterfactual interventions
        arms = [('eig_first_step160', 'eig', 'step_160'), ('maxstep_first_sine160', 'maxstep', 'sine_160')]
        if eig_saved != 'sine_160':
            arms.append(('eig_first_sine160', 'eig', 'sine_160'))
        for arm, pol, first in arms:
            for r in trajectory(seed, regime, pol, first, cands, test):
                cf_rows.append({'arm': arm, **r})
    # test-set sensitivity to single-parameter errors at the truth
    sens = []
    base = B.rmse(TRUE_N, test)
    for name, th in [('rate_x0.8', [.21, 2, 5., 440.]), ('rate_x1.25', [.21, 2, 5., 687.5]),
                     ('tau_x0.8', [.168, 2, 5., 550.]), ('tau_x1.25', [.2625, 2, 5., 550.]),
                     ('deadzone_-3', [.21, 2, 2., 550.]), ('deadzone_+3', [.21, 2, 8., 550.]),
                     ('delay_-1', [.21, 1, 5., 550.]), ('delay_+1', [.21, 3, 5., 550.])]:
        sens.append({'seed': seed, 'perturbation': name, 'rmse_true_deg': base,
                     'rmse_perturbed_deg': B.rmse(th, test), 'delta_deg': B.rmse(th, test) - base})
    return {'cand': cand_rows, 'state': state_rows, 'cf': cf_rows, 'sens': sens}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--seeds', default='0-29')
    ap.add_argument('--workers', type=int, default=7)
    a = ap.parse_args()
    lo, hi = map(int, a.seeds.split('-'))
    OUT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        res = list(ex.map(run_seed, range(lo, hi + 1)))
    for key, name in (('cand', 'candidate_table_budget0_EXPLORATORY_SYNTHETIC.csv'),
                      ('state', 'posterior_state_budget0_EXPLORATORY_SYNTHETIC.csv'),
                      ('cf', 'counterfactual_trajectories_EXPLORATORY_SYNTHETIC.csv'),
                      ('sens', 'testset_parameter_sensitivity_SYNTHETIC.csv')):
        df = pd.DataFrame([r for x in res for r in x[key]])
        df['provenance'] = 'OFFLINE_SYNTHETIC'
        df['status'] = 'EXPLORATORY_POST_HOC'
        df.to_csv(OUT / name, index=False)
    meta = {'label': 'EXPLORATORY_POST_HOC OFFLINE_SYNTHETIC', 'seeds': [lo, hi], 'regimes': list(REGIMES),
            'eig_argmax_matches_saved_benchmark': True, 'elapsed_s': round(time.time() - t0, 1)}
    (OUT / 'run_metadata.json').write_text(json.dumps(meta, indent=2) + '\n')
    print(json.dumps(meta))


if __name__ == '__main__':
    main()
