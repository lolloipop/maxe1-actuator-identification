"""Loading and metrics for the P10 studies (A1, A2, M, V, B).  Written 2026-12-12 by Claude Code (AI).

Pure functions on recorded trials; the hypothesis tests and their thresholds live in the analysis scripts
(scripts/analyze_p10_b.py, scripts/analyze_p10_mech.py) and in the pre-registration documents.

Sign convention on ID 1 (researcher, 2026-12-12): decreasing ticks RAISES the arm (against gravity).
shortfall after a move = distance still missing in the direction of the move:
  raise (target decreased): q - r          lower (target increased): r - q
Two PHENOMENOLOGICAL components of the settling error (encoder ticks; NOT measured torques or forces):
  c = (s_raise - s_lower)/2   direction-independent component (an offset that always points the same way)
  h = (s_raise + s_lower)/2   hysteresis half-width (an offset that always opposes the last move)
Under the working model H_GF, c = G/Kp (a load such as gravity) and h = F/Kp (Coulomb friction), but other mechanisms
(a torque offset, an elastic element, direction-dependent friction) also produce c and h; see the pre-registration.

Every tracking metric is computed against the UNCOMPENSATED target r (what the user asked for), never against the
command actually sent.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from . import p10_commands as P
from .compensation import DEG_PER_TICK, hold_end, hold_segments, tracking_metrics
from .real_trials import load_gate2_trial

END_GUARD_S = 0.12      # holds are evaluated >= 0.12 s before their last sample (> the 0.10 s preview),
                        # the same rule for every condition and study
SETTLE_TOL_TICKS = 3.0


def _pwm(path: Path) -> np.ndarray:
    df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    return df[df.status == 'ok'].present_pwm_raw.astype(float).to_numpy()


def load_folder(folder: Path, after: str | None = None) -> tuple[list[dict], list[dict]]:
    """Valid P10 recordings below folder (recursively) and a log of EVERY attempt (used, excluded with reason, skipped).
    Frozen exclusion rules of real_trials.load_gate2_trial, plus: start inside the command's start range and
    |start - probe| <= 3 ticks.  The first valid recording per (experiment, session, command, condition, repeat) is used."""
    trials, log = [], []
    for p in sorted(Path(folder).rglob('p10_*.csv')):
        stamp = p.name.split('_axis1_')[1][:15].replace('_', '')
        if after is not None and stamp <= after:
            log.append({'file': p.name, 'skipped': 'recorded before the freeze'})
            continue
        side = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
        try:
            z = load_gate2_trial(p)
            cmd = P.COMMANDS[side['command']]
            start = side.get('start_position')
            if not cmd.start_ok(start):
                raise ValueError(f'start position {start} outside {cmd.start_range[0]}..{cmd.start_range[1]}')
            probe = side.get('start_probe')
            if probe is None or abs(start - probe) > 3:
                raise ValueError(f'start moved between probe ({probe}) and run ({start}) by more than 3 ticks')
        except ValueError as exc:
            log.append({'file': p.name, 'excluded': str(exc), 'stop_reason': side.get('stop_reason'),
                        'experiment': side.get('experiment'), 'command': side.get('command'),
                        'label': side.get('condition_label'), 'session': side.get('session')})
            continue
        z.update(experiment=side['experiment'], command=side['command'], label=side['condition_label'],
                 condition=side['condition'], session=side['session'], repeat=side['repeat'], start=start, probe=probe,
                 stamp=stamp, file=p.name, pwm=_pwm(p))
        trials.append(z)
        log.append({'file': p.name, 'used_candidate': f"{z['experiment']} {z['command']} {z['label']} "
                                                       f"{z['session']} r{z['repeat']}"})
    seen, used = set(), []
    for z in sorted(trials, key=lambda z: z['stamp']):
        key = (z['experiment'], z['session'], z['command'], z['label'], z['repeat'])
        if key not in seen:
            seen.add(key)
            used.append(z)
    return used, log


def load_stopped(folder: Path, after: str | None = None) -> list[dict]:
    """Runs that did NOT complete (safety stop, operator stop, ...): the samples recorded before the stop, for a
    DESCRIPTIVE report.  They are never mixed into the confirmatory tests, and never silently dropped."""
    out = []
    for p in sorted(Path(folder).rglob('p10_*.csv')):
        stamp = p.name.split('_axis1_')[1][:15].replace('_', '')
        if after is not None and stamp <= after:
            continue
        side = json.loads(p.with_suffix('.summary.json').read_text(encoding='utf-8'))
        if side.get('stop_reason') == 'plan_completed':
            continue
        df = pd.read_csv(p, encoding='utf-8-sig', dtype=str, keep_default_na=False)
        ok = df[df.status == 'ok']
        rec = {'file': p.name, 'stop_reason': side.get('stop_reason'), 'experiment': side.get('experiment'),
               'command': side.get('command'), 'label': side.get('condition_label'), 'session': side.get('session'),
               'repeat': side.get('repeat'), 'condition': side.get('condition'), 'stamp': stamp,
               'torque_off': side.get('torque_off'), 'n_ok_samples': int(len(ok))}
        if len(ok) >= 2 and side.get('start_position') is not None and side.get('start_probe') is not None:
            z = {'t': ok.elapsed_s.astype(float).to_numpy() - float(ok.elapsed_s.iloc[0]),
                 'q': ok.present_position_raw.astype(float).to_numpy(), 'command': side['command'],
                 'start': side['start_position'], 'probe': side['start_probe']}
            rec['holds_before_stop'] = holds(z, 0.6)
            rec['last_time_s'] = float(z['t'][-1])
        out.append(rec)
    return out


def target_of(z: dict) -> np.ndarray:
    """Uncompensated target as gate2 actually applied it: the runner builds the plan from the probe, gate2 adds the
    plan's offsets to its own start read, so every absolute level is shifted by (start - probe) (|.| <= 3 ticks)."""
    key = (z['command'], float(z['probe']), float(z['start']), len(z['t']), float(z['t'][-1]))
    cached = z.get('_target_cache')
    if cached is not None and cached[0] == key:
        return cached[1]
    r = P.sampled_target(z['command'], float(z['probe']), z['t']) + (float(z['start']) - float(z['probe']))
    z['_target_cache'] = (key, r)          # same trial, same inputs -> same target; recomputed if any input changes
    return r


