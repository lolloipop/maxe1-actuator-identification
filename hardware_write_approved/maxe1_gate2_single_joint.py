"""Gate 2: PC commands to ONE servo (ID 1, right shoulder).  WRITES TORQUE / GOAL.
DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-11 by Claude Code (AI).
Plan (draft, needs researcher review and a separate approval per stage and per run):
  outputs/real_robot_gate2_2026-12-11/01_GATE2_SAFETY_PLAN_DRAFT.md

Writes ONLY servo ID 1, addresses 64 Torque Enable, 100 Goal PWM, 108 Profile Acceleration,
112 Profile Velocity, 116 Goal Position, through maxe1lab.gate2_control.SafeWriter (allow-list and
bounds).  No EEPROM, no other ID, no broadcast, no REBOOT.  CM-550 Manage mode is set separately
by maxe1_cm550_set_manage_mode.py.  Torque OFF is attempted on every exit path.
The power switch, operated by a person, is the emergency stop; this software is not.

Stages and exact approval phrases:
  --stage hold                         --approve G2-1-HOLD-ID1
  --stage step   (+-30 ticks x3)       --approve G2-2-STEP30-ID1
  --stage pool --family F --amplitude A   --approve G2-3-<F upper>-<A>-ID1   (e.g. G2-3-STEP-60-ID1)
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
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START  # noqa: E402
from maxe1lab.gate2_control import (GATE2_COLUMNS, Gate2Config, Gate2Refused, hold_plan,  # noqa: E402
                                    pool_plan, preflight, run, step_plan)


def phrase_for(stage: str, family: str, amplitude: int) -> str:
    if stage == "hold":
        return "G2-1-HOLD-ID1"
    if stage == "step":
        return "G2-2-STEP30-ID1"
    return f"G2-3-{family.upper()}-{amplitude}-ID1"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--stage", choices=["hold", "step", "pool"], required=True)
    ap.add_argument("--family", default="step", choices=["step", "sine", "triangle", "pulse"])
    ap.add_argument("--amplitude", type=int, default=60, choices=[60, 110, 160])
    ap.add_argument("--band-lo", type=int, default=1150)
    ap.add_argument("--band-hi", type=int, default=1800)
    ap.add_argument("--goal-pwm", type=int, default=265)
    ap.add_argument("--profile-velocity", type=int, default=30)
    ap.add_argument("--profile-accel", type=int, default=0)
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "real" / "gate2_incoming"))
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    need = phrase_for(a.stage, a.family, a.amplitude)
    if a.approve != need:
        print(f"Refusing: this script WRITES torque/goal. Approved runs pass --approve {need}")
        return 3
    cfg = Gate2Config(band_lo=a.band_lo, band_hi=a.band_hi, goal_pwm=a.goal_pwm,
                      profile_velocity=a.profile_velocity, profile_accel=a.profile_accel)
    try:
        cfg.validate()
    except Gate2Refused as exc:
        print(f"Refusing: {exc}")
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

        pre = preflight(read, read_block, cfg, plan)
        print(json.dumps({"preflight_pass": pre["pass"], "failed": pre["failed"],
                          "required_start_window": pre["values"].get("required_start_window"),
                          "present": (pre["values"]["block"] or {}).get("present_position_raw")},
                         indent=2, ensure_ascii=False))
        if not pre["pass"]:
            print("PREFLIGHT FAILED: nothing was written. 토크를 켜지 않았습니다.")
            return 6
        print(f"\n{plan.stage} {plan.name}: 3초 뒤 ID 1 토크 ON. 멈추려면 지금 Ctrl+C. 전원 스위치에 손을 두세요.")
        for k in (3, 2, 1):
            print(f"  {k}...", flush=True)
            time.sleep(1.0)
        out_dir = Path(a.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"gate2_{plan.stage}_{plan.name}_axis1_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
            w.writeheader()

            def write_row(row):
                w.writerow(row)
                f.flush()
            summary = run(read, read_block, raw_write, write_row, cfg, plan)
        summary.update(provenance="REAL_HARDWARE_UNREVIEWED", csv=out.name, approve_phrase=a.approve,
                       time=datetime.now().isoformat(timespec="seconds"))
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                                               default=str) + "\n", encoding="utf-8")
        print(json.dumps({k: summary.get(k) for k in ("stop_reason", "samples", "ok_samples", "torque_off",
                                                      "writes_count")}, indent=2, ensure_ascii=False))
        if not (summary.get("torque_off") or {}).get("confirmed_off", True):
            print("WARNING: 토크 OFF를 확인하지 못했습니다. 로봇 전원 스위치를 끄세요.")
        print(f"Saved {out.resolve()}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
