"""v4 SYNTHETIC servo oracles for the model-mismatch benchmark (pre-registered 2026-12-09).

OFFLINE_SYNTHETIC only.  NOT a model of the MAX-E1 or of the 2XL430-W250; every condition is
a hypothesis about what a low-cost position servo MIGHT do, with a plausibility label that is
a judgement, not a measurement.  The learner in every condition is the unchanged M2-v3
(first-order + delay + deadzone + symmetric rate limit), so conditions X* are deliberately
outside the learner's model class.

Condition S0_nominal reproduces maxe1lab.synthetic.generate(changed=False) exactly
(same equations, same noise draws for the same seed) - checked by a regression test.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import Optional

import numpy as np

from .synthetic import command

DT = 0.04
DURATION = 3.2
Q0 = 1503.0


@dataclass(frozen=True)
class ServoCondition:
    name: str
    group: str                    # 'reference' | 'parameter_shift' | 'structural_mismatch'
    plausibility: str             # judgement for a low-cost servo; see PREREGISTRATION_v4
    rationale: str
    tau_up: float = 0.21          # s, time constant when moving in +direction
    tau_down: float = 0.21
    delay: int = 2                # samples
    deadzone: float = 5.0         # ticks
    rate_up: float = 550.0        # ticks/s
    rate_down: float = 550.0
    accel: Optional[float] = None         # ticks/s^2 velocity-change limit (trapezoidal profile)
    backlash: float = 0.0                 # ticks, full play width between drive and output
    second_order: Optional[tuple] = None  # (omega_n rad/s, zeta): underdamped inner loop
    noise_sd: float = 0.7                 # ticks, Gaussian measurement noise
    quantize: bool = False                # round measurements to integer ticks

    @property
    def m2_truth(self) -> Optional[list]:
        """True M2 parameters if the condition lies inside the learner's model class."""
        inside = (self.tau_up == self.tau_down and self.rate_up == self.rate_down and self.accel is None
                  and self.backlash == 0 and self.second_order is None)
        return [self.tau_up, self.delay, self.deadzone, self.rate_up] if inside else None


_S0 = ServoCondition('S0_nominal', 'reference', 'reference',
                     'v3 oracle unchanged; replication on fresh seeds')

CONDITIONS: dict[str, ServoCondition] = {c.name: c for c in [
    _S0,
    replace(_S0, name='S1_rate_inactive', group='parameter_shift', plausibility='plausible',
            rationale='velocity limit far above any demanded speed (no profile-velocity limit, light '
                      'load); 3500 ticks/s is below the ~3890 ticks/s implied by a 57 rpm no-load '
                      'speed. Mechanism probe: rate limit never binds.',
            rate_up=3500., rate_down=3500.),
    replace(_S0, name='S2_rate_low', group='parameter_shift', plausibility='plausible',
            rationale='strong velocity limit (profile velocity or heavy load): 300 ticks/s binds for '
                      'medium sines and steps. Mechanism probe: many candidates excite the rate limit.',
            rate_up=300., rate_down=300.),
    replace(_S0, name='S3_slow_tau', group='parameter_shift', plausibility='plausible',
            rationale='soft position gain / larger load inertia: tau 0.45 s; with 550 ticks/s no '
                      'candidate or test command reaches the rate limit.',
            tau_up=0.45, tau_down=0.45),
    replace(_S0, name='S4_long_delay', group='parameter_shift', plausibility='plausible',
            rationale='4 samples (160 ms) total latency (USB polling + controller cycle); upper '
                      'end, still inside the learner delay range 0-5.',
            delay=4),
    replace(_S0, name='S5_large_deadzone', group='parameter_shift', plausibility='uncertain',
            rationale='15 ticks (~1.3 deg) effective deadband from friction/backlash under load; '
                      'magnitude not measured on MAX-E1.',
            deadzone=15.),
    replace(_S0, name='N1_high_noise', group='parameter_shift', plausibility='uncertain',
            rationale='2.0 ticks Gaussian noise (sampling jitter while moving); static MAX-E1 '
                      'log suggests much LOWER noise at rest.',
            noise_sd=2.0),
    replace(_S0, name='X1_quantized_lownoise', group='structural_mismatch', plausibility='plausible',
            rationale='integer-tick readings with small analogue noise (0.3 tick before rounding); '
                      'consistent with the REAL_STATIC log where Present stayed 1503 for 150 samples.',
            noise_sd=0.3, quantize=True),
    replace(_S0, name='X2_backlash', group='structural_mismatch', plausibility='uncertain',
            rationale='8-tick (~0.7 deg) play operator between drive and measured output; a '
                      'simplified structure, the real encoder location/compensation is unverified.',
            backlash=8.),
    replace(_S0, name='X3_second_order', group='structural_mismatch', plausibility='plausible',
            rationale='inertia + PD inner loop: underdamped second order (omega_n 7 rad/s, zeta 0.6, '
                      '~10% overshoot) with the same velocity limit; learner is first order.',
            second_order=(7.0, 0.6)),
    replace(_S0, name='X4_asymmetric_load', group='structural_mismatch', plausibility='plausible',
            rationale='gravity load makes motion direction-dependent: tau 0.25/0.18 s and rate '
                      '400/700 ticks/s for +/- direction; learner assumes symmetry.',
            tau_up=0.25, tau_down=0.18, rate_up=400., rate_down=700.),
    replace(_S0, name='X5_accel_limit', group='structural_mismatch', plausibility='plausible',
            rationale='trapezoidal profile: velocity may change by at most 2500 ticks/s^2 '
                      '(Profile Acceleration-like); learner has no acceleration limit.',
            accel=2500.),
]}

