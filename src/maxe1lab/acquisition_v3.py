"""v3 offline experiment selection on top of the M2 Laplace posterior. Never sends commands.

Diagnosis of v2 (2026-12-06, from results/v2_synthetic):
  * the M1 model has ONE parameter, so ensemble disagreement U and the sensitivity proxy I
    are the same signal (Spearman median 1.00 over 320 score tables; U/I ratio CV 0.45%);
  * 'proposed' and 'disagreement' chose the same set in 20/20 nominal seeds, and the
    selection sequence was identical across all 20 seeds (largest amplitude first) -> the
    'active' policy did not depend on the data;
  * the learner (M1) is misspecified, so held-out error was bias-dominated and did not
    improve with more data (nominal budget 0: 0.744 deg, budget 8: 0.749-0.761 deg).

v3 criteria (both use the SAME posterior samples, so they differ only in the criterion):
  uncertainty : total predictive variance  trace(C)            (classic uncertainty sampling)
  eig         : 0.5 * logdet(I + C / sigma^2)                  (Gaussian approximation of the
                expected information gain about the parameters = maximum-entropy sampling)
where C is the sample covariance of K posterior-sample rollouts of a candidate command.
No hand-tuned weights, no cost or diversity term.  'Posterior' = local Laplace
approximation with delay profile weights: NOT a calibrated Bayesian posterior.
"""
from __future__ import annotations

import hashlib

import numpy as np

from . import acquisition_v2 as A2
from . import m2_identification as M

METHODS_V3 = ('fixed', 'random', 'uniform', 'uncertainty', 'eig')
N_POSTERIOR_SAMPLES = 32


def stable_rng(*parts) -> np.random.Generator:
    h = hashlib.sha256('|'.join(map(str, parts)).encode()).hexdigest()[:16]
    return np.random.default_rng(int(h, 16))


def candidate_scores(fit: M.M2Fit, candidates: list[dict], rng: np.random.Generator,
                     n_samples: int = N_POSTERIOR_SAMPLES) -> list[dict]:
    """Score candidate COMMANDS only (t, u, q0); never their hidden responses."""
    samples = M.sample_posterior(fit, n_samples, rng)
    groups = M._groups(candidates, initial='q0')   # commands only; never a hidden q
    preds = [None] * len(candidates)          # each -> [K, T-1]
    for t, U, Q0, idx in groups:
        out = np.empty((n_samples, len(idx), len(t)))
        for d in sorted({d for d, _ in samples}):
            rows = [i for i, (dd, _) in enumerate(samples) if dd == d]
            phis = np.array([samples[i][1] for i in rows])
            out[rows] = M.rollout_batch(t, U, Q0, phis, d)
        for j, ci in enumerate(idx):
            preds[ci] = out[:, j, 1:]
    s2 = fit.sigma ** 2
    table = []
    for c, Y in zip(candidates, preds):
        Acen = (Y - Y.mean(axis=0)) / np.sqrt(n_samples - 1)        # [K, T]
        G = Acen @ Acen.T                                            # [K, K]
        sign, logdet = np.linalg.slogdet(np.eye(n_samples) + G / s2)
        table.append({'candidate_id': c['id'], 'uncertainty': float(np.trace(G)),
                      'eig': float(0.5 * logdet), 'sigma_ticks': float(fit.sigma),
                      'origin': 'OFFLINE_CANDIDATE_COMMANDS_ONLY'})
    return table


def select_v3(approved: list[dict], fit: M.M2Fit, selected: list[dict], *, method: str,
              iteration: int, seed: int, phase: str) -> tuple[dict, dict]:
    """Return a PROPOSAL (never executed). fixed/random/uniform reuse the v2 baselines
    unchanged so the comparison with v2 stays like-for-like."""
    if method not in METHODS_V3:
        raise ValueError(f'Unknown method {method}')
    if method in ('fixed', 'random', 'uniform'):
        return A2.select(approved, [], selected, method=method, iteration=iteration, seed=seed)
    seen = {c['id'] for c in selected}
    remaining = [c for c in approved if c['id'] not in seen]
    if not remaining:
        raise ValueError('Approved candidate pool exhausted; no replacement allowed')
    if any(not c.get('human_approved', False) for c in remaining):
        raise PermissionError('Every candidate must carry explicit offline human approval')
    # same RNG stream for 'uncertainty' and 'eig' given (seed, phase, iteration)
    table = candidate_scores(fit, remaining, stable_rng('v3post', seed, phase, iteration))
    chosen = remaining[int(np.argmax([r[method] for r in table]))]
    return chosen, {'proposal_only': True, 'commands_sent': False,
                    'human_approval_required_at_execution': True, 'method': method,
                    'selected_id': chosen['id'], 'scores': table}


def prior_fit(pre: M.M2Fit, prior: M.Prior, delay_window: int = 1) -> M.M2Fit:
    """Posterior object before any post-change data: the adaptation prior itself.
    Delay is uniform over pre-change delay +/- delay_window (pre-registered)."""
    d0 = int(pre.theta[1])
    ds = [d for d in M.DELAYS if abs(d - d0) <= delay_window]
    cov = np.diag(prior.sd ** 2)
    return M.M2Fit(list(pre.theta), pre.sigma, 0, {}, {d: 1.0 / len(ds) for d in ds},
                   {d: (prior.mean.copy(), cov) for d in ds}, prior)
