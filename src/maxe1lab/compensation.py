"""Feedforward command compensation for one position-controlled servo joint (OFFLINE ONLY).

Written 2026-12-12 by Claude Code (AI).  Nothing here talks to hardware.  The functions turn a TARGET trajectory r(t)
into a COMMAND trajectory u(t) that a model predicts will track r better, and report the safety-relevant properties
of u (deviation from r, rate, band).  Whether any of this improves the REAL joint is an open question that only a
separately approved hardware test can answer; model-plant results here are predictions, not evidence.

Plant models use m2_asym.rollout_asym: theta = [tau, delay, dz_up, dz_down, rate, bias]
(M2 = [tau, delay, dz, dz, rate, 0]).

Compensators
  raw            u = r
  static_bias    u = r - c                    (one constant, direction-agnostic)
  direction_ff   u = r - c_dir(segment)       (c_up / c_down chosen by the sign of the last target change)
  preview        u[k] = r[k + n]              (time advance by n samples; r is known in advance)
  model_inverse  iterative inversion of a plant model (ILC run on the model, offline), with |u - r| <= max_dev
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import numpy as np

from .m2_asym import rollout_asym

DEG_PER_TICK = 360.0 / 4096.0


def m2_as_asym(theta_m2: Sequence[float]) -> list:
    tau, delay, dz, rate = theta_m2
    return [tau, delay, dz, dz, rate, 0.0]


def last_change_direction(r: np.ndarray) -> np.ndarray:
    """+1 / -1 = sign of the most recent change of r up to each sample (0 before the first change)."""
    r = np.asarray(r, float)
    d = np.zeros(len(r))
    cur = 0.0
    for k in range(1, len(r)):
        if r[k] > r[k - 1]:
            cur = 1.0
        elif r[k] < r[k - 1]:
            cur = -1.0
        d[k] = cur
    return d


def static_bias(r, c: float) -> np.ndarray:
    return np.asarray(r, float) - float(c)


def direction_ff(r, c_up: float, c_down: float) -> np.ndarray:
    """u = r - c_dir.  c_* are the expected settling errors q - u after up / down moves (ticks).
    The offset follows the TARGET's direction, so it does not create extra direction changes of u
    as long as |c_up - c_down| is smaller than the target steps (checked by the caller via safety_report)."""
    r = np.asarray(r, float)
    d = last_change_direction(r)
    c = np.where(d > 0, c_up, np.where(d < 0, c_down, 0.0))
    return r - c


def preview(r, n: int) -> np.ndarray:
    """u[k] = r[min(k + n, end)]: advance the target by n samples."""
    r = np.asarray(r, float)
    if n <= 0:
        return r.copy()
    return np.r_[r[n:], np.full(n, r[-1])]


def model_inverse(t, r, q0: float, theta: Sequence[float], *, max_dev: float = 25.0, gain: float = 0.8,
                  iters: int = 40, band: tuple[float, float] | None = None) -> np.ndarray:
    """Offline iterative inversion: repeat u <- u + gain * (r - y) shifted by the model's input-to-output delay,
    with y = rollout_asym(t, u, q0, theta).  |u - r| <= max_dev and u inside band at every iteration."""
    t = np.asarray(t, float)
    r = np.asarray(r, float)
    shift = 1 + int(round(theta[1]))
    u = r.copy()
    best_u, best = u.copy(), np.inf
    for _ in range(iters):
        y = rollout_asym(t, u, q0, theta)
        e = r - y
        cost = float(np.mean(e * e))
        if cost < best:
            best, best_u = cost, u.copy()
        corr = np.r_[e[shift:], np.zeros(shift)]
        u = np.clip(u + gain * corr, r - max_dev, r + max_dev)
        if band is not None:
            u = np.clip(u, band[0], band[1])
    y = rollout_asym(t, u, q0, theta)
    if float(np.mean((r - y) ** 2)) < best:
        best_u = u
    return best_u


def hold_segments(t, r, min_hold: float = 0.6, t0: float = 0.0) -> list[tuple[int, int, float]]:
    """(start, end, jump) of constant-target segments >= min_hold s that follow a change and start at t >= t0."""
    t, r = np.asarray(t, float), np.asarray(r, float)
    ch = np.r_[0, np.where(np.diff(r) != 0)[0] + 1, len(r)]
    out = []
    for a, b in zip(ch[:-1], ch[1:]):
        if a == 0 or t[a] < t0 or t[b - 1] - t[a] < min_hold:
            continue
        out.append((int(a), int(b), float(r[a] - r[a - 1])))
    return out


def hold_end(t, a: int, b: int, guard_s: float = 0.0) -> int:
    """Index at which a hold [a, b) is evaluated: the last sample at least guard_s before the hold's last sample.
    A previewed command (u(t) = r(t + 0.1 s)) starts the next move before the target changes, so the last samples of
    a hold already show that move; guard_s > preview keeps the evaluation inside the hold for every condition."""
    t = np.asarray(t, float)
    i = int(np.searchsorted(t[a:b], t[b - 1] - guard_s, side='right')) - 1 + a
    return max(a, i)


@dataclass
class Tracking:
    rmse_deg: float
    max_abs_deg: float
    hold_abs_mean_ticks: float | None
    hold_n: int
    overshoot_max_ticks: float | None


def tracking_metrics(t, y, r, t0: float = 0.0, min_hold: float = 0.6, end_guard_s: float = 0.0) -> Tracking:
    """Tracking of the TARGET r by the (measured or simulated) position y on t >= t0.
    hold error = y - r at the end of each hold (hold_end with end_guard_s); overshoot = largest excursion beyond r in
    the direction of the preceding jump within the hold up to that sample (0 if none)."""
    t, y, r = (np.asarray(v, float) for v in (t, y, r))
    m = t >= t0
    e = y[m] - r[m]
    segs = hold_segments(t, r, min_hold, t0)
    ends = [hold_end(t, a, b, end_guard_s) for a, b, _ in segs]
    he = [abs(y[i] - r[i]) for i in ends]
    ov = [max(0.0, float(np.max((y[a:i + 1] - r[a:i + 1]) * np.sign(j)))) for (a, b, j), i in zip(segs, ends)]
    return Tracking(float(np.sqrt(np.mean(e * e)) * DEG_PER_TICK), float(np.max(np.abs(e)) * DEG_PER_TICK),
                    float(np.mean(he)) if he else None, len(segs), float(np.max(ov)) if ov else None)


def safety_report(t, u, r, band: tuple[float, float], rate_limit: float) -> dict:
    """Properties of a command that the hardware gate would check: band, deviation from the target, the largest
    command rate between samples, and the number of direction reversals added relative to r."""
    t, u, r = (np.asarray(v, float) for v in (t, u, r))
    du = np.diff(u) / np.diff(t)

    def reversals(x):
        s = np.sign(np.diff(x))
        s = s[s != 0]
        return int(np.sum(s[1:] != s[:-1]))
    return {'inside_band': bool(np.all((u >= band[0]) & (u <= band[1]))),
            'max_abs_dev_ticks': float(np.max(np.abs(u - r))),
            'max_rate_tick_s': float(np.max(np.abs(du))) if len(du) else 0.0,
            'rate_limit_tick_s': float(rate_limit),
            'extra_reversals': reversals(u) - reversals(r)}
