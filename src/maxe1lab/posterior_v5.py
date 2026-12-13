"""v5 posterior-intervention arms for EIG (DRAFT for pre-registration, 2026-12-10).  OFFLINE_SYNTHETIC.

Purpose: test whether errors of the approximate posterior CAUSE poor first-experiment choices.
Every EIG arm uses the same learner fit, the same noise scale sigma, the same 32 standard-normal
draws z and the same delay draws (common random numbers); arms differ ONLY in the centre and/or
covariance used to turn z into parameter samples:

    arm       centre (phi = log tau, deadzone, log rate)    covariance
    eig_LL    MAP for each delay (as v3/v4)                 Laplace (as v3/v4)
    eig_LW    MAP                                           SNIS posterior covariance   (width only)
    eig_CL    SNIS posterior mean                           Laplace                     (centre only)
    eig_CW    SNIS posterior mean                           SNIS posterior covariance   (both)
    eig_IS    32 draws resampled from the SNIS posterior itself (non-Gaussian; secondary)
    oracle_center  TRUE phi and TRUE delay                  Laplace   (ORACLE DIAGNOSTIC, not deployable)

SNIS posterior (method 'adaptive1', DEFAULT since DRAFT-2, 2026-12-10): two-stage adaptive importance
sampling.  Stage 1 = the defensive mixture below (method 'defensive', DRAFT-1, kept unchanged for
comparison).  Stage 2 draws ADAPT_N samples from
  q2(phi, d) = ADAPT_DEFENSIVE x q1(phi)/6  +  (1 - ADAPT_DEFENSIVE) x sum_d pi_d N(phi; m_d, ADAPT_INFLATE^2 C_d) 1[d],
where pi_d, m_d, C_d are the stage-1 weighted delay probabilities, means and covariances (C_d shrunk
toward the inflated Laplace covariance when the stage-1 ESS e_d within delay d is small, plus an eigenvalue
floor, then multiplied by (1 + 1/e_d) for the Monte Carlo uncertainty of m_d).  The covariance rule and
ADAPT_INFLATE were chosen on exact Gaussian toy posteriors only (tests), before any evaluation seed.  All stage-1 and stage-2 draws are pooled with balance-heuristic (deterministic-mixture) weights
w ~ target / ((n1 q1j + n2 q2j)/(n1 + n2)).  Fixed procedure; no truth input.

DRAFT-1 description - SNIS posterior = self-normalised importance sampling of prior(phi) x uniform(delay) x Gaussian
likelihood(training data | phi, delay, sigma_hat), with a generic defensive mixture proposal:
  0.25 x prior  +  0.25 x N(MAP, INFLATE^2 Laplace)  +  sum_j (0.5/3) x Q_j,
where Q_j is N(MAP, INFLATE^2 Laplace) with coordinate j replaced by its PRIOR marginal (so a
parameter the data barely constrain - e.g. a one-sided plateau - is explored over its prior range
while the well-identified ones stay near the MAP).  Applied identically to all three coordinates.  It uses ONLY the training trials, the prior and
the fit; it never receives the oracle condition (no truth leakage; enforced by signatures and tests).
Hyper-parameters below are fixed before any evaluation seed is run.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np

from . import m2_identification as M
from .acquisition_v3 import stable_rng

N_POST = 32                 # posterior samples per EIG evaluation (= v3/v4)
IS_N = 20_000               # SNIS draws
IS_RETRY_FACTOR = 4         # one retry with 4x draws if ESS < ESS_MIN
ESS_MIN = 200.0
INFLATE = 2.0               # sd multiplier of the Laplace proposal component
MIX_WEIGHTS = (0.25, 0.25, 0.5 / 3, 0.5 / 3, 0.5 / 3)   # prior, Laplace, Q_0, Q_1, Q_2
SNIS_METHOD = 'adaptive1'   # DRAFT-2 default (approved D2); 'defensive' = DRAFT-1; 'adaptive2' = alternative
ADAPT_N = 20_000            # stage-2 draws (stage 1 uses IS_N)
ADAPT_DEFENSIVE = 0.2       # weight of the stage-1 mixture inside the stage-2 proposal
ADAPT_INFLATE = 2.0         # sd multiplier of the adapted per-delay Gaussians (chosen on exact toys only)
ADAPT_MIN_DELAY_MASS = 1e-3 # delays with less stage-1 mass get no adapted component
ADAPT_SHRINK_K = 20.0       # C_d <- (e/(e+K)) C_d + (K/(e+K)) INFLATE^2 Laplace,  e = stage-1 ESS in delay d
ADAPT_EIG_FLOOR = 1e-5      # eigenvalue floor as a fraction of the prior variance per coordinate
DEPLOYABLE_EIG_ARMS = ('eig_LL', 'eig_LW', 'eig_CL', 'eig_CW', 'eig_IS')
ORACLE_ARMS = ('oracle_center', 'oracle_first')


@dataclass
class SNISPosterior:
    delays: np.ndarray          # [n] int
    phis: np.ndarray            # [n, 3]
    weights: np.ndarray         # [n] normalised
    ess: float
    n_draws: int
    retried: bool
    stage1_ess: float = float('nan')

    @property
    def mean(self) -> np.ndarray:
        return self.weights @ self.phis

    @property
    def cov(self) -> np.ndarray:
        d = self.phis - self.mean
        c = (d * self.weights[:, None]).T @ d
        return c + 1e-9 * np.eye(3)

    def delay_probs(self) -> dict:
        return {int(k): float(self.weights[self.delays == k].sum()) for k in np.unique(self.delays)}


def _log_normal_pdf(x: np.ndarray, mean: np.ndarray, cov: np.ndarray) -> np.ndarray:
    L = np.linalg.cholesky(cov)
    z = np.linalg.solve(L, (x - mean).T).T
    return -0.5 * np.sum(z * z, axis=1) - np.log(np.diag(L)).sum() - 1.5 * np.log(2 * np.pi)


def _in_bounds(phi: np.ndarray) -> np.ndarray:
    lt, lr = np.log(M.TAU_BOUNDS), np.log(M.RATE_BOUNDS)
    return ((phi[:, 0] >= lt[0]) & (phi[:, 0] <= lt[1]) & (phi[:, 1] >= M.DZ_BOUNDS[0]) &
            (phi[:, 1] <= M.DZ_BOUNDS[1]) & (phi[:, 2] >= lr[0]) & (phi[:, 2] <= lr[1]))


def _laplace_map_cov(fit: M.M2Fit) -> tuple[np.ndarray, np.ndarray]:
    d = int(fit.theta[1])
    if d in fit.laplace:
        return fit.laplace[d][0], fit.laplace[d][1]
    return M.theta_to_phi(fit.theta), np.diag(fit.prior.sd ** 2)


def proposal_components(fit: M.M2Fit) -> list[tuple[np.ndarray, np.ndarray]]:
    prior = fit.prior if fit.prior is not None else M.WEAK_PRIOR
    pc = np.diag(prior.sd ** 2)
    mu_l, cov_l = _laplace_map_cov(fit)
    cov_q = cov_l * INFLATE ** 2
    comps = [(prior.mean.copy(), pc), (mu_l.copy(), cov_q)]
    for j in range(3):
        m, cv = mu_l.copy(), cov_q.copy()
        m[j] = prior.mean[j]
        cv[j, :] = 0.0
        cv[:, j] = 0.0
        cv[j, j] = prior.sd[j] ** 2
        comps.append((m, cv))
    return comps


def snis_posterior(trials: Sequence[dict], fit: M.M2Fit, rng: np.random.Generator,
                   n: int = IS_N, _retry: bool = True) -> SNISPosterior:
    """Bayesian posterior under the learner's own prior and noise scale, by defensive SNIS."""
    prior = fit.prior if fit.prior is not None else M.WEAK_PRIOR
    comps = proposal_components(fit)
    k = rng.choice(len(comps), size=n, p=np.array(MIX_WEIGHTS))
    phis = np.empty((n, 3))
    for c, (m, cv) in enumerate(comps):
        idx = np.where(k == c)[0]
        if len(idx):
            phis[idx] = rng.multivariate_normal(m, cv, len(idx))
    delays = rng.integers(0, len(M.DELAYS), n)
    logq = np.logaddexp.reduce(np.stack([np.log(w) + _log_normal_pdf(phis, m, cv)
                                         for w, (m, cv) in zip(MIX_WEIGHTS, comps)]), axis=0)
    logp = _log_normal_pdf(phis, prior.mean, np.diag(prior.sd ** 2))
    loglik = np.full(n, -np.inf)
    ok = _in_bounds(phis)
    for d in M.DELAYS:
        idx = np.where(ok & (delays == d))[0]
        if len(idx):
            loglik[idx] = -M.sse_batch(trials, phis[idx], d) / (2 * fit.sigma ** 2)
    logw = logp + loglik - logq
    logw[~ok] = -np.inf
    w = np.exp(logw - logw.max())
    w = w / w.sum()
    ess = float(1.0 / np.sum(w * w))
    if ess < ESS_MIN and _retry:
        r = snis_posterior(trials, fit, rng, n * IS_RETRY_FACTOR, _retry=False)
        r.retried = True
        return r
    return SNISPosterior(np.asarray(delays), phis, w, ess, n, False)


