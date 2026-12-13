"""Route A decode/poll tests (fake reader, SYNTHETIC bytes), static no-write checks,
legacy audit fix regression, and workbench task generator checks."""
import hashlib
import re
import subprocess
import sys
from pathlib import Path

import pytest

from maxe1lab import dxl_snapshot as D
from maxe1lab.data import audit_real_csv
from maxe1lab.gate1_validate import validate_capture

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parent
REAL_CSV = ROOT / "data" / "real" / "maxe1_axis1_20261119_001030.csv"


# ----------------------------------------------------------------------------- Route A
def test_block_layout_matches_documented_addresses():
    assert D.BLOCK_LENGTH == 31
    addr = {f.name: f.address for f in D.FIELDS}
    assert (addr["goal_position_raw"], addr["present_position_raw"], addr["voltage_raw"]) == (116, 132, 144)
    ends = [f.address + f.size for f in D.FIELDS]
    starts = [f.address for f in D.FIELDS]
    assert starts[1:] == ends[:-1]                      # contiguous, no overlap
    assert ends[-1] == D.BLOCK_END + 1


def test_decode_round_trip_with_negatives():
    vals = {"goal_position_raw": 1603, "realtime_tick_ms": 32767, "moving": 1,
            "moving_status": 0b1011, "present_pwm_raw": -120, "present_load_raw": -35,
            "present_velocity_raw": -7, "present_position_raw": 1588,
            "velocity_trajectory_raw": 5, "position_trajectory_raw": 1600,
            "voltage_raw": 112, "temperature_raw": 31}
    assert D.decode_block(D.encode_block(vals)) == vals


def test_decode_rejects_wrong_length_and_bad_bytes():
    with pytest.raises(ValueError):
        D.decode_block([0] * 30)
    with pytest.raises(ValueError):
        D.decode_block([256] + [0] * 30)


def test_tick_unwrap():
    u = D.TickUnwrapper()
    assert [u.update(t) for t in (32700, 32760, 20, 80)] == [0, 60, 88, 148]


