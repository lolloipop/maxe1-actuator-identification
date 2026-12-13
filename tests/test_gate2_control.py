"""Offline tests for Gate 2 logic with a SYNTHETIC fake servo bus (no port, no robot)."""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maxe1lab.dxl_snapshot import encode_block  # noqa: E402
from maxe1lab.gate2_control import (A_GOAL_POS, A_TORQUE, HARD_CAPS, Gate2Config, Gate2Refused,  # noqa: E402
                                    SafeWriter, WriteNotAllowed, hold_plan, pool_plan, preflight, run,
                                    step_plan)


class FakeServoBus:
    """SYNTHETIC TEST FIXTURE: first-order servo for ID 1, other IDs idle, CM-550 at ID 200."""

    def __init__(self, present=1500, **kw):
        self.t = 0.0
        self.mem = {(200, 21): 2, (200, 89): 114, (1, 10): 0, (1, 11): 3, (1, 64): 0, (1, 70): 0,
                    (1, 100): 885, (1, 108): 0, (1, 112): 0}
        for i in range(2, 13):
            self.mem[(i, 64)] = 0
        self.present = float(present)
        self.goal = present
        self.temp, self.volt = 30, 114
        self.writes = []
        self.block_fail_from = kw.get("block_fail_from")
        self.alert_from = kw.get("alert_from")
        self.stuck = kw.get("stuck", False)
        self.torque_off_ignored = kw.get("torque_off_ignored", 0)
        self.n_block = 0

    # bus API
    def read(self, i, addr, size):
        if i == 1 and addr == A_GOAL_POS:
            return self.goal, None, 0
        return self.mem.get((i, addr), 0), None, 0

    def read_block(self, i):
        self.n_block += 1
        if self.block_fail_from and self.n_block >= self.block_fail_from:
            return None, "[TxRxResult] There is no status packet!", 0
        alert = 0x80 if (self.alert_from and self.n_block >= self.alert_from) else 0
        if self.mem[(1, 64)] == 0:
            self.goal = int(round(self.present))       # REAL observation: goal mirrors present when torque off
        elif not self.stuck:
            self.present += 0.5 * (self.goal - self.present)
        p = int(round(self.present))
        traj = self.goal if self.mem[(1, 64)] else p
        return encode_block({"goal_position_raw": self.goal, "present_position_raw": p,
                             "position_trajectory_raw": traj, "temperature_raw": self.temp,
                             "voltage_raw": self.volt, "realtime_tick_ms": int(self.t * 1000) % 32768}), None, alert

    def raw_write(self, i, addr, size, value):
        self.writes.append((i, addr, value))
        if addr == A_TORQUE and value == 0 and self.torque_off_ignored > 0:
            self.torque_off_ignored -= 1
            return True, None, 0
        if addr == A_GOAL_POS:
            self.goal = value
        self.mem[(i, addr)] = value
        return True, None, 0


def _run(bus, plan, cfg=None):
    rows = []
    clk = {"t": 0.0}

    def clock():
        return clk["t"]

    def sleep(d):
        clk["t"] += d
        bus.t = clk["t"]
    s = run(bus.read, bus.read_block, bus.raw_write, rows.append, cfg or Gate2Config(), plan,
            clock=clock, sleep=sleep, wall=lambda: "T")
    return s, rows


def test_hold_completes_and_torque_is_turned_off():
    bus = FakeServoBus(1500)
    s, rows = _run(bus, hold_plan(5.0))
    assert s["stop_reason"] == "plan_completed" and s["torque_off"]["confirmed_off"] is True
    assert bus.mem[(1, 64)] == 0 and len(rows) >= 90
    assert {(i, a) for i, a, _ in bus.writes} <= {(1, 64), (1, 100), (1, 108), (1, 112), (1, 116)}
    assert all(int(r["commanded_goal_raw"]) == 1500 for r in rows)


def test_step_plan_moves_back_by_30_and_returns():
    bus = FakeServoBus(1500)
    s, rows = _run(bus, step_plan(30, 3, -1))
    cmds = {int(r["commanded_goal_raw"]) for r in rows}
    assert cmds == {1500, 1470} and s["stop_reason"] == "plan_completed"
    assert min(int(r["present_position_raw"]) for r in rows) <= 1472


@pytest.mark.parametrize("family", ["step", "sine", "triangle", "pulse"])
def test_pool_plans_stay_within_amplitude(family):
    p = pool_plan(family, 160, -1)
    assert p.max_abs_offset() <= 160 + 1e-9 and p.duration_s <= HARD_CAPS["duration_max_s"]


