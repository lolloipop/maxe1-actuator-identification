"""SYNTHETIC TEST FIXTURE for the P10 code path.  Written 2026-12-12 by Claude Code (AI).  NOT REAL DATA.

A fake bus (read / read_block / raw_write, the callables gate2_control.run takes) backed by a simulated servo whose
force law is p10_fastsim.step (one law for both synthetic paths): Profile-Velocity-limited trajectory, proportional
drive Kp*(traj - q) clipped at the Goal PWM, a load (by default gravity: (G0 + G_per_gram*mass)*cos(elevation),
robot supine, decreasing ticks raises the arm on ID 1) and Coulomb friction F.  With the defaults the settling errors
after a move are about s_raise = G + F and s_lower = F - G ticks (the H_GF picture), but every competing mechanism of
p10_fastsim.Mech (constant offset, spring, direction-dependent or load-dependent friction, soft saturation, latency)
can be switched on, so the analyses can be checked on plants where H_GF is false.
The parameters are hand-chosen (G 4.5, F 3.9 ticks resemble p9); they are NOT estimates of anything.

record() runs the frozen gate2_control.run against this bus with a simulated clock and writes the CSV + summary in the
exact layout of hardware_write_approved/maxe1_p10_single_joint.py, so the frozen loader and the P10 analyses can be
tested end to end.  It refuses to write under data/real/.
"""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from . import p10_commands as P
from .dxl_snapshot import encode_block
from .gate2_control import A_GOAL_POS, A_GOAL_PWM, A_PROFILE_VEL, A_TORQUE, GATE2_COLUMNS, run
from .p10_fastsim import RATE_PER_VEL_UNIT, Mech, step

LABEL = 'SYNTHETIC_FIXTURE_NOT_REAL'
PlantParams = Mech            # one parameter set and one force law for both synthetic paths (see p10_fastsim)


@dataclass
class PlantBus:
    """SYNTHETIC: one servo (ID 1), other IDs idle, CM-550 at ID 200; physics = p10_fastsim.step."""
    start: float
    mass_g: float = 0.0
    params: Mech = field(default_factory=Mech)
    seed: int = 0

    def __post_init__(self):
        self.rng = np.random.default_rng(self.seed)
        self.mem = {(200, 21): 2, (200, 89): 114, (1, 10): 0, (1, 11): 3, (1, A_TORQUE): 0, (1, 70): 0,
                    (1, A_GOAL_PWM): 885, (1, 108): 0, (1, A_PROFILE_VEL): 0}
        for i in range(2, 13):
            self.mem[(i, A_TORQUE)] = 0
        self.q = np.array([float(self.start)])
        self.traj = self.q.copy()
        self.goal = int(round(self.start))
        self._applied = np.array([float(self.goal)])
        self._pending: list[tuple[float, int]] = []
        self.F_run = self.params.F + self.rng.normal(0, self.params.F_run_sd)
        self.F = np.array([self.F_run])
        self.clock = 0.0
        self._sim_t = 0.0
        self.pwm = np.zeros(1)

    def _advance(self) -> None:
        dt = 0.001
        on = self.mem[(1, A_TORQUE)] == 1
        vmax = RATE_PER_VEL_UNIT * max(self.mem[(1, A_PROFILE_VEL)], 1) * self.params.rate_scale
        lim = float(self.mem[(1, A_GOAL_PWM)])
        while self._sim_t + dt <= self.clock:
            self._sim_t += dt
            while self._pending and self._pending[0][0] <= self._sim_t:
                g = self._pending.pop(0)[1]
                if g != self._applied[0]:
                    self.F = np.array([max(0.5, self.F_run + self.rng.normal(0, self.params.F_move_sd))])
                self._applied = np.array([float(g)])
            if not on:
                self.traj, self.pwm = self.q.copy(), np.zeros(1)
                continue
            self.q, self.traj, self.pwm = step(self.params, self.q, self.traj, self._applied, self.F, lim, vmax,
                                               float(self.mass_g), 0.0, dt)

    # ------------------------------------------------------------------------------------------- bus API (gate2)
    def read(self, i, addr, size):
        if i == 1 and addr == A_GOAL_POS:
            return self.goal, None, 0
        return self.mem.get((i, addr), 0), None, 0

    def read_block(self, i):
        self.clock += float(self.rng.uniform(*self.params.comm_s))
        self._advance()
        if self.mem[(1, A_TORQUE)] == 0:
            self.goal = int(round(self.q[0]))              # REAL observation: Goal mirrors Present with torque off
            self._applied = np.array([float(self.goal)])
        p = int(round(self.q[0] + self.rng.normal(0, self.params.noise_ticks)))
        traj = int(round(self.traj[0])) if self.mem[(1, A_TORQUE)] else p
        return encode_block({'goal_position_raw': self.goal, 'present_position_raw': p,
                             'position_trajectory_raw': traj, 'present_pwm_raw': int(round(self.pwm[0])),
                             'temperature_raw': 32, 'voltage_raw': 114,
                             'realtime_tick_ms': int(self.clock * 1000) % 32768}), None, 0

    def raw_write(self, i, addr, size, value):
        self._advance()
        if addr == A_GOAL_POS:
            self.goal = int(value)
            self._pending.append((self.clock + self.params.latency_s, int(value)))
        self.mem[(i, addr)] = int(value)
        return True, None, 0

    def sleep(self, d: float) -> None:
        self.clock += d

    def now(self) -> float:
        return self.clock


