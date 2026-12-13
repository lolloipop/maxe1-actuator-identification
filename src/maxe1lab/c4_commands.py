"""C4 (unseen waveforms) and R (repeat) commands for the weekend study, with offline safety checks.

DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-11 by Claude Code (AI).  Pure functions: no SDK, no serial I/O.
Draft plan: results/run_2026-12-12_c4r_prereg/PREREGISTRATION_C4R_DRAFT.md (needs the researcher's review; each
hardware run needs its own approval).

Every command has the same shape, so that every run starts from the same place, approached from the same side:
  1. pre-position (fixed 4.3 s): ramp from the start position to APPROACH = 1450 in 1.0 s, hold 0.8 s,
     ramp up to HOME = 1500 in 0.5 s (100 tick/s), hold 2.0 s.  HOME is therefore always reached moving UP
     (the direction whose settling error was about 0 ticks in C1-C3).
  2. waveform w(t) relative to HOME (the part that is evaluated), then 1.0 s at HOME.
The start position must lie in HOME +- START_WINDOW (the operator positions the arm by hand, torque OFF, using a
read-only reading).  Offsets relative to the start never exceed START_WINDOW + max|w| <= 150 < 160 ticks, the cap
in gate2_control.HARD_CAPS, and command jumps never exceed the largest jump already run on hardware (160 ticks).
Servo limits are those of C1-C3 (Goal PWM 265, Profile Velocity 30, Profile Acceleration 0); this module does not
change them.

Roles
  C4: 8 waveforms never used for fitting (new shapes, frequencies, amplitudes, step sizes, ramp speeds).
  R : 3 C3 commands (same waveform as gate2_control.pool_plan) repeated for the reproducibility study.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .gate2_control import GATE1A_HAND_RANGE, HARD_CAPS, Gate2Config, Plan
from .synthetic import command as pool_command

HOME, APPROACH, START_WINDOW = 1500, 1450, 40
T_RAMP1, T_HOLD1, T_RAMP2, T_HOLD2 = 1.0, 0.8, 0.5, 2.0
T_PRE = T_RAMP1 + T_HOLD1 + T_RAMP2 + T_HOLD2          # 4.3 s; the evaluated window starts here
T_END_HOLD = 1.0
MAX_TESTED_JUMP = 160          # ticks; largest command jump already run on hardware (step/pulse amp 160, C1-C3)
MAX_W = 110                    # ticks; largest |w| allowed (START_WINDOW + MAX_W = 150 <= 160 cap)
VISITED_RANGE = (1211, 1667)   # ticks; min/max Present Position over all G2-3 captures of 2026-12-11 (C1-C3, REAL)
CFG = Gate2Config()            # limits of C1-C3: band 1150..1800, PWM 265, velocity 30, accel 0


def _steps(levels, hold):
    lv = np.asarray(levels, float)

    def w(t):
        k = min(int(t // hold), len(lv) - 1)
        return float(lv[k])
    return w, hold * len(lv)


def _pwl(knots):
    """Piecewise-linear w(t) through (time, level) knots."""
    ts = np.array([k[0] for k in knots], float)
    ys = np.array([k[1] for k in knots], float)
    return (lambda t: float(np.interp(t, ts, ys))), float(ts[-1])


def _taper(t, dur, edge=0.5):
    return min(1.0, t / edge, (dur - t) / edge) if 0 <= t <= dur else 0.0


# random_steps: a FIXED, hand-written irregular sequence (chosen by Claude Code on 2026-12-11, NOT drawn from a
# random generator): levels on a 5-tick grid in [-100, 100] alternating in sign with uneven sizes, consecutive jumps
# <= 160 ticks, holds between 0.45 and 1.2 s.  Written out literally so the command is reproducible.
_RS_LEVELS = [0, -35, 60, -20, 85, -70, 15, -95, 40, 100, -45, 25, 0]
_RS_HOLDS = [0.9, 0.55, 1.15, 0.45, 0.8, 1.05, 0.6, 0.95, 0.5, 1.2, 0.7, 0.85, 1.0]


def _random_steps():
    ends = np.cumsum(_RS_HOLDS)

    def w(t):
        k = int(np.searchsorted(ends, t, side='right'))
        return float(_RS_LEVELS[min(k, len(_RS_LEVELS) - 1)])
    return w, float(ends[-1])


_MS_F = (0.15, 0.4, 0.85)                                     # Hz; none equals a training frequency (0.35, 0.5)
_MS_PHI = tuple(-math.pi * k * (k - 1) / len(_MS_F) for k in range(1, len(_MS_F) + 1))   # Schroeder phases


def _multisine():
    dur = 10.0
    raw = lambda t: sum(math.sin(2 * math.pi * f * t + p) for f, p in zip(_MS_F, _MS_PHI))
    grid = np.arange(0, dur + 1e-9, 0.001)
    peak = max(abs(raw(x) * _taper(x, dur)) for x in grid)
    return (lambda t: 100.0 * raw(t) * _taper(t, dur) / peak), dur


def _pool(family, amplitude):
    """Exactly gate2_control.pool_plan's waveform (direction -1), 3.2 s, followed by HOME."""
    return (lambda t: -float(pool_command(t, family, amplitude, center=0.0)) if t <= 3.2 else 0.0), 3.2