def test_preflight_failure_writes_nothing():
    for patch in ({(200, 21): 0}, {(1, 11): 1}, {(1, 10): 0x08}, {(1, 64): 1}, {(1, 70): 4},
                  {(5, 64): 1}, {(200, 89): 105}):
        bus = FakeServoBus(1500)
        bus.mem.update(patch)
        s, rows = _run(bus, hold_plan(5.0))
        assert s["stop_reason"] == "preflight_failed_no_write", patch
        assert bus.writes == [] and rows == []


def test_start_position_must_leave_room_for_plan():
    bus = FakeServoBus(1200)            # band 1150..1800, plan needs 160 ticks each side
    s, _ = _run(bus, pool_plan("sine", 160, -1))
    assert s["stop_reason"] == "preflight_failed_no_write"
    assert "start_leaves_room_for_plan" in s["preflight"]["failed"] and bus.writes == []


@pytest.mark.parametrize("kw,reason", [({"block_fail_from": 10}, "comm_failures"),
                                       ({"alert_from": 10}, "hardware_alert"),
                                       ({"stuck": True}, "tracking_error")])
def test_abort_paths_turn_torque_off(kw, reason):
    bus = FakeServoBus(1500, **kw)
    plan = pool_plan("step", 160, -1) if reason == "tracking_error" else hold_plan(5.0)
    s, _ = _run(bus, plan)
    assert s["stop_reason"] == reason
    assert s["torque_off"]["confirmed_off"] is True and bus.mem[(1, 64)] == 0


def test_torque_off_is_retried_and_failure_is_reported():
    bus = FakeServoBus(1500, torque_off_ignored=2)
    s, _ = _run(bus, hold_plan(1.0))
    assert s["torque_off"] == {"attempts": 3, "confirmed_off": True}
    bus = FakeServoBus(1500, torque_off_ignored=5)
    s, _ = _run(bus, hold_plan(1.0))
    assert s["torque_off"]["confirmed_off"] is False


def test_operator_interrupt_turns_torque_off():
    bus = FakeServoBus(1500)
    calls = {"n": 0}
    orig = bus.read_block

    def rb(i):
        calls["n"] += 1
        if calls["n"] == 20:
            raise KeyboardInterrupt
        return orig(i)
    bus.read_block = rb
    s, _ = _run(bus, hold_plan(5.0))
    assert s["stop_reason"] == "operator_interrupt" and bus.mem[(1, 64)] == 0


def test_safe_writer_rejects_everything_outside_allow_list():
    cfg = Gate2Config()
    w = SafeWriter(lambda *a: (True, None, 0), cfg)
    for args in [(2, 64, 1), (200, 21, 2), (1, 11, 3), (1, 7, 5), (1, 116, 1100), (1, 116, 1900),
                 (1, 100, 400), (1, 112, 0), (1, 112, 61), (1, 64, 2), (1, 98, 10)]:
        with pytest.raises(WriteNotAllowed):
            w.write(*args)
    w.write(1, 116, 1500)
    w.write(1, 64, 1)


def test_config_hard_caps():
    for kw in [{"axis_id": 2}, {"band_lo": 900}, {"band_hi": 2000}, {"goal_pwm": 400},
               {"profile_velocity": 0}, {"profile_velocity": 100}, {"interval_s": 0.01}]:
        with pytest.raises(Gate2Refused):
            Gate2Config(**kw).validate()


def test_preflight_reads_only():
    bus = FakeServoBus(1500)
    pre = preflight(bus.read, bus.read_block, Gate2Config(), step_plan())
    assert pre["pass"] and bus.writes == []


def test_hardware_scripts_refuse_without_exact_phrase():
    p = ROOT / "hardware_write_approved" / "maxe1_gate2_single_joint.py"
    for extra in (["--stage", "hold"], ["--stage", "hold", "--approve", "yes"],
                  ["--stage", "step", "--approve", "G2-1-HOLD-ID1"],
                  ["--stage", "pool", "--family", "sine", "--amplitude", "160", "--approve", "G2-3-SINE-60-ID1"]):
        r = subprocess.run([sys.executable, str(p), "--port", "COM_DOES_NOT_EXIST", *extra],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and "Refusing" in r.stdout, extra
    q = ROOT / "hardware_readonly" / "maxe1_gate2_preflight_readonly.py"
    r = subprocess.run([sys.executable, str(q), "--port", "COM_DOES_NOT_EXIST"], capture_output=True,
                       text=True, timeout=60)
    assert r.returncode == 3


def test_sdk_writes_only_inside_raw_write():
    src = (ROOT / "hardware_write_approved" / "maxe1_gate2_single_joint.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    fn = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "raw_write"]
    assert len(fn) == 1
    assert src.count("write1ByteTxRx") == 1 and src.count("write2ByteTxRx") == 1 and src.count("write4ByteTxRx") == 1
    assert "reboot" not in src.lower().replace("no reboot", "") and "broadcast" not in src.lower().replace("no broadcast", "")