def _mvn_draw(rng: np.random.Generator, mean: np.ndarray, cov: np.ndarray, n: int) -> np.ndarray:
    """Explicit Cholesky draw (deterministic linear algebra; avoids SVD-based multivariate_normal)."""
    L = np.linalg.cholesky(cov)
    return mean + rng.standard_normal((n, len(mean))) @ L.T


def _log_target(trials: Sequence[dict], fit: M.M2Fit, phis: np.ndarray, delays: np.ndarray) -> np.ndarray:
    """log prior(phi) + log uniform(delay) + Gaussian log-likelihood; -inf outside the parameter bounds."""
    prior = fit.prior if fit.prior is not None else M.WEAK_PRIOR
    out = _log_normal_pdf(phis, prior.mean, np.diag(prior.sd ** 2)) - np.log(len(M.DELAYS))
    ok = _in_bounds(phis)
    ll = np.full(len(phis), -np.inf)
    for d in M.DELAYS:
        idx = np.where(ok & (delays == d))[0]
        if len(idx):
            ll[idx] = -M.sse_batch(trials, phis[idx], d) / (2 * fit.sigma ** 2)
    return out + ll


def _log_q1_joint(comps, phis: np.ndarray) -> np.ndarray:
    lq = np.logaddexp.reduce(np.stack([np.log(w) + _log_normal_pdf(phis, m, cv)
                                       for w, (m, cv) in zip(MIX_WEIGHTS, comps)]), axis=0)
    return lq - np.log(len(M.DELAYS))


