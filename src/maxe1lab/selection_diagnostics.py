"""Diagnostics that separate WHY an experiment-selection score prefers a candidate (2026-12-09).

OFFLINE_SYNTHETIC analysis helpers. No hardware access, never sends commands.

Four quantities are kept apart on purpose (they are often conflated):
  1. predictive uncertainty      trace(C) of posterior-sample rollouts       (model-based)
  2. expected information gain   0.5 logdet(I + C/sigma^2)                   (model-based)
  3. command magnitude           peak-to-peak, max single-sample step, TV    (model-free)
  4. dynamic sensitivity         Fisher diag  J^T J / sigma^2 per parameter  at the MAP
                                 (what the selector can know) and at the TRUE parameters
                                 (oracle-only, available only in simulation)
plus the 'one-at-a-time' attribution of predictive variance to each parameter and the
fraction of samples where the rate limit / deadzone is active in the true dynamics.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

from . import m2_identification as M

PARAM_NAMES = ('log_tau', 'deadzone', 'log_rate')


def command_features(cand: dict) -> dict:
    u = np.asarray(cand['u'], float)
    du = np.abs(np.diff(u))
    return {'ptp': float(np.ptp(u)), 'max_step': float(du.max()), 'total_variation': float(du.sum())}


def _as_trial(cand: dict) -> dict:
    """Candidate command -> trial-shaped dict whose only 'measured' value is the declared q0."""
    t = np.asarray(cand['t'], float)
    return {'t': t, 'u': np.asarray(cand['u'], float), 'q': np.full(len(t), float(cand['q0']))}


def rollout_flags(t: np.ndarray, u: np.ndarray, q0: float, theta: Sequence[float]) -> dict:
    """Noise-free M2 rollout that also reports when the rate clip / deadzone are active."""
    tau, delay, dz, rate = float(theta[0]), int(theta[1]), float(theta[2]), float(theta[3])
    t = np.asarray(t, float)
    u = np.asarray(u, float)
    y = np.empty(len(t))
    y[0] = q0
    sat = np.zeros(len(t) - 1, bool)
    dead = np.zeros(len(t) - 1, bool)
    for k in range(1, len(t)):
        dt = t[k] - t[k - 1]
        e = u[max(k - 1 - delay, 0)] - y[k - 1]
        dead[k - 1] = abs(e) <= dz and abs(e) > 0
        e = np.sign(e) * max(abs(e) - dz, 0.0)
        step = (1.0 - np.exp(-dt / tau)) * e
        sat[k - 1] = abs(step) > rate * dt
        y[k] = y[k - 1] + np.clip(step, -rate * dt, rate * dt)
    return {'y': y, 'rate_saturated_frac': float(sat.mean()), 'deadzone_frac': float(dead.mean()),
            'max_abs_velocity': float(np.max(np.abs(np.diff(y) / np.diff(t))))}


def fisher_diag(cand: dict, theta: Sequence[float], sigma: float) -> dict:
    """Diagonal of J^T J / sigma^2 for phi=(log tau, deadzone, log rate) at theta (one trial)."""
    J = M._jacobian_rows([_as_trial(cand)], M.theta_to_phi(theta), int(theta[1]))
    F = J.T @ J / sigma ** 2
    return {f'fisher_{n}': float(F[i, i]) for i, n in enumerate(PARAM_NAMES)}


def fisher_full(cand: dict, theta: Sequence[float], sigma: float) -> np.ndarray:
    J = M._jacobian_rows([_as_trial(cand)], M.theta_to_phi(theta), int(theta[1]))
    return J.T @ J / sigma ** 2


def _trace_and_eig(Y: np.ndarray, sigma: float) -> tuple[float, float]:
    K = Y.shape[0]
    A = (Y - Y.mean(axis=0)) / np.sqrt(K - 1)
    G = A @ A.T
    _, logdet = np.linalg.slogdet(np.eye(K) + G / sigma ** 2)
    return float(np.trace(G)), float(0.5 * logdet)


def _rollouts(cand: dict, samples: list[tuple[int, np.ndarray]]) -> np.ndarray:
    t = np.asarray(cand['t'], float)
    U = np.asarray(cand['u'], float)[None]
    Q0 = np.array([float(cand['q0'])])
    out = np.empty((len(samples), len(t) - 1))
    for i, (d, phi) in enumerate(samples):
        out[i] = M.rollout_batch(t, U, Q0, phi[None], d)[0, 0, 1:]
    return out


def score_decomposition(fit: M.M2Fit, cand: dict, samples: list[tuple[int, np.ndarray]]) -> dict:
    """Full trace/EIG from the given posterior samples, and one-at-a-time attributions:
    vary only parameter j (others at the MAP of the MAP delay) or only the delay."""
    d_map = int(fit.theta[1])
    phi_map = M.theta_to_phi(fit.theta)
    out = {}
    out['uncertainty'], out['eig'] = _trace_and_eig(_rollouts(cand, samples), fit.sigma)
    for j, name in enumerate(PARAM_NAMES):
        s_j = []
        for _, phi in samples:
            p = phi_map.copy()
            p[j] = phi[j]
            s_j.append((d_map, p))
        tr, eg = _trace_and_eig(_rollouts(cand, s_j), fit.sigma)
        out[f'trace_only_{name}'], out[f'eig_only_{name}'] = tr, eg
    s_d = [(d, phi_map.copy()) for d, _ in samples]
    out['trace_only_delay'], out['eig_only_delay'] = _trace_and_eig(_rollouts(cand, s_d), fit.sigma)
    # which samples drive the variance: correlation of each sample's squared deviation from the
    # sample mean with its log-rate (positive -> low/high-rate samples dominate?)
    Y = _rollouts(cand, samples)
    dev = np.sum((Y - Y.mean(axis=0)) ** 2, axis=1)
    lr = np.array([phi[2] for _, phi in samples])
    out['dev_vs_lograte_spearman'] = float(_spearman(dev, lr))
    return out


def _spearman(a: np.ndarray, b: np.ndarray) -> float:
    ra = np.argsort(np.argsort(a)).astype(float)
    rb = np.argsort(np.argsort(b)).astype(float)
    if ra.std() == 0 or rb.std() == 0:
        return float('nan')
    return float(np.corrcoef(ra, rb)[0, 1])


def posterior_rate_summary(samples: list[tuple[int, np.ndarray]], true_rate: float) -> dict:
    r = np.exp(np.array([phi[2] for _, phi in samples]))
    lo, med, hi = np.quantile(r, [0.025, 0.5, 0.975])
    return {'post_rate_q025': float(lo), 'post_rate_median': float(med), 'post_rate_q975': float(hi),
            'true_rate_in_95': bool(lo <= true_rate <= hi),
            'post_frac_rate_below_true': float(np.mean(r < true_rate))}


def linearized_eig(fit: M.M2Fit, cand: dict, theta_lin: Sequence[float]) -> float:
    """0.5 logdet(I + Sigma F(theta_lin)) with Sigma = Laplace covariance of the MAP delay.
    With theta_lin = truth this is an ORACLE quantity: the information the candidate would
    carry if the posterior covariance were right but linearised at the true parameters."""
    d = int(fit.theta[1])
    cov = fit.laplace[d][1] if d in fit.laplace else np.diag(fit.prior.sd ** 2)
    F = fisher_full(cand, theta_lin, fit.sigma)
    _, logdet = np.linalg.slogdet(np.eye(3) + cov @ F)
    return float(0.5 * logdet)
