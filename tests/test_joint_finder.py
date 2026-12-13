"""Offline tests for the Gate 1a joint finder (synthetic inputs only; no port is opened)."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from maxe1lab.dxl_snapshot import encode_block, poll_snapshots  # noqa: E402
from maxe1lab.joint_finder import (MotionDetector, TorqueNotOff, TorqueUnconfirmed,  # noqa: E402
                                   guarded_reader)

DT = 0.05


def feed(det: MotionDetector, values):
    return [det.update(i * DT, v) for i, v in enumerate(values)]


def test_static_noise_gives_no_event():
    det = MotionDetector()
    out = feed(det, [1503, 1504, 1503, 1502, 1503] * 40)
    assert all(e is None for e in out)
    s = det.summary()
    assert s["motion_detected"] is False and s["present_range_ticks"] == 2


def test_slow_ramp_triggers_exactly_one_event_with_direction():
    det = MotionDetector()
    vals = [1500] * 20 + [1500 + 3 * k for k in range(40)] + [1617] * 10
    out = feed(det, vals)
    events = [e for e in out if e is not None]
    assert len(events) == 1
    assert events[0].direction == "increase" and events[0].delta_ticks >= 20


def test_two_episodes_separated_by_rest_and_decrease_direction():
    det = MotionDetector()
    vals = [2000] * 20 + [2000 - 5 * k for k in range(20)] + [1905] * 40 + [1905 + 5 * k for k in range(20)]
    feed(det, vals)
    s = det.summary()
    assert s["n_motion_episodes"] == 2
    assert s["first_motion_direction"] == "decrease"
    assert s["events"][1]["direction"] == "increase"


def test_continuous_back_and_forth_is_one_episode():
    det = MotionDetector()
    wave = [1500 + (k % 20) * 4 if (k // 20) % 2 == 0 else 1576 - (k % 20) * 4 for k in range(120)]
    feed(det, wave)
    assert det.summary()["n_motion_episodes"] == 1


def test_detector_rejects_bad_parameters():
    with pytest.raises(ValueError):
        MotionDetector(threshold_ticks=0)


def _block_reader():
    blk = encode_block({"goal_position_raw": 1503, "present_position_raw": 1503, "realtime_tick_ms": 0})
    return lambda: (blk, None)


def test_guard_checks_torque_every_n_and_passes_when_zero():
    calls = []

    def torque():
        calls.append(1)
        return 0, ""

    st: dict = {}
    r = guarded_reader(_block_reader(), torque, every=5, stats=st)
    for _ in range(23):
        data, err = r()
        assert err is None and data is not None
    assert len(calls) == 4 and st["torque_checks"] == 4 and st["torque_check_failures"] == 0


def test_guard_raises_when_torque_turns_on():
    seq = iter([0, 1])
    r = guarded_reader(_block_reader(), lambda: (next(seq), ""), every=2)
    r(); r(); r()
    with pytest.raises(TorqueNotOff):
        r()


def test_guard_raises_after_consecutive_failed_checks_only():
    seq = iter([None, 0, None, None, None])
    r = guarded_reader(_block_reader(), lambda: (next(seq), "no status packet"), every=1,
                       max_check_failures=3)
    for _ in range(4):
        r()
    with pytest.raises(TorqueUnconfirmed):
        r()


def test_torque_stop_keeps_rows_already_written():
    """Integration with the unchanged poll_snapshots loop using a fake clock."""
    now = [0.0]
    seq = iter([0, 0, 1])
    r = guarded_reader(_block_reader(), lambda: (next(seq), ""), every=5)
    rows = []
    with pytest.raises(TorqueNotOff):
        poll_snapshots(r, rows.append, axis_id=1, seconds=10, interval_s=DT,
                       clock=lambda: now[0], sleep=lambda d: now.__setitem__(0, now[0] + d))
    assert len(rows) == 14 and all(row["status"] == "ok" for row in rows)


def test_script_refuses_without_confirmation_flag():
    r = subprocess.run([sys.executable, str(ROOT / "hardware_readonly" / "maxe1_joint_finder_readonly.py"),
                        "--port", "COM_DOES_NOT_EXIST"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout


def test_jointfind_csv_name_does_not_match_qc_glob():
    src = (ROOT / "hardware_readonly" / "maxe1_joint_finder_readonly.py").read_text(encoding="utf-8")
    assert 'f"gate1a_jointfind_axis{a.id}_' in src
    assert Path("gate1a_jointfind_axis1_20261211_000000_REAL_HARDWARE_UNREVIEWED.csv").match(
        "gate1a_axis1_*_REAL_HARDWARE_UNREVIEWED.csv") is False


FAKE_SDK = '''
"""SYNTHETIC TEST FIXTURE: fake dynamixel_sdk with READ functions only (no serial port)."""
import os
COMM_SUCCESS = 0
_n = {"blk": 0, "tq": 0}
TORQUE_ON_AT = int(os.environ.get("FAKE_TORQUE_ON_AT", "0"))
class PortHandler:
    def __init__(self, name): self.name = name
    def openPort(self): return True
    def setBaudRate(self, b): return True
    def closePort(self): pass
class PacketHandler:
    def __init__(self, v): pass
    def getTxRxResult(self, r): return "ok" if r == 0 else "fail"
    def getRxPacketError(self, e): return ""
    def read1ByteTxRx(self, port, i, addr):
        _n["tq"] += 1
        on = TORQUE_ON_AT and _n["tq"] >= TORQUE_ON_AT
        return (1 if on else 0), 0, 0
    def readTxRx(self, port, i, addr, length):
        k = _n["blk"]; _n["blk"] += 1
        p = 1500 + (4 * (k - 10) if k > 10 else 0)
        b = [0] * 31
        for off, v, s in ((0, 1500, 4), (16, p, 4), (4, (k * 50) % 32768, 2)):
            for j in range(s): b[off + j] = (v >> (8 * j)) & 0xFF
        return b, 0, 0
'''


def _run_with_fake_sdk(tmp_path, extra_env=None):
    import json
    import os
    sdk = tmp_path / "fake_sdk" / "dynamixel_sdk"
    sdk.mkdir(parents=True)
    (sdk / "__init__.py").write_text(FAKE_SDK, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(sdk.parent), PYTHONIOENCODING="utf-8", **(extra_env or {}))
    out = tmp_path / "out"
    r = subprocess.run([sys.executable, str(ROOT / "hardware_readonly" / "maxe1_joint_finder_readonly.py"),
                        "--port", "FAKE", "--seconds", "2", "--out-dir", str(out), "--no-prompt",
                        "--i-confirm-approved-session"], capture_output=True, text=True, timeout=60,
                       env=env, encoding="utf-8")
    sums = list(out.glob("gate1a_jointfind_axis1_*_REAL_HARDWARE_UNREVIEWED.summary.json"))
    return r, (json.loads(sums[0].read_text(encoding="utf-8")) if sums else None)


def test_end_to_end_with_fake_sdk_detects_motion(tmp_path):
    r, s = _run_with_fake_sdk(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "움직임 감지" in r.stdout
    assert s["instructions_sent"] == "READ only" and s["purpose"] == "joint_finding"
    assert s["torque_enable_start"] == 0 and s["torque_enable_end"] == 0
    assert s["auto_motion_detection"]["first_motion_direction"] == "increase"
    assert s["mid_run_torque_checks"] >= 1 and s["operator_joint_label"] == ""


def test_end_to_end_with_fake_sdk_stops_when_torque_turns_on(tmp_path):
    r, s = _run_with_fake_sdk(tmp_path, {"FAKE_TORQUE_ON_AT": "3"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "STOP" in r.stdout and s["stop_reason"] == "torque_on_detected_mid_run"
    assert s["attempts"] == 39 and s["torque_enable_end"] == 1


def test_power_diagnosis_script_refuses_without_flag_and_reads_only_id200():
    p = ROOT / "hardware_readonly" / "maxe1_controller_power_readonly.py"
    r = subprocess.run([sys.executable, str(p), "--port", "COM_DOES_NOT_EXIST"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout
    src = p.read_text(encoding="utf-8")
    assert "ByteTxRx(port, 200, addr)" in src and src.count("TxRx(port,") == 2


def test_bus_scan_refuses_without_flag_and_never_broadcasts():
    p = ROOT / "hardware_readonly" / "maxe1_bus_scan_readonly.py"
    r = subprocess.run([sys.executable, str(p), "--port", "COM_DOES_NOT_EXIST"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout
    src = p.read_text(encoding="utf-8")
    assert "broadcastPing" not in src and "254" not in src and "a.last <= 252" in src
