"""Phase 4: PC commands to ONE servo, ID 3 (left shoulder, forward/backward).  WRITES TORQUE / GOAL.
DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-12 by Claude Code (AI).
Plan: outputs/weekend_2026-12-12/05_AXIS3_SAFETY_PLAN_KR.md (needs the researcher's review; each run needs its own phrase).

Same write path as the C4/R runs: maxe1lab.gate2_control.run with its SafeWriter (driven ID only; addresses 64, 100,
108, 112, 116), configured by maxe1lab.axis3_config.Gate2ConfigAxis3 (ID 3; Goal Position 2300..2950; Goal PWM 265;
Profile Velocity 30; same abort rules; Torque OFF on every exit path).  The power switch, operated by a person, is the
emergency stop; this software is not.

Usage
  --dry-run --stage A3_hold5 --start 2600         no port is opened: prints the plan checks
  --stage A3_hold5 --approve AX3-A3_HOLD5-ID3
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.axis3_config import (AXIS3_HOME, AXIS3_START_WINDOW, STAGE_ORDER, Gate2ConfigAxis3,  # noqa: E402
                                   axis3_plans, check_plan)
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START, decode_block  # noqa: E402
from maxe1lab.gate2_control import GATE2_COLUMNS, Gate2Refused, run  # noqa: E402


def phrase_for(stage: str) -> str:
    return f"AX3-{stage.upper()}-ID3"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--stage", required=True, choices=list(STAGE_ORDER))
    ap.add_argument("--start", type=int, help="dry run only: hypothetical start position")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "real" / "axis3_incoming"))
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    if a.dry_run:
        res = check_plan(a.stage, AXIS3_HOME if a.start is None else a.start)
        print(json.dumps(res, indent=2, ensure_ascii=False, default=float))
        return 0 if res["pass"] else 3
    need = phrase_for(a.stage)
    if a.approve != need:
        print(f"Refusing: this script WRITES torque/goal to ID 3. Approved runs pass --approve {need}")
        return 3
    cfg = Gate2ConfigAxis3()
    try:
        cfg.validate()
    except Gate2Refused as exc:
        print(f"Refusing: {exc}")
        return 3
    plan = axis3_plans()[a.stage]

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
        writers = {1: pk.write1ByteTxRx, 2: pk.write2ByteTxRx, 4: pk.write4ByteTxRx}

        def read(i, addr, size):
            v, res, err = readers[size](port, i, addr)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res), err
            if size == 4 and v >= 1 << 31:
                v -= 1 << 32
            return v, None, err

        def read_block(i):
            data, res, err = pk.readTxRx(port, i, BLOCK_START, BLOCK_LENGTH)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res), err
            return data, None, err

        def raw_write(i, addr, size, value):
            if value < 0:
                value += 1 << (8 * size)
            res, err = writers[size](port, i, addr, value)
            return (res == COMM_SUCCESS and not err), (None if res == COMM_SUCCESS else pk.getTxRxResult(res)), err

        data, err, dev = read_block(cfg.axis_id)
        if data is None or err or dev:
            print(f"Read-only probe failed ({err or dev}); nothing was written.")
            return 6
        probe = int(decode_block(data)["present_position_raw"])
        chk = check_plan(a.stage, probe)
        if not chk["pass"]:
            print(f"Start {probe}: plan check failed {chk['checks']}. 시작 창은 {AXIS3_HOME}+-{AXIS3_START_WINDOW}. "
                  "토크 OFF 상태에서 왼쪽 어깨를 손으로 옮긴 뒤 다시 실행하세요. Nothing was written.")
            return 6
        print(f"\n{a.stage}: ID 3 start {probe}, {plan.duration_s:.1f} s, range {chk['abs_min']:.0f}..{chk['abs_max']:.0f}. "
              "3초 뒤 ID 3 토크 ON. 멈추려면 지금 Ctrl+C. 전원 스위치에 손을 두세요.")
        for k in (3, 2, 1):
            print(f"  {k}...", flush=True)
            time.sleep(1.0)
        out_dir = Path(a.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"axis3_{a.stage}_axis3_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
            w.writeheader()

            def write_row(row):
                w.writerow(row)
                f.flush()
            summary = run(read, read_block, raw_write, write_row, cfg, plan)
        summary.update(provenance="REAL_HARDWARE_UNREVIEWED", csv=out.name, approve_phrase=a.approve,
                       start_probe=probe, time=datetime.now().isoformat(timespec="seconds"))
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                                               default=str) + "\n", encoding="utf-8")
        print(json.dumps({k: summary.get(k) for k in ("stop_reason", "samples", "ok_samples", "torque_off",
                                                      "writes_count", "start_position")}, indent=2, ensure_ascii=False))
        if not (summary.get("torque_off") or {}).get("confirmed_off", True):
            print("WARNING: 토크 OFF를 확인하지 못했습니다. 로봇 전원 스위치를 끄세요.")
        print(f"Saved {out.resolve()}")
        return 0 if summary.get("stop_reason") == "plan_completed" else 7
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