def _draw_q1(comps, rng: np.random.Generator, n: int) -> tuple[np.ndarray, np.ndarray]:
    k = rng.choice(len(comps), size=n, p=np.array(MIX_WEIGHTS))
    phis = np.empty((n, 3))
    for c, (m, cv) in enumerate(comps):
        idx = np.where(k == c)[0]
        if len(idx):
            phis[idx] = _mvn_draw(rng, m, cv, len(idx))
    return phis, rng.integers(0, len(M.DELAYS), n)


def _normalise(logw: np.ndarray) -> tuple[np.ndarray, float]:
    if not np.isfinite(logw).any():
        raise FloatingPointError('all importance weights are zero')
    w = np.exp(logw - logw[np.isfinite(logw)].max())
    w[~np.isfinite(w)] = 0.0
    w = w / w.sum()
    return w, float(1.0 / np.sum(w * w))


def adapted_components(fit: M.M2Fit, phis: np.ndarray, delays: np.ndarray, w: np.ndarray) -> list:
    """Stage-2 Gaussians per delay from stage-1 weighted draws (fixed rule, see module docstring)."""
    prior = fit.prior if fit.prior is not None else M.WEAK_PRIOR
    _, cov_l = _laplace_map_cov(fit)
    cov_q = cov_l * INFLATE ** 2
    floor = np.diag(ADAPT_EIG_FLOOR * prior.sd ** 2)
    comps = []
    for d in M.DELAYS:
        sel = delays == d
        pi = float(w[sel].sum())
        if pi < ADAPT_MIN_DELAY_MASS:
            continue
        wd = w[sel] / pi
        m = wd @ phis[sel]
        dv = phis[sel] - m
        c = (dv * wd[:, None]).T @ dv
        e = float(1.0 / np.sum(wd * wd))
        a = e / (e + ADAPT_SHRINK_K)
        c = (a * c + (1 - a) * cov_q + floor) * (1.0 + 1.0 / e)   # + Monte Carlo uncertainty of m_d
        comps.append((int(d), pi, m, ADAPT_INFLATE ** 2 * c))
    tot = sum(p for _, p, _, _ in comps)
    return [(d, p / tot, m, c) for d, p, m, c in comps]


