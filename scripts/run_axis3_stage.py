"""Operator-side helper for ID 3 stages (2026-12-12, Claude Code (AI)): rest >= --rest-s, then run ONE approved stage
through hardware_write_approved/maxe1_axis3_single_joint.py with its phrase, and print a short movement summary
(direction of the first motion, position range, PWM range, temperature).  It never runs a second stage.

  py scripts/run_axis3_stage.py --stage A3_step30
"""
from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNNER = ROOT / "hardware_write_approved" / "maxe1_axis3_single_joint.py"
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab.axis3_config import STAGE_ORDER  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", required=True, choices=list(STAGE_ORDER))
    ap.add_argument("--rest-s", type=float, default=30.0)
    a = ap.parse_args()
    print(f"rest {a.rest_s:.0f} s before {a.stage}", flush=True)
    time.sleep(a.rest_s)
    p = subprocess.run([sys.executable, str(RUNNER), "--stage", a.stage, "--approve", f"AX3-{a.stage.upper()}-ID3"],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = p.stdout + p.stderr
    print(out.strip()[-1800:], flush=True)
    m = re.search(r"Saved (.+\.csv)", out)
    if m:
        with Path(m.group(1).strip()).open(encoding="utf-8-sig") as f:
            rows = [r for r in csv.DictReader(f) if r["status"] == "ok"]
        pos = [int(r["present_position_raw"]) for r in rows]
        pwm = [int(r["present_pwm_raw"]) for r in rows]
        tmp = [int(r["temperature_raw"]) for r in rows]
        s0 = pos[0]
        first = next((q for q in pos if abs(q - s0) >= 5), None)
        print(f"  position {min(pos)}..{max(pos)} (start {s0}); first move "
              f"{'none' if first is None else ('+ (value up)' if first > s0 else '- (value down)')}; "
              f"PWM {min(pwm)}..{max(pwm)}; temperature {min(tmp)}-{max(tmp)} C", flush=True)
    return p.returncode


if __name__ == "__main__":
    raise SystemExit(main())
