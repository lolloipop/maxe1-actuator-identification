"""Tests of the offline feed-forward compensation helpers (synthetic inputs only).  Written 2026-12-12 by Claude Code (AI)."""
import numpy as np

from maxe1lab import compensation as C
from maxe1lab.m2_asym import rollout_asym
from maxe1lab.models import rollout

TH_M2 = [0.02, 1, 1.3125, 471.0]
TH_M2B = [0.02, 1, 2.03, 2.03, 467.6, 3.54]


def staircase(dt=0.05):
    t = np.arange(0, 12, dt)
    r = np.full(len(t), 1500.0)
    r[(t >= 2) & (t < 5)] = 1450
    r[(t >= 5) & (t < 8)] = 1550
    r[t >= 8] = 1500
    return t, r


def test_m2_as_asym_matches_models_rollout():
    t, r = staircase()
    a = rollout_asym(t, r, 1500.0, C.m2_as_asym(TH_M2))
    b = rollout(t, r, 1500.0, 'M2', TH_M2)
    assert np.allclose(a, b)


def test_direction_ff_uses_last_target_change():
    t, r = staircase()
    u = C.direction_ff(r, c_up=0.5, c_down=7.5)
    assert u[0] == 1500.0                                 # before any change: no offset
    assert np.allclose(u[(t > 2.1) & (t < 5)], 1450 - 7.5)  # after a down move
    assert np.allclose(u[(t > 5.1) & (t < 8)], 1550 - 0.5)  # after an up move
    assert np.allclose(u[t > 8.1], 1500 - 7.5)


def test_preview_advances_by_n_samples_and_keeps_values():
    r = np.array([0., 0., 1., 2., 3.])
    assert np.array_equal(C.preview(r, 2), [1., 2., 3., 3., 3.])
    assert np.array_equal(C.preview(r, 0), r)


def test_model_inverse_reduces_error_and_respects_limits():
    t, r = staircase()
    raw = rollout_asym(t, r, 1500.0, TH_M2B)
    u = C.model_inverse(t, r, 1500.0, TH_M2B, max_dev=10.0, band=(1440.0, 1560.0))
    inv = rollout_asym(t, u, 1500.0, TH_M2B)
    # steps: the rate-limited transition cannot be removed by a bounded command change, so only a moderate
    # reduction of the whole-trajectory error is expected; the settling error itself should vanish on the model
    assert np.mean((inv - r) ** 2) < 0.9 * np.mean((raw - r) ** 2)
    assert C.tracking_metrics(t, inv, r).hold_abs_mean_ticks < 0.5 < C.tracking_metrics(t, raw, r).hold_abs_mean_ticks
    assert np.max(np.abs(u - r)) <= 10.0 + 1e-9
    assert u.min() >= 1440.0 and u.max() <= 1560.0


def test_tracking_metrics_hold_error_and_overshoot():
    t, r = staircase()
    y = r.copy()
    seg = (t >= 5) & (t < 8)
    y[seg] = 1553.0                       # 3 ticks beyond the target after an UP move -> overshoot 3
    m = C.tracking_metrics(t, y, r, t0=0.0)
    assert m.hold_n == 3
    assert abs(m.overshoot_max_ticks - 3.0) < 1e-9
    assert abs(m.hold_abs_mean_ticks - 1.0) < 1e-9


def test_safety_report_flags_band_and_counts_reversals():
    t, r = staircase()
    u = C.direction_ff(r, 0.3, 7.5)
    s = C.safety_report(t, u, r, (1400.0, 1600.0), 469.0)
    assert s['inside_band'] and s['extra_reversals'] == 0 and abs(s['max_abs_dev_ticks'] - 7.5) < 1e-9
    s2 = C.safety_report(t, u, r, (1445.0, 1600.0), 469.0)
    assert not s2['inside_band']
