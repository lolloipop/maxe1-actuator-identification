"""P10 commands for servo ID 1 (right shoulder): mechanism tests (A1, A2, M, V) and model-based compensation (B).

DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-12 by Claude Code (AI).  Pure functions: no SDK, no serial I/O.
Plan: outputs/weekend_2026-12-12/06_PHYSICAL_AI_RESEARCH_PLAN_KR.md; pre-registration drafts in
results/run_2026-12-12_p10_prereg/.  Every hardware run needs the researcher's approval.

Direction convention (researcher, 2026-12-12): robot supine; on ID 1 DECREASING ticks RAISES the arm toward the ceiling
(against gravity); increasing ticks lowers it.  "raise" below always means decreasing ticks on ID 1.

Write path and limits are those of maxe1lab.gate2_control (frozen, unchanged): ID 1 only, Goal Position inside
1150..1800, offsets from the start position <= 160 ticks, duration <= 30 s, abort rules every sample, torque off on every
exit.  The only settings that differ between conditions are Goal PWM (A1, <= 265, i.e. never above the value used so
far) and Profile Velocity (V: 15 / 30 / 45, all <= the hard cap 60); both go through gate2_control.SafeWriter.

Every command: pre-position to its HOME from below (ramp to HOME-50 in 1.0 s, hold 0.8 s, ramp up to HOME in 0.5 s, hold
2.0 s; 4.3 s, as in C4/R), then the waveform w(t) relative to HOME, then 1.0 s at HOME.  The operator places the arm at
HOME +- window by hand (torque off) before each run.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .gate2_control import GATE1A_HAND_RANGE, HARD_CAPS, Gate2Config, Plan

T_RAMP1, T_HOLD1, T_RAMP2, T_HOLD2 = 1.0, 0.8, 0.5, 2.0
T_PRE = T_RAMP1 + T_HOLD1 + T_RAMP2 + T_HOLD2          # 4.3 s; evaluation window starts here
T_END_HOLD = 1.0
APPROACH_BELOW = 50
MAX_TESTED_JUMP = 160
VISITED_RANGE = (1211, 1667)       # min/max Present Position of the C1-C3 runs (REAL, 2026-12-11)
DT_GRID = 0.001

# --- compensation parameters, all fixed from data recorded BEFORE this study --------------------------------------
# M2b parameters fitted on T (results/run_real_v2/real_v2_report.json): bias 3.5357, dead band 2.0306, delay 1 sample.
M2B_BIAS, M2B_DZ = 3.535685938635888, 2.0306084536758804
M2B_C_RAISE = M2B_BIAS + M2B_DZ          # model settling error q-u after a RAISING (down-tick) move: 5.566 ticks
M2B_C_LOWER = M2B_BIAS - M2B_DZ          # after a LOWERING (up-tick) move: 1.505 ticks
# preview: (1 + delay) samples at the 47 ms median interval = 0.094 s; measured sine lag 0.094-0.108 s -> 0.10 s
PREVIEW_S = 0.10

# 2 x 2 factorial: temporal (preview) compensation x direction-dependent compensation.  The preview is a
# PLANNED-TRAJECTORY feed-forward: it needs the future target, so it applies only to targets known in advance; it is
# not a real-time closed-loop controller (the servo's own position loop is the only feedback).
B_CONDITIONS = {
    'B0': 'no compensation (u = r)',
    'BP': f'temporal only: planned-trajectory preview u(t) = r(t + {PREVIEW_S} s)',
    'BD': 'direction only: u = r - c, c from the M2b parameters '
          f'({M2B_C_RAISE:.3f} ticks after a raising move, {M2B_C_LOWER:.3f} after a lowering move)',
    'BPD': 'combined: preview, then the same direction offsets on the previewed target'}
B_FACTORS = {'B0': (0, 0), 'BP': (1, 0), 'BD': (0, 1), 'BPD': (1, 1)}       # (preview, direction)

A1_PWM_ORDER = (265, 45, 120, 35, 60, 25, 50, 40, 265)      # fixed order (written by hand), anchors at both ends
V_ORDER = (30, 15, 45, 30)                                  # Profile Velocity; anchors at both ends
M_ORDER = (0, 20, 40, 40, 20, 0) * 2                        # added mass in grams (ABCCBA twice: 4 runs per mass)
A2_ORDER = ('A2_lo_up', 'A2_hi_dn', 'A2_lo_dn', 'A2_hi_up', 'A2_hi_up', 'A2_lo_dn',
            'A2_hi_dn', 'A2_lo_up', 'A2_lo_up', 'A2_hi_dn', 'A2_lo_dn', 'A2_hi_up')   # 3 runs per command, interleaved
A1_CYCLES = 5


# ---------------------------------------------------------------------------------------------------------------- shapes
def _steps(levels, hold):
    lv = np.asarray(levels, float)
    return (lambda t: float(lv[min(int(t // hold), len(lv) - 1)])), hold * len(lv)


def _seq(pairs):
    """Piecewise-constant w from (level, hold_s) pairs."""
    levels = [p[0] for p in pairs]
    ends = np.cumsum([p[1] for p in pairs])
    return (lambda t: float(levels[min(int(np.searchsorted(ends, t, side='right')), len(levels) - 1)])), float(ends[-1])


def _both_sides(levels, gap=25, pre=0.8, hold=1.2):
    """At every level L: approach from ABOVE (L+gap -> L: a raising move on ID 1) and from BELOW (L-gap -> L)."""
    pairs = []
    for L in levels:
        pairs += [(L + gap, pre), (L, hold), (L - gap, pre), (L, hold)]
    return _seq(pairs)


def _taper(t, dur, edge=0.5):
    return min(1.0, t / edge, (dur - t) / edge) if 0 <= t <= dur else 0.0


def _multisine(freqs, peak, dur):
    phi = tuple(-math.pi * k * (k - 1) / len(freqs) for k in range(1, len(freqs) + 1))
    raw = lambda t: sum(math.sin(2 * math.pi * f * t + p) for f, p in zip(freqs, phi))
    grid = np.arange(0, dur + 1e-9, 0.001)
    pk = max(abs(raw(x) * _taper(x, dur)) for x in grid)
    return (lambda t: peak * raw(t) * _taper(t, dur) / pk), dur


def _triangle(amp, f, cycles):
    dur = cycles / f

    def w(t):
        ph = (t * f) % 1.0
        return float(amp * (4 * ph if ph < 0.25 else 2 - 4 * ph if ph < 0.75 else 4 * ph - 4))
    return w, dur


# B targets: new shapes (not C1-C4).  Fixed lists written by hand on 2026-12-12 (no random generator).
_B_RS = [(0, 0.8), (-60, 1.0), (30, 0.7), (-90, 1.1), (45, 0.6), (95, 0.9), (-25, 0.75), (-80, 1.2), (20, 0.65),
         (70, 1.0), (-40, 0.85), (0, 1.0)]
_B_RS2 = [(0, 0.8), (45, 1.1), (-35, 0.9), (-100, 1.0), (-20, 0.7), (85, 1.2), (15, 0.8), (-60, 1.0), (40, 0.9),
          (-10, 1.1), (60, 0.75), (0, 1.0)]
# every level of B_mixed except 70 / -80 is reached once from above and once from below, with different step sizes
_B_MIX = [(0, 0.8), (70, 1.0), (20, 1.0), (-30, 1.0), (20, 1.0), (-80, 1.0), (-30, 1.0), (40, 1.0), (-30, 1.0), (0, 1.0)]
B_STEP_TARGETS = ('B_steps', 'B_stair', 'B_steps2', 'B_mixed')        # targets with holds (steady-state error)


@dataclass(frozen=True)
class Command:
    name: str
    experiment: str
    w: Callable[[float], float]
    w_duration: float
    description: str
    home: int = 1500
    window: int = 40
    raised_start_only: bool = False      # start must be in [home - window, home] (at or above HOME, arm raised)

    @property
    def start_range(self) -> tuple[int, int]:
        return (self.home - self.window, self.home if self.raised_start_only else self.home + self.window)

    def start_ok(self, start) -> bool:
        return start is not None and self.start_range[0] <= start <= self.start_range[1]


def _build() -> dict:
    c = {}

    def add(name, exp, wd, desc, home=1500, window=40, raised_start_only=False):
        c[name] = Command(name, exp, wd[0], wd[1], desc, home, window, raised_start_only)
    # A1: LOWER first (gravity-assisted, possible at any Goal PWM), then RAISE back (needs PWM > Kp*(G+F) under H_GF).
    # The start must be at or above HOME: the pre-positioning then ends at HOME by lowering, even when raising stalls.
    add('A1_steps', 'A1', _seq([(0, 1.0), (30, 1.5), (0, 1.5)] * A1_CYCLES),
        f'{A1_CYCLES} cycles: 1.0 s at HOME, 1.5 s 30 ticks LOWERED, 1.5 s back at HOME (raising)', raised_start_only=True)
    # A2: every level from both sides; each range once in ascending and once in descending level order, so a drift
    # during a run cannot look like a dependence on position.
    lv = [-100, -50, 0, 50, 100]
    for rng_, home, win, lo_hi in (('lo', 1380, 30, '1280..1480'), ('hi', 1620, 25, '1520..1720')):
        # hi window 25, not 30: at 1650 gate2 preflight (start leaves room for the plan) would refuse
        for order_, levels in (('up', lv), ('dn', lv[::-1])):
            add(f'A2_{rng_}_{order_}', 'A2', _both_sides(levels),
                f'levels {lo_hi} (step 50) in {"ascending" if order_ == "up" else "descending"} order, each approached '
                'from above (raise) and from below (lower), 25-tick approach', home=home, window=win)
    add('M_levels', 'M', _both_sides([-50, 0, 50]), 'levels 1450/1500/1550, each approached from both sides')
    add('V_steps', 'V', _steps([0, 60, 0, -60, 0, 120, 0, -120, 0], 1.2), 'steps of 60 and 120 ticks, both directions')
    add('V_sine', 'V', (lambda t: 80.0 * math.sin(2 * math.pi * 0.35 * t), 3 / 0.35), 'sine 0.35 Hz, 80 ticks, 3 cycles')
    add('B_steps', 'B', _seq(_B_RS), '12 irregular levels (fixed list), holds 0.6-1.2 s, +-95 ticks')
    add('B_stair', 'B', _steps([0, 40, 80, 40, 0, -40, -80, -40, 0], 1.2), 'staircase of 40-tick steps, both directions')
    add('B_steps2', 'B', _seq(_B_RS2), 'a second list of 12 irregular levels (fixed, by hand), holds 0.7-1.2 s')
    add('B_mixed', 'B', _seq(_B_MIX), 'levels reached from above and from below with different step sizes, 1.0 s holds')
    add('B_sine035', 'B', (lambda t: 80.0 * math.sin(2 * math.pi * 0.35 * t), 3 / 0.35), 'sine 0.35 Hz, 80 ticks')
    add('B_sine08', 'B', (lambda t: 50.0 * math.sin(2 * math.pi * 0.8 * t), 5 / 0.8), 'sine 0.8 Hz, 50 ticks')
    add('B_tri', 'B', _triangle(80.0, 0.3, 2), 'triangle 0.3 Hz, 80 ticks (96 tick/s)')
    add('B_msine', 'B', _multisine((0.25, 0.55, 1.0), 90.0, 10.0), 'sum of 0.25/0.55/1.0 Hz sines, peak 90, tapers')
    return c


COMMANDS = _build()
EXPERIMENTS = {'A1': ['A1_steps'], 'A2': ['A2_lo_up', 'A2_lo_dn', 'A2_hi_dn', 'A2_hi_up'], 'M': ['M_levels'], 'V': ['V_steps', 'V_sine'],
               'B': [n for n, x in COMMANDS.items() if x.experiment == 'B']}


# ---------------------------------------------------------------------------------------------------------- conditions
@dataclass(frozen=True)
class Condition:
    """goal_pwm / profile_velocity go to Gate2Config; mass_g is a physical label; comp is a B condition."""
    goal_pwm: int = 265
    profile_velocity: int = 30
    mass_g: int = 0
    comp: str = 'B0'

    def label(self, experiment: str) -> str:
        return {'A1': f'PWM{self.goal_pwm}', 'V': f'VEL{self.profile_velocity}', 'M': f'MASS{self.mass_g}',
                'B': self.comp}.get(experiment, 'BASE')

    def config(self) -> Gate2Config:
        return Gate2Config(goal_pwm=self.goal_pwm, profile_velocity=self.profile_velocity)


def allowed_conditions(experiment: str) -> list[Condition]:
    if experiment == 'A1':
        return [Condition(goal_pwm=p) for p in sorted(set(A1_PWM_ORDER))]
    if experiment == 'V':
        return [Condition(profile_velocity=v) for v in sorted(set(V_ORDER))]
    if experiment == 'M':
        return [Condition(mass_g=m) for m in sorted(set(M_ORDER))]
    if experiment == 'B':
        return [Condition(comp=k) for k in B_CONDITIONS]
    return [Condition()]


# -------------------------------------------------------------------------------------------------------------- targets
def target(cmd: Command, t: float, start: float) -> float:
    """Uncompensated absolute target r(t) (ticks) for a run that starts at `start`."""
    a = cmd.home - APPROACH_BELOW
    if t < 0:
        return float(start)
    if t < T_RAMP1:
        return start + (a - start) * t / T_RAMP1
    if t < T_RAMP1 + T_HOLD1:
        return float(a)
    if t < T_RAMP1 + T_HOLD1 + T_RAMP2:
        return a + (cmd.home - a) * (t - T_RAMP1 - T_HOLD1) / T_RAMP2
    if t < T_PRE:
        return float(cmd.home)
    tw = t - T_PRE
    return cmd.home + (cmd.w(tw) if tw <= cmd.w_duration else 0.0)


def duration(cmd: Command) -> float:
    return T_PRE + cmd.w_duration + T_END_HOLD


def _grid(cmd: Command, start: float):
    tt = np.arange(0.0, duration(cmd) + PREVIEW_S + DT_GRID / 2, DT_GRID)
    return tt, np.array([target(cmd, x, start) for x in tt])


def command_trace(cmd: Command, cond: Condition, start: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(t, r, u) on a 1 ms grid over [0, duration]: r = target, u = the command actually sent (compensated for B)."""
    tt, rr = _grid(cmd, start)
    n = int(round(duration(cmd) / DT_GRID)) + 1
    if cmd.experiment != 'B' or cond.comp == 'B0':
        return tt[:n], rr[:n], rr[:n].copy()
    preview, direction = B_FACTORS[cond.comp]
    k = int(round(PREVIEW_S / DT_GRID))
    base = np.r_[rr[k:], np.full(k, rr[-1])] if preview else rr.copy()      # r(t + PREVIEW_S) or r(t)
    u = base
    if direction:
        d = np.zeros(len(base))
        cur = 0.0
        for i in range(1, len(base)):
            if base[i] < base[i - 1]:
                cur = -1.0                                   # decreasing ticks = raising
            elif base[i] > base[i - 1]:
                cur = 1.0
            d[i] = cur
        u = base - np.where(d < 0, M2B_C_RAISE, np.where(d > 0, M2B_C_LOWER, 0.0))
    return tt[:n], rr[:n], u[:n]