def _log_q2_joint(q1c, acomps, phis: np.ndarray, delays: np.ndarray) -> np.ndarray:
    a = np.log(ADAPT_DEFENSIVE) + _log_q1_joint(q1c, phis)
    b = np.full(len(phis), -np.inf)
    for d, pi, m, c in acomps:
        idx = np.where(delays == d)[0]
        if len(idx):
            b[idx] = np.log(1 - ADAPT_DEFENSIVE) + np.log(pi) + _log_normal_pdf(phis[idx], m, c)
    return np.logaddexp(a, b)


def snis_posterior_adaptive(trials: Sequence[dict], fit: M.M2Fit, rng: np.random.Generator,
                            n1: int = IS_N, n2: int = ADAPT_N, stages: int = 1,
                            _retry: bool = True) -> SNISPosterior:
    """Adaptive SNIS ('adaptive1' when stages == 1).  stages > 1 is used ONLY for the dev reference
    posterior (repeated adaptation, all draws pooled with balance-heuristic weights)."""
    q1c = proposal_components(fit)
    phis, delays = _draw_q1(q1c, rng, n1)
    lt = _log_target(trials, fit, phis, delays)
    lq1 = _log_q1_joint(q1c, phis)
    w, ess1 = _normalise(lt - lq1)
    ns, proposals = [n1], [None]
    all_phi, all_d, all_lt = phis, delays, lt
    for _ in range(stages):
        ac = adapted_components(fit, all_phi, all_d, w)
        pis = np.array([p for _, p, _, _ in ac])
        nd = rng.multinomial(n2, np.r_[(1 - ADAPT_DEFENSIVE) * pis, ADAPT_DEFENSIVE])
        ph2, d2 = [], []
        for (d, _, m, c), k in zip(ac, nd[:-1]):
            if k:
                ph2.append(_mvn_draw(rng, m, c, k))
                d2.append(np.full(k, d))
        if nd[-1]:
            p_, d_ = _draw_q1(q1c, rng, int(nd[-1]))
            ph2.append(p_)
            d2.append(d_)
        ph2, d2 = np.concatenate(ph2), np.concatenate(d2).astype(int)
        all_phi = np.concatenate([all_phi, ph2])
        all_d = np.concatenate([all_d, d2])
        all_lt = np.concatenate([all_lt, _log_target(trials, fit, ph2, d2)])
        ns.append(n2)
        proposals.append(ac)
        # balance heuristic over every proposal used so far
        dens = []
        for nk, pk in zip(ns, proposals):
            lq = _log_q1_joint(q1c, all_phi) if pk is None else _log_q2_joint(q1c, pk, all_phi, all_d)
            dens.append(np.log(nk) + lq)
        lmix = np.logaddexp.reduce(np.stack(dens), axis=0) - np.log(sum(ns))
        w, ess = _normalise(all_lt - lmix)
    if ess < ESS_MIN and _retry:
        r = snis_posterior_adaptive(trials, fit, rng, n1 * IS_RETRY_FACTOR, n2 * IS_RETRY_FACTOR, stages,
                                    _retry=False)
        r.retried = True
        return r
    return SNISPosterior(all_d, all_phi, w, ess, int(sum(ns)), False, ess1)


