"""READ-ONLY CM-550 (ID 200) power / bus diagnosis: why does servo ID 1 not answer?
Written 2026-12-11 by Claude Code (AI).  NOT YET RUN ON HARDWARE.

Observed 2026-12-11 10:19 (REAL): ID 200 answered (Bypass Port = 2 USB, Mode = 0 IDLE, app not
connected) but servo ID 1 gave "There is no status packet!".  This script reads, from ID 200 only:
  22 Dxl Power Switch (1 B; 0 False / 1 True; "In detecting an error, it sets the value to '0'")
  23 Error Code (2 B)      39 Num of Dxl (1 B)      89 Voltage (1 B, 0.1 V)      90 Temperature (1 B, C)
Source: ROBOTIS CM-550 e-Manual control table, fetched 2026-12-11.  Num of Dxl may only be
refreshed by a scan; this script does NOT trigger a scan.  Sends Protocol 2.0 READ only.

  py hardware_readonly\\maxe1_controller_power_readonly.py --port COM3 --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

REGS = [(22, 1, "dxl_power_switch", {0: "False (DYNAMIXEL power OFF)", 1: "True (DYNAMIXEL power ON)"}),
        (23, 2, "error_code_raw", {}),
        (39, 1, "num_of_dxl", {}),
        (89, 1, "voltage_0p1V", {}),
        (90, 1, "temperature_C", {}),
        (20, 1, "bypass_port", {0: "BLE", 1: "UART", 2: "USB"}),
        (21, 1, "mode_number", {0: "IDLE", 1: "Task Play", 2: "Manage", 3: "Bootloader", 4: "Reboot"})]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--label", default="")
    ap.add_argument("--i-confirm-approved-session", action="store_true")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session")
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
        out = {"time": datetime.now().isoformat(timespec="seconds"), "label": a.label,
               "port": a.port, "instructions_sent": "READ only (ID 200)"}
        for addr, size, name, meaning in REGS:
            if size == 1:
                v, res, err = pk.read1ByteTxRx(port, 200, addr)
            else:
                v, res, err = pk.read2ByteTxRx(port, 200, addr)
            if res != COMM_SUCCESS or err:
                out[name] = f"READ FAILED: {pk.getTxRxResult(res)} / device error={err}"
            elif name == "voltage_0p1V":
                out[name] = f"{v} (= {v / 10:.1f} V)"
            else:
                out[name] = f"{v} ({meaning.get(v, '-')})" if meaning else v
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