def holds(z: dict, min_hold: float = 0.6, guard_s: float = END_GUARD_S) -> list[dict]:
    """Constant-target segments (uncompensated target) >= min_hold s inside the window, with the shortfall at the
    evaluated sample and the distance still to go when the target jumped (start_distance)."""
    t, q = z['t'], z['q']
    r = target_of(z)
    out = []
    for a, b, jump in hold_segments(t, np.round(r), min_hold, P.T_PRE):
        e = hold_end(t, a, b, guard_s)
        level = float(np.round(r[e]))
        nominal = level - (float(z['start']) - float(z['probe']))
        move = 'raise' if jump < 0 else 'lower'
        s = (q[e] - level) if move == 'raise' else (level - q[e])
        d0 = (q[a - 1] - level) if move == 'raise' else (level - q[a - 1])
        out.append({'move': move, 'level': level, 'level_nominal': nominal, 'jump': float(jump), 'shortfall': float(s),
                    'start_distance': float(d0), 'err_q_minus_r': float(q[e] - level),
                    'hold_s': float(t[b - 1] - t[a]), 'start_s': float(t[a]), 'end_s': float(t[b - 1]), 'end_index': e,
                    'settle_s': settle_time(t, q, level, a, e)})
    return out


def settle_time(t, q, level, a: int, e: int, tol: float = SETTLE_TOL_TICKS) -> float | None:
    """Time from the target jump (sample a) until |q - level| stays <= tol up to the evaluated sample e; None if never."""
    inside = np.abs(np.asarray(q[a:e + 1], float) - level) <= tol
    if not inside[-1]:
        return None
    k = len(inside) - 1
    while k > 0 and inside[k - 1]:
        k -= 1
    return float(t[a + k] - t[a])


