"""ID 3 (Phase 4) configuration, plans and runner: offline tests with a FAKE servo (SYNTHETIC; no hardware)."""
from __future__ import annotations

import ast
import dataclasses
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.axis3_config import (AXIS3_HOME, STAGE_ORDER, Gate2ConfigAxis3, axis3_plans,  # noqa: E402
                                   check_plan)
from maxe1lab.gate2_control import Gate2Config, Gate2Refused, SafeWriter, WriteNotAllowed  # noqa: E402

SCRIPT = ROOT / "hardware_write_approved" / "maxe1_axis3_single_joint.py"


def test_default_config_validates_and_frozen_id1_config_still_refuses_id3():
    Gate2ConfigAxis3().validate()
    with pytest.raises(Gate2Refused):
        Gate2Config(axis_id=3, band_lo=2300, band_hi=2950, other_ids=(1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12)).validate()


@pytest.mark.parametrize("change", [dict(axis_id=1), dict(band_lo=2200), dict(band_hi=3500), dict(band_lo=2300, band_hi=3000),
                                    dict(goal_pwm=300), dict(profile_velocity=31),
                                    dict(other_ids=tuple(range(1, 13))), dict(other_ids=(1, 2))])
def test_config_refuses_unsafe_changes(change):
    with pytest.raises(Gate2Refused):
        dataclasses.replace(Gate2ConfigAxis3(), **change).validate()


def test_safe_writer_only_id3_and_band():
    log = []
    w = SafeWriter(lambda *a: (log.append(a) or (True, None, 0)), Gate2ConfigAxis3())
    w.write(3, 116, 2600)
    for args in ((1, 116, 1500), (3, 116, 2299), (3, 116, 2951), (3, 11, 3), (3, 64, 2)):
        with pytest.raises(WriteNotAllowed):
            w.write(*args)
    assert log == [(3, 116, 4, 2600)]


@pytest.mark.parametrize("stage", STAGE_ORDER)
@pytest.mark.parametrize("start", [AXIS3_HOME - 40, AXIS3_HOME, AXIS3_HOME + 40])
def test_every_stage_stays_in_band_from_the_whole_start_window(stage, start):
    assert check_plan(stage, start)["pass"]


def test_start_outside_window_fails_check():
    assert not check_plan("A3_hold5", AXIS3_HOME + 41)["pass"]
    assert not check_plan("A3_hold5", 2162)["pass"]


def test_first_motion_is_backward_plus_and_small():
    p = axis3_plans()["A3_step30"]
    assert p.offset(1.5) == 30 and max(abs(p.offset(t / 100)) for t in range(int(p.duration_s * 100))) == 30


class FakeAxis3Bus:
    """SYNTHETIC TEST FIXTURE: first-order servo at ID 3, other IDs idle, CM-550 at ID 200."""

    def __init__(self, present=AXIS3_HOME):
        from maxe1lab.dxl_snapshot import encode_block
        self.encode = encode_block
        self.mem = {(200, 21): 2, (200, 89): 117, (3, 10): 0, (3, 11): 3, (3, 64): 0, (3, 70): 0,
                    (3, 100): 885, (3, 108): 0, (3, 112): 0}
        for i in (1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12):
            self.mem[(i, 64)] = 0
        self.present, self.goal, self.t, self.writes = float(present), present, 0.0, []

    def read(self, i, addr, size):
        if i == 3 and addr == 116:
            return self.goal, None, 0
        return self.mem.get((i, addr), 0), None, 0

    def read_block(self, i):
        assert i == 3
        if self.mem[(3, 64)] == 0:
            self.goal = int(round(self.present))
        else:
            self.present += 0.5 * (self.goal - self.present)
        p = int(round(self.present))
        return self.encode({"goal_position_raw": self.goal, "present_position_raw": p,
                            "position_trajectory_raw": self.goal if self.mem[(3, 64)] else p, "temperature_raw": 30,
                            "voltage_raw": 117, "realtime_tick_ms": int(self.t * 1000) % 32768}), None, 0

    def raw_write(self, i, addr, size, value):
        self.writes.append((i, addr, value))
        if addr == 116:
            self.goal = value
        self.mem[(i, addr)] = value
        return True, None, 0


@pytest.mark.parametrize("stage", STAGE_ORDER)
def test_fake_servo_run_completes_and_turns_torque_off(stage):
    from maxe1lab.gate2_control import run
    bus, rows, clk = FakeAxis3Bus(), [], {"t": 0.0}

    def sleep(d):
        clk["t"] += d
        bus.t = clk["t"]
    s = run(bus.read, bus.read_block, bus.raw_write, rows.append, Gate2ConfigAxis3(), axis3_plans()[stage],
            clock=lambda: clk["t"], sleep=sleep, wall=lambda: "T")
    assert s["stop_reason"] == "plan_completed" and s["torque_off"]["confirmed_off"] is True
    assert bus.mem[(3, 64)] == 0
    assert {i for i, _, _ in bus.writes} == {3}
    assert all(2300 <= v <= 2950 for i, a, v in bus.writes if a == 116)


def test_fake_servo_refuses_when_another_id_has_torque_on():
    from maxe1lab.gate2_control import run
    bus = FakeAxis3Bus()
    bus.mem[(1, 64)] = 1
    s = run(bus.read, bus.read_block, bus.raw_write, lambda r: None, Gate2ConfigAxis3(), axis3_plans()["A3_hold5"],
            clock=lambda: 0.0, sleep=lambda d: None, wall=lambda: "T")
    assert s["stop_reason"] == "preflight_failed_no_write" and bus.writes == []


def test_script_refuses_without_phrase_and_dry_run_passes():
    r = subprocess.run([sys.executable, str(SCRIPT), "--stage", "A3_hold5", "--port", "COM_DOES_NOT_EXIST"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout
    r = subprocess.run([sys.executable, str(SCRIPT), "--stage", "A3_R_sine110", "--dry-run", "--start", "2640"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and '"pass": true' in r.stdout


def test_script_writes_nothing_the_gate2_script_does_not():
    def names(f):
        tree = ast.parse((ROOT / "hardware_write_approved" / f).read_text(encoding="utf-8"))
        return {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and "write" in n.func.attr.lower() and n.func.attr not in ("write_text", "writerow", "writeheader")}
    assert names("maxe1_axis3_single_joint.py") <= names("maxe1_gate2_single_joint.py")
    src = SCRIPT.read_text(encoding="utf-8")
    assert "Gate2ConfigAxis3()" in src and "run(read, read_block, raw_write" in src
