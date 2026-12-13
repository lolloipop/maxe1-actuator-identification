"""READ-ONLY communication timing benchmark for servo ID 1 (Phase 6).  Sends READ instructions only.

DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-11 by Claude Code (AI).
Opening COM3 needs the researcher's approval at the time (CLAUDE.md), so the script refuses without
--approve READONLY-LATENCY-ID1.  Torque must already be OFF (checked by a read); nothing is ever written.

Measures (perf_counter, 0.1 us resolution):
  1. round trip of the 31-byte status block read used by the Gate 2 logger (address 116..146), back to back;
  2. round trip of a 4-byte Present Position read (address 132);
  3. time.sleep(0.02) accuracy with the default Windows timer and with timeBeginPeriod(1);
  4. a paced READ-only loop at 20 ms (50 Hz target): achieved intervals and jitter, with time.sleep vs
     sleep-then-spin pacing.  A Goal write (about 4.7 ms on the wire at 57600 baud) is NOT included: the write
     side can only be measured in an approved torque-on run.
Output: data/real/latency_bench/latency_<stamp>_REAL_HARDWARE_READONLY.json
"""
from __future__ import annotations

import argparse
import ctypes
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START  # noqa: E402

PHRASE = "READONLY-LATENCY-ID1"
A_TORQUE, A_PRESENT_POS = 64, 132


def stats_ms(x) -> dict:
    a = np.asarray(x) * 1e3
    return {"n": int(len(a)), "mean": float(a.mean()), "median": float(np.median(a)), "std": float(a.std()),
            "p95": float(np.percentile(a, 95)), "max": float(a.max())}


def paced(fn, period: float, n: int, spin: bool) -> dict:
    t0 = time.perf_counter()
    nxt, stamps, fails = t0, [], 0
    for _ in range(n):
        ok = fn()
        fails += 0 if ok else 1
        stamps.append(time.perf_counter())
        nxt += period
        if spin:
            rest = nxt - time.perf_counter()
            if rest > 0.002:
                time.sleep(rest - 0.002)
            while time.perf_counter() < nxt:
                pass
        else:
            rest = nxt - time.perf_counter()
            if rest > 0:
                time.sleep(rest)
    return {"intervals_ms": stats_ms(np.diff(stamps)), "achieved_hz": float((n - 1) / (stamps[-1] - stamps[0])),
            "read_failures": fails}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--id", type=int, default=1, choices=[1])
    ap.add_argument("--n", type=int, default=300)
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    if a.approve != PHRASE:
        print(f"Refusing: opening {a.port} needs approval. Approved runs pass --approve {PHRASE}")
        return 3
    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler
    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}")
        return 4
    winmm = ctypes.WinDLL("winmm") if sys.platform == "win32" else None
    try:
        if not port.setBaudRate(a.baud):
            print(f"Cannot set {a.baud} bps")
            return 4
        torque, res, err = pk.read1ByteTxRx(port, a.id, A_TORQUE)
        if res != COMM_SUCCESS or torque != 0:
            print(f"Refusing: torque must be OFF and readable (value {torque}, {pk.getTxRxResult(res)})")
            return 6

        def block():
            _, r, e = pk.readTxRx(port, a.id, BLOCK_START, BLOCK_LENGTH)
            return r == COMM_SUCCESS and not e

        def pos():
            _, r, e = pk.read4ByteTxRx(port, a.id, A_PRESENT_POS)
            return r == COMM_SUCCESS and not e

        out = {"provenance": "REAL_HARDWARE_READONLY", "port": a.port, "baud": a.baud, "id": a.id,
               "time": datetime.now().isoformat(timespec="seconds")}
        for name, fn in (("block_read_rtt", block), ("position_read_rtt", pos)):
            rtt, fails = [], 0
            for _ in range(a.n):
                t = time.perf_counter()
                fails += 0 if fn() else 1
                rtt.append(time.perf_counter() - t)
            out[name] = {**stats_ms(rtt), "failures": fails}
        for label, hi_res in (("sleep20ms_default_timer", False), ("sleep20ms_timeBeginPeriod1", True)):
            if hi_res and winmm is not None:
                winmm.timeBeginPeriod(1)
            try:
                d = []
                for _ in range(100):
                    t = time.perf_counter()
                    time.sleep(0.02)
                    d.append(time.perf_counter() - t)
                out[label] = stats_ms(d)
                out[f"paced_block_read_50hz_sleep_{'hires' if hi_res else 'default'}"] = paced(block, 0.02, a.n, False)
                out[f"paced_block_read_50hz_spin_{'hires' if hi_res else 'default'}"] = paced(block, 0.02, a.n, True)
            finally:
                if hi_res and winmm is not None:
                    winmm.timeEndPeriod(1)
        d = ROOT / "data" / "real" / "latency_bench"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"latency_{datetime.now():%Y%m%d_%H%M%S}_REAL_HARDWARE_READONLY.json"
        f.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in out.items() if isinstance(v, dict)}, indent=2))
        print(f"Saved {f}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
