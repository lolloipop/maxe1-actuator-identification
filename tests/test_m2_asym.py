"""m2_asym (EXPLORATORY) on SYNTHETIC data only."""
from __future__ import annotations

import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.m2_asym import fit_asym, rollout_asym  # noqa: E402
from maxe1lab.models import rollout  # noqa: E402
from maxe1lab.synthetic import command  # noqa: E402


def _t(n=90, seed=0):
    rng = np.random.default_rng(seed)
    return np.cumsum(np.r_[0.0, 0.047 + 0.004 * rng.standard_normal(n - 1)])


def test_symmetric_case_equals_frozen_m2():
    t = _t()
    u = command(t, "sine", 160, 1500.0)
    for th in ([0.08, 1, 3.0, 469.0], [0.3, 0, 0.0, 5000.0], [0.02, 3, 10.0, 200.0]):
        a = rollout_asym(t, u, 1490.0, [th[0], th[1], th[2], th[2], th[3], 0.0])
        assert np.allclose(a, rollout(t, u, 1490.0, "M2", th))


def test_asymmetric_deadzone_gives_direction_dependent_steady_state():
    t = _t(120)
    u = np.where((t > 1) & (t < 3), 1400.0, 1500.0)          # down, then back up
    y = rollout_asym(t, u, 1500.0, [0.05, 0, 1.0, 7.0, 469.0, 0.0])
    assert abs((y[np.searchsorted(t, 2.9)] - 1400) - 7.0) < 0.5    # stays 7 above after moving down
    assert abs((y[-1] - 1500) + 1.0) < 0.5                         # stays 1 below after moving up


def test_fit_recovers_synthetic_asymmetry():
    true = [0.06, 1, 1.0, 7.0, 469.0, 0.0]
    trials = []
    for i, (fam, amp) in enumerate([("step", 110), ("pulse", 160), ("sine", 60)]):
        t = _t(90, i)
        u = command(t, fam, -amp, 1500.0)
        q = rollout_asym(t, u, 1500.0, true) + 0.3 * np.random.default_rng(i).standard_normal(len(t))
        trials.append({"t": t, "u": u, "q": q})
    f = fit_asym(trials, "M2a", starts=[[math.log(0.1), 3.0, 3.0, math.log(500.0)]], delays=(0, 1, 2))
    assert f.theta[1] == 1 and abs(f.theta[3] - 7.0) < 1.5 and abs(f.theta[2] - 1.0) < 1.5
    assert abs(f.theta[4] - 469) / 469 < 0.1 and f.sigma < 0.5
