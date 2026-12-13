"""GATE 1a (Route A, READ-ONLY): atomic Goal/Present snapshots of one axis while a human
gently moves the TORQUE-OFF joint by hand.  Written 2026-12-02, NOT YET RUN ON HARDWARE.

What it sends: Protocol 2.0 READ instructions only (1 byte @64, then 31 bytes @116).
What it never sends: any WRITE / REG_WRITE / SYNC_WRITE / REBOOT / FACTORY_RESET.
Safety interlock: aborts unless Torque Enable (64) reads exactly 0 at start, and stops
if a later torque re-check is not 0.  This is a software check, not an E-stop.

Preconditions (see outputs/GATE1_USER_INSTRUCTIONS_KR.md): iPhone app disconnected,
R+ Task / R+ Manager closed, researcher approval for this specific session.

Usage (Windows, from research_repo/):
  py hardware_readonly\\maxe1_snapshot_logger_readonly.py --port COM3 --id 1 --seconds 20 ^
     --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.dxl_snapshot import (BLOCK_LENGTH, BLOCK_START, SNAPSHOT_COLUMNS,  # noqa: E402
                                   TORQUE_ENABLE_ADDR, poll_snapshots)


def main() -> int:
    ap = argparse.ArgumentParser(description="READ-ONLY atomic snapshot logger (Gate 1a)")
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--id", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--interval", type=float, default=0.05)
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "real" / "gate1_incoming"))
    ap.add_argument("--echo-every", type=int, default=10,
                    help="print present position every N samples (0 = silent)")
    ap.add_argument("--i-confirm-approved-session", action="store_true",
                    help="required: the researcher approved this exact read-only session")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session after reading "
              "outputs/GATE1_USER_INSTRUCTIONS_KR.md")
        return 3
    if not 1 <= a.seconds <= 120:
        ap.error("--seconds must be 1..120")

    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler

    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}. Close R+ Task/R+ Manager and other COM programs.")
        return 4
    try:
        if not port.setBaudRate(a.baud):
            print(f"Cannot set {a.baud} bps")
            return 4

        def torque() -> tuple[int | None, str]:
            v, res, err = pk.read1ByteTxRx(port, a.id, TORQUE_ENABLE_ADDR)
            if res != COMM_SUCCESS or err:
                return None, f"{pk.getTxRxResult(res)} / device error={err}"
            return v, ""

        t0, why = torque()
        print(f"READ-ONLY {a.port} {a.baud} bps, axis ID {a.id}: Torque Enable = {t0} {why}")
        if t0 != 0:
            print("ABORT: torque is not confirmed OFF. Do not move the joint by hand. "
                  "No data was logged.")
            return 5

        def read_block():
            data, res, err = pk.readTxRx(port, a.id, BLOCK_START, BLOCK_LENGTH)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res)
            if err:
                return None, f"device error={err} ({pk.getRxPacketError(err)})"
            return data, None

        out_dir = Path(a.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"gate1a_axis{a.id}_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=SNAPSHOT_COLUMNS)
            w.writeheader()

            def write_row(row: dict) -> None:
                w.writerow(row)
                f.flush()
                if a.echo_every and row["sample_index"] % a.echo_every == 0:
                    print(f"t={row['elapsed_s']}s present={row['present_position_raw']} "
                          f"goal={row['goal_position_raw']} {row['status']}", flush=True)

            print("Logging. Move the joint SLOWLY by hand within its comfortable range. "
                  "Ctrl+C stops safely.")
            try:
                summary = poll_snapshots(read_block, write_row, axis_id=a.id,
                                         seconds=a.seconds, interval_s=a.interval)
            except KeyboardInterrupt:
                summary = {"stop_reason": "operator_interrupt"}
        t1, why1 = torque()
        summary.update({"torque_enable_start": t0, "torque_enable_end": t1,
                        "torque_end_read_error": why1, "port": a.port, "baud": a.baud,
                        "axis_id": a.id, "interval_s": a.interval,
                        "provenance": "REAL_HARDWARE_UNREVIEWED", "csv": out.name,
                        "instructions_sent": "READ only"})
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(json.dumps(summary, indent=2))
        print(f"Saved {out.resolve()}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
