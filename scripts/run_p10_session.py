"""Operator-side sequencer for the P10 studies (written 2026-12-12 by Claude Code (AI)).  DESIGN_ONLY - NOT RUN.

It only calls hardware_write_approved/maxe1_p10_single_joint.py, one run at a time, in the fixed order below, with the
approval phrase for that run.  It must only be started after the researcher approved that study and range of runs.
Between runs it rests >= --rest-s seconds.  It STOPS at the first run that exits non-zero, does not report
stop_reason == plan_completed, or does not report torque_off.confirmed_off == true.  A safely completed run that the
frozen loader EXCLUDES (a measurement-quality reason: sampling irregularity, valid fraction, start moved) is re-recorded
up to MAX_REREC = 3 times; the reason is unrelated to the condition (4 of 81 real gate2 runs had dt CV > 0.25), and every
attempt is kept on disk and in the analysis log.  A fourth exclusion is logged and the order continues.  A safety or
operator stop ends the call; whether to re-record it (once) is the researcher's decision after the cause is known.

Runs that need the researcher's hands are not chained: A2 (arm repositioned between the lo and hi ranges) and M (mass
changed between runs) are run with --from i --to i, one run per call.

  py scripts/run_p10_session.py --study A1 --session S1 --from 1 --to 9
  py scripts/run_p10_session.py --study B --session S1 --from 1 --to 32
  py scripts/run_p10_session.py --list --study B --session S2
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "hardware_write_approved" / "maxe1_p10_single_joint.py"
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab import p10_commands as P  # noqa: E402

MAX_REREC = 3          # re-records of a run excluded on measurement quality (pre-registered, revision 2)

# B: 4 blocks of 8 runs per session; every block holds each target once and each condition twice (Latin square:
# condition of target i in block b = B_CONDITIONS[(i + b + shift) % 4], shift 0 in S1 and 2 in S2); the order inside
# a block is a permutation from numpy.random.default_rng(seed).permutation(8), seeds 2026121211 (S1) / 2026121212 (S2).
# Generated once on 2026-12-12 and written out here, so a different numpy version cannot change it.
_B = {
    "S1": [
           ("B_sine08", "BP"), ("B_mixed", "BPD"), ("B_stair", "BP"), ("B_steps2", "BD"), ("B_sine035", "B0"),
           ("B_tri", "BD"), ("B_msine", "BPD"), ("B_steps", "B0"), ("B_steps", "BP"), ("B_sine08", "BD"),
           ("B_steps2", "BPD"), ("B_sine035", "BP"), ("B_msine", "B0"), ("B_tri", "BPD"), ("B_mixed", "B0"),
           ("B_stair", "BD"), ("B_mixed", "BP"), ("B_sine035", "BD"), ("B_sine08", "BPD"), ("B_steps", "BD"),
           ("B_steps2", "B0"), ("B_msine", "BP"), ("B_stair", "BPD"), ("B_tri", "B0"), ("B_msine", "BD"),
           ("B_tri", "BP"), ("B_mixed", "BD"), ("B_sine08", "B0"), ("B_steps", "BPD"), ("B_sine035", "BPD"),
           ("B_stair", "B0"), ("B_steps2", "BP")],
    "S2": [
           ("B_stair", "BPD"), ("B_tri", "B0"), ("B_steps2", "B0"), ("B_steps", "BD"), ("B_sine08", "BPD"),
           ("B_sine035", "BD"), ("B_mixed", "BP"), ("B_msine", "BP"), ("B_msine", "BD"), ("B_tri", "BP"),
           ("B_sine035", "BPD"), ("B_stair", "B0"), ("B_steps", "BPD"), ("B_mixed", "BD"), ("B_sine08", "B0"),
           ("B_steps2", "BP"), ("B_msine", "BPD"), ("B_sine08", "BP"), ("B_sine035", "B0"), ("B_stair", "BP"),
           ("B_steps", "B0"), ("B_steps2", "BD"), ("B_tri", "BD"), ("B_mixed", "BPD"), ("B_msine", "B0"),
           ("B_tri", "BPD"), ("B_steps", "BP"), ("B_steps2", "BPD"), ("B_stair", "BD"), ("B_mixed", "B0"),
           ("B_sine035", "BP"), ("B_sine08", "BD")]}


def order(study: str, session: str) -> list[tuple[str, P.Condition]]:
    if study == "A1":          # S2 runs the PWM order backwards, so order and drift are balanced over the two sessions
        pw = P.A1_PWM_ORDER if session == "S1" else P.A1_PWM_ORDER[::-1]
        return [("A1_steps", P.Condition(goal_pwm=p)) for p in pw]
    if study == "A2":
        return [(n, P.Condition()) for n in P.A2_ORDER]
    if study == "M":
        return [("M_levels", P.Condition(mass_g=m)) for m in P.M_ORDER]
    if study == "V":
        return [(n, P.Condition(profile_velocity=v)) for v in P.V_ORDER for n in ("V_steps", "V_sine")]
    if study == "B":
        return [(n, P.Condition(comp=c)) for n, c in _B[session]]
    raise ValueError(study)


def schedule(study: str, session: str) -> list[tuple[int, str, P.Condition, int]]:
    seen: dict[tuple, int] = {}
    out = []
    for i, (name, cond) in enumerate(order(study, session), start=1):
        key = (name, cond.label(study))
        seen[key] = seen.get(key, 0) + 1
        out.append((i, name, cond, seen[key]))
    return out


def args_for(study: str, name: str, cond: P.Condition, session: str, k: int) -> list[str]:
    label = cond.label(study)
    phrase = f"P10-{study}-{name.upper()}-{label}-{session}-R{k}-ID1"
    return [sys.executable, str(RUNNER), "--experiment", study, "--command", name, "--pwm", str(cond.goal_pwm),
            "--velocity", str(cond.profile_velocity), "--mass-g", str(cond.mass_g), "--comp", cond.comp,
            "--session", session, "--repeat", str(k), "--approve", phrase]


def run_once(a, idx, name, cond, k, attempt) -> str:
    time.sleep(a.rest_s)
    argv = args_for(a.study, name, cond, a.session, k)      # a re-record keeps the phrase; the file stamp differs
    print(f"[{a.study} {a.session} #{idx} {name} {cond.label(a.study)} r{k} attempt {attempt}]", flush=True)
    r = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", errors="replace")
    print(r.stdout[-1500:], flush=True)
    if r.returncode != 0:
        return "abort"
    m = re.search(r'"stop_reason": "([^"]+)"', r.stdout)
    off = re.search(r'"confirmed_off": (true|false|null)', r.stdout)
    if not m or m.group(1) != "plan_completed" or not off or off.group(1) != "true":
        return "abort"
    if "Loaded OK" in r.stdout:
        return "valid"
    if "EXCLUDED by the frozen rules" in r.stdout:
        return "excluded"
    return "abort"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--study", choices=["A1", "A2", "M", "V", "B"], required=True)
    ap.add_argument("--session", choices=["S1", "S2"], required=True)
    ap.add_argument("--from", dest="first", type=int, default=1)
    ap.add_argument("--to", dest="last", type=int, default=99)
    ap.add_argument("--rest-s", type=float, default=30.0)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    sch = schedule(a.study, a.session)
    if a.list:
        print(json.dumps([{"idx": i, "command": n, "condition": c.label(a.study), "repeat": k,
                           "phrase": args_for(a.study, n, c, a.session, k)[-1]} for i, n, c, k in sch], indent=1))
        return 0
    if a.study in ("A2", "M") and a.last != a.first:
        print("Refusing: A2 and M runs need the researcher's hands between runs; run one index per call.")
        return 3
    for idx, name, cond, k in sch:
        if not a.first <= idx <= a.last:
            continue
        for attempt in range(1, MAX_REREC + 2):
            status = run_once(a, idx, name, cond, k, attempt)
            if status == "abort":
                print(f"STOPPED at #{idx}. No further runs.", flush=True)
                return 2
            if status == "valid":
                break
            if attempt == MAX_REREC + 1:
                print(f"  #{idx} excluded {attempt} times; logged, continuing.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
