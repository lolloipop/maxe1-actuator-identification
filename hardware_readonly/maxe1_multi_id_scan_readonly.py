"""READ-ONLY multi-ID joint scanner (Phase 4 joint mapping): which servo ID moves when a joint is moved by hand?
Written 2026-12-12 by Claude Code (AI).

Sends Protocol 2.0 READ instructions only:
  * Torque Enable (64, 1 byte) of every scanned ID at start, then one ID per loop (round robin) during logging;
  * Present Position (132, 4 bytes) of every scanned ID each loop.
What it never sends: any WRITE / REG_WRITE / SYNC_WRITE / BULK / REBOOT / FACTORY_RESET.
Aborts before logging unless every scanned ID reads Torque Enable == 0; stops if a later check is not 0.
These are software checks, not an E-stop.  All torque must be OFF: joints are moved by a human hand.

Output: data/real/gate1_incoming/gate1a_multiscan_<stamp>_REAL_HARDWARE_UNREVIEWED.csv (+ .summary.json)

  py hardware_readonly\\maxe1_multi_id_scan_readonly.py --port COM3 --seconds 120 --i-confirm-approved-session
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
from maxe1lab.multi_id_scan import MultiIdMotion  # noqa: E402

TORQUE_ENABLE_ADDR = 64
PRESENT_POSITION_ADDR = 132


def to_signed32(v: int) -> int:
    return v - (1 << 32) if v >= (1 << 31) else v


def main() -> int:
    ap = argparse.ArgumentParser(description="READ-ONLY multi-ID joint scanner")
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--ids", default="2-12", help="e.g. 2-12 or 2,3,5")
    ap.add_argument("--seconds", type=float, default=120.0)
    ap.add_argument("--threshold-ticks", type=int, default=20)
    ap.add_argument("--out-dir", default=str(ROOT / "data" / "real" / "gate1_incoming"))
    ap.add_argument("--i-confirm-approved-session", action="store_true")
    a = ap.parse_args()
    if not a.i_confirm_approved_session:
        print("Refusing to open the port: pass --i-confirm-approved-session for an approved read-only session")
        return 3
    if not 1 <= a.seconds <= 600:
        ap.error("--seconds must be 1..600")
    if "-" in a.ids:
        lo, hi = (int(x) for x in a.ids.split("-"))
        ids = list(range(lo, hi + 1))
    else:
        ids = [int(x) for x in a.ids.split(",")]
    if not ids or any(not 1 <= i <= 252 for i in ids):
        ap.error("bad --ids")

    from dynamixel_sdk import COMM_SUCCESS, PacketHandler, PortHandler

    port, pk = PortHandler(a.port), PacketHandler(2.0)
    if not port.openPort():
        print(f"Cannot open {a.port}")
        return 4
    try:
        if not port.setBaudRate(a.baud):
            print(f"Cannot set {a.baud} bps")
            return 4

        def torque(sid: int) -> int | None:
            v, res, err = pk.read1ByteTxRx(port, sid, TORQUE_ENABLE_ADDR)
            return v if res == COMM_SUCCESS and not err else None

        def present(sid: int) -> int | None:
            v, res, err = pk.read4ByteTxRx(port, sid, PRESENT_POSITION_ADDR)
            return to_signed32(v) if res == COMM_SUCCESS and not err else None

        t0s = {sid: torque(sid) for sid in ids}
        print(f"READ-ONLY {a.port}: Torque Enable at start {t0s}")
        if any(v != 0 for v in t0s.values()):
            print("ABORT: torque not confirmed OFF on every ID. Do not move joints by hand. Nothing logged.")
            return 5

        det = MultiIdMotion(ids, threshold_ticks=a.threshold_ticks)
        out_dir = Path(a.out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / f"gate1a_multiscan_{stamp}_REAL_HARDWARE_UNREVIEWED.csv"
        stop_reason = "duration_reached"
        torque_checks, rr = 0, 0
        print(f"Logging {a.seconds:.0f} s.  Move ONE joint at a time, slowly, by hand.  Ctrl+C stops safely.")
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(["elapsed_s", "wall_time", "id", "present_position_raw", "status"])
            start = time.perf_counter()
            last_beat = 0.0
            try:
                while (t := time.perf_counter() - start) < a.seconds:
                    for sid in ids:
                        p = present(sid)
                        te = time.perf_counter() - start
                        w.writerow([f"{te:.4f}", datetime.now().isoformat(timespec="milliseconds"), sid,
                                    "" if p is None else p, "ok" if p is not None else "read_failed"])
                        ev = det.update(sid, te, p)
                        if ev == "start":
                            print(f"\n  >>>>>  ID {sid} 움직임 감지  (t={te:5.1f}s, 위치 {p})  <<<<<", flush=True)
                        elif ev == "end":
                            tr = det.tracks[sid]
                            print(f"         ID {sid} 멈춤 (이번 범위 {tr.episodes[-1][2]}–{tr.episodes[-1][3]})",
                                  flush=True)
                    sid = ids[rr % len(ids)]
                    rr += 1
                    tv = torque(sid)
                    torque_checks += 1
                    if tv != 0:
                        stop_reason = f"torque_check_failed_id{sid}_{tv}"
                        print(f"STOP: Torque Enable of ID {sid} read {tv}. Stop moving joints.")
                        break
                    if t - last_beat >= 5:
                        moving = [s for s in ids if det.tracks[s].moving]
                        print(f"  t={t:5.1f}s  움직이는 ID: {moving if moving else '없음'}", flush=True)
                        last_beat = t
                    f.flush()
            except KeyboardInterrupt:
                stop_reason = "operator_interrupt"
        t_end = {sid: torque(sid) for sid in ids}
        summ = {"provenance": "REAL_HARDWARE_UNREVIEWED", "purpose": "joint_mapping_multi_id",
                "instructions_sent": "READ only", "port": a.port, "baud": a.baud, "ids": ids,
                "seconds": a.seconds, "threshold_ticks": a.threshold_ticks, "stop_reason": stop_reason,
                "torque_enable_start": t0s, "torque_enable_end": t_end, "mid_run_torque_checks": torque_checks,
                "csv": out.name, "per_id": det.summary()}
        out.with_suffix(".summary.json").write_text(json.dumps(summ, indent=2, ensure_ascii=False) + "\n",
                                                    encoding="utf-8")
        print("\n=== 결과 (움직인 ID만) ===")
        for sid in ids:
            s = summ["per_id"][str(sid)]
            if s["episodes"]:
                print(f"  ID {sid}: 범위 {s['min']}–{s['max']} ({s['range_ticks']} ticks), "
                      f"움직임 {len(s['episodes'])}회, 처음 t={s['episodes'][0]['start_s']}s")
        print(f"Saved {out.resolve()}")
        return 0 if stop_reason in ("duration_reached", "operator_interrupt") else 6
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
