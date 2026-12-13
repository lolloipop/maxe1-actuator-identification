"""v3 M2 identification: joint (tau, delay, deadzone, rate) fit + Laplace posterior.

Why (2026-12-06 audit): models.fit_m2 fixes tau at the biased M1 estimate and runs a tiny
differential-evolution search with delay <= 2.  On the synthetic oracle (which is exactly
M2-structured) it returned training SSE 54.2 vs 0.52 at the true parameters, and held-out
open-loop RMSE 0.634 deg vs 0.065 deg.  That is an optimisation failure, not a limit of M2.

Model (identical equations to models.rollout(kind='M2')):
    e_k   = deadzone( u[k-1-d] - y[k-1] )
    y_k   = y[k-1] + clip( (1 - exp(-dt/tau)) * e_k , -rate*dt, +rate*dt )
Continuous parameters are fitted in phi = (log tau, deadzone, log rate); delay d is an
integer profiled over DELAYS.  Objective = SSE/(2 sigma^2) + Gaussian prior penalty.
The Laplace covariance is a local Gauss-Newton approximation, not a calibrated posterior.
No hardware access.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Sequence

import numpy as np

DELAYS = tuple(range(0, 6))
TAU_BOUNDS = (0.02, 3.0)
DZ_BOUNDS = (0.0, 60.0)
RATE_BOUNDS = (30.0, 8000.0)
SIGMA_FLOOR = 0.3          # ticks; avoids over-confident posteriors on near-perfect fits
FD_STEP = np.array([0.02, 0.25, 0.02])   # finite-difference steps in phi units


@dataclass(frozen=True)
class Prior:
    """Independent Gaussian prior on phi = (log tau, deadzone, log rate)."""
    mean: np.ndarray
    sd: np.ndarray

    def penalty(self, phi: np.ndarray) -> np.ndarray:
        z = (np.atleast_2d(phi) - self.mean) / self.sd
        return 0.5 * np.sum(z * z, axis=1)

    def precision(self) -> np.ndarray:
        return np.diag(1.0 / self.sd ** 2)


# Weak, deliberately generic prior for nominal identification (pre-registered 2026-12-06).
WEAK_PRIOR = Prior(np.array([np.log(0.3), 10.0, np.log(1000.0)]), np.array([1.5, 30.0, 1.5]))


def phi_to_theta(phi: np.ndarray, delay: int) -> list:
    phi = np.asarray(phi, float)
    return [float(np.exp(phi[0])), int(delay), float(max(phi[1], 0.0)), float(np.exp(phi[2]))]


def theta_to_phi(theta: Sequence[float]) -> np.ndarray:
    return np.array([np.log(theta[0]), theta[2], np.log(theta[3])], float)


def _clip_phi(phi: np.ndarray) -> np.ndarray:
    phi = np.array(phi, float, ndmin=2)
    phi[:, 0] = np.clip(phi[:, 0], *np.log(TAU_BOUNDS))
    phi[:, 1] = np.clip(phi[:, 1], *DZ_BOUNDS)
    phi[:, 2] = np.clip(phi[:, 2], *np.log(RATE_BOUNDS))
    return phi


# --------------------------------------------------------------------------- simulation
def _groups(trials: Sequence[dict], initial: str = 'measured'
            ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray, list[int]]]:
    """Group trials sharing an identical time grid so they roll out in one batch.
    initial='measured': start from the observed q[0] (training data);
    initial='q0': start from the declared command start state only (candidates), so a
    candidate's hidden response can never leak into scoring."""
    if initial not in ('measured', 'q0'):
        raise ValueError(initial)
    out: dict[tuple, list[int]] = {}
    for i, tr in enumerate(trials):
        t = np.asarray(tr['t'], float)
        out.setdefault((len(t), t.tobytes()), []).append(i)
    res = []
    for (_, _), idx in out.items():
        t = np.asarray(trials[idx[0]]['t'], float)
        U = np.stack([np.asarray(trials[i]['u'], float) for i in idx])          # [N,T]
        Q0 = np.array([float(trials[i]['q'][0] if initial == 'measured' else trials[i]['q0'])
                       for i in idx])
        res.append((t, U, Q0, idx))
    return res


