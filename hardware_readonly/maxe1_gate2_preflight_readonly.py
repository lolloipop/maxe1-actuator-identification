"""G2-pre (READ-ONLY): run the Gate 2 preflight checks without writing anything.
Written 2026-12-11 by Claude Code (AI).  NOT YET RUN ON HARDWARE.
Sends Protocol 2.0 READ only: ID 200 (21, 89), ID 1 (10, 11, 64, 70, block 116-146), IDs 2-12 (64).

  py hardware_readonly\\maxe1_gate2_preflight_readonly.py --port COM3 --stage step --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START  # noqa: E402
from maxe1lab.gate2_control import Gate2Config, hold_plan, pool_plan, preflight, step_plan  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--stage", choices=["hold", "step", "pool"], default="hold")
    ap.add_argument("--family", default="step")
    ap.add_argument("--amplitude", type=int, default=60)
    ap.add_argument("--i-confirm-approved-session", action="store_true")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session")
        return 3
    plan = {"hold": lambda: hold_plan(5.0), "step": lambda: step_plan(30.0, 3, -1),
            "pool": lambda: pool_plan(a.family, float(a.amplitude), -1)}[a.stage]()
    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler
    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}")
        return 4
    try:
        if not port.setBaudRate(a.baud):
            print(f"Cannot set {a.baud} bps")
            return 4
        readers = {1: pk.read1ByteTxRx, 2: pk.read2ByteTxRx, 4: pk.read4ByteTxRx}

        def read(i, addr, size):
            v, res, err = readers[size](port, i, addr)
            return (v, None, err) if res == COMM_SUCCESS else (None, pk.getTxRxResult(res), err)

        def read_block(i):
            data, res, err = pk.readTxRx(port, i, BLOCK_START, BLOCK_LENGTH)
            return (data, None, err) if res == COMM_SUCCESS else (None, pk.getTxRxResult(res), err)

        pre = preflight(read, read_block, Gate2Config(), plan)
        pre["instructions_sent"] = "READ only"
        print(json.dumps(pre, indent=2, ensure_ascii=False, default=str))
        return 0 if pre["pass"] else 6
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