def posterior(trials: Sequence[dict], fit: M.M2Fit, rng: np.random.Generator,
              method: Optional[str] = None) -> SNISPosterior:
    """Dispatch to the pre-registered SNIS procedure (default SNIS_METHOD)."""
    method = method or SNIS_METHOD
    if method == 'adaptive1':
        return snis_posterior_adaptive(trials, fit, rng)
    if method == 'adaptive2':          # ALTERNATIVE under review (not approved as default)
        return snis_posterior_adaptive(trials, fit, rng, stages=2)
    if method == 'defensive':
        return snis_posterior(trials, fit, rng)
    raise ValueError(method)


def crn_draws(seed: int, phase: str, iteration: int, k: int = N_POST) -> tuple[np.ndarray, np.ndarray]:
    """Common random numbers shared by every EIG arm at (seed, phase, iteration)."""
    z = stable_rng('v5z', seed, phase, iteration).standard_normal((k, 3))
    u = stable_rng('v5d', seed, phase, iteration).random(k)
    return z, u


def _pick_delays(weights: dict, u: np.ndarray) -> np.ndarray:
    ds = np.array(sorted(weights))
    p = np.array([weights[d] for d in ds], float)
    p = p / p.sum()
    return ds[np.minimum(np.searchsorted(np.cumsum(p), u, side='right'), len(ds) - 1)]


def gaussian_arm_samples(fit: M.M2Fit, z: np.ndarray, u: np.ndarray, *, center: str, width: str,
                         post: Optional[SNISPosterior] = None) -> list[tuple[int, np.ndarray]]:
    """center in {'map','snis'}, width in {'laplace','snis'}; delays ~ profile weights (all arms)."""
    if (center == 'snis' or width == 'snis') and post is None:
        raise ValueError('SNIS posterior required')
    lap = {d: fit.laplace[d] for d in fit.laplace}
    dw = {d: fit.delay_weights[d] for d in lap}
    delays = _pick_delays(dw, u)
    out = []
    for i, d in enumerate(delays):
        mu_d, cov_d = lap[int(d)]
        mu = mu_d if center == 'map' else post.mean
        cov = cov_d if width == 'laplace' else post.cov
        L = np.linalg.cholesky(cov + 1e-12 * np.eye(3))
        out.append((int(d), M._clip_phi(mu + L @ z[i])[0]))
    return out


def snis_resample(post: SNISPosterior, u: np.ndarray) -> list[tuple[int, np.ndarray]]:
    """Systematic-style resampling driven by the shared uniforms u (sorted for stability)."""
    cdf = np.cumsum(post.weights)
    idx = np.minimum(np.searchsorted(cdf, np.sort(u), side='right'), len(cdf) - 1)
    return [(int(post.delays[i]), M._clip_phi(post.phis[i])[0]) for i in idx]


def oracle_center_samples(fit: M.M2Fit, truth: Sequence[float], z: np.ndarray) -> list[tuple[int, np.ndarray]]:
    """ORACLE DIAGNOSTIC: true phi and true delay as centre, Laplace covariance of the MAP delay."""
    _, cov = _laplace_map_cov(fit)
    L = np.linalg.cholesky(cov + 1e-12 * np.eye(3))
    mu = M.theta_to_phi(truth)
    return [(int(truth[1]), M._clip_phi(mu + L @ z[i])[0]) for i in range(len(z))]