def rollout_batch(t: np.ndarray, U: np.ndarray, Q0: np.ndarray, phi: np.ndarray,
                  delay: int) -> np.ndarray:
    """Open-loop M2 rollout for P parameter sets x N commands sharing time grid t.
    Returns [P, N, T]."""
    phi = np.atleast_2d(phi)
    tau = np.exp(phi[:, 0])[:, None]
    dz = np.maximum(phi[:, 1], 0.0)[:, None]
    rate = np.exp(phi[:, 2])[:, None]
    t = np.asarray(t, float)
    if len(t) < 2 or not np.all(np.diff(t) > 0):
        raise ValueError('Time must be strictly increasing')
    U = np.atleast_2d(U)
    P, (N, T) = phi.shape[0], U.shape
    y = np.empty((P, N, T))
    y[:, :, 0] = Q0[None, :]
    dts = np.diff(t)
    for k in range(1, T):
        dt = dts[k - 1]
        e = U[:, max(k - 1 - delay, 0)][None, :] - y[:, :, k - 1]
        e = np.sign(e) * np.maximum(np.abs(e) - dz, 0.0)
        step = (1.0 - np.exp(-dt / tau)) * e
        lim = rate * dt
        y[:, :, k] = y[:, :, k - 1] + np.clip(step, -lim, lim)
    return y


def sse_batch(trials: Sequence[dict], phi: np.ndarray, delay: int) -> np.ndarray:
    phi = np.atleast_2d(phi)
    total = np.zeros(phi.shape[0])
    for t, U, Q0, idx in _groups(trials):
        Y = rollout_batch(t, U, Q0, phi, delay)
        Q = np.stack([np.asarray(trials[i]['q'], float) for i in idx])
        total += np.sum((Y - Q[None]) ** 2, axis=(1, 2))
    return total


def predict(trial: dict, theta: Sequence[float]) -> np.ndarray:
    t = np.asarray(trial['t'], float)
    q0 = float(trial['q'][0]) if 'q' in trial else float(trial['q0'])
    return rollout_batch(t, np.asarray(trial['u'], float)[None], np.array([q0]),
                         theta_to_phi(theta), int(theta[1]))[0, 0]


# --------------------------------------------------------------------------- fitting
@dataclass
class M2Fit:
    theta: list                       # [tau, delay, deadzone, rate] at MAP
    sigma: float                      # residual noise estimate (ticks), floored
    n_obs: int
    per_delay: dict = field(default_factory=dict)   # delay -> (objective, phi)
    delay_weights: dict = field(default_factory=dict)
    laplace: dict = field(default_factory=dict)     # delay -> (phi, cov)
    prior: Optional[Prior] = None

    @property
    def phi(self) -> np.ndarray:
        return theta_to_phi(self.theta)


_TAU_G = np.log(np.geomspace(0.03, 1.5, 14))
_DZ_G = np.array([0.0, 1.0, 2.5, 4.5, 7.0, 10.0, 14.0, 20.0, 28.0, 40.0])
_RATE_G = np.log(np.geomspace(80.0, 6000.0, 12))
_GRID = np.array(np.meshgrid(_TAU_G, _DZ_G, _RATE_G, indexing='ij')).reshape(3, -1).T


def _objective(trials, phi, delay, sigma, prior):
    return sse_batch(trials, phi, delay) / (2 * sigma ** 2) + prior.penalty(phi)


_SCAN = (np.linspace(*np.log(TAU_BOUNDS), 48), np.linspace(*DZ_BOUNDS, 61),
         np.linspace(*np.log(RATE_BOUNDS), 72))


def _refine(trials, phi0, delay, sigma, prior, cycles=2, rounds=3):
    """Deterministic local search for a piecewise-smooth objective.
    (1) dense 1-D scans of each coordinate over its full range (finds narrow valleys such
        as an active rate limit that a coarse joint grid misses), then
    (2) a shrinking 5x5x5 lattice around the incumbent."""
    best = _clip_phi(phi0)[0]
    best_obj = float(_objective(trials, best, delay, sigma, prior)[0])
    for _ in range(cycles):
        for j in range(3):
            cand = np.repeat(best[None], len(_SCAN[j]), axis=0)
            cand[:, j] = _SCAN[j]
            obj = _objective(trials, cand, delay, sigma, prior)
            i = int(np.argmin(obj))
            if obj[i] < best_obj:
                best, best_obj = cand[i], float(obj[i])
    span = np.array([0.15, 2.0, 0.15])
    offs = np.array(np.meshgrid(*[np.linspace(-1, 1, 5)] * 3, indexing='ij')).reshape(3, -1).T
    for _ in range(rounds):
        for _inner in range(2):
            cand = _clip_phi(best + offs * span)
            obj = _objective(trials, cand, delay, sigma, prior)
            i = int(np.argmin(obj))
            if obj[i] < best_obj - 1e-12:
                best, best_obj = cand[i], float(obj[i])
            else:
                break
        span = span / 4.0
    return best, best_obj


