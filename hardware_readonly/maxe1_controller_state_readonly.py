"""READ-ONLY CM-550 (ID 200) state check: which port is bridged to the servo bus?
Written 2026-12-02, NOT YET RUN ON HARDWARE.

Purpose: test hypothesis H1 for the earlier failure ("There is no status packet!" from
servo ID 1 while the iPhone app ran, although ID 200 answered):
  H1: in Task Play mode with the app on BLE, the CM-550 bridges BLE (not USB) to the
      DYNAMIXEL bus, so USB packets addressed to servos are not forwarded.
Registers (CM-550 e-Manual control table, all 1 byte, read access):
  20 Bypass Port (R: 0=BLE 1=UART 2=USB)   21 Mode Number (0 IDLE,1 Task Play,2 Manage,...)
  35 Task Print Port (0 BLE,1 UART,2 USB)  36 App Port (0 BLE,1 UART)   37 App Connected
Sends Protocol 2.0 READ only.  Writes nothing.  A result supports or weakens H1; it does
not prove the routing mechanism.

  py hardware_readonly\\maxe1_controller_state_readonly.py --port COM3 --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

REGS = [(20, "bypass_port", {0: "BLE", 1: "UART", 2: "USB"}),
        (21, "mode_number", {0: "IDLE", 1: "Task Play", 2: "Manage", 3: "Bootloader", 4: "Reboot"}),
        (35, "task_print_port", {0: "BLE", 1: "UART", 2: "USB"}),
        (36, "app_port", {0: "BLE", 1: "UART"}),
        (37, "app_connected", {0: "False", 1: "True"})]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--label", default="", help="free text, e.g. 'iphone app connected'")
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
        for addr, name, meaning in REGS:
            v, res, err = pk.read1ByteTxRx(port, 200, addr)
            if res != COMM_SUCCESS or err:
                out[name] = f"READ FAILED: {pk.getTxRxResult(res)} / device error={err}"
            else:
                out[name] = f"{v} ({meaning.get(v, 'undocumented value')})"
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
