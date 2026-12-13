"""GATE 1a joint finder (Route A, READ-ONLY): which physical joint is servo ID N?
Written 2026-12-11 by Claude Code (AI) as a SEPARATE version; maxe1_snapshot_logger_readonly.py is
unchanged.  NOT YET RUN ON HARDWARE.

Same READ instructions as the snapshot logger (1 byte @64, 31 bytes @116), plus:
  * a big on-screen alert the moment ID N starts moving (no need to watch numbers);
  * Torque Enable re-read every ~1 s during logging; stops if it is not 0 (READ only);
  * at the end, asks the operator to type the joint name and stores it in .summary.json.
What it never sends: any WRITE / REG_WRITE / SYNC_WRITE / BULK / REBOOT / FACTORY_RESET.
The torque checks are software checks, not an E-stop.

Usage (Windows, from research_repo/):
  py hardware_readonly\\maxe1_joint_finder_readonly.py --port COM3 --id 1 --seconds 60 ^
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
from maxe1lab.joint_finder import (MotionDetector, TorqueNotOff,  # noqa: E402
                                   TorqueUnconfirmed, guarded_reader)

BAR = "=" * 60


def alert(lines: list[str]) -> None:
    print("\a\n" + BAR, flush=True)
    for s in lines:
        print("  " + s, flush=True)
    print(BAR + "\n", flush=True)


def ask_joint_name(axis_id: int, enabled: bool) -> str:
    if not enabled or not sys.stdin or not sys.stdin.isatty():
        return ""
    try:
        return input(f"\nID {axis_id}였던 관절 이름을 입력하고 Enter (예: 오른쪽 어깨 / 모르면 그냥 Enter): ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""


def main() -> int:
    ap = argparse.ArgumentParser(description="READ-ONLY joint finder with motion alert (Gate 1a)")
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--id", type=int, default=1)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--interval", type=float, default=0.05)
    ap.add_argument("--threshold-ticks", type=int, default=20)
    ap.add_argument("--torque-check-every", type=int, default=20,
                    help="re-read Torque Enable every N block reads (20 x 0.05 s = about 1 s)")
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "real" / "gate1_incoming"))
    ap.add_argument("--no-prompt", action="store_true", help="do not ask for the joint name at the end")
    ap.add_argument("--i-confirm-approved-session", action="store_true",
                    help="required: the researcher approved this exact read-only session")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session after reading "
              "outputs/real_robot_2026-12-10_gate1a/01_GATE1A_EXECUTION_PACKET.md")
        return 3
    if not 1 <= a.seconds <= 120:
        ap.error("--seconds must be 1..120")

    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler

    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}. R+ Task/R+ Manager 등 다른 프로그램을 닫으세요.")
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
            alert(["ABORT: 토크 OFF가 확인되지 않았습니다.",
                   "관절을 손으로 움직이지 마세요. 기록은 만들어지지 않았습니다.",
                   "이 화면 내용을 그대로 복사해서 보내 주세요."])
            return 5

        def read_block():
            data, res, err = pk.readTxRx(port, a.id, BLOCK_START, BLOCK_LENGTH)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res)
            if err:
                return None, f"device error={err} ({pk.getRxPacketError(err)})"
            return data, None

        stats: dict = {}
        reader = guarded_reader(read_block, torque, every=a.torque_check_every, stats=stats)
        det = MotionDetector(threshold_ticks=a.threshold_ticks)
        counts = {"rows": 0, "ok": 0}

        out_dir = Path(a.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"gate1a_jointfind_axis{a.id}_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        stop_reason = None
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=SNAPSHOT_COLUMNS)
            w.writeheader()

            def write_row(row: dict) -> None:
                w.writerow(row)
                f.flush()
                counts["rows"] += 1
                if row["status"] != "ok":
                    return
                counts["ok"] += 1
                ev = det.update(float(row["elapsed_s"]), int(row["present_position_raw"]))
                if ev is not None:
                    sign = "증가" if ev.direction == "increase" else "감소"
                    alert([f"★ ID {a.id} 움직임 감지!  (t={ev.elapsed_s:.1f}s, 값 {sign} {ev.delta_ticks:+d} tick)",
                           f"지금 손에 잡고 있는 관절이 ID {a.id}입니다.",
                           "관절 이름을 기억하고, 손을 뗀 뒤 그대로 두세요."])
                elif row["sample_index"] % 20 == 0:
                    print(f"  t={row['elapsed_s']}s  present={row['present_position_raw']}", flush=True)

            print(f"기록 시작({a.seconds:.0f}초). 관절을 하나씩 '들어 올리는 방향'으로 먼저, 천천히 조금 움직이세요.\n"
                  "버티거나 제자리로 돌아오는 관절은 즉시 손을 떼세요. Ctrl+C로 언제든 멈출 수 있습니다.",
                  flush=True)
            try:
                summary = poll_snapshots(reader, write_row, axis_id=a.id,
                                         seconds=a.seconds, interval_s=a.interval)
            except KeyboardInterrupt:
                stop_reason = "operator_interrupt"
            except TorqueNotOff as exc:
                stop_reason = "torque_on_detected_mid_run"
                alert(["STOP: 기록 중 토크가 켜졌습니다. 즉시 손을 떼세요.", str(exc),
                       "로봇 전원을 끄고 이 화면 내용을 보내 주세요."])
            except TorqueUnconfirmed as exc:
                stop_reason = "torque_unconfirmed_mid_run"
                alert(["STOP: 토크 상태를 확인할 수 없습니다. 손을 떼세요.", str(exc)])
            if stop_reason is not None:
                n, ok = counts["rows"], counts["ok"]
                summary = {"attempts": n, "ok": ok, "failed": n - ok,
                           "failure_fraction": (n - ok) / n if n else None, "stop_reason": stop_reason}
        t1, why1 = torque()
        det_summary = det.summary()
        if det_summary["motion_detected"]:
            print(f"\n자동 감지 결과: ID {a.id} 움직임 {det_summary['n_motion_episodes']}회, "
                  f"처음 방향 = {det_summary['first_motion_direction']}")
        else:
            print(f"\n자동 감지 결과: ID {a.id}의 움직임이 감지되지 않았습니다 "
                  f"(범위 {det_summary['present_range_ticks']} tick).")
        label = ask_joint_name(a.id, det_summary["motion_detected"] and not a.no_prompt)
        summary.update({"torque_enable_start": t0, "torque_enable_end": t1,
                        "torque_end_read_error": why1, "port": a.port, "baud": a.baud,
                        "axis_id": a.id, "interval_s": a.interval,
                        "provenance": "REAL_HARDWARE_UNREVIEWED", "purpose": "joint_finding",
                        "csv": out.name, "instructions_sent": "READ only",
                        "mid_run_torque_checks": stats.get("torque_checks", 0),
                        "mid_run_torque_check_failures": stats.get("torque_check_failures", 0),
                        "auto_motion_detection": det_summary,
                        "operator_joint_label": label})
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
        print(json.dumps({k: v for k, v in summary.items() if k != "auto_motion_detection"},
                         indent=2, ensure_ascii=False))
        print(f"Saved {out.resolve()}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
