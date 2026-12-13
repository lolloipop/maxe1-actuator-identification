"""Read-only CM-550 IMU connection check (ROBOTIS Protocol 2.0).

Reads only RAM addresses 102 (Roll) and 104 (Pitch) from controller ID 200.
Never writes registers, enables torque, commands motions or updates firmware.

Usage (Windows):
  py maxe1_imu_readonly.py --port COM3
"""
import argparse
import csv
import time
from datetime import datetime
from pathlib import Path

from dynamixel_sdk import PortHandler, PacketHandler, COMM_SUCCESS


def signed16(value):
    return value - 65536 if value >= 32768 else value


def main():
    parser = argparse.ArgumentParser(description='Read CM-550 IMU only (NO writes)')
    parser.add_argument('--port', default='COM3')
    parser.add_argument('--baud', type=int, default=57600)
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--interval', type=float, default=0.2)
    args = parser.parse_args()
    if args.seconds <= 0 or args.interval < 0.1:
        parser.error('seconds > 0 and interval >= 0.1 are required')
    port = PortHandler(args.port)
    packet = PacketHandler(2.0)
    if not port.openPort():
        print('ERROR: Cannot open port. Close R+ Task / R+ Manager and check COM port.')
        return
    try:
        if not port.setBaudRate(args.baud):
            print(f'ERROR: Cannot configure baud rate {args.baud}.')
            return
        print(f'READ ONLY: CM-550 ID 200 at {args.port}, {args.baud} bps.')
        print('Reading Roll/Pitch (addresses 102/104); no write or motor commands.')
        print('If another program is using this COM port, stop and close that program.')
        records = []
        successes = 0
        failures = 0
        start = time.monotonic()
        next_read = start
        while time.monotonic() - start < args.seconds:
            now = time.monotonic()
            if now < next_read:
                time.sleep(min(next_read - now, 0.05))
                continue
            elapsed = time.monotonic() - start
            vals = []
            errors = []
            for addr in (102, 104):
                raw, result, error = packet.read2ByteTxRx(port, 200, addr)
                if result != COMM_SUCCESS or error != 0:
                    errors.append(packet.getTxRxResult(result) if result != COMM_SUCCESS else packet.getRxPacketError(error))
                    vals.append(None)
                else:
                    vals.append(round(signed16(raw) / 100.0, 2))
            ok = len(errors) == 0
            successes += int(ok)
            failures += int(not ok)
            row = {'elapsed_s':round(elapsed, 3), 'roll_deg': vals[0], 'pitch_deg': vals[1], 'status':'ok' if ok else 'fail'}
            records.append(row)
            if len(records) == 1 or len(records) % 10 == 0 or not ok:
                detail = f' ({errors[0]})' if errors else ''
                print(f"t={elapsed:5.1f}s roll={str(vals[0]):>6} pitch={str(vals[1]):>6} {row['status']}{detail}")
            next_read += args.interval
        filename = Path.cwd() / f"maxe1_imu_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        with filename.open('w', newline='', encoding='utf-8-sig') as handle:
            writer = csv.DictWriter(handle, fieldnames=['elapsed_s','roll_deg','pitch_deg','status'])
            writer.writeheader()
            writer.writerows(records)
        print(f'Completed: {successes} successful samples, {failures} failed samples.')
        print('Saved:', filename)
    finally:
        port.closePort()


if __name__ == '__main__':
    main()