def decompose(rows: list[dict]) -> dict:
    sr = [h['shortfall'] for h in rows if h['move'] == 'raise']
    sl = [h['shortfall'] for h in rows if h['move'] == 'lower']
    if not sr or not sl:
        return {'n_raise': len(sr), 'n_lower': len(sl)}
    a, b = float(np.mean(sr)), float(np.mean(sl))
    return {'n_raise': len(sr), 'n_lower': len(sl), 's_raise': a, 's_lower': b, 'c_ticks': (a - b) / 2,
            'h_ticks': (a + b) / 2}


def window_mask(z: dict, window: str = 'primary') -> np.ndarray:
    """Evaluation windows (all pre-specified).  primary: t >= 4.3 s (waveform + final 1 s hold);
    waveform: 4.3 s <= t <= 4.3 s + waveform duration; late: t >= 4.8 s (drops the first 0.5 s after pre-positioning)."""
    t = z['t']
    w = P.COMMANDS[z['command']].w_duration
    return {'primary': t >= P.T_PRE, 'waveform': (t >= P.T_PRE) & (t <= P.T_PRE + w),
            'late': t >= P.T_PRE + 0.5}[window]


def tracking(z: dict, window: str = 'primary') -> dict:
    """Tracking of the UNCOMPENSATED target (what a user of the joint cares about) on one evaluation window."""
    r = target_of(z)
    m = tracking_metrics(z['t'], z['q'], r, P.T_PRE, end_guard_s=END_GUARD_S)
    w = window_mask(z, window)
    e = z['q'][w] - r[w]
    return {'rmse_deg': float(np.sqrt(np.mean(e * e)) * DEG_PER_TICK), 'max_abs_deg': float(np.max(np.abs(e)) * DEG_PER_TICK),
            'hold_abs_mean_ticks': m.hold_abs_mean_ticks, 'hold_n': m.hold_n, 'overshoot_max_ticks': m.overshoot_max_ticks}


def command_side_effects(z: dict) -> dict:
    """What the compensation did to the command itself (recorded u vs the target r): largest deviation, direction
    reversals added, and the Present PWM at the evaluated hold samples (descriptive; PWM is not torque)."""
    r, u = target_of(z), np.asarray(z['u'], float)
    w = window_mask(z)

    def reversals(x):
        s = np.sign(np.diff(x))
        s = s[s != 0]
        return int(np.sum(s[1:] != s[:-1]))
    hs = holds(z)
    pw = z.get('pwm')
    return {'max_abs_u_minus_r_ticks': float(np.max(np.abs(u[w] - r[w]))),
            'extra_command_reversals': reversals(u[w]) - reversals(np.round(r[w])),
            'hold_abs_pwm_mean': (float(np.mean([abs(pw[h['end_index']]) for h in hs])) if hs and pw is not None
                                  else None)}


def max_slope(z: dict, min_jump: float = 100.0) -> list[float]:
    """Largest |dq/dt| (tick/s, over 2 samples) after each target jump >= min_jump (rate during big steps)."""
    t, q = z['t'], z['q']
    r = np.round(target_of(z))
    ch = np.where(np.abs(np.diff(r)) >= min_jump)[0] + 1
    out = []
    for c in ch:
        if t[c] < P.T_PRE:
            continue
        seg = slice(c, min(c + 20, len(t)))
        tt, qq = t[seg], q[seg]
        if len(tt) >= 3:
            out.append(float(np.max(np.abs((qq[2:] - qq[:-2]) / (tt[2:] - tt[:-2])))))
    return out


