"""Operator-side sequencer for the FROZEN C4/R session order (2026-12-12, written by Claude Code (AI)).

It only calls hardware_write_approved/maxe1_c4r_single_joint.py, one run at a time, in the
pre-registered order, with the approval phrase for that run.  The researcher approved the whole
of S1 and S2 (34 runs, ID 1 only) in chat on 2026-12-12 ("오늘 모든 계획을 다 할거야").

Between runs it rests >= --rest-s seconds (runbook: >= 30 s).  It STOPS at the first run that:
  - exits non-zero (start outside window, preflight failure, abort, ...), or
  - does not report stop_reason == plan_completed, or
  - does not report torque_off.confirmed_off == true.
A run that completed safely but is EXCLUDED by the frozen loader rules is re-recorded ONCE
(pre-registration: "an excluded run is re-recorded once ... in the same session"; the researcher
approved up to one re-record per excluded run).  If the re-record is also excluded, it is logged
and the session continues.

  py scripts/run_c4r_session.py --session S1 --from 2 --to 6
  py scripts/run_c4r_session.py --session S1 --from 3 --to 3 --rerecord-first   # re-record only
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "hardware_write_approved" / "maxe1_c4r_single_joint.py"

ORDER = {
    "S1": ["R_step110", "multisine", "small_steps", "R_step110", "R_sine110", "R_step110",
           "R_sine110", "fast_sine", "random_steps", "R_pulse60", "ramps", "chirp", "R_pulse60",
           "stair_mixed", "slow_sine", "R_pulse60", "R_sine110"],
    "S2": ["R_step110", "stair_mixed", "R_sine110", "slow_sine", "chirp", "fast_sine",
           "R_sine110", "R_sine110", "R_pulse60", "R_step110", "R_step110", "ramps", "R_pulse60",
           "small_steps", "R_pulse60", "multisine", "random_steps"],
}


def schedule(session: str) -> list[tuple[int, str, int]]:
    seen: dict[str, int] = {}
    out = []
    for i, name in enumerate(ORDER[session], start=1):
        seen[name] = seen.get(name, 0) + 1
        out.append((i, name, seen[name] if name.startswith("R_") else 1))
    return out


def temps(csv_path: Path) -> tuple[int | None, int | None]:
    with csv_path.open(encoding="utf-8-sig") as f:
        t = [int(r["temperature_raw"]) for r in csv.DictReader(f) if r.get("temperature_raw")]
    return (min(t), max(t)) if t else (None, None)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", choices=["S1", "S2"], required=True)
    ap.add_argument("--from", dest="first", type=int, required=True)
    ap.add_argument("--to", dest="last", type=int, required=True)
    ap.add_argument("--rest-s", type=float, default=30.0)
    ap.add_argument("--rerecord-first", action="store_true",
                    help="the first run in range already has one excluded attempt: do only its re-record")
    a = ap.parse_args()
    for idx, name, k in schedule(a.session):
        if not a.first <= idx <= a.last:
            continue
        attempts = (2,) if (a.rerecord_first and idx == a.first) else (1, 2)
        for attempt in attempts:  # attempt 2 = the single pre-registered re-record
            status = run_once(a, idx, name, k, attempt)
            if status == "abort":
                print(f"STOPPED at {a.session} #{idx} {name} r{k} attempt {attempt}. "
                      "No further runs.", flush=True)
                return 2
            if status == "valid":
                print(f"  OK {a.session} #{idx} (attempt {attempt})", flush=True)
                break
            if attempt == 2:
                print(f"  {a.session} #{idx} {name} r{k}: re-record also EXCLUDED; "
                      "logged, continuing (all attempts are reported).", flush=True)
    return 0


def run_once(a, idx: int, name: str, k: int, attempt: int) -> str:
    """Returns 'valid', 'excluded' (completed safely but excluded by frozen rules) or 'abort'."""
    phrase = f"C4R-{name.upper()}-{a.session}-R{k}-ID1"
    tag = "" if attempt == 1 else " RE-RECORD"
    print(f"\n=== {a.session} #{idx} {name} r{k}{tag}: rest {a.rest_s:.0f} s ===", flush=True)
    time.sleep(a.rest_s)
    p = subprocess.run([sys.executable, str(RUNNER), "--command", name, "--session",
                        a.session, "--repeat", str(k), "--approve", phrase],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    out = p.stdout + p.stderr
    print(out.strip()[-1500:], flush=True)
    m = re.search(r"\{.*\}", out, re.S)
    summ = {}
    if m:
        try:
            summ = json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    saved = re.search(r"Saved (.+\.csv)", out)
    if saved:
        lo, hi = temps(Path(saved.group(1).strip()))
        print(f"  temperature {lo}-{hi} C", flush=True)
    safe = (p.returncode == 0 and summ.get("stop_reason") == "plan_completed"
            and summ.get("torque_off", {}).get("confirmed_off") is True and saved)
    if not safe:
        return "abort"
    if "Loaded OK" in out:
        return "valid"
    if "EXCLUDED by the frozen rules" in out:
        return "excluded"
    return "abort"


if __name__ == "__main__":
    raise SystemExit(main())