def plan_for(name: str, cond: Condition, start: int) -> Plan:
    cmd = COMMANDS[name]
    tt, _, u = command_trace(cmd, cond, float(start))
    s = float(start)

    def off(t: float) -> float:
        i = min(max(int(round(t / DT_GRID)), 0), len(u) - 1)
        return float(u[i]) - s
    stage = f'P10-{cmd.experiment}'
    return Plan(stage, f'{name}_{cond.label(cmd.experiment)}', duration(cmd), off)


def sampled_target(name: str, start: float, t: np.ndarray) -> np.ndarray:
    """Uncompensated target r at loop times t (for the analysis)."""
    cmd = COMMANDS[name]
    return np.array([target(cmd, float(x), start) for x in t])


# --------------------------------------------------------------------------------------------------------------- checks
def check(name: str, cond: Condition, start: int | None = None) -> dict:
    cmd = COMMANDS[name]
    starts = list(cmd.start_range) if start is None else [int(start)]
    cfg = cond.config()
    res = {'name': name, 'experiment': cmd.experiment, 'condition': cond.label(cmd.experiment),
           'duration_s': duration(cmd), 'values': {}, 'checks': {}}
    try:
        cfg.validate()
        cfg_ok = True
    except Exception as exc:                                  # noqa: BLE001
        cfg_ok, res['values']['config_error'] = False, str(exc)
    rate_limit = 469.0 * cond.profile_velocity / 30.0
    jumps, outside_visited, ext_rev, room = [], False, 0, True
    for s in starts:                       # gate2 preflight: band_lo + need <= start <= band_hi - need
        need = plan_for(name, cond, s).max_abs_offset()
        room &= cfg.band_lo + need <= s <= cfg.band_hi - need
    for s in starts:
        t, r, u = command_trace(cmd, cond, float(s))
        ui = np.round(u)
        du = np.diff(ui)
        big = np.abs(du) > 1.0
        jumps.append(float(np.max(np.abs(du))) if len(du) else 0.0)
        cont = np.abs(np.diff(u)) / DT_GRID
        cont = cont[np.abs(np.diff(u)) <= 1.0]
        sgn = lambda x: (lambda s_: int(np.sum(s_[1:] != s_[:-1])))(np.sign(np.diff(x))[np.sign(np.diff(x)) != 0])
        ext_rev = max(ext_rev, sgn(u) - sgn(r))
        res['values'][f'start{s}'] = {'abs_min': float(ui.min()), 'abs_max': float(ui.max()),
                                      'max_abs_offset': float(np.max(np.abs(ui - s))),
                                      'max_continuous_rate_tick_s': float(cont.max()) if len(cont) else 0.0,
                                      'max_abs_u_minus_r': float(np.max(np.abs(u - r)))}
        outside_visited |= ui.min() < VISITED_RANGE[0] or ui.max() > VISITED_RANGE[1]
    v = res['values']
    res['checks'] = {
        'config_valid': cfg_ok,
        'goal_pwm_not_above_265': cond.goal_pwm <= 265,
        'offset_within_gate2_cap': max(v[f'start{s}']['max_abs_offset'] for s in starts) <= HARD_CAPS['amplitude_max'],
        'inside_approved_band': all(cfg.band_lo <= v[f'start{s}']['abs_min'] and v[f'start{s}']['abs_max'] <= cfg.band_hi
                                    for s in starts),
        'inside_gate1a_hand_range': all(GATE1A_HAND_RANGE[0] <= v[f'start{s}']['abs_min']
                                        and v[f'start{s}']['abs_max'] <= GATE1A_HAND_RANGE[1] for s in starts),
        'duration_within_cap': duration(cmd) <= HARD_CAPS['duration_max_s'],
        'start_window_passes_preflight_room': bool(room),
        'jumps_le_largest_tested': max(jumps) <= MAX_TESTED_JUMP,
        'continuous_rate_below_profile_limit': all(v[f'start{s}']['max_continuous_rate_tick_s'] <= 0.9 * rate_limit
                                                   for s in starts),
        'no_extra_direction_reversals': ext_rev <= 0,
        'ends_at_home': abs(target(cmd, duration(cmd), starts[0]) - cmd.home) < 1e-9}
    v['largest_jump_ticks'] = max(jumps)
    v['outside_range_visited_C1_C3'] = bool(outside_visited)     # reported for the approval, not a failure
    v['profile_rate_limit_tick_s'] = rate_limit
    res['pass'] = all(res['checks'].values())
    return res


def check_all() -> dict:
    out = {}
    for exp, names in EXPERIMENTS.items():
        for n in names:
            for c in allowed_conditions(exp):
                out[f'{n}|{c.label(exp)}'] = check(n, c)
    return {'pass': all(r['pass'] for r in out.values()), 'n': len(out), 'results': out}
