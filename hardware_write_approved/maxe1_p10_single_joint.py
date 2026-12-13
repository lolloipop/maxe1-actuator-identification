"""P10: PC commands to ONE servo (ID 1, right shoulder) for the mechanism (A1, A2, M, V) and compensation (B) studies.
WRITES TORQUE / GOAL (and Goal PWM / Profile Velocity, within the frozen SafeWriter limits).
DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-12 by Claude Code (AI).

Plan: outputs/weekend_2026-12-12/06_PHYSICAL_AI_RESEARCH_PLAN_KR.md; pre-registration drafts in
results/run_2026-12-12_p10_prereg/.  Every run needs its own approval phrase; the researcher approves each study.

Same write path as C4/R: maxe1lab.gate2_control.run with its SafeWriter (ID 1 only; addresses 64, 100, 108, 112, 116;
Goal Position inside 1150..1800; offsets <= 160 ticks; duration <= 30 s; abort rules every sample; Torque OFF on every
exit path).  What differs per condition:
  A1: Goal PWM from maxe1lab.p10_commands.A1_PWM_ORDER (all <= 265, the value used so far: less force, never more)
  V : Profile Velocity 15 / 30 / 45 (<= hard cap 60)
  M : nothing in software; --mass-g only labels the mass the researcher attached (recorded in the summary)
  B : the command shape (compensated target); servo settings as C4/R
The power switch, operated by a person, is the emergency stop; this software is not.

Usage
  --dry-run --experiment B --command B_steps --comp BD --start 1500
  --experiment A1 --command A1_steps --pwm 45 --session S1 --repeat 1 --approve P10-A1-A1_STEPS-PWM45-S1-R1-ID1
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
from maxe1lab import p10_commands as P  # noqa: E402
from maxe1lab.dxl_snapshot import BLOCK_LENGTH, BLOCK_START, decode_block  # noqa: E402
from maxe1lab.gate2_control import GATE2_COLUMNS, Gate2Refused, run  # noqa: E402

MAX_REPEAT = 4


def phrase_for(experiment: str, command: str, label: str, session: str, repeat: int) -> str:
    return f"P10-{experiment}-{command.upper()}-{label}-{session}-R{repeat}-ID1"


def condition_from(a) -> P.Condition:
    return P.Condition(goal_pwm=a.pwm, profile_velocity=a.velocity, mass_g=a.mass_g, comp=a.comp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600)
    ap.add_argument("--experiment", required=True, choices=sorted(P.EXPERIMENTS))
    ap.add_argument("--command", required=True, choices=sorted(P.COMMANDS))
    ap.add_argument("--pwm", type=int, default=265)
    ap.add_argument("--velocity", type=int, default=30)
    ap.add_argument("--mass-g", type=int, default=0)
    ap.add_argument("--comp", default="B0", choices=sorted(P.B_CONDITIONS))
    ap.add_argument("--session", choices=["S1", "S2"])
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--start", type=int, help="dry run only: hypothetical start position")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--out-root", default=str(ROOT / "data" / "real" / "p10_incoming"))
    ap.add_argument("--approve", default="")
    a = ap.parse_args()
    cmd = P.COMMANDS[a.command]
    cond = condition_from(a)
    if cmd.experiment != a.experiment:
        print(f"Refusing: {a.command} belongs to experiment {cmd.experiment}")
        return 3
    if cond not in P.allowed_conditions(a.experiment):
        print(f"Refusing: condition {cond} is not pre-registered for {a.experiment}")
        return 3
    label = cond.label(a.experiment)
    if a.dry_run:
        res = P.check(a.command, cond, a.start)
        print(json.dumps({"command": a.command, "description": cmd.description, **res},
                         indent=2, ensure_ascii=False, default=float))
        return 0 if res["pass"] else 3
    if a.session is None or not 1 <= a.repeat <= MAX_REPEAT:
        print(f"Refusing: give --session S1|S2 and --repeat 1..{MAX_REPEAT}")
        return 3
    need = phrase_for(a.experiment, a.command, label, a.session, a.repeat)
    if a.approve != need:
        print(f"Refusing: this script WRITES torque/goal. Approved runs pass --approve {need}")
        return 3
    cfg = cond.config()
    try:
        cfg.validate()
    except Gate2Refused as exc:
        print(f"Refusing: {exc}")
        return 3
    if not P.check(a.command, cond)["pass"]:
        print("Refusing: offline command check failed")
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
        readers = {1: pk.read1ByteTxRx, 2: pk.read2ByteTxRx, 4: pk.read4ByteTxRx}
        writers = {1: pk.write1ByteTxRx, 2: pk.write2ByteTxRx, 4: pk.write4ByteTxRx}

        def read(i, addr, size):
            v, res, err = readers[size](port, i, addr)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res), err
            if size == 4 and v >= 1 << 31:
                v -= 1 << 32
            return v, None, err

        def read_block(i):
            data, res, err = pk.readTxRx(port, i, BLOCK_START, BLOCK_LENGTH)
            if res != COMM_SUCCESS:
                return None, pk.getTxRxResult(res), err
            return data, None, err

        def raw_write(i, addr, size, value):
            if value < 0:
                value += 1 << (8 * size)
            res, err = writers[size](port, i, addr, value)
            return (res == COMM_SUCCESS and not err), (None if res == COMM_SUCCESS else pk.getTxRxResult(res)), err

        data, err, dev = read_block(cfg.axis_id)
        if data is None or err or dev:
            print(f"Read-only probe failed ({err or dev}); nothing was written.")
            return 6
        probe = int(decode_block(data)["present_position_raw"])
        if not cmd.start_ok(probe):
            print(f"Start {probe} is outside {cmd.start_range[0]}..{cmd.start_range[1]}. 토크 OFF 상태에서 팔을 손으로 옮긴 뒤 "
                  "다시 실행하세요. Nothing was written.")
            return 6
        plan = P.plan_for(a.command, cond, probe)
        print(f"\n{a.experiment} {a.command} {label} {a.session} r{a.repeat}: start {probe}, {plan.duration_s:.1f} s, "
              f"Goal PWM {cfg.goal_pwm}, Profile Velocity {cfg.profile_velocity}, mass label {cond.mass_g} g. "
              "3초 뒤 ID 1 토크 ON. 멈추려면 지금 Ctrl+C. 전원 스위치에 손을 두세요.")
        for k in (3, 2, 1):
            print(f"  {k}...", flush=True)
            time.sleep(1.0)
        out_dir = Path(a.out_root) / a.experiment / a.session
        out_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out = out_dir / (f"p10_{a.experiment}_{a.command}_{label}_{a.session}_r{a.repeat}_axis1_{stamp}"
                         "_REAL_HARDWARE_UNREVIEWED.csv")
        with out.open("x", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
            w.writeheader()

            def write_row(row):
                w.writerow(row)
                f.flush()
            summary = run(read, read_block, raw_write, write_row, cfg, plan)
        summary.update(provenance="REAL_HARDWARE_UNREVIEWED", csv=out.name, approve_phrase=a.approve,
                       experiment=a.experiment, command=a.command, condition_label=label,
                       condition={"goal_pwm": cond.goal_pwm, "profile_velocity": cond.profile_velocity,
                                  "mass_g": cond.mass_g, "comp": cond.comp},
                       session=a.session, repeat=a.repeat, start_probe=probe, home=cmd.home, window=cmd.window, start_range=list(cmd.start_range),
                       command_description=cmd.description, time=datetime.now().isoformat(timespec="seconds"))
        out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False,
                                                               default=str) + "\n", encoding="utf-8")
        print(json.dumps({k: summary.get(k) for k in ("stop_reason", "samples", "ok_samples", "torque_off",
                                                      "writes_count", "start_position")}, indent=2, ensure_ascii=False))
        if not (summary.get("torque_off") or {}).get("confirmed_off", True):
            print("WARNING: 토크 OFF를 확인하지 못했습니다. 로봇 전원 스위치를 끄세요.")
        from maxe1lab.real_trials import load_gate2_trial
        try:
            z = load_gate2_trial(out)
            print(f"Loaded OK: {z['n_valid']} valid samples, dt CV {z['dt_cv']:.2f}")
        except ValueError as exc:
            print(f"EXCLUDED by the frozen rules: {exc}  (re-record once, with a new approval)")
        print(f"Saved {out.resolve()}")
        return 0
    finally:
        port.closePort()


if __name__ == "__main__":
    raise SystemExit(main())