def eig_scores(sigma: float, candidates: list[dict], samples: list[tuple[int, np.ndarray]]) -> np.ndarray:
    """0.5 logdet(I + C/sigma^2) from rollouts of the given samples (same formula as v3)."""
    k = len(samples)
    groups = M._groups(candidates, initial='q0')
    preds = [None] * len(candidates)
    for t, U, Q0, idx in groups:
        out = np.empty((k, len(idx), len(t)))
        for d in sorted({d for d, _ in samples}):
            rows = [i for i, (dd, _) in enumerate(samples) if dd == d]
            out[rows] = M.rollout_batch(t, U, Q0, np.array([samples[i][1] for i in rows]), d)
        for j, ci in enumerate(idx):
            preds[ci] = out[:, j, 1:]
    s2 = sigma ** 2
    res = []
    for Y in preds:
        A = (Y - Y.mean(axis=0)) / np.sqrt(k - 1)
        _, logdet = np.linalg.slogdet(np.eye(k) + (A @ A.T) / s2)
        res.append(0.5 * logdet)
    return np.array(res)


def select_eig_arm(arm: str, cands: list[dict], fit: M.M2Fit, trials: Sequence[dict], used: list[dict],
                   *, seed: int, phase: str, iteration: int, snis_method: Optional[str] = None,
                   snis_stream: int = 0) -> tuple[dict, dict]:
    """DEPLOYABLE arms only.  Receives no oracle/condition object by design.
    snis_method / snis_stream are for DEV Monte Carlo sensitivity checks only; the benchmark uses the
    defaults (pre-registered method, stream 0)."""
    if arm not in DEPLOYABLE_EIG_ARMS:
        raise ValueError(arm)
    rem = [c for c in cands if c['id'] not in {x['id'] for x in used}]
    if not rem:
        raise ValueError('Approved candidate pool exhausted; no replacement allowed')
    if any(not c.get('human_approved', False) for c in rem):
        raise PermissionError('Every candidate must carry explicit offline human approval')
    z, u = crn_draws(seed, phase, iteration)
    post = None
    info: dict = {'arm': arm, 'proposal_only': True, 'commands_sent': False}
    if arm != 'eig_LL':
        key = ('v5is', seed, phase, iteration) if snis_stream == 0 else ('v5is', seed, phase, iteration,
                                                                          'stream', snis_stream)
        post = posterior(trials, fit, stable_rng(*key), snis_method)
        info.update({'snis_method': snis_method or SNIS_METHOD, 'snis_ess': post.ess, 'snis_draws': post.n_draws, 'snis_retried': post.retried,
                     'snis_low_ess': post.ess < ESS_MIN, 'snis_mean_lograte': float(post.mean[2]),
                     'snis_sd_lograte': float(np.sqrt(post.cov[2, 2]))})
    if arm == 'eig_IS':
        samples = snis_resample(post, u)
    else:
        center = 'snis' if arm in ('eig_CL', 'eig_CW') else 'map'
        width = 'snis' if arm in ('eig_LW', 'eig_CW') else 'laplace'
        samples = gaussian_arm_samples(fit, z, u, center=center, width=width, post=post)
    sc = eig_scores(fit.sigma, rem, samples)
    chosen = rem[int(np.argmax(sc))]
    info['selected_id'] = chosen['id']
    return chosen, info


def select_oracle_center(cands: list[dict], fit: M.M2Fit, used: list[dict], truth: Sequence[float],
                         *, seed: int, phase: str, iteration: int) -> dict:
    """ORACLE DIAGNOSTIC (needs the true M2 parameters; not deployable)."""
    rem = [c for c in cands if c['id'] not in {x['id'] for x in used}]
    z, _ = crn_draws(seed, phase, iteration)
    sc = eig_scores(fit.sigma, rem, oracle_center_samples(fit, truth, z))
    return rem[int(np.argmax(sc))]