PRIMARY_CONDITIONS = tuple(CONDITIONS)           # all 12 oracle conditions are confirmatory


def simulate(cond: ServoCondition, u: np.ndarray, dt: float = DT, q0: float = Q0) -> dict:
    """Noise-free response.  Returns output y, and per-step flags rate_bound / accel_bound."""
    u = np.asarray(u, float)
    n = len(u)
    y = np.empty(n)
    x = q0                    # drive-side position (equals y without backlash)
    v = 0.0                   # velocity (ticks/s)
    y[0] = q0
    rate_bound = np.zeros(n - 1, bool)
    accel_bound = np.zeros(n - 1, bool)
    half = cond.backlash / 2.0
    for k in range(1, n):
        ref = u[max(k - 1 - cond.delay, 0)]
        e = ref - x
        e = np.sign(e) * max(0.0, abs(e) - cond.deadzone)
        if cond.second_order is not None:
            wn, zeta = cond.second_order
            inc_cmd = (v + (wn * wn * e - 2.0 * zeta * wn * v) * dt) * dt
        else:
            tau = cond.tau_up if e > 0 else cond.tau_down
            inc_cmd = (1.0 - np.exp(-dt / tau)) * e          # identical to synthetic.generate
        lo_r, hi_r = -cond.rate_down * dt, cond.rate_up * dt
        inc = float(np.clip(inc_cmd, lo_r, hi_r))
        rate_bound[k - 1] = inc_cmd > hi_r or inc_cmd < lo_r
        if cond.accel is not None:
            v_try = inc / dt
            lo, hi = v - cond.accel * dt, v + cond.accel * dt
            if not (lo <= v_try <= hi):
                accel_bound[k - 1] = True
                inc = float(np.clip(v_try, lo, hi)) * dt
        x = x + inc
        v = inc / dt
        if cond.backlash > 0:
            prev = y[k - 1]
            y[k] = x - half if x - prev > half else (x + half if prev - x > half else prev)
        else:
            y[k] = x
    return {'y': y, 'rate_bound_frac': float(rate_bound.mean()),
            'accel_bound_frac': float(accel_bound.mean())}


def generate_v4(cond: ServoCondition, family: str, amplitude: float, seed: int) -> dict:
    """One SYNTHETIC trial.  Noise draws depend only on `seed` (common random numbers across
    conditions), the dynamics only on `cond`."""
    rng = np.random.default_rng(seed)
    t = np.arange(0, DURATION + DT / 2, DT)
    u = command(t, family, amplitude)
    sim = simulate(cond, u)
    noise = rng.normal(0, 1.0, len(u)) * cond.noise_sd
    q = sim['y'] + noise
    if cond.quantize:
        q = np.round(q)
    return {'id': f'{family}_amp{int(amplitude)}_seed{seed}', 'family': family, 't': t, 'u': u, 'q': q,
            'truth': sim['y'], 'condition': cond.name, 'rate_bound_frac': sim['rate_bound_frac'],
            'accel_bound_frac': sim['accel_bound_frac'], 'provenance': 'SYNTHETIC'}


def condition_table() -> list[dict]:
    return [{k: (list(v) if isinstance(v, tuple) else v) for k, v in asdict(c).items()}
            | {'m2_truth': c.m2_truth} for c in CONDITIONS.values()]
