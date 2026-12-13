"""SYNTHETIC C4/R captures for testing scripts/analyze_c4r.py.  NOT real data.

Written 2026-12-11 by Claude Code (AI).  Writes Gate 2-format CSV + .summary.json files whose names end in
_SYNTHETIC_FIXTURE.csv into OUT/S1 and OUT/S2.  Refuses to write anywhere under data/real/.
The 'servo' is m2_asym.rollout_asym with a chosen truth theta plus Gaussian noise, sampled on an irregular host clock
(intervals 31/47/62 ms, as seen on 2026-12-11), with the command sampled exactly as gate2_control.run would send it.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.c4_commands import C4_NAMES, COMMANDS, R_NAMES, sampled  # noqa: E402
from maxe1lab.gate2_control import GATE2_COLUMNS  # noqa: E402
from maxe1lab.m2_asym import rollout_asym  # noqa: E402

TRUTHS = {'M2b_like': [0.02, 1, 2.0, 2.0, 468.0, 3.5],      # symmetric deadzone + bias (direction-dependent offset)
          'M2_like': [0.02, 1, 1.3, 1.3, 471.0, 0.0]}       # no offset


def write_capture(folder: Path, name: str, session: str, repeat: int, start: int, truth: list, rng,
                  stamp: str, noise: float = 0.7, probe: int | None = None) -> Path:
    c = COMMANDS[name]
    n = int(c.duration / 0.05) + 2
    dt = rng.choice([0.031, 0.047, 0.062], size=n, p=[0.12, 0.6, 0.28])
    t = np.r_[0.0, np.cumsum(dt)]
    t = t[t <= c.duration]
    u = sampled(name, start, t)
    q = np.round(rollout_asym(t, u, float(start), truth) + rng.normal(0, noise, len(t)))
    q[0] = start
    stage = 'C4' if c.role == 'C4' else 'R'
    path = folder / f'c4r_{stage}_{name}_{session}_r{repeat}_axis1_{stamp}_SYNTHETIC_FIXTURE.csv'
    with path.open('w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
        w.writeheader()
        for k in range(len(t)):
            w.writerow({**{col: '' for col in GATE2_COLUMNS}, 'sample_index': k, 'elapsed_s': f'{t[k]:.4f}',
                        'axis_id': 1, 'status': 'ok', 'goal_position_raw': int(u[k]),
                        'present_position_raw': int(q[k]), 'commanded_goal_raw': int(u[k]), 'phase': stage})
    side = {'provenance': 'SYNTHETIC_FIXTURE', 'stop_reason': 'plan_completed', 'torque_off': {'confirmed_off': True},
            'plan': {'stage': stage, 'name': name, 'duration_s': c.duration},
            'config': {'goal_pwm': 265, 'profile_velocity': 30, 'profile_accel': 0},
            'start_position': start, 'start_probe': start if probe is None else probe, 'session': session,
            'repeat': repeat, 'preflight_values': {'controller_voltage_0p1v': 121}}
    path.with_suffix('.summary.json').write_text(json.dumps(side, indent=2) + '\n', encoding='utf-8')
    return path


def make(out: Path, truth: str = 'M2b_like', seed: int = 0) -> list[Path]:
    out = Path(out).resolve()
    if (ROOT / 'data' / 'real').resolve() in out.parents or out == (ROOT / 'data' / 'real').resolve():
        raise SystemExit('refusing to write synthetic files under data/real/')
    rng = np.random.default_rng(seed)
    files, k = [], 0
    for s in ('S1', 'S2'):
        (out / s).mkdir(parents=True, exist_ok=True)
        jobs = [(n, 1) for n in C4_NAMES] + [(n, r) for r in (1, 2, 3) for n in R_NAMES]
        for name, rep in jobs:
            k += 1
            start = int(rng.integers(1465, 1536))
            stamp = f"2026121{3 if s == 'S2' else 2}_{10 + k // 60:02d}{k % 60:02d}00"
            files.append(write_capture(out / s, name, s, rep, start, TRUTHS[truth], rng, stamp))
    return files


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('out', type=Path)
    ap.add_argument('--truth', choices=sorted(TRUTHS), default='M2b_like')
    ap.add_argument('--seed', type=int, default=0)
    a = ap.parse_args()
    print(f'{len(make(a.out, a.truth, a.seed))} SYNTHETIC files in {a.out}')


if __name__ == '__main__':
    main()