def _refuse_real(root: Path) -> None:
    parts = [x.lower() for x in Path(root).resolve().parts]
    if any(a == 'data' and b == 'real' for a, b in zip(parts, parts[1:])):
        raise ValueError('synthetic fixtures must never be written under data/real/')


def record(out_root: Path, experiment: str, command: str, cond: P.Condition, session: str, repeat: int,
           start: int, stamp: str, params: PlantParams | None = None, seed: int = 0) -> Path:
    """One simulated run written like the P10 runner writes a real one (file name, CSV columns, summary keys)."""
    _refuse_real(out_root)
    cmd = P.COMMANDS[command]
    bus = PlantBus(float(start), cond.mass_g, params or PlantParams(), seed)
    label = cond.label(experiment)
    plan = P.plan_for(command, cond, start)
    out_dir = Path(out_root) / experiment / session
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f'p10_{experiment}_{command}_{label}_{session}_r{repeat}_axis1_{stamp}_{LABEL}.csv'
    with out.open('x', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=GATE2_COLUMNS)
        w.writeheader()
        summary = run(bus.read, bus.read_block, bus.raw_write, w.writerow, cond.config(), plan,
                      clock=bus.now, sleep=bus.sleep, wall=lambda: 'SYNTHETIC')
    summary.update(provenance=LABEL, csv=out.name, experiment=experiment, command=command, condition_label=label,
                   condition={'goal_pwm': cond.goal_pwm, 'profile_velocity': cond.profile_velocity,
                              'mass_g': cond.mass_g, 'comp': cond.comp},
                   session=session, repeat=repeat, start_probe=start, home=cmd.home, window=cmd.window, start_range=list(cmd.start_range),
                   plant_params=asdict(bus.params), plant_F_this_run=bus.F_run)
    out.with_suffix('.summary.json').write_text(json.dumps(summary, indent=2, default=str) + '\n', encoding='utf-8')
    return out


def build_study(out_root: Path, study: str, params: PlantParams | None = None, seed: int = 0,
                sessions=('S1',)) -> list[Path]:
    """Every run of a study in the frozen order of scripts/run_p10_session.py (imported lazily: it lives in scripts/)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('run_p10_session',
                                                  Path(__file__).resolve().parents[2] / 'scripts' / 'run_p10_session.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    rng = np.random.default_rng(seed)
    paths, k = [], 0
    for s in sessions:
        for idx, name, cond, rep in mod.schedule(study, s):
            cmd = P.COMMANDS[name]
            lo, hi = cmd.start_range
            start = int(rng.integers(lo + (hi - lo) // 4, hi - (hi - lo) // 4 + 1))
            k += 1
            stamp = f'20000101_{k // 3600:02d}{(k // 60) % 60:02d}{k % 60:02d}'
            paths.append(record(out_root, study, name, cond, s, rep, start, stamp, params, seed * 1000 + k))
    return paths


__all__ = ['LABEL', 'PlantParams', 'PlantBus', 'record', 'build_study']
