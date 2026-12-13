"""EXPLORATORY direction-dependent extensions of M2 (PREREGISTRATION_REAL_v1 section 5).

Written 2026-12-11 by Claude Code (AI), after the confirmatory REAL-v1 analysis.  Not pre-registered as a
hypothesis: the form was suggested by the G2-2 steady-state error (down -6..-7 ticks, up 0..-1), so any
result is hypothesis-generating only.  The frozen learners (models.py, m2_identification.py) are untouched.

theta = [tau, delay, dz_up, dz_down, rate, bias]
  e = u[k-1-delay] + bias - y[k-1]
  e > 0 (target above, moving up):   e -> max(e - dz_up, 0)
  e < 0 (target below, moving down): e -> min(e + dz_down, 0)
  y[k] = y[k-1] + clip((1 - exp(-dt/tau)) e, +-rate dt)
With dz_up = dz_down = dz and bias = 0 this is exactly M2 (models.rollout kind='M2').
Variants: 'M2a' = asymmetric deadzone (bias fixed 0); 'M2b' = symmetric deadzone + constant bias.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np
from scipy.optimize import minimize

DELAYS = (0, 1, 2, 3, 4, 5)
TAU_B, DZ_B, RATE_B, BIAS_B = (0.02, 3.0), (0.0, 60.0), (30.0, 8000.0), (-40.0, 40.0)


def rollout_asym(t, u, q0: float, theta: Sequence[float]) -> np.ndarray:
    tau, delay, dz_up, dz_dn, rate, bias = theta
    delay = int(round(delay))
    t = np.asarray(t, float)
    u = np.asarray(u, float)
    if len(t) != len(u) or len(t) < 2 or not np.all(np.diff(t) > 0):
        raise ValueError('Time must be strictly increasing')
    y = np.empty(len(u))
    y[0] = q0
    prev = float(q0)
    for k in range(1, len(u)):
        dt = t[k] - t[k - 1]
        e = u[max(k - 1 - delay, 0)] + bias - prev
        e = max(e - dz_up, 0.0) if e > 0 else min(e + dz_dn, 0.0)
        step = (1.0 - math.exp(-dt / max(tau, 1e-5))) * e
        lim = rate * dt
        prev = prev + min(max(step, -lim), lim)
        y[k] = prev
    return y


def _theta(variant: str, x: np.ndarray, delay: int) -> list:
    if variant == 'M2a':
        return [math.exp(x[0]), delay, x[1], x[2], math.exp(x[3]), 0.0]
    if variant == 'M2b':
        return [math.exp(x[0]), delay, x[1], x[1], math.exp(x[2]), x[3]]
    raise ValueError(variant)


def _bounds(variant: str) -> list:
    lt, lr = tuple(np.log(TAU_B)), tuple(np.log(RATE_B))
    return [lt, DZ_B, DZ_B, lr] if variant == 'M2a' else [lt, DZ_B, lr, BIAS_B]


def sse(trials: Sequence[dict], theta: Sequence[float]) -> float:
    return float(sum(np.sum((rollout_asym(tr['t'], tr['u'], tr['q'][0], theta) - tr['q']) ** 2) for tr in trials))


@dataclass
class AsymFit:
    variant: str
    theta: list
    sse: float
    sigma: float
    per_delay: dict


def fit_asym(trials: Sequence[dict], variant: str, starts: Sequence[Sequence[float]],
             delays: Sequence[int] = DELAYS) -> AsymFit:
    """Least-squares fit (no prior), bounded Powell from each start, for every delay."""
    if not trials:
        raise ValueError('No training trials')
    n = int(sum(len(tr['q']) - 1 for tr in trials))
    per = {}
    for d in delays:
        best = None
        for x0 in starts:
            r = minimize(lambda x: sse(trials, _theta(variant, x, d)), np.asarray(x0, float), method='Powell',
                         bounds=_bounds(variant), options={'xtol': 1e-3, 'ftol': 1e-6, 'maxfev': 4000})
            if best is None or r.fun < best.fun:
                best = r
        per[d] = (float(best.fun), _theta(variant, best.x, d))
    d_best = min(per, key=lambda d: per[d][0])
    s, th = per[d_best]
    return AsymFit(variant, th, s, math.sqrt(s / max(n - 5, 1)),   # 5 free parameters incl. delay
                   {d: v[0] for d, v in per.items()})
