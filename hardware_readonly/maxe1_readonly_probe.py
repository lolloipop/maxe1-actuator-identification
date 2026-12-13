"""MAX-E1/CM-550 COM-port, READ-ONLY Protocol 2.0 communication test.

Does NOT write to any motor/controller register. Does NOT enable torque or move joints.
Note: successful R+ Manager connection DOES NOT guarantee direct SDK access through CM-550 USB.
"""
import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

try:
    from dynamixel_sdk import PortHandler, PacketHandler, COMM_SUCCESS
except ImportError:
    raise SystemExit("Install SDK: py -m pip install dynamixel-sdk")


def to_signed(value, bits):
    return value - (1 << bits) if value >= (1 << (bits - 1)) else value


def main():
    parser = argparse.ArgumentParser(description="MAX-E1 read-only telemetry probe")
    parser.add_argument("--port", default="COM3")
    parser.add_argument("--baud", type=int, default=57600)
    parser.add_argument("--id", type=int, default=1, help="DYNAMIXEL axis ID")
    parser.add_argument("--seconds", type=float, default=15)
    parser.add_argument("--interval", type=float, default=0.1)
    args = parser.parse_args()
    ph = PortHandler(args.port)
    pk = PacketHandler(2.0)
    print(f"Opening {args.port} at {args.baud} bps; read-only, no motion commands.", flush=True)
    if not ph.openPort():
        raise SystemExit(f"Cannot open {args.port}. Close R+ Manager, R+ Task and other COM programs.")
    try:
        if not ph.setBaudRate(args.baud):
            raise SystemExit("Cannot set baud rate")
        print("Testing Protocol 2.0 PING (controller ID 200, axis ID %d)..." % args.id)
        for device_id in [200, args.id]:
            model, result, error = pk.ping(ph, device_id)
            if result == COMM_SUCCESS and error == 0:
                print(f"  ID {device_id}: responds; model={model}")
            else:
                print(f"  ID {device_id}: no usable response; {pk.getTxRxResult(result)}, device_error={error}")
        model, result, error = pk.ping(ph, args.id)
        if result != COMM_SUCCESS or error != 0:
            print("\nNo direct Protocol 2.0 read from the motor via CM-550 USB.")
            print("This DOES NOT mean the robot is disconnected or defective: R+ Manager may use a different path.")
            print("Do not change firmware, ID, baud rate or bypass settings. Use R+ Task/pycm logging pathway next.")
            return

        output = Path(f"maxe1_axis{args.id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        columns = ["wall_time", "elapsed_s", "axis_id", "goal_position_raw", "present_position_raw", "present_velocity_raw", "present_pwm_raw", "present_load_raw", "voltage_raw", "status"]
        successes = 0
        with output.open("w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            start = time.monotonic()
            next_read = start
            while time.monotonic() - start < args.seconds:
                elapsed = time.monotonic() - start
                vals = {}
                specs = [
                    ("goal_position_raw", 116, 4, True),
                    ("present_position_raw", 132, 4, True),
                    ("present_velocity_raw", 128, 4, True),
                    ("present_pwm_raw", 124, 2, True),
                    ("present_load_raw", 126, 2, True),
                    ("voltage_raw", 144, 2, False),
                ]
                issues = []
                for name, address, size, signed in specs:
                    if size == 4:
                        value, result, error = pk.read4ByteTxRx(ph, args.id, address)
                    else:
                        value, result, error = pk.read2ByteTxRx(ph, args.id, address)
                    if result == COMM_SUCCESS and error == 0:
                        vals[name] = to_signed(value, size * 8) if signed else value
                    else:
                        vals[name] = ""
                        issues.append(name)
                status = "ok" if not issues else "read_failed:" + ",".join(issues)
                if not issues:
                    successes += 1
                writer.writerow({"wall_time": datetime.now().isoformat(timespec="milliseconds"), "elapsed_s": f"{elapsed:.4f}", "axis_id": args.id, **vals, "status": status})
                next_read += args.interval
                delay = next_read - time.monotonic()
                if delay > 0:
                    time.sleep(delay)
        print(f"Saved {output.resolve()} | complete samples: {successes}")
        print("The measurements are raw register values; they are not direct torque/energy measurements.")
    finally:
        ph.closePort()


if __name__ == "__main__":
    main()
