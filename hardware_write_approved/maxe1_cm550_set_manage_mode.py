"""WRITES ONE BYTE: CM-550 (ID 200) address 21 'Mode Number' := 2 (Manage).
Written 2026-12-11 by Claude Code (AI).  Approved by the researcher in chat (option A), 2026-12-11.

Why: in Mode 0 (IDLE) no servo answered a PING through the CM-550 (REAL, 10:37).  Hypothesis H4
(unverified): the CM-550 bridges USB to the DYNAMIXEL bus only in Manage mode.
Source: CM-550 e-Manual control table: 21 Mode Number, RAM, 1 byte, RW,
  "0 : IDLE / 1 : Task Play / 2 : Manage / 3 : Bootloader / 4 : Reboot".
Writes nothing else.  No retry.  It does not touch servo torque, Goal, ID, baud, EEPROM or firmware.
If the mode already reads 2, it does not write.

  py hardware_write_approved\\maxe1_cm550_set_manage_mode.py --port COM3 --approve CM550-MODE-21-TO-2
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime

CONTROLLER_ID = 200
MODE_ADDR = 21
MANAGE = 2
APPROVAL = "CM550-MODE-21-TO-2"
READS = [(21, "mode_number"), (20, "bypass_port"), (22, "dxl_power_switch"), (89, "voltage_0p1V")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    if a.approve != APPROVAL:
        print(f"Refusing: this script WRITES. Pass --approve {APPROVAL} only for an approved run.")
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

        def snapshot() -> dict:
            d = {}
            for addr, name in READS:
                v, res, err = pk.read1ByteTxRx(port, CONTROLLER_ID, addr)
                d[name] = v if (res == COMM_SUCCESS and not err) else f"READ FAILED: {pk.getTxRxResult(res)}"
            return d

        log = {"time": datetime.now().isoformat(timespec="seconds"), "port": a.port,
               "write_planned": f"ID {CONTROLLER_ID} addr {MODE_ADDR} := {MANAGE}"}
        log["before"] = before = snapshot()
        if before["mode_number"] == MANAGE:
            log["write_sent"] = False
            log["note"] = "mode already 2; nothing written"
        elif not isinstance(before["mode_number"], int):
            log["write_sent"] = False
            log["note"] = "controller did not answer; nothing written"
        else:
            res, err = pk.write1ByteTxRx(port, CONTROLLER_ID, MODE_ADDR, MANAGE)
            log["write_sent"] = True
            log["write_result"] = f"{pk.getTxRxResult(res)} / device error={err}"
            time.sleep(0.5)
        log["after"] = snapshot()
        print(json.dumps(log, indent=2, ensure_ascii=False))
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
