"""Convert Gate 1 capture CSVs into trial dicts for model fitting (no hardware access).

Only rows with status 'ok' (and row_type 'frame' for Route B) are used; error rows are
counted, never repaired or interpolated.  The M2 delay is expressed in SAMPLES, so it is
only meaningful when sampling is close to uniform: the irregularity of the sampling grid is
reported and a trial is rejected for model fitting above `max_dt_cv`.
Provenance is copied from the file and never upgraded.

2026-12-09 guard: a Gate 1a capture (torque confirmed OFF, joint moved BY HAND) is a passive
position trace, not an actuator response.  `load_gate1_trial` refuses it (PassiveTraceError)
and refuses any Route A capture whose .summary.json (torque state) is missing, as well as any
capture whose command is constant while the position moves.  `load_passive_trace` returns such
a trace for communication / position-observation checks only, without a command channel.
"""
from __future__ import annotations

from pathlib import Path

import json

import numpy as np
import pandas as pd

PASSIVE_LABEL = 'REAL_PASSIVE_MANUAL_TORQUE_OFF'
PASSIVE_USE = ('communication and position-observation validation only; NOT actuator-response data; '
               'never use for M0/M1/M2 fitting or experiment-selection evaluation')


class PassiveTraceError(ValueError):
    """Raised when a capture is not an actuator-response trial (e.g. torque OFF, hand-moved)."""


def _sidecar(path: Path) -> dict | None:
    p = Path(path).with_suffix('.summary.json')
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None


def _check_actuated(ok: pd.DataFrame, route: str, path: Path) -> None:
    if route == 'A':
        s = _sidecar(path)
        if s is None:
            raise PassiveTraceError('Route A capture without its .summary.json: torque state unknown, '
                                    'cannot be treated as actuator-response data')
        if s.get('torque_enable_start') == 0 or s.get('torque_enable_end') == 0:
            raise PassiveTraceError('torque was OFF (Gate 1a passive/manual trace): use load_passive_trace; '
                                    + PASSIVE_USE)
    goal = ok.goal_position_raw.astype(float).to_numpy()
    pres = ok.present_position_raw.astype(float).to_numpy()
    if np.ptp(goal) == 0 and np.ptp(pres) > 2:
        raise PassiveTraceError('command constant while position moves: not an actuator-response trial')


def load_gate1_trial(path: Path, *, trial_id: str | None = None, min_samples: int = 20,
                     max_dt_cv: float = 0.25) -> dict:
    df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    if 'row_type' in df.columns:          # Route B MAXE1-LOG/0
        ok = df[(df.row_type == 'frame') & (df.status == 'ok')]
        tcol = 'device_elapsed_s'
        provenance = sorted(set(df.provenance))
    elif 'tick_unwrapped_ms' in df.columns:   # Route A snapshot
        ok = df[df.status == 'ok']
        tcol = 'elapsed_s'
        provenance = ['REAL_HARDWARE_UNREVIEWED' if 'REAL_HARDWARE' in Path(path).name else 'UNLABELLED']
    else:
        raise ValueError('not a Gate 1 CSV')
    if len(ok) < min_samples:
        raise ValueError(f'only {len(ok)} valid samples (< {min_samples})')
    t = ok[tcol].astype(float).to_numpy()
    if not np.all(np.diff(t) > 0):
        raise ValueError('time not strictly increasing among valid samples')
    dt = np.diff(t)
    cv = float(dt.std() / dt.mean())
    if cv > max_dt_cv:
        raise ValueError(f'sampling too irregular for sample-delay models (dt CV {cv:.2f} > {max_dt_cv})')
    _check_actuated(ok, 'B' if 'row_type' in df.columns else 'A', Path(path))
    return {'id': trial_id or Path(path).stem, 't': t - t[0],
            'u': ok.goal_position_raw.astype(float).to_numpy(),
            'q': ok.present_position_raw.astype(float).to_numpy(),
            'provenance': provenance, 'n_rows_total': int(len(df)), 'n_valid': int(len(ok)),
            'dt_mean_s': float(dt.mean()), 'dt_cv': cv}