def fit_m2_v3(trials: Sequence[dict], prior: Prior = WEAK_PRIOR, delays: Sequence[int] = DELAYS,
              sigma: Optional[float] = None, refine_delays: int = 2) -> M2Fit:
    """MAP fit.  If sigma is None the search runs with sigma=1 tick, sigma is re-estimated
    from the residuals, and per-delay objectives are re-evaluated with it (no re-search;
    only the weak prior's relative weight changes).  Only the `refine_delays` delays with
    the best coarse-grid objective are refined; the others keep their grid optimum."""
    if not trials:
        raise ValueError('No training trials')
    n_obs = int(sum(len(tr['q']) - 1 for tr in trials))   # first sample is the initial state
    s = 1.0 if sigma is None else float(sigma)
    per = {}
    for d in delays:
        obj = _objective(trials, _GRID, d, s, prior)
        i = int(np.argmin(obj))
        per[d] = (_GRID[i].copy(), float(obj[i]))
    for d in sorted(delays, key=lambda d: per[d][1])[:refine_delays]:
        # two basins: rate limit active vs inactive (objective is flat in rate once the
        # limit never binds), so refine from the grid optimum and from its rate-free twin
        free = per[d][0].copy()
        free[2] = np.log(RATE_BOUNDS[1])
        per[d] = min((_refine(trials, p0, d, s, prior) for p0 in (per[d][0], free)),
                     key=lambda r: r[1])
    d_best = min(per, key=lambda d: per[d][1])
    if sigma is None:
        sse = float(sse_batch(trials, per[d_best][0], d_best)[0])
        s = max(np.sqrt(sse / max(n_obs - 4, 1)), SIGMA_FLOOR)
        per = {d: (p, float(_objective(trials, p, d, s, prior)[0])) for d, (p, _) in per.items()}
        d_best = min(per, key=lambda d: per[d][1])
    objs = np.array([per[d][1] for d in delays])
    w = np.exp(-(objs - objs.min()))
    w = w / w.sum()
    fit = M2Fit(phi_to_theta(per[d_best][0], d_best), float(s), n_obs,
                {d: (float(per[d][1]), per[d][0]) for d in delays},
                {d: float(wi) for d, wi in zip(delays, w)}, {}, prior)
    for d, wi in fit.delay_weights.items():
        if wi >= 1e-3 or d == d_best:
            fit.laplace[d] = (per[d][0], laplace_cov(trials, per[d][0], d, fit.sigma, prior))
    return fit


def _jacobian_rows(trials, phi, delay):
    """Finite-difference Jacobian of all rolled-out samples w.r.t. phi -> [n_obs, 3]."""
    phi = np.asarray(phi, float)
    pts = [phi]
    for j in range(3):
        for sgn in (1, -1):
            p = phi.copy()
            p[j] += sgn * FD_STEP[j]
            pts.append(p)
    pts = np.array(pts)
    pts[:, 1] = np.maximum(pts[:, 1], 0.0)       # deadzone >= 0: use one-sided step at 0
    rows = []
    for t, U, Q0, _ in _groups(trials):
        Y = rollout_batch(t, U, Q0, pts, delay)[:, :, 1:]      # drop given initial state
        cols = []
        for j in range(3):
            h = pts[1 + 2 * j, j] - pts[2 + 2 * j, j]
            cols.append(((Y[1 + 2 * j] - Y[2 + 2 * j]) / h).ravel())
        rows.append(np.stack(cols, axis=1))
    return np.concatenate(rows, axis=0)


def laplace_cov(trials, phi, delay, sigma, prior: Prior) -> np.ndarray:
    J = _jacobian_rows(trials, phi, delay)
    H = J.T @ J / sigma ** 2 + prior.precision()
    return np.linalg.inv(H)


def adaptation_prior(pre: M2Fit, sd=(0.5, 8.0, 0.5)) -> Prior:
    """Prior for post-change refits: centred at the common pre-change MAP (pre-registered sd)."""
    return Prior(pre.phi.copy(), np.array(sd, float))


def sample_posterior(fit: M2Fit, n: int, rng: np.random.Generator) -> list[tuple[int, np.ndarray]]:
    """Draw (delay, phi) samples: delay ~ profile weights, phi ~ Laplace N(MAP_d, cov_d)."""
    ds = list(fit.laplace)
    w = np.array([fit.delay_weights[d] for d in ds])
    w = w / w.sum()
    picks = rng.choice(len(ds), size=n, p=w)
    out = []
    for i in picks:
        d = ds[i]
        mu, cov = fit.laplace[d]
        phi = rng.multivariate_normal(mu, cov)
        out.append((d, _clip_phi(phi)[0]))
    return out
