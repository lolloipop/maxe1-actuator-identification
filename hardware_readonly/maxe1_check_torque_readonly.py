"""Read-only torque state check for ROBOTIS MAX-E1 (2XL430) via CM-550 USB.

No register writes, no torque enable, no motion. Close R+ Task/Manager first.
"""
import argparse
from dynamixel_sdk import PortHandler, PacketHandler, COMM_SUCCESS


def read_reg(packet, port, dxl_id, address, size):
    fun = {1: packet.read1ByteTxRx, 2: packet.read2ByteTxRx, 4: packet.read4ByteTxRx}[size]
    value, result, error = fun(port, dxl_id, address)
    if result != COMM_SUCCESS or error:
        return None, f"{packet.getTxRxResult(result)} / device error={error}"
    return value, None


def main():
    p = argparse.ArgumentParser(description="Read-only MAX-E1 torque / position check")
    p.add_argument("--port", default="COM3")
    p.add_argument("--baud", type=int, default=57600)
    p.add_argument("--id", type=int, default=1)
    args = p.parse_args()
    port = PortHandler(args.port)
    packet = PacketHandler(2.0)
    if not port.openPort():
        raise SystemExit(f"Cannot open {args.port}: close R+ Manager and R+ Task first")
    try:
        if not port.setBaudRate(args.baud):
            raise SystemExit(f"Cannot use baud rate {args.baud}")
        print(f"READ-ONLY: {args.port}, {args.baud} bps, axis ID {args.id}")
        for title, address, size in [
            ("Torque Enable",64,1),
            ("Hardware Error Status",70,1),
            ("Goal Position",116,4),
            ("Present Position",132,4),
            ("Present PWM",124,2),
            ("Present Load",126,2),
            ("Input Voltage (0.1V)",144,2),
        ]:
            value, err = read_reg(packet,port,args.id,address,size)
            if err:
                print(f"  {title}: READ FAILED: {err}")
            elif title == "Torque Enable":
                print(f"  {title}: {value} ({'ON' if value == 1 else 'OFF' if value == 0 else 'unexpected'})")
            elif title == "Input Voltage (0.1V)":
                print(f"  {title}: {value} = {value/10:.1f} V")
            else:
                if title in ("Present PWM", "Present Load") and value >= 32768:
                    value -= 65536
                print(f"  {title}: {value}")
        print("No commands to move a joint or change torque were sent.")
    finally:
        port.closePort()


if __name__ == '__main__':
    main()
