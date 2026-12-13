"""C4/R: PC commands to ONE servo (ID 1, right shoulder).  WRITES TORQUE / GOAL.
DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-11 by Claude Code (AI).
Plan (draft, needs the researcher's review; each run needs its own approval phrase):
  results/run_2026-12-12_c4r_prereg/PREREGISTRATION_C4R_DRAFT.md
  outputs/weekend_2026-12-12/01_C4R_SAFETY_AND_RUNBOOK_KR.md

Same write path and limits as the Gate 2 runs of 2026-12-11: maxe1lab.gate2_control.run with its SafeWriter
(servo ID 1 only; addresses 64, 100, 108, 112, 116; Goal PWM 265, Profile Velocity 30, Profile Acceleration 0;
Goal Position inside 1150..1800; offsets <= 160 ticks; duration <= 30 s; abort rules every sample; Torque OFF on
every exit path).  The only new part is the command shape (maxe1lab.c4_commands): pre-position to 1500 from below,
then the waveform.  The power switch, operated by a person, is the emergency stop; this software is not.

Usage
  --dry-run --command chirp --start 1500          no port is opened: prints the plan checks
  --command chirp --session S1 --repeat 1 --approve C4R-CHIRP-S1-R1-ID1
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
from maxe1lab.c4_commands import COMMANDS, HOME, START_WINDOW, check, plan_for  # noqa: E402
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START, decode_block  # noqa: E402
from maxe1lab.gate2_control import GATE2_COLUMNS, Gate2Config, Gate2Refused, run  # noqa: E402

MAX_REPEAT = 3


def phrase_for(command: str, session: str, repeat: int) -> str:
    return f"C4R-{command.upper()}-{session}-R{repeat}-ID1"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--command", required=True, choices=sorted(COMMANDS))
    ap.add_argument("--session", choices=["S1", "S2"])
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--start", type=int, help="dry run only: hypothetical start position")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-root", default=str(ROOT / "data" / "real" / "c4r_incoming"))
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    c = COMMANDS[a.command]
    if a.dry_run:
        res = check(a.command, a.start)
        print(json.dumps({"command": a.command, "role": c.role, "description": c.description, **res},
                         indent=2, ensure_ascii=False, default=float))
        return 0 if res["pass"] else 3
    if a.session is None or not 1 <= a.repeat <= MAX_REPEAT or (c.role == "C4" and a.repeat != 1):
        print("Refusing: give --session S1|S2; C4 commands use --repeat 1, R commands --repeat 1..3")
        return 3
    need = phrase_for(a.command, a.session, a.repeat)
    if a.approve != need:
        print(f"Refusing: this script WRITES torque/goal. Approved runs pass --approve {need}")
        return 3
    cfg = Gate2Config()                       # exactly the 2026-12-11 limits
    try:
        cfg.validate()
    except Gate2Refused as exc:
        print(f"Refusing: {exc}")
        return 3
    if not check(a.command)["pass"]:
        print("Refusing: offline command check failed")
        return 3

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

        # READ-only probe of the start position: the plan's pre-position ramp is built from it
        data, err, dev = read_block(cfg.axis_id)
        if data is None or err or dev:
            print(f"Read-only probe failed ({err or dev}); nothing was written.")
            return 6
        probe = int(decode_block(data)["present_position_raw"])
        if abs(probe - HOME) > START_WINDOW:
            print(f"Start {probe} is outside {HOME}+-{START_WINDOW}. 토크 OFF 상태에서 팔을 손으로 옮긴 뒤 다시 실행하세요. "
                  "Nothing was written.")
            return 6
        plan = plan_for(a.command, probe)
        print(f"\n{a.command} ({c.role}) {a.session} r{a.repeat}: start {probe}, {plan.duration_s:.1f} s. "
              "3초 뒤 ID 1 토크 ON. 멈추려면 지금 Ctrl+C. 전원 스위치에 손을 두세요.")
        for k in (3, 2, 1):
            print(f"  {k}...", flush=True)
            time.sleep(1.0)
        out_dir = Path(a.out_root) / a.session
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"c4r_{plan.stage}_{a.command}_{a.session}_r{a.repeat}_axis1_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
            w.writeheader()

            def write_row(row):
                w.writerow(row)
                f.flush()
            summary = run(read, read_block, raw_write, write_row, cfg, plan)
        summary.update(provenance="REAL_HARDWARE_UNREVIEWED", csv=out.name, approve_phrase=a.approve,
                       session=a.session, repeat=a.repeat, start_probe=probe, command_role=c.role,
                       command_description=c.description, time=datetime.now().isoformat(timespec="seconds"))
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                                               default=str) + "\n", encoding="utf-8")
        print(json.dumps({k: summary.get(k) for k in ("stop_reason", "samples", "ok_samples", "torque_off",
                                                      "writes_count", "start_position")}, indent=2, ensure_ascii=False))
        if not (summary.get("torque_off") or {}).get("confirmed_off", True):
            print("WARNING: 토크 OFF를 확인하지 못했습니다. 로봇 전원 스위치를 끄세요.")
        # load immediately with the frozen exclusion rules, so an excluded run is found within the session
        from maxe1lab.real_trials import load_gate2_trial
        try:
            z = load_gate2_trial(out)
            print(f"Loaded OK: {z['n_valid']} valid samples, dt CV {z['dt_cv']:.2f}")
        except ValueError as exc:
            print(f"EXCLUDED by the frozen rules: {exc}  (re-record once, with a new approval)")
        print(f"Saved {out.resolve()}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
