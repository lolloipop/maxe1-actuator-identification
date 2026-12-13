"""Gate 1a QC on SYNTHETIC TEST FIXTURES only (generated in a temp dir; never under data/real)."""
from __future__ import annotations

import csv
import json

import numpy as np

from maxe1lab.dxl_snapshot import SNAPSHOT_COLUMNS
from maxe1lab.gate1a_qc import LABEL, qc_passive_capture


def _write(tmp_path, *, torque=(0, 0), speed_scale=1.0, goal_moves=False, rest=True, n=400, noise=0.0,
           name='gate1a_axis1_SYNTHETIC_TEST_FIXTURE.csv', sidecar=True):
    rng = np.random.default_rng(1)
    t = np.arange(n) * 0.05
    # rest 3 s, slow +/-150 tick sweep, rest 3 s
    q = 2048 + np.where((t > 3) & (t < t[-1] - 3), 150 * np.sin(2 * np.pi * speed_scale / 7.0 * (t - 3)), 0.0)
    if not rest:
        q = 2048 + 150 * np.sin(2 * np.pi * 0.2 * t)
    q = np.round(q + rng.normal(0, noise, n))
    p = tmp_path / name
    with p.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=SNAPSHOT_COLUMNS)
        w.writeheader()
        for i in range(n):
            row = {c: '' for c in SNAPSHOT_COLUMNS}
            row.update({'sample_index': i, 'elapsed_s': f'{t[i]:.4f}', 'axis_id': 1, 'status': 'ok',
                        'tick_unwrapped_ms': int(1000 * t[i]) + 5,
                        'goal_position_raw': 1503 + (i if goal_moves else 0),
                        'present_position_raw': int(q[i]), 'present_velocity_raw': 0})
            w.writerow(row)
    if sidecar:
        p.with_suffix('.summary.json').write_text(json.dumps(
            {'torque_enable_start': torque[0], 'torque_enable_end': torque[1], 'instructions_sent': 'READ only'}))
    return p


def test_good_passive_fixture_passes(tmp_path):
    r = qc_passive_capture(_write(tmp_path))
    assert r['label'] == LABEL and 'NOT an actuator response' in r['use_limit']
    assert r['qc_pass'], r['failed_checks']
    assert r['synthetic_input'] and any('SYNTHETIC' in w for w in r['warnings'])
    assert r['rest_noise_sd_ticks'] == 0.0


def test_torque_not_off_fails(tmp_path):
    r = qc_passive_capture(_write(tmp_path, torque=(0, 1)))
    assert not r['qc_pass'] and 'torque_off_start_and_end' in r['failed_checks']


def test_missing_sidecar_fails(tmp_path):
    r = qc_passive_capture(_write(tmp_path, sidecar=False))
    assert {'sidecar_present', 'torque_off_start_and_end'} <= set(r['failed_checks'])


def test_fast_hand_motion_flagged(tmp_path):
    r = qc_passive_capture(_write(tmp_path, speed_scale=12.0))
    assert 'hand_speed_ok' in r['failed_checks']


def test_goal_change_and_no_rest_flagged(tmp_path):
    r = qc_passive_capture(_write(tmp_path, goal_moves=True, rest=False))
    assert {'goal_constant', 'enough_rest_for_noise'} <= set(r['failed_checks'])


def test_rest_noise_estimated(tmp_path):
    r = qc_passive_capture(_write(tmp_path, noise=0.6))
    assert np.isfinite(r['rest_noise_sd_ticks'])


def test_amendment_keeps_original_verdict_and_replaces_goal_constant(tmp_path):
    """SYNTHETIC: goal mirrors present (as the real 2XL430 did with torque off on 2026-12-11)."""
    import json as _json
    import numpy as _np
    from maxe1lab.dxl_snapshot import SNAPSHOT_COLUMNS
    from maxe1lab.gate1a_qc import qc_passive_capture
    t = _np.arange(0, 20, 0.05)
    q = _np.round(2000 + 80 * _np.clip(_np.sin(2 * _np.pi * 0.2 * t), -0.5, 0.5)).astype(int)
    q[t < 4] = 2000
    p = tmp_path / "gate1a_axis1_SYNTHETIC_mirror.csv"
    import csv as _csv
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        w = _csv.DictWriter(f, fieldnames=SNAPSHOT_COLUMNS)
        w.writeheader()
        for i, (ti, qi) in enumerate(zip(t, q)):
            row = {c: 0 for c in SNAPSHOT_COLUMNS}
            row.update(sample_index=i, elapsed_s=f"{ti:.4f}", wall_time="", axis_id=1, status="ok",
                       detail="", tick_unwrapped_ms=int(round(ti * 1000)), goal_position_raw=qi,
                       present_position_raw=qi, position_trajectory_raw=qi)
            w.writerow(row)
    p.with_suffix(".summary.json").write_text(_json.dumps(
        {"torque_enable_start": 0, "torque_enable_end": 0, "instructions_sent": "READ only"}), encoding="utf-8")
    rep = qc_passive_capture(p)
    assert rep["qc_pass"] is False and "goal_constant" in rep["failed_checks"]
    am = rep["amendment_2026_12_11"]
    assert "goal_constant" not in am["checks"] and am["checks"]["goal_mirrors_present_every_sample"]
    assert am["qc_pass_amended"] is True, am["failed_checks"]