def move_rate(z: dict, min_jump: float = 100.0, lo: float = 0.1, hi: float = 0.9) -> list[float]:
    """Rate of each move after a target jump >= min_jump (tick/s): OLS slope of q on the recorded time t over the
    samples between lo and hi of the way from the old to the new level (>= 3 samples, else the move is skipped).
    Uses every sample of the move and the real time stamps, so it is less sensitive to read noise and to the
    loop-time jitter than the largest two-sample slope (max_slope, kept as a description)."""
    t, q = z['t'], z['q']
    r = np.round(target_of(z))
    ch = np.where(np.abs(np.diff(r)) >= min_jump)[0] + 1
    out = []
    for c in ch:
        if t[c] < P.T_PRE:
            continue
        l0, l1 = r[c - 1], r[c]
        seg = slice(c - 1, min(c + 20, len(t)))
        tt, qq = t[seg], q[seg]
        prog = (qq - l0) / (l1 - l0)
        k = (prog >= lo) & (prog <= hi)
        if k.sum() >= 3:
            out.append(float(abs(np.polyfit(tt[k], qq[k], 1)[0])))
    return out


def bootstrap_mean_ci(x, n: int = 10000, seed: int = 0) -> list[float]:
    x = np.asarray(x, float)
    rng = np.random.default_rng(seed)
    m = rng.choice(x, (n, len(x)), replace=True).mean(axis=1)
    return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]


def t_ci(x) -> dict:
    """Mean with a t-based 95 % CI (one value per independent unit)."""
    from scipy.stats import t as tdist
    x = np.asarray(x, float)
    m, se = float(x.mean()), float(x.std(ddof=1) / np.sqrt(len(x)))
    h = float(tdist.ppf(0.975, len(x) - 1)) * se
    return {'mean': m, 'se': se, 'df': int(len(x) - 1), 'ci95': [m - h, m + h], 'n': int(len(x))}


def wilson(k: int, n: int) -> list[float]:
    """Wilson 95 % interval for a proportion k/n."""
    if n == 0:
        return [float('nan'), float('nan')]
    z = 1.959964
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [float(c - h), float(c + h)]


def within_slope(x, y, groups) -> dict:
    """OLS slope of y on x with one intercept per group (recording), t-based 95 % CI (df = n - groups - 1)."""
    from scipy.stats import t as tdist
    x, y, g = np.asarray(x, float), np.asarray(y, float), np.asarray(groups)
    xc, yc = x.copy(), y.copy()
    for u in np.unique(g):
        m = g == u
        xc[m] -= x[m].mean()
        yc[m] -= y[m].mean()
    sxx = float((xc ** 2).sum())
    k = float((xc * yc).sum() / sxx)
    df = len(x) - len(np.unique(g)) - 1
    se = float(np.sqrt(((yc - k * xc) ** 2).sum() / df / sxx))
    h = float(tdist.ppf(0.975, df)) * se
    return {'slope': k, 'se': se, 'df': int(df), 'ci95': [k - h, k + h], 'n': int(len(x))}


def ols_slope(x, y) -> dict:
    """Plain OLS slope with a t-based 95 % CI (df = n - 2), for one estimate per recording."""
    from scipy.stats import t as tdist
    x, y = np.asarray(x, float), np.asarray(y, float)
    xc = x - x.mean()
    sxx = float((xc ** 2).sum())
    k = float((xc * (y - y.mean())).sum() / sxx)
    df = len(x) - 2
    se = float(np.sqrt(((y - y.mean() - k * xc) ** 2).sum() / df / sxx))
    h = float(tdist.ppf(0.975, df)) * se
    return {'slope': k, 'se': se, 'df': int(df), 'ci95': [k - h, k + h], 'n': int(len(x))}


__all__ = ['load_folder', 'load_stopped', 'target_of', 'holds', 'settle_time', 'decompose', 'window_mask', 'tracking',
           'command_side_effects', 'max_slope', 'bootstrap_mean_ci', 't_ci', 'wilson', 'within_slope', 'ols_slope',
           'DEG_PER_TICK', 'END_GUARD_S']
