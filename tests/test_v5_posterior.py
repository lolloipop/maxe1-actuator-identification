"""Tests for the v5 posterior-intervention arms (OFFLINE_SYNTHETIC; dev seeds only)."""
from __future__ import annotations

import inspect

import numpy as np
import pytest

from maxe1lab import m2_identification as M
from maxe1lab import posterior_v5 as P
from maxe1lab.acquisition_v3 import stable_rng
from maxe1lab.oracles_v4 import CONDITIONS, generate_v4
from maxe1lab.synthetic import command


def _pool():
    t = np.arange(0, 3.201, .04)
    return [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': t, 'u': command(t, f, a), 'q0': 1503.,
             'human_approved': True} for f in ('step', 'sine') for a in (60, 160)]


@pytest.fixture(scope='module')
def d0_fit():
    d0 = [generate_v4(CONDITIONS['S0_nominal'], 'step', 70, seed=5000)]
    return d0, M.fit_m2_v3(d0)


def test_snis_weights_normalised_and_ess(d0_fit):
    d0, fit = d0_fit
    post = P.snis_posterior(d0, fit, stable_rng('t', 1), n=4000)
    assert np.isclose(post.weights.sum(), 1.0)
    assert np.all(post.weights >= 0)
    assert 1.0 <= post.ess <= post.n_draws
    assert post.cov.shape == (3, 3) and np.all(np.linalg.eigvalsh(post.cov) > 0)
    assert np.isclose(sum(post.delay_probs().values()), 1.0)


def test_snis_retry_when_ess_low(d0_fit, monkeypatch):
    d0, fit = d0_fit
    monkeypatch.setattr(P, 'ESS_MIN', 1e12)          # force the retry branch
    post = P.snis_posterior(d0, fit, stable_rng('t', 2), n=500)
    assert post.retried and post.n_draws == 500 * P.IS_RETRY_FACTOR


def test_snis_recovers_gaussian_toy(monkeypatch):
    """Toy check: flat likelihood -> SNIS posterior = prior (truncated mildly by bounds)."""
    prior = M.Prior(np.array([np.log(0.3), 20.0, np.log(500.0)]), np.array([0.2, 3.0, 0.2]))
    fit = M.M2Fit([0.3, 2, 20.0, 500.0], 1.0, 10, {}, {2: 1.0},
                  {2: (prior.mean.copy(), np.diag(prior.sd ** 2))}, prior)
    monkeypatch.setattr(M, 'sse_batch', lambda trials, phi, d: np.zeros(np.atleast_2d(phi).shape[0]))
    post = P.snis_posterior([], fit, stable_rng('toy'), n=40000)
    assert np.allclose(post.mean, prior.mean, atol=0.05 * prior.sd.max() + 0.02)
    assert np.allclose(np.sqrt(np.diag(post.cov)), prior.sd, rtol=0.08)


def test_proposal_components_are_valid(d0_fit):
    _, fit = d0_fit
    comps = P.proposal_components(fit)
    assert len(comps) == len(P.MIX_WEIGHTS) == 5
    assert np.isclose(sum(P.MIX_WEIGHTS), 1.0)
    for m, cv in comps:
        assert m.shape == (3,) and np.all(np.linalg.eigvalsh(cv) > 0)


def test_crn_identical_across_arms_and_reproducible():
    z1, u1 = P.crn_draws(5000, 'v5_A', 0)
    z2, u2 = P.crn_draws(5000, 'v5_A', 0)
    z3, _ = P.crn_draws(5000, 'v5_A', 1)
    assert np.array_equal(z1, z2) and np.array_equal(u1, u2)
    assert not np.array_equal(z1, z3)


def test_ll_arm_matches_laplace_construction(d0_fit):
    _, fit = d0_fit
    z, u = P.crn_draws(5000, 'v5_A', 0, k=2000)
    s = P.gaussian_arm_samples(fit, z, u, center='map', width='laplace')
    d_best = max(fit.laplace, key=lambda d: fit.delay_weights[d])
    rows = np.array([p for d, p in s if d == d_best])
    mu, cov = fit.laplace[d_best]
    # unclipped coordinates should follow N(mu, cov) closely (clipping only at bounds)
    assert np.allclose(np.median(rows, axis=0)[[0, 2]], mu[[0, 2]], atol=0.1)


def test_arms_share_delays_and_z(d0_fit):
    d0, fit = d0_fit
    post = P.snis_posterior(d0, fit, stable_rng('t', 3), n=3000)
    z, u = P.crn_draws(5000, 'v5_A', 0)
    a = P.gaussian_arm_samples(fit, z, u, center='map', width='laplace')
    b = P.gaussian_arm_samples(fit, z, u, center='snis', width='snis', post=post)
    assert [d for d, _ in a] == [d for d, _ in b]
    with pytest.raises(ValueError):
        P.gaussian_arm_samples(fit, z, u, center='snis', width='laplace')


def test_deployable_selector_has_no_truth_input():
    params = set(inspect.signature(P.select_eig_arm).parameters)
    for banned in ('truth', 'cond', 'condition', 'oracle', 'm2_truth', 'test'):
        assert banned not in params
    src = inspect.getsource(P.select_eig_arm) + inspect.getsource(P.snis_posterior)
    for banned in ('m2_truth', 'CONDITIONS', 'oracles_v4', 'truth'):
        assert banned not in src
    with pytest.raises(ValueError):
        P.select_eig_arm('oracle_center', [], None, [], [], seed=0, phase='x', iteration=0)