def load_passive_trace(path: Path) -> dict:
    """Gate 1a (torque OFF, moved by hand) Route A capture -> position trace WITHOUT a command channel.
    Requires the logger's .summary.json with torque_enable_start == torque_enable_end == 0."""
    df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    if 'tick_unwrapped_ms' not in df.columns:
        raise ValueError('not a Route A snapshot CSV')
    s = _sidecar(Path(path))
    if s is None or s.get('torque_enable_start') != 0 or s.get('torque_enable_end') != 0:
        raise ValueError('torque OFF at start AND end is not documented in .summary.json; refusing')
    ok = df[df.status == 'ok']
    t = ok.elapsed_s.astype(float).to_numpy()
    q = ok.present_position_raw.astype(float).to_numpy()
    dt = np.diff(t) if len(t) > 1 else np.array([np.nan])
    goal = ok.goal_position_raw.astype(float).to_numpy()
    return {'id': Path(path).stem, 't': t - (t[0] if len(t) else 0.0), 'q': q, 'label': PASSIVE_LABEL,
            'use': PASSIVE_USE, 'n_rows_total': int(len(df)), 'n_valid': int(len(ok)),
            'valid_fraction': float(len(ok) / max(len(df), 1)),
            'dt_mean_s': float(np.nanmean(dt)), 'dt_min_s': float(np.nanmin(dt)), 'dt_max_s': float(np.nanmax(dt)),
            'position_range_ticks': float(np.ptp(q)) if len(q) else 0.0,
            'goal_constant': bool(len(goal) and np.ptp(goal) == 0),
            'torque_enable_start': s.get('torque_enable_start'), 'torque_enable_end': s.get('torque_enable_end')}


GATE2_LABEL = 'REAL_HARDWARE_COMMANDED_SINGLE_JOINT'


def load_gate2_trial(path: Path, *, min_valid_fraction: float = 0.95, max_dt_cv: float = 0.25) -> dict:
    """Gate 2 capture (PC position commands, torque ON) -> trial dict for M0/M1/M2.

    u = commanded_goal_raw (the value the PC sent), NOT the Goal register: with torque off the
    2XL430 mirrored Goal to Present (REAL, 2026-12-11), so the register is not a command record.
    Exclusion rules of PREREGISTRATION_REAL_v1 (draft) section 1 are enforced here."""
    path = Path(path)
    s = _sidecar(path)
    if s is None:
        raise ValueError('missing .summary.json; refusing')
    if s.get('stop_reason') != 'plan_completed':
        raise ValueError(f"run did not complete (stop_reason={s.get('stop_reason')}); excluded")
    if not (s.get('torque_off') or {}).get('confirmed_off'):
        raise ValueError('torque off not confirmed; excluded')
    df = pd.read_csv(path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    if 'commanded_goal_raw' not in df.columns:
        raise ValueError('not a Gate 2 CSV (no commanded_goal_raw column)')
    ok = df[df.status == 'ok']
    frac = len(ok) / max(len(df), 1)
    if frac < min_valid_fraction:
        raise ValueError(f'valid fraction {frac:.3f} < {min_valid_fraction}; excluded')
    t = ok.elapsed_s.astype(float).to_numpy()
    if not np.all(np.diff(t) > 0):
        raise ValueError('time not strictly increasing among valid samples')
    dt = np.diff(t)
    cv = float(dt.std() / dt.mean())
    if cv > max_dt_cv:
        raise ValueError(f'sampling too irregular (dt CV {cv:.2f} > {max_dt_cv}); excluded')
    plan = s.get('plan') or {}
    return {'id': plan.get('name') or path.stem, 'file': path.name, 't': t - t[0],
            'u': ok.commanded_goal_raw.astype(float).to_numpy(),
            'q': ok.present_position_raw.astype(float).to_numpy(),
            'label': GATE2_LABEL, 'stage': plan.get('stage'), 'n_rows_total': int(len(df)),
            'n_valid': int(len(ok)), 'dt_mean_s': float(dt.mean()), 'dt_cv': cv,
            'limits': {k: (s.get('config') or {}).get(k) for k in ('goal_pwm', 'profile_velocity', 'profile_accel')}}
