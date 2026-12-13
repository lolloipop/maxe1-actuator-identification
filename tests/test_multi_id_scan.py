"""Tests for the READ-ONLY multi-ID scanner (SYNTHETIC sample sequences; no hardware)."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.multi_id_scan import MultiIdMotion  # noqa: E402

SCRIPT = ROOT / "hardware_readonly" / "maxe1_multi_id_scan_readonly.py"


def feed(det, sid, seq, dt=0.05, t0=0.0):
    ev = []
    for k, p in enumerate(seq):
        e = det.update(sid, t0 + k * dt, p)
        if e:
            ev.append((e, round(t0 + k * dt, 2)))
    return ev


def test_still_servo_never_moves():
    det = MultiIdMotion([2, 3])
    assert feed(det, 2, [1808] * 200) == []
    s = det.summary()
    assert s["2"]["range_ticks"] == 0 and s["2"]["episodes"] == [] and s["_motion_order"] == []


def test_noise_below_threshold_is_ignored():
    det = MultiIdMotion([2], threshold_ticks=20)
    assert feed(det, 2, [1500 + (k % 3) * 5 for k in range(200)]) == []


def test_episode_start_end_range_and_order():
    det = MultiIdMotion([2, 5])
    ramp = [1000] * 20 + list(range(1000, 1400, 10)) + [1400] * 60
    e5 = feed(det, 5, ramp)
    e2 = feed(det, 2, [2000] * 20 + list(range(2000, 1800, -10)) + [1800] * 60, t0=10.0)
    assert [e for e, _ in e5] == ["start", "end"] and [e for e, _ in e2] == ["start", "end"]
    s = det.summary()
    assert s["5"]["min"] == 1000 and s["5"]["max"] == 1400 and len(s["5"]["episodes"]) == 1
    assert [x["id"] for x in s["_motion_order"]] == [5, 2]


def test_failed_reads_are_counted_not_used():
    det = MultiIdMotion([7])
    feed(det, 7, [None, 1500, None, 1500])
    s = det.summary()["7"]
    assert s["n_fail"] == 2 and s["n_ok"] == 2 and s["min"] == 1500


def test_bad_settings_rejected():
    with pytest.raises(ValueError):
        MultiIdMotion([2], threshold_ticks=0)


def test_script_refuses_without_confirmation():
    r = subprocess.run([sys.executable, str(SCRIPT), "--port", "COM_DOES_NOT_EXIST"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 3 and "Refusing" in r.stdout


def test_script_sends_reads_only():
    src = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"write\dByte|writeTx|regWrite|GroupSync|GroupBulk|reboot|factoryReset", src)
    assert "read1ByteTxRx" in src and "read4ByteTxRx" in src
