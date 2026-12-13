"""Gate 1a data-quality report for a READ-ONLY, TORQUE-OFF, hand-moved Route A capture (2026-12-10).

Adds checks that gate1_validate.validate_capture does not make (that validator is left unchanged):
  * torque state from the logger's .summary.json (start AND end must read 0), 'READ only' declared;
  * sampling regularity: interval median / CV / p95 / max gap, realtime_tick vs host clock drift;
  * stationary segments: present-position noise SD and quantisation while the joint is at rest;
  * hand-motion speed (99th percentile |dq/dt|) and per-sample step size (aliasing risk);
  * encoder range / wrap jumps; goal constant; valid fraction.
The result is labelled REAL_PASSIVE_MANUAL_TORQUE_OFF.  It can only qualify the capture for
COMMUNICATION and POSITION-OBSERVATION checks.  It is NEVER actuator-response data and must never
be fed to M0-M2 identification as a commanded trial (real_trials.load_gate1_trial refuses it).
Thresholds below are engineering defaults chosen before any real Gate 1a capture exists; they are
screening limits, not validated robot specifications.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

TICK_DEG = 360.0 / 4096.0
LABEL = 'REAL_PASSIVE_MANUAL_TORQUE_OFF'
USE_LIMIT = ('communication / position-observation check only; NOT an actuator response; '
             'must not be used to fit or evaluate M0-M2 servo models')
THRESH = {
    'min_valid_samples': 100,          # ~10 s at 0.05 s
    'min_valid_fraction': 0.95,
    'max_interval_cv': 0.25,
    'max_gap_factor': 3.0,             # max interval <= 3 x median
    'min_present_span_ticks': 20,      # the joint was actually moved (~1.8 deg)
    'max_step_ticks': 60,              # per-sample change; larger -> hand too fast for the poll rate
    'max_hand_speed_deg_s_p99': 90.0,  # screening: 'slow' hand motion as instructed
    'stationary_window_s': 1.0,
    'stationary_ptp_ticks': 2,
    'min_stationary_s': 2.0,           # at least 2 s of rest in total (noise estimate)
    'max_clock_drift_frac': 0.05,      # |device tick span - host span| / host span
}


def _stationary(t: np.ndarray, q: np.ndarray, win_s: float, ptp: float) -> np.ndarray:
    """Boolean mask of samples inside a rest window (ptp <= `ptp` ticks over >= win_s)."""
    mask = np.zeros(len(q), bool)
    j = 0
    for i in range(len(q)):
        while t[i] - t[j] > win_s:
            j += 1
        if t[i] - t[j] >= win_s * 0.9 and np.ptp(q[j:i + 1]) <= ptp:
            mask[j:i + 1] = True
    return mask


def qc_passive_capture(csv_path: Path, thresholds: dict | None = None) -> dict:
    th = {**THRESH, **(thresholds or {})}
    csv_path = Path(csv_path)
    side_p = csv_path.with_suffix('.summary.json')
    side = json.loads(side_p.read_text(encoding='utf-8')) if side_p.exists() else None
    df = pd.read_csv(csv_path, encoding='utf-8-sig', dtype=str, keep_default_na=False)
    if 'tick_unwrapped_ms' not in df.columns:
        raise ValueError('not a Route A snapshot CSV (no tick_unwrapped_ms column)')
    ok = df[df.status == 'ok']
    rep: dict = {'file': csv_path.name, 'label': LABEL, 'use_limit': USE_LIMIT, 'rows': len(df),
                 'valid_samples': len(ok), 'valid_fraction': len(ok) / len(df) if len(df) else 0.0,
                 'synthetic_input': 'SYNTHETIC' in csv_path.name.upper(), 'thresholds': th}
    checks: dict[str, bool] = {
        'sidecar_present': side is not None,
        'torque_off_start_and_end': bool(side and side.get('torque_enable_start') == 0
                                         and side.get('torque_enable_end') == 0),
        'read_only_declared': bool(side and side.get('instructions_sent') == 'READ only'),
        'enough_valid_samples': len(ok) >= th['min_valid_samples'],
        'valid_fraction_ok': rep['valid_fraction'] >= th['min_valid_fraction'],
    }
    warnings: list[str] = []
    if len(ok) >= 3:
        t = ok.elapsed_s.astype(float).to_numpy()
        q = ok.present_position_raw.astype(float).to_numpy()
        g = ok.goal_position_raw.astype(float).to_numpy()
        dt = np.diff(t)
        med = float(np.median(dt))
        cv = float(dt.std() / dt.mean()) if dt.mean() > 0 else np.inf
        dq = np.diff(q)
        speed = np.abs(dq) / np.where(dt > 0, dt, np.nan)
        p99 = float(np.nanpercentile(speed, 99)) * TICK_DEG
        tick = ok.tick_unwrapped_ms.replace('', np.nan).astype(float).to_numpy()
        drift = np.nan
        if np.isfinite(tick).sum() >= 2 and t[-1] > t[0]:
            fin = np.isfinite(tick)
            drift = abs((tick[fin][-1] - tick[fin][0]) / 1000.0 - (t[fin][-1] - t[fin][0])) / (t[fin][-1] - t[fin][0])
        rest = _stationary(t, q, th['stationary_window_s'], th['stationary_ptp_ticks'])
        rest_s = float(np.sum(np.diff(t)[rest[1:] & rest[:-1]])) if len(t) > 1 else 0.0
        if rest.any():
            # noise around each rest segment's own median (removes the rest position itself)
            seg_id = np.cumsum(np.r_[True, ~rest[1:] | ~rest[:-1]])
            resid = np.concatenate([q[rest & (seg_id == k)] - np.median(q[rest & (seg_id == k)])
                                    for k in np.unique(seg_id[rest])])
            noise_sd = float(resid.std())
            frac_int = float(np.mean(np.isclose(q[rest], np.round(q[rest]))))
            levels = int(len(np.unique(q[rest])))
        else:
            noise_sd, frac_int, levels = np.nan, np.nan, 0
        checks.update({
            'time_strictly_increasing': bool(np.all(dt > 0)),
            'interval_cv_ok': cv <= th['max_interval_cv'],
            'no_long_gaps': float(dt.max()) <= th['max_gap_factor'] * med,
            'goal_constant': float(np.ptp(g)) == 0.0,
            'joint_was_moved': float(np.ptp(q)) >= th['min_present_span_ticks'],
            'per_sample_step_ok': float(np.max(np.abs(dq))) <= th['max_step_ticks'],
            'hand_speed_ok': p99 <= th['max_hand_speed_deg_s_p99'],
            'enough_rest_for_noise': rest_s >= th['min_stationary_s'],
            'in_encoder_range': bool(np.all((q >= 0) & (q <= 4095))),
            'clock_drift_ok': bool(np.isfinite(drift) and drift <= th['max_clock_drift_frac']),
        })
        rep.update({
            'duration_s': float(t[-1] - t[0]),
            'interval_ms': {'median': med * 1000, 'cv': cv, 'p95': float(np.percentile(dt, 95)) * 1000,
                            'max': float(dt.max()) * 1000},
            'present_span_ticks': float(np.ptp(q)), 'present_span_deg_encoder_scale': float(np.ptp(q)) * TICK_DEG,
            'goal_span_ticks': float(np.ptp(g)), 'max_step_ticks': float(np.max(np.abs(dq))),
            'hand_speed_p99_deg_s': p99, 'device_vs_host_clock_drift_frac': float(drift),
            'rest_total_s': rest_s, 'rest_noise_sd_ticks': noise_sd,
            'rest_noise_sd_deg': noise_sd * TICK_DEG if np.isfinite(noise_sd) else np.nan,
            'rest_integer_fraction': frac_int, 'rest_distinct_levels': levels,
            'velocity_raw_nonzero_fraction': float(np.mean(ok.present_velocity_raw.astype(float) != 0))
            if 'present_velocity_raw' in ok else np.nan,
        })
        if np.isfinite(noise_sd) and noise_sd == 0.0:
            warnings.append('rest noise SD is exactly 0 ticks: quantisation dominates; the 0.7-tick '
                            'synthetic noise assumption is NOT confirmed by this capture')
    else:
        checks['time_strictly_increasing'] = False
    if rep['synthetic_input']:
        warnings.append('SYNTHETIC test fixture: a pass says nothing about the robot')
    rep['checks'] = checks
    rep['warnings'] = warnings
    rep['qc_pass'] = all(checks.values())
    rep['failed_checks'] = [k for k, v in checks.items() if not v]
    rep['amendment_2026_12_11'] = _amended_verdict(checks, ok, side)
    return rep


AMENDMENT_NOTE = (
    "Added 2026-12-11 after the first REAL joint-finding capture (110048) and BEFORE the 20 s clean "
    "capture. With Torque Enable read 0 at start, at 60 mid-run checks and at end, the 2XL430 reported "
    "Goal Position == Present Position at every sample, so 'goal_constant' encodes a false hardware "
    "assumption. The original qc_pass is kept unchanged and must be reported alongside this one.")


def _amended_verdict(checks: dict, ok: pd.DataFrame, side: dict | None) -> dict:
    """Pre-declared replacement for 'goal_constant' (does not modify the original verdict)."""
    am = {k: v for k, v in checks.items() if k != 'goal_constant'}
    if len(ok):
        g = ok.goal_position_raw.astype(float).to_numpy()
        q = ok.present_position_raw.astype(float).to_numpy()
        am['goal_mirrors_present_every_sample'] = bool(np.all(g == q))
    else:
        am['goal_mirrors_present_every_sample'] = False
    if side and 'mid_run_torque_checks' in side:
        am['mid_run_torque_checks_clean'] = bool(side.get('mid_run_torque_checks', 0) > 0
                                                 and side.get('mid_run_torque_check_failures', 1) == 0)
    return {'note': AMENDMENT_NOTE, 'checks': am, 'qc_pass_amended': all(am.values()),
            'failed_checks': [k for k, v in am.items() if not v]}
