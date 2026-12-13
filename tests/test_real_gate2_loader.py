"""load_gate2_trial on SYNTHETIC Gate 2 fixtures only (no real data is read here)."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.gate2_control import GATE2_COLUMNS  # noqa: E402
from maxe1lab.real_trials import load_gate2_trial  # noqa: E402


def _fixture(tmp_path, *, stop="plan_completed", off=True, fail_every=0, jitter=0.0):
    p = tmp_path / "gate2_SYNTHETIC_FIXTURE.csv"
    rng = np.random.default_rng(0)
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
        w.writeheader()
        t = 0.0
        for i in range(84):
            row = {c: "" for c in GATE2_COLUMNS}
            u = 1500 - (60 if 20 <= i < 50 else 0)
            row.update(sample_index=i, elapsed_s=f"{t:.4f}", axis_id=1, commanded_goal_raw=u,
                       goal_position_raw=9999, present_position_raw=u + 3, status="ok")
            if fail_every and i % fail_every == 0:
                row["status"] = "read_failed"
            w.writerow(row)
            t += 0.05 + jitter * rng.standard_normal()
    p.with_suffix(".summary.json").write_text(json.dumps({
        "stop_reason": stop, "torque_off": {"confirmed_off": off},
        "plan": {"stage": "G2-3", "name": "step_amp60_dir-1"},
        "config": {"goal_pwm": 265, "profile_velocity": 30, "profile_accel": 0}}), encoding="utf-8")
    return p


def test_uses_commanded_value_not_goal_register(tmp_path):
    tr = load_gate2_trial(_fixture(tmp_path))
    assert tr["u"].min() == 1440 and tr["u"].max() == 1500 and 9999 not in tr["u"]
    assert tr["label"] == "REAL_HARDWARE_COMMANDED_SINGLE_JOINT" and tr["t"][0] == 0.0
    assert tr["limits"]["profile_velocity"] == 30 and tr["id"] == "step_amp60_dir-1"


@pytest.mark.parametrize("kw", [{"stop": "tracking_error"}, {"off": False}, {"fail_every": 10},
                                {"jitter": 0.03}])
def test_preregistered_exclusions(tmp_path, kw):
    with pytest.raises(ValueError):
        load_gate2_trial(_fixture(tmp_path, **kw))
