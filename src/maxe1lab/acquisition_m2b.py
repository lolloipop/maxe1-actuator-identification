"""M2b posterior and EIG / uncertainty experiment scoring (NEW module, 2026-12-11, Claude Code, AI).

Offline only; proposals only; never sends commands.  Does NOT modify m2_identification, m2_asym,
acquisition_v3 or selectors_v4 (those are frozen in the REAL-v1/v2 hashes).

Model M2b (identical equations to m2_asym.rollout_asym with dz_up = dz_down = dz):
    e_k = u[k-1-d] + b - y[k-1]
    e_k <- sign(e_k) * max(|e_k| - dz, 0)
    y_k = y[k-1] + clip((1 - exp(-dt_k/tau)) e_k, -r dt_k, +r dt_k)
Compared with M2 (b = 0) the steady state after a move is no longer u +- dz but
    after a downward move  y -> u + b + dz,      after an upward move  y -> u + b - dz,
so the pair (dz, b) encodes a direction-dependent offset (REAL-v1 E1, REAL-v2 H3).

Continuous parameters  phi = (log tau, dz, log r, b)   (4, vs 3 for M2), integer delay d profiled.

Learner (unchanged from REAL-v2): least squares per delay with bounded Powell from 3 starts derived
from the M2 MAP (`default_starts` == scripts/explore_real_v1.starts_b).  `fit_m2b` re-implements
m2_asym.fit_asym('M2b') with the SAME objective and optimiser calls but keeps the per-delay optimum,
which the Laplace step needs (tested to give the identical theta).

Posterior (local Laplace, NOT a calibrated Bayesian posterior; same construction as M2 v3):
    sigma_hat = max( sqrt(SSE_min / (n - 5)), SIGMA_FLOOR )
    w_d      ~ exp( -(SSE_d - SSE_min) / (2 sigma_hat^2) )                  (profile delay weights)
    J_d      = d y_hat / d phi  by central finite differences (one-sided at dz = 0)
    Sigma_d  = ( J_d^T J_d / sigma_hat^2 + P )^-1,   P = diag(1/prior_sd^2)  (Gauss-Newton + prior)
    samples  : d ~ w,  phi ~ N(phi_d, Sigma_d), clipped to the parameter bounds
Note: the centre phi_d is the least-squares optimum (the learner's estimate), not the mode of
SSE/2s^2 + prior; with the weak prior the difference is small but non-zero (reported in validation).

Scores (identical formulas to acquisition_v3 for M2), for a candidate command with K posterior rollouts
Y in R^{K x T} (from the candidate's declared q0; responses are never used):
    A = (Y - mean_K Y) / sqrt(K - 1),   G = A A^T
    uncertainty = trace(G)                       (= sum over time of predictive variance)
    eig         = 0.5 logdet(I_K + G / sigma_hat^2)
               (= 0.5 sum_i log(1 + lambda_i / sigma_hat^2), lambda_i eigenvalues of the sample covariance)
How M2b changes the scores relative to M2: the extra direction b and the coupling (dz, b) add
predictive spread on every sample where the command has been constant long enough to settle, so
candidates with long holds gain score when b is uncertain; and sigma_hat is smaller when the
asymmetry is real (M2 absorbs it as noise), which raises all EIG values.

Hyper-parameters fixed BEFORE any validation run (2026-12-11), not tuned on results:
    prior: WEAK_PRIOR for (log tau, dz, log r) + b ~ N(0, 10^2) ticks;  FD steps (0.02, 0.25, 0.02, 0.25);
    K = 32 posterior samples;  sigma floor 0.3 tick;  delay weight cut-off 1e-3;  bounds = m2_asym bounds.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np
from scipy.optimize import minimize

from . import acquisition_v2 as A2
from . import m2_asym as AS
from . import m2_identification as M
from .acquisition_v3 import stable_rng
from .selectors_v4 import MODEL_FREE, model_free_pick

METHODS_M2B = ('fixed', 'random', 'uniform', 'uncertainty', 'eig', 'max_step', 'max_amplitude')
N_POSTERIOR_SAMPLES = 32
FD_STEP_B = np.array([0.02, 0.25, 0.02, 0.25])
M2B_PRIOR = M.Prior(np.r_[M.WEAK_PRIOR.mean, 0.0], np.r_[M.WEAK_PRIOR.sd, 10.0])
LO = np.array([math.log(AS.TAU_B[0]), AS.DZ_B[0], math.log(AS.RATE_B[0]), AS.BIAS_B[0]])
HI = np.array([math.log(AS.TAU_B[1]), AS.DZ_B[1], math.log(AS.RATE_B[1]), AS.BIAS_B[1]])
DELAY_WEIGHT_CUTOFF = 1e-3


def theta_from_phi(phi: Sequence[float], delay: int) -> list:
    """phi -> theta in m2_asym.rollout_asym layout [tau, delay, dz_up, dz_down, rate, bias]."""
    p = np.asarray(phi, float)
    return [math.exp(p[0]), int(delay), max(p[1], 0.0), max(p[1], 0.0), math.exp(p[2]), float(p[3])]


def clip_phi(phi: np.ndarray) -> np.ndarray:
    return np.clip(np.atleast_2d(np.asarray(phi, float)), LO, HI)


def default_starts(m2_theta: Sequence[float]) -> list:
    """Identical to scripts/explore_real_v1.starts_b (used by the REAL-v2 learner)."""
    th = m2_theta
    return [[math.log(th[0]), th[2], math.log(th[3]), 0.0], [math.log(0.05), 4.0, math.log(469.0), -3.0],
            [math.log(0.05), 4.0, math.log(469.0), 3.0]]


def rollout_batch_m2b(t: np.ndarray, U: np.ndarray, Q0: np.ndarray, phi: np.ndarray, delay: int) -> np.ndarray:
    """Open-loop M2b rollout for P parameter sets x N commands on one time grid -> [P, N, T]."""
    phi = np.atleast_2d(np.asarray(phi, float))
    tau = np.exp(phi[:, 0])[:, None]
    dz = np.maximum(phi[:, 1], 0.0)[:, None]
    rate = np.exp(phi[:, 2])[:, None]
    bias = phi[:, 3][:, None]
    t = np.asarray(t, float)
    if len(t) < 2 or not np.all(np.diff(t) > 0):
        raise ValueError('Time must be strictly increasing')
    U = np.atleast_2d(np.asarray(U, float))
    Q0 = np.atleast_1d(np.asarray(Q0, float))
    P, (N, T) = phi.shape[0], U.shape
    y = np.empty((P, N, T))
    y[:, :, 0] = Q0[None, :]
    dts = np.diff(t)
    for k in range(1, T):
        dt = dts[k - 1]
        e = U[:, max(k - 1 - delay, 0)][None, :] + bias - y[:, :, k - 1]
        e = np.sign(e) * np.maximum(np.abs(e) - dz, 0.0)
        step = (1.0 - np.exp(-dt / np.maximum(tau, 1e-5))) * e
        lim = rate * dt
        y[:, :, k] = y[:, :, k - 1] + np.clip(step, -lim, lim)
    return y


@dataclass
class M2bFit:
    theta: list                         # rollout_asym layout at the best delay (the learner's estimate)
    phi: np.ndarray
    delay: int
    sigma_ls: float                     # sqrt(SSE/(n-5)) exactly as m2_asym.fit_asym
    sigma: float                        # floored, used by the posterior and the scores
    n_obs: int
    sse_by_delay: dict
    phi_by_delay: dict
    delay_weights: dict = field(default_factory=dict)
    laplace: dict = field(default_factory=dict)     # delay -> (phi, cov)
    prior: Optional[M.Prior] = None


def jacobian_m2b(trials: Sequence[dict], phi: np.ndarray, delay: int) -> np.ndarray:
    """Central finite-difference Jacobian of all rolled-out samples (first sample dropped) -> [n_obs, 4]."""
    phi = np.asarray(phi, float)
    pts = [phi]
    for j in range(4):
        for sgn in (1, -1):
            p = phi.copy()
            p[j] += sgn * FD_STEP_B[j]
            pts.append(p)
    pts = np.array(pts)
    pts[:, 1] = np.maximum(pts[:, 1], 0.0)          # dz >= 0: one-sided difference at the boundary
    rows = []
    for tr in trials:
        Y = rollout_batch_m2b(tr['t'], np.asarray(tr['u'], float)[None], np.array([float(tr['q'][0])]),
                              pts, delay)[:, 0, 1:]
        cols = []
        for j in range(4):
            h = pts[1 + 2 * j, j] - pts[2 + 2 * j, j]
            cols.append((Y[1 + 2 * j] - Y[2 + 2 * j]) / h if h > 0 else np.zeros(Y.shape[1]))
        rows.append(np.stack(cols, axis=1))
    return np.concatenate(rows, axis=0)


def laplace_cov_m2b(trials, phi, delay, sigma, prior: M.Prior = M2B_PRIOR) -> np.ndarray:
    J = jacobian_m2b(trials, phi, delay)
    H = J.T @ J / sigma ** 2 + prior.precision()
    return np.linalg.inv(H)


def fit_m2b(trials: Sequence[dict], m2_theta: Optional[Sequence[float]] = None,
            delays: Sequence[int] = AS.DELAYS, prior: M.Prior = M2B_PRIOR) -> M2bFit:
    """REAL-v2 learner (same objective/optimiser as m2_asym.fit_asym 'M2b') + Laplace posterior."""
    if not trials:
        raise ValueError('No training trials')
    if m2_theta is None:
        m2_theta = M.fit_m2_v3(trials).theta
    starts = default_starts(m2_theta)
    n = int(sum(len(tr['q']) - 1 for tr in trials))
    per_sse, per_phi = {}, {}
    for d in delays:
        best = None
        for x0 in starts:
            r = minimize(lambda x: AS.sse(trials, AS._theta('M2b', x, d)), np.asarray(x0, float), method='Powell',
                         bounds=AS._bounds('M2b'), options={'xtol': 1e-3, 'ftol': 1e-6, 'maxfev': 4000})
            if best is None or r.fun < best.fun:
                best = r
        per_sse[d], per_phi[d] = float(best.fun), np.asarray(best.x, float)
    d_best = min(per_sse, key=lambda d: per_sse[d])
    s_ls = math.sqrt(per_sse[d_best] / max(n - 5, 1))
    s = max(s_ls, M.SIGMA_FLOOR)
    objs = np.array([per_sse[d] for d in delays]) / (2 * s * s)
    w = np.exp(-(objs - objs.min()))
    w = w / w.sum()
    fit = M2bFit(AS._theta('M2b', per_phi[d_best], d_best), per_phi[d_best].copy(), int(d_best), s_ls, s, n,
                 per_sse, per_phi, {d: float(wi) for d, wi in zip(delays, w)}, {}, prior)
    for d, wi in fit.delay_weights.items():
        if wi >= DELAY_WEIGHT_CUTOFF or d == d_best:
            fit.laplace[d] = (per_phi[d].copy(), laplace_cov_m2b(trials, per_phi[d], d, s, prior))
    return fit


def sample_posterior_m2b(fit: M2bFit, n: int, rng: np.random.Generator) -> list[tuple[int, np.ndarray]]:
    """(delay, phi) draws: delay ~ profile weights over the Laplace delays, phi ~ N(phi_d, Sigma_d), clipped."""
    ds = list(fit.laplace)
    w = np.array([fit.delay_weights[d] for d in ds])
    w = w / w.sum()
    picks = rng.choice(len(ds), size=n, p=w)
    out = []
    for i in picks:
        d = ds[i]
        mu, cov = fit.laplace[d]
        out.append((d, clip_phi(rng.multivariate_normal(mu, cov))[0]))
    return out


def scores_from_rollouts(Y: np.ndarray, sigma: float) -> tuple[float, float]:
    """Exactly the acquisition_v3 formulas.  Y: [K, T] posterior rollouts of one candidate."""
    K = Y.shape[0]
    A = (Y - Y.mean(axis=0)) / np.sqrt(K - 1)
    G = A @ A.T
    _, logdet = np.linalg.slogdet(np.eye(K) + G / sigma ** 2)
    return float(np.trace(G)), float(0.5 * logdet)


def candidate_rollouts(samples, cand: dict) -> np.ndarray:
    """[K, T-1] rollouts of a candidate COMMAND from its declared q0 (never a hidden response)."""
    t, u = np.asarray(cand['t'], float), np.asarray(cand['u'], float)
    q0 = np.array([float(cand['q0'])])
    Y = np.empty((len(samples), len(t)))
    for d in sorted({d for d, _ in samples}):
        rows = [i for i, (dd, _) in enumerate(samples) if dd == d]
        Y[rows] = rollout_batch_m2b(t, u[None], q0, np.array([samples[i][1] for i in rows]), d)[:, 0]
    return Y[:, 1:]


def candidate_scores_m2b(fit: M2bFit, candidates: list[dict], rng: np.random.Generator,
                         n_samples: int = N_POSTERIOR_SAMPLES) -> list[dict]:
    samples = sample_posterior_m2b(fit, n_samples, rng)
    table = []
    for c in candidates:
        unc, eig = scores_from_rollouts(candidate_rollouts(samples, {'t': c['t'], 'u': c['u'], 'q0': c['q0']}),
                                        fit.sigma)
        table.append({'candidate_id': c['id'], 'uncertainty': unc, 'eig': eig, 'sigma_ticks': fit.sigma,
                      'origin': 'OFFLINE_CANDIDATE_COMMANDS_ONLY'})
    return table


def select_m2b(approved: list[dict], fit: M2bFit, selected: list[dict], *, method: str, iteration: int,
               seed: int, phase: str) -> tuple[dict, dict]:
    """PROPOSAL only.  Model-free and baseline rules are the unchanged v2/v4 implementations."""
    if method not in METHODS_M2B:
        raise ValueError(f'Unknown method {method}')
    if method in MODEL_FREE:
        c = model_free_pick(method, approved, selected)
        return c, {'proposal_only': True, 'commands_sent': False, 'method': method, 'selected_id': c['id'],
                   'scores': []}
    if method in ('fixed', 'random', 'uniform'):
        return A2.select(approved, [], selected, method=method, iteration=iteration, seed=seed)
    seen = {c['id'] for c in selected}
    remaining = [c for c in approved if c['id'] not in seen]
    if not remaining:
        raise ValueError('Approved candidate pool exhausted; no replacement allowed')
    if any(not c.get('human_approved', False) for c in remaining):
        raise PermissionError('Every candidate must carry explicit offline human approval')
    table = candidate_scores_m2b(fit, remaining, stable_rng('m2bpost', seed, phase, iteration))
    chosen = remaining[int(np.argmax([r[method] for r in table]))]
    return chosen, {'proposal_only': True, 'commands_sent': False, 'human_approval_required_at_execution': True,
                    'method': method, 'selected_id': chosen['id'], 'scores': table}
