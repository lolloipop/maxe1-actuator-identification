"""Limits and plans for servo ID 3 (left shoulder, forward/backward axis) - Phase 4 cross-joint, DESIGN_ONLY.

Written 2026-12-12 by Claude Code (AI).  gate2_control.py is frozen (C4/R hash) and approves ID 1 only; this module
does NOT change it.  It subclasses Gate2Config so that the SAME run() / SafeWriter / abort rules are used, with an
ID-3 validation in place of the ID-1 one.

Facts used (REAL 2026-12-12, read-only, torque off):
  * ID 3 moved 2162..3519 when the researcher moved the LEFT SHOULDER forward/backward by hand
    (gate1a_multiscan_20261212_023036); it rests at about 2162 (start of that scan).
  * The researcher reported moving it "뒤쪽으로" (backward); the scan went from 2162 upward, so backward is taken as
    +ticks.  UNVERIFIED until the first approved hold/step run (ID 1: backward = -ticks, i.e. mirrored).
Proposals (researcher decides): band 2300..2950 (138 ticks above the resting end, 569 below the hand maximum; the same
650-tick width as ID 1's band), home 2600 +- 40 (start window, placed by hand with torque off).
Everything else is the 2026-12-11 Gate 2 configuration (Goal PWM 265, Profile Velocity 30, Acceleration 0, 20 Hz,
same abort rules).
"""
from __future__ import annotations

from dataclasses import dataclass

from .gate2_control import HARD_CAPS, Gate2Config, Gate2Refused, Plan, hold_plan, pool_plan, step_plan

AXIS3_ID = 3
AXIS3_HAND_RANGE = (2162, 3519)     # REAL 2026-12-12, moved by hand without problems
AXIS3_MIN_MARGIN = 100              # band must stay this far inside the hand range
AXIS3_HOME = 2600
AXIS3_START_WINDOW = 40
AXIS3_BACKWARD = +1                 # UNVERIFIED sign (see module docstring)


@dataclass(frozen=True)
class Gate2ConfigAxis3(Gate2Config):
    axis_id: int = AXIS3_ID
    band_lo: int = 2300
    band_hi: int = 2950
    other_ids: tuple = (1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12)

    def validate(self) -> None:
        bad = []
        if self.axis_id != AXIS3_ID:
            bad.append(f'axis_id {self.axis_id} is not 3')
        lo, hi = AXIS3_HAND_RANGE[0] + AXIS3_MIN_MARGIN, AXIS3_HAND_RANGE[1] - AXIS3_MIN_MARGIN
        if not (lo <= self.band_lo < self.band_hi <= hi):
            bad.append(f'band {self.band_lo}..{self.band_hi} not inside {lo}..{hi}')
        if self.band_hi - self.band_lo > 650:
            bad.append('band wider than the ID 1 band (650 ticks)')
        if not 1 <= self.goal_pwm <= 265:
            bad.append('goal_pwm must be <= 265 (the value used on ID 1)')
        if not 1 <= self.profile_velocity <= 30:
            bad.append('profile_velocity must be 1..30 (the value used on ID 1)')
        if not 0 <= self.profile_accel <= HARD_CAPS['profile_accel_max']:
            bad.append('profile_accel out of 0..cap')
        if not 0.02 <= self.interval_s <= 0.2:
            bad.append('interval_s out of 0.02..0.2')
        if self.axis_id in self.other_ids or set(self.other_ids) != set(range(1, 13)) - {self.axis_id}:
            bad.append('other_ids must be all of 1..12 except the driven axis')
        if not AXIS3_HOME - AXIS3_START_WINDOW >= self.band_lo + 160 - 1e-9 or \
                not AXIS3_HOME + AXIS3_START_WINDOW <= self.band_hi - 160 + 1e-9:
            bad.append('home window does not leave room for a 160-tick offset inside the band')
        if bad:
            raise Gate2Refused('; '.join(bad))


def axis3_plans() -> dict[str, Plan]:
    """Stages in order: hold, small backward step, then the three C3/R command shapes mirrored (backward = +ticks)."""
    d = AXIS3_BACKWARD
    plans = {'A3_hold5': hold_plan(5.0),
             'A3_step30': step_plan(30.0, 3, direction=d),
             'A3_R_step110': pool_plan('step', 110.0, direction=d),
             'A3_R_sine110': pool_plan('sine', 110.0, direction=d),
             'A3_R_pulse60': pool_plan('pulse', 60.0, direction=d)}
    for k, p in plans.items():
        plans[k] = Plan(p.stage if k in ('A3_hold5', 'A3_step30') else 'A3', k, p.duration_s, p.offset)
    return plans


STAGE_ORDER = ('A3_hold5', 'A3_step30', 'A3_R_step110', 'A3_R_sine110', 'A3_R_pulse60')


def check_plan(name: str, start: int) -> dict:
    p = axis3_plans()[name]
    cfg = Gate2ConfigAxis3()
    import numpy as np
    t = np.arange(0.0, p.duration_s + 1e-9, 0.001)
    off = np.array([p.offset(float(x)) for x in t])
    lo, hi = start + off.min(), start + off.max()
    checks = {'start_in_window': abs(start - AXIS3_HOME) <= AXIS3_START_WINDOW,
              'inside_band': cfg.band_lo <= lo and hi <= cfg.band_hi,
              'offset_within_cap': float(np.abs(off).max()) <= HARD_CAPS['amplitude_max'],
              'duration_within_cap': p.duration_s <= HARD_CAPS['duration_max_s'],
              'ends_at_start': abs(float(off[-1])) < 1e-9}
    return {'name': name, 'start': start, 'duration_s': p.duration_s, 'abs_min': float(lo), 'abs_max': float(hi),
            'max_abs_offset': float(np.abs(off).max()), 'checks': checks, 'pass': all(checks.values())}
