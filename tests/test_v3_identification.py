"""v3 identification / acquisition tests. All data SYNTHETIC (development seeds)."""
import sys
from pathlib import Path

import numpy as np
import pytest

from maxe1lab import m2_identification as M
from maxe1lab.acquisition_v3 import candidate_scores, prior_fit, select_v3, stable_rng
from maxe1lab.models import fit_m2, rollout
from maxe1lab.synthetic import command, generate

ROOT = Path(__file__).resolve().parents[1]
TRUE = [.21, 2, 5., 550.]


def nine(changed=False, base=500):
    return [generate(f, a, seed=base + i, changed=changed) for i, (f, a) in
            enumerate((f, a) for f in ('step', 'sine', 'triangle') for a in (70, 110, 150))]


def pool():
    t = np.arange(0, 3.201, .04)
    return [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': t, 'u': command(t, f, a), 'q0': 1503.,
             'human_approved': True} for f in ('step', 'sine', 'pulse') for a in (60, 160)]


@pytest.fixture(scope='module')
def fit9():
    return M.fit_m2_v3(nine())


def test_batch_rollout_equals_legacy_m2():
    rng = np.random.default_rng(1)
    z = generate('chirp', 120, seed=3)
    for _ in range(5):
        th = [float(rng.uniform(.05, 1)), int(rng.integers(0, 5)), float(rng.uniform(0, 20)),
              float(rng.uniform(100, 3000))]
        assert np.allclose(M.predict(z, th), rollout(z['t'], z['u'], z['q'][0], 'M2', th), atol=1e-9)


def test_parameter_recovery_nominal(fit9):
    tau, d, dz, rate = fit9.theta
    assert abs(tau / .21 - 1) < .05 and d == 2 and abs(dz - 5) < 1 and abs(rate / 550 - 1) < .1


def test_parameter_recovery_changed():
    tau, d, dz, rate = M.fit_m2_v3(nine(True, 700)).theta
    assert abs(tau / .34 - 1) < .05 and d == 3 and abs(dz - 12) < 1.5 and abs(rate / 360 - 1) < .15


def test_v3_fit_beats_v2_fit_objective():
    data = nine()
    v2 = fit_m2(data, maxiter=12)
    v3 = M.fit_m2_v3(data).theta
    sse = lambda th: M.sse_batch(data, M.theta_to_phi(th), int(th[1]))[0]
    assert sse(v3) < 0.05 * sse(v2)            # 2026-12-06 audit: v2 fitter defective


def test_fit_close_to_truth_objective(fit9):
    p, t = M.theta_to_phi(fit9.theta), M.theta_to_phi(TRUE)
    data = nine()
    obj = lambda ph, d: M.sse_batch(data, ph, d)[0] / (2 * fit9.sigma ** 2) + M.WEAK_PRIOR.penalty(ph)[0]
    assert obj(p, fit9.theta[1]) <= obj(t, 2) + 2.0


def test_laplace_cov_positive_definite(fit9):
    for _, (mu, cov) in fit9.laplace.items():
        assert np.all(np.linalg.eigvalsh(cov) > 0) and np.allclose(cov, cov.T)


def test_posterior_samples_within_bounds(fit9):
    for d, phi in M.sample_posterior(fit9, 200, np.random.default_rng(0)):
        assert d in M.DELAYS and phi[1] >= 0
        assert M.TAU_BOUNDS[0] - 1e-9 <= np.exp(phi[0]) <= M.TAU_BOUNDS[1] + 1e-9


def test_scores_ignore_hidden_responses():
    fit = M.fit_m2_v3([generate('step', 70, seed=1)])
    cands = pool()
    a = candidate_scores(fit, cands, stable_rng('t', 1))
    # a candidate carrying a (garbage) hidden response must score identically
    leaked = [dict(c, q=np.full_like(c['u'], 9999.0)) for c in cands]
    b = candidate_scores(fit, leaked, stable_rng('t', 1))
    assert [x['eig'] for x in a] == [x['eig'] for x in b]
    assert all(np.isfinite(x['eig']) and x['uncertainty'] >= 0 for x in a)


def test_uncertainty_and_eig_share_posterior_samples():
    fit = M.fit_m2_v3([generate('step', 70, seed=1)])
    a = candidate_scores(fit, pool(), stable_rng('s', 7))
    b = candidate_scores(fit, pool(), stable_rng('s', 7))
    assert a == b