class FakeTime:
    def __init__(self):
        self.t = 0.0

    def clock(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _reader(script, ft):
    def read():
        ft.t += 0.004                                   # simulated transaction time
        item = script.pop(0) if script else ("ok", 1503)
        if item[0] == "fail":
            return None, "[TxRxResult] There is no status packet!"
        if item[0] == "short":
            return [0] * 10, None
        return D.encode_block({"goal_position_raw": 1503, "present_position_raw": item[1],
                               "realtime_tick_ms": int(ft.t * 1000) % 32768}), None
    return read


def test_poll_records_every_attempt_including_failures():
    ft, rows = FakeTime(), []
    script = [("ok", 1503), ("fail",), ("ok", 1510), ("short",), ("ok", 1530)]
    s = D.poll_snapshots(_reader(script, ft), rows.append, axis_id=1, seconds=0.25,
                         interval_s=0.05, clock=ft.clock, sleep=ft.sleep, wall=lambda: "w")
    assert s["attempts"] == len(rows) == 5
    assert [r["status"] for r in rows] == ["ok", "read_failed", "ok", "decode_failed", "ok"]
    assert "no status packet" in rows[1]["detail"]
    assert s["failed"] == 2


def test_poll_stops_after_consecutive_failures():
    ft, rows = FakeTime(), []
    s = D.poll_snapshots(_reader([("fail",)] * 50, ft), rows.append, axis_id=1, seconds=10,
                         interval_s=0.05, clock=ft.clock, sleep=ft.sleep,
                         max_consecutive_failures=5)
    assert s["stop_reason"] == "too_many_consecutive_failures" and len(rows) == 5


def test_poll_rejects_too_fast_interval():
    with pytest.raises(ValueError):
        D.poll_snapshots(lambda: (None, "x"), lambda r: None, axis_id=1, seconds=1, interval_s=0.001)


def test_passive_validation_on_synthetic_snapshot_csv(tmp_path):
    import csv
    ft, rows = FakeTime(), []
    script = [("ok", 1503 + 3 * k) for k in range(30)]   # SYNTHETIC hand-motion stand-in
    D.poll_snapshots(_reader(script, ft), rows.append, axis_id=1, seconds=1.5, interval_s=0.05,
                     clock=ft.clock, sleep=ft.sleep, wall=lambda: "w")
    p = tmp_path / "gate1a_SYNTHETIC.csv"
    with p.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=D.SNAPSHOT_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    rep = validate_capture(p, expect="passive")
    assert rep["checks"]["goal_constant_while_passive"] and rep["gate1_pass"]
    assert validate_capture(p, expect="commanded")["gate1_pass"] is False


def test_real_static_csv_fails_gate1():
    """The REAL static file uses the old probe schema, so the Gate 1 validator rejects it
    instead of silently treating it as a passing capture."""
    with pytest.raises(ValueError):
        validate_capture(REAL_CSV, expect="passive")


# ----------------------------------------------------------------------------- static safety
WRITE_CALLS = re.compile(r"\b(write\dByteTxRx|write\dByteTxOnly|writeTxRx|writeTxOnly|regWrite"
                         r"\w*|GroupSyncWrite|GroupBulkWrite|action\(|reboot\(|factoryReset|"
                         r"clearMultiTurn)")


@pytest.mark.parametrize("path", sorted((ROOT / "hardware_readonly").glob("*.py"))
                         + sorted((ROOT / "src" / "maxe1lab").glob("*.py"))
                         + sorted((ROOT / "scripts").glob("*.py")))
def test_no_dynamixel_write_instruction_anywhere(path):
    assert not WRITE_CALLS.search(path.read_text(encoding="utf-8")), path.name


def test_receiver_never_calls_serial_write():
    src = (ROOT / "src" / "maxe1lab" / "gate1_capture.py").read_text(encoding="utf-8")
    assert "_ser.write" not in src and "self._ser.read(" in src


@pytest.mark.parametrize("script", ["maxe1_snapshot_logger_readonly.py",
                                    "maxe1_controller_state_readonly.py"])
def test_hardware_scripts_require_explicit_confirmation(script):
    r = subprocess.run([sys.executable, str(ROOT / "hardware_readonly" / script),
                        "--port", "COM_DOES_NOT_EXIST"], capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout


# ----------------------------------------------------------------------------- legacy audit fix
def test_legacy_audit_handles_failed_read_rows(tmp_path):
    p = tmp_path / "probe_like.csv"
    p.write_text("elapsed_s,goal_position_raw,present_position_raw,voltage_raw,status\n"
                 "0.0,1503,1503,112,ok\n0.1,,,,read_failed:goal_position_raw\n"
                 "0.2,1503,1503,112,ok\n")
    a = audit_real_csv(p)
    assert a["voltage_raw"] == [112]                     # was [-2147483648, 112]
    assert a["timestamps_valid"] is True                 # was False
    assert a["all_values_finite"] is False
    assert a["goal_min"] == 1503.0                       # was NaN
    assert a["dynamic_model_training_supported"] is False


def test_legacy_audit_unchanged_on_real_static_file():
    a = audit_real_csv(REAL_CSV)
    assert a["n_samples"] == 150 and a["voltage_raw"] == [112]
    assert a["timestamps_valid"] and a["goal_min"] == a["goal_max"] == 1503
    assert a["dynamic_model_training_supported"] is False


# ----------------------------------------------------------------------------- workbench task
OFFICIAL = WS / "robot_source" / "03_ENG1_MAX_E1_KR.tsk3"


@pytest.mark.skipif(not OFFICIAL.exists(), reason="workspace robot_source not present")
def test_official_robot_sources_untouched():
    h = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
    assert h(OFFICIAL) == "15a36578d6b39fe27180adee099a886d901aef9dc2ed704bc362710832a9f6fd"
    assert h(WS / "robot_source" / "MAXE1_Research_USB_Print_Test.tsk3") == \
        "4893de851d858b464a224de5425ac4f83876355b15374bc9d039adab2f7d4fc4"


@pytest.mark.skipif(not OFFICIAL.exists(), reason="workspace robot_source not present")
def test_workbench_task_is_original_plus_insertions_only():
    sys.path.insert(0, str(WS / "workbench"))
    import make_streamlog_task as m
    orig = OFFICIAL.read_bytes()
    new = m.build(orig)
    a, b = orig[3:].decode().splitlines(), new[3:].decode().splitlines()
    added = len(m.INIT) + len(m.CALL) + len(m.FUNC)
    assert len(b) == len(a) + added
    it = iter(b)                                         # original is a subsequence of new
    assert all(any(x == y for y in it) for x in a)
    # inserted code must not write motors, torque, motion, or EEPROM-like targets
    inserted = m.INIT + m.CALL + m.FUNC
    dests = [re.search(r"param_dest:(\S+)", l).group(1) for l in inserted if "param_dest:" in l]
    for d in dests:
        assert d.startswith(("var:", "cm_custom:dw:55", "cm_custom:b:35")) or d == "RLog_Frame" \
            or d.startswith("faddr"), d
    assert not any("motor5" in l or "param_dest:custom" in l or "param_dest:motion" in l
                   for l in inserted)
    # frame layout in the task matches the Python protocol
    prints = [l for l in m.FUNC if "cm_custom:dw:55" in l]
    assert len(prints) == 7 and "dec_num:-31111" in prints[0]
    out = WS / "workbench" / "MAXE1_Research_StreamLog_UNVERIFIED.tsk3"
    assert out.read_bytes() == new