def _build() -> dict:
    c = {}
    c['stair_mixed'] = ('C4', *_steps([0, 25, 50, 100, 50, 0, -50, -100, -50, 0], 1.2),
                        'staircase, steps 25/50 ticks in both directions at 5 levels')
    c['small_steps'] = ('C4', *_steps([0, 10, 0, -10, 0, 20, 0, -20, 0, 40, 0, -40, 0], 1.0),
                        'steps of 10/20/40 ticks (below the trained 60-160), both directions')
    c['chirp'] = ('C4', lambda t: 80.0 * math.sin(2 * math.pi * (0.1 * t + 0.045 * t * t)), 10.0,
                  'linear chirp 0.1 -> 1.0 Hz, 80 ticks')
    c['multisine'] = ('C4', *_multisine(), 'sum of 0.15/0.4/0.85 Hz sines, Schroeder phases, peak 100, 0.5 s tapers')
    c['ramps'] = ('C4', *_pwl([(0, 0), (2, 100), (3, 100), (4, -100), (5, -100), (6, 0), (7, 0), (7.25, 100),
                               (8.25, 100), (12.25, 0), (13, 0)]),
                  'ramps at 50, 200, 100, 400 and 25 tick/s with 1 s holds')
    c['random_steps'] = ('C4', *_random_steps(), '13 random levels (fixed list), holds 0.45-1.2 s')
    c['slow_sine'] = ('C4', lambda t: 100.0 * math.sin(2 * math.pi * 0.2 * t), 10.0, 'sine 0.2 Hz, 100 ticks')
    c['fast_sine'] = ('C4', lambda t: 40.0 * math.sin(2 * math.pi * 1.2 * t), 5.0, 'sine 1.2 Hz, 40 ticks')
    c['R_step110'] = ('R', *_pool('step', 110.0), 'C3 command step_amp110_dir-1 after pre-positioning')
    c['R_sine110'] = ('R', *_pool('sine', 110.0), 'C3 command sine_amp110_dir-1 after pre-positioning')
    c['R_pulse60'] = ('R', *_pool('pulse', 60.0), 'C3 command pulse_amp60_dir-1 after pre-positioning')
    return c


@dataclass(frozen=True)
class Command:
    name: str
    role: str
    w: Callable[[float], float]
    w_duration: float
    description: str

    @property
    def duration(self) -> float:
        return T_PRE + self.w_duration + T_END_HOLD

    def target(self, t: float, start: float) -> float:
        """Absolute Goal Position (ticks) at time t for a run that starts at `start`."""
        if t < T_RAMP1:
            return start + (APPROACH - start) * t / T_RAMP1
        if t < T_RAMP1 + T_HOLD1:
            return float(APPROACH)
        if t < T_RAMP1 + T_HOLD1 + T_RAMP2:
            return APPROACH + (HOME - APPROACH) * (t - T_RAMP1 - T_HOLD1) / T_RAMP2
        if t < T_PRE:
            return float(HOME)
        tw = t - T_PRE
        return HOME + (self.w(tw) if tw <= self.w_duration else 0.0)