@pytest.mark.parametrize('method', ['fixed', 'random', 'uniform', 'uncertainty', 'eig'])
def test_select_v3_no_replacement_and_proposal_only(method):
    fit = M.fit_m2_v3([generate('step', 70, seed=1)])
    p, used = pool(), []
    for k in range(len(p)):
        c, meta = select_v3(p, fit, used, method=method, iteration=k, seed=3, phase='A')
        assert c not in used and meta['commands_sent'] is False
        used.append(c)
    with pytest.raises(ValueError):
        select_v3(p, fit, used, method=method, iteration=99, seed=3, phase='A')


def test_unapproved_candidate_refused():
    fit = M.fit_m2_v3([generate('step', 70, seed=1)])
    p = pool()
    p[0]['human_approved'] = False
    with pytest.raises(PermissionError):
        select_v3(p, fit, [], method='eig', iteration=0, seed=0, phase='A')


def test_adaptation_prior_and_prior_fit(fit9):
    pr = M.adaptation_prior(fit9)
    assert np.allclose(pr.mean, fit9.phi)
    pf = prior_fit(fit9, pr)
    assert set(pf.laplace) == {1, 2, 3} and abs(sum(pf.delay_weights.values()) - 1) < 1e-12


def test_benchmark_seed_fairness_small(monkeypatch):
    sys.path.insert(0, str(ROOT / 'scripts'))
    import benchmark_v3 as B
    monkeypatch.setattr(B, 'BUDGET', 1)
    monkeypatch.setattr(B, 'ALL_METHODS', ('fixed', 'eig'))
    out = B.run_seed(2000)
    import pandas as pd
    rows = pd.DataFrame(out['rows'])
    b0 = rows[rows.budget.eq(0)].groupby('regime').heldout_rmse_deg.nunique()
    assert b0.eq(1).all()                                  # same start for every method
    c = rows[rows.regime.eq('C_adapt')]
    assert c.pre_model_hash.nunique() == 1
    assert rows.groupby(['regime', 'budget']).n_train_trials.nunique().eq(1).all()


def test_gate1_csv_to_trial_and_fit(tmp_path):
    """SYNTHETIC Route-B-like capture -> trial -> M2 fit (pipeline test, not robot data)."""
    import csv
    from maxe1lab.real_trials import load_gate1_trial
    z = generate('step', 160, seed=5)
    p = tmp_path / 'synthetic_capture.csv'
    with p.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=['row_type', 'status', 'provenance', 'device_elapsed_s',
                                          'goal_position_raw', 'present_position_raw'])
        w.writeheader()
        for i, (t, u, q) in enumerate(zip(z['t'], z['u'], z['q'])):
            w.writerow({'row_type': 'frame', 'status': 'ok', 'provenance': 'OFFLINE_SYNTHETIC_TEST_FIXTURE',
                        'device_elapsed_s': f'{t:.3f}', 'goal_position_raw': u, 'present_position_raw': q})
            if i == 10:
                w.writerow({'row_type': 'error', 'status': 'malformed_line',
                            'provenance': 'OFFLINE_SYNTHETIC_TEST_FIXTURE'})
    tr = load_gate1_trial(p)
    assert tr['n_valid'] == len(z['t']) and tr['n_rows_total'] == len(z['t']) + 1
    assert tr['provenance'] == ['OFFLINE_SYNTHETIC_TEST_FIXTURE']
    assert M.fit_m2_v3([tr]).theta[1] == 2


def test_gate1_irregular_sampling_rejected(tmp_path):
    from maxe1lab.real_trials import load_gate1_trial
    rows = ['sample_index,elapsed_s,status,tick_unwrapped_ms,goal_position_raw,present_position_raw']
    t = np.cumsum(np.r_[0, np.tile([.01, .2], 15)])
    rows += [f'{i},{x:.3f},ok,0,1503,{1503 + i}' for i, x in enumerate(t)]
    p = tmp_path / 'irregular.csv'
    p.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='irregular'):
        load_gate1_trial(p)


def test_v2_adaptation_fairness_verified_on_saved_results():
    sys.path.insert(0, str(ROOT / 'scripts'))
    import verify_adaptation_fairness as V
    r = V.check_v2(ROOT / 'results/v2_synthetic/adaptation_curves_PER_SEED_SYNTHETIC.csv',
                   ROOT / 'results/v2_synthetic/selected_candidates_SYNTHETIC.csv')
    assert all(v['pass'] for v in r.values())