def test_select_eig_arm_runs_and_is_proposal_only(d0_fit, monkeypatch):
    d0, fit = d0_fit
    monkeypatch.setattr(P, 'IS_N', 2000)
    cands = _pool()
    for arm in P.DEPLOYABLE_EIG_ARMS:
        c, info = P.select_eig_arm(arm, cands, fit, d0, [], seed=5000, phase='v5_A', iteration=0)
        assert c['id'] in {x['id'] for x in cands}
        assert info['commands_sent'] is False and info['proposal_only'] is True
        if arm != 'eig_LL':
            assert info['snis_ess'] > 0


def test_unapproved_candidate_refused(d0_fit):
    d0, fit = d0_fit
    cands = _pool()
    cands[0]['human_approved'] = False
    with pytest.raises(PermissionError):
        P.select_eig_arm('eig_LL', cands, fit, d0, [], seed=5000, phase='v5_A', iteration=0)


def test_oracle_center_uses_truth(d0_fit):
    _, fit = d0_fit
    truth = CONDITIONS['S0_nominal'].m2_truth
    z, _ = P.crn_draws(5000, 'v5_A', 0, k=500)
    s = P.oracle_center_samples(fit, truth, z)
    assert all(d == truth[1] for d, _ in s)
    assert abs(np.median([p[2] for _, p in s]) - np.log(truth[3])) < 0.2


# ---------------------------------------------------------------- DRAFT-2: adaptive SNIS
def _gauss_toy(monkeypatch, like_sd, offset_sd):
    """Exact Gaussian posterior: prior N(mu0, S0) x likelihood N(phi; a, S) (delay 2 only).
    The learner's 'Laplace' is centred offset_sd posterior-SDs away and 3x too narrow (like X3/S0)."""
    prior = M.Prior(np.array([np.log(0.3), 15.0, np.log(800.0)]), np.array([1.5, 30.0, 1.5]))
    a = np.array([np.log(0.21), 5.0, np.log(550.0)])
    S = np.diag(np.asarray(like_sd, float) ** 2)
    P0, P1 = np.diag(1 / prior.sd ** 2), np.linalg.inv(S)
    cov = np.linalg.inv(P0 + P1)
    mean = cov @ (P0 @ prior.mean + P1 @ a)
    sigma = 1.0

    def sse(trials, phi, d):
        phi = np.atleast_2d(phi)
        q = np.einsum('ij,jk,ik->i', phi - a, P1, phi - a)
        return sigma ** 2 * q + (0.0 if d == 2 else 1e6)
    monkeypatch.setattr(M, 'sse_batch', sse)
    lap_mu = mean + offset_sd * np.sqrt(np.diag(cov))
    fit = M.M2Fit([0.21, 2, 5.0, 550.0], sigma, 10, {}, {2: 1.0}, {2: (lap_mu, cov / 9.0)}, prior)
    return fit, mean, cov


def test_adaptive1_improves_ess_on_sharp_posterior(monkeypatch):
    fit, mean, cov = _gauss_toy(monkeypatch, like_sd=(0.02, 0.4, 0.012), offset_sd=3.0)
    a1 = P.snis_posterior_adaptive([], fit, stable_rng('toy', 'sharp'))
    assert a1.ess > 50 * a1.stage1_ess          # one adaptation stage: large gain, not yet exact


def test_adaptive2_matches_exact_sharp_posterior(monkeypatch):
    fit, mean, cov = _gauss_toy(monkeypatch, like_sd=(0.02, 0.4, 0.012), offset_sd=3.0)
    post = P.snis_posterior_adaptive([], fit, stable_rng('toy', 'sharp'), stages=2)
    sd = np.sqrt(np.diag(cov))
    assert post.ess >= 2000
    assert np.all(np.abs(post.mean - mean) <= 0.1 * sd)
    assert np.allclose(np.sqrt(np.diag(post.cov)), sd, rtol=0.1)
    assert post.delay_probs().get(2, 0) > 0.999


def test_adaptive_snis_matches_exact_broad_posterior(monkeypatch):
    fit, mean, cov = _gauss_toy(monkeypatch, like_sd=(0.05, 2.0, 1.0), offset_sd=1.0)
    post = P.snis_posterior_adaptive([], fit, stable_rng('toy', 'broad'))
    sd = np.sqrt(np.diag(cov))
    assert np.all(np.abs(post.mean - mean) <= 0.1 * sd)
    assert np.allclose(np.sqrt(np.diag(post.cov)), sd, rtol=0.1)


def test_dispatch_default_is_adaptive_and_old_method_kept(d0_fit):
    d0, fit = d0_fit
    assert P.SNIS_METHOD == 'adaptive1'
    a = P.posterior(d0, fit, stable_rng('t', 9))
    b = P.posterior(d0, fit, stable_rng('t', 9), 'defensive')
    assert a.n_draws == P.IS_N + P.ADAPT_N or a.retried
    assert b.n_draws == P.IS_N or b.retried
    with pytest.raises(ValueError):
        P.posterior(d0, fit, stable_rng('t', 9), 'other')