COMMANDS = {k: Command(k, r, w, d, desc) for k, (r, w, d, desc) in _build().items()}
C4_NAMES = [k for k, c in COMMANDS.items() if c.role == 'C4']
R_NAMES = [k for k, c in COMMANDS.items() if c.role == 'R']


def plan_for(name: str, start: int) -> Plan:
    """gate2_control.Plan whose offsets are relative to `start` (as gate2_control.run expects)."""
    c = COMMANDS[name]
    stage = 'C4' if c.role == 'C4' else 'R'
    return Plan(stage, name, c.duration, lambda t, c=c, s=float(start): c.target(t, s) - s)


def check(name: str, start: int | None = None, dt: float = 0.001) -> dict:
    """Offline checks of one command.  With start=None the two edges of the start window are checked."""
    c = COMMANDS[name]
    starts = [HOME - START_WINDOW, HOME + START_WINDOW] if start is None else [int(start)]
    t = np.arange(0.0, c.duration + 1e-9, dt)
    res = {'name': name, 'role': c.role, 'duration_s': c.duration, 'checks': {}, 'values': {}}
    w = np.array([c.w(x) for x in np.arange(0.0, c.w_duration + 1e-9, dt)])
    res['values']['max_abs_w'] = float(np.max(np.abs(w)))
    jumps = []
    for s in starts:
        u = np.array([c.target(x, s) for x in t])
        du = np.diff(u)
        big = np.abs(du) > 1.0                       # discontinuities (step commands)
        jumps.append(float(np.max(np.abs(du[big]))) if big.any() else 0.0)
        res['values'][f'start{s}'] = {
            'abs_min': float(u.min()), 'abs_max': float(u.max()), 'max_abs_offset': float(np.max(np.abs(u - s))),
            'max_ramp_rate_tick_s': float(np.max(np.abs(du[~big])) / dt) if (~big).any() else 0.0}
    v = res['values']
    offs = [v[f'start{s}']['max_abs_offset'] for s in starts]
    res['checks'] = {
        'start_in_window': all(abs(s - HOME) <= START_WINDOW for s in starts),
        'max_abs_w_le_MAX_W': v['max_abs_w'] <= MAX_W + 1e-9,
        'offset_within_gate2_cap': max(offs) <= HARD_CAPS['amplitude_max'],
        'inside_approved_band': all(CFG.band_lo <= v[f'start{s}']['abs_min'] and v[f'start{s}']['abs_max'] <= CFG.band_hi
                                    for s in starts),
        'inside_gate1a_hand_range': all(GATE1A_HAND_RANGE[0] <= v[f'start{s}']['abs_min']
                                        and v[f'start{s}']['abs_max'] <= GATE1A_HAND_RANGE[1] for s in starts),
        'inside_range_visited_C1_C3': all(VISITED_RANGE[0] <= v[f'start{s}']['abs_min']
                                          and v[f'start{s}']['abs_max'] <= VISITED_RANGE[1] for s in starts),
        'duration_within_cap': c.duration <= HARD_CAPS['duration_max_s'],
        'jumps_le_largest_tested': max(jumps) <= MAX_TESTED_JUMP + 1e-9,
        'ends_at_home': abs(c.target(c.duration, starts[0]) - HOME) < 1e-9}
    v['largest_jump_ticks'] = max(jumps)
    res['pass'] = all(res['checks'].values())
    return res


def check_all() -> dict:
    out = {n: check(n) for n in COMMANDS}
    return {'pass': all(r['pass'] for r in out.values()), 'commands': out}


def sampled(name: str, start: int, t: np.ndarray) -> np.ndarray:
    """Integer Goal Positions that gate2_control.run would send at loop times t (it rounds start + offset)."""
    p = plan_for(name, start)
    return np.array([int(round(start + p.offset(float(x)))) for x in t], float)
