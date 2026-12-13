"""READ-ONLY bus diagnosis: which DYNAMIXEL IDs answer a unicast PING through the CM-550?
Written 2026-12-11 by Claude Code (AI).  NOT YET RUN ON HARDWARE.

Context (REAL, 2026-12-11): ID 200 answers.  Voltage was 0.0 V, then 11.1 V after external power
was connected.  Servo ID 1 still gave "There is no status packet!".
This script sends only:
  - Protocol 2.0 READ to ID 200: 12 Baud Rate (DYNAMIXEL), 22 Dxl Power Switch, 89 Voltage,
    21 Mode Number, 20 Bypass Port.  Addresses are from the CM-550 e-Manual (fetched 2026-12-11).
    The meaning of each raw baud value is NOT decoded here; it is printed raw.
  - Protocol 2.0 unicast PING to IDs --first..--last, one at a time (no broadcast).

  py hardware_readonly\\maxe1_bus_scan_readonly.py --port COM3 --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime

CTRL = [(12, "dxl_baud_rate_raw"), (22, "dxl_power_switch"), (89, "voltage_0p1V"),
        (21, "mode_number"), (20, "bypass_port")]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--first", type=int, default=1)
    ap.add_argument("--last", type=int, default=30)
    ap.add_argument("--label", default="")
    ap.add_argument("--i-confirm-approved-session", action="store_true")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session")
        return 3
    if not (0 <= a.first <= a.last <= 252):
        ap.error("--first/--last must satisfy 0 <= first <= last <= 252 (no broadcast)")
    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler
    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}")
        return 4
    try:
        if not port.setBaudRate(a.baud):
            print(f"Cannot set {a.baud} bps")
            return 4
        out = {"time": datetime.now().isoformat(timespec="seconds"), "label": a.label, "port": a.port,
               "pc_baud": a.baud, "instructions_sent": "READ (ID 200) + unicast PING only"}
        for addr, name in CTRL:
            v, res, err = pk.read1ByteTxRx(port, 200, addr)
            out[name] = v if (res == COMM_SUCCESS and not err) else \
                f"READ FAILED: {pk.getTxRxResult(res)} / device error={err}"
        found = {}
        for i in range(a.first, a.last + 1):
            model, res, err = pk.ping(port, i)
            if res == COMM_SUCCESS:
                found[str(i)] = {"model_number": model, "device_error": err}
        out["ping_range"] = f"{a.first}..{a.last}"
        out["responding_ids"] = found
        out["n_responding"] = len(found)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
