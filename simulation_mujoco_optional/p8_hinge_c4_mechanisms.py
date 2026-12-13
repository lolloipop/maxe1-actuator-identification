"""Phase 8 (MUJOCO_ENGINE, ABSTRACT, NOT MAX-E1): which simple mechanisms give a direction-dependent settling error?
Written 2026-12-12 by Claude Code (AI).  Run after MuJoCo was installed with the researcher's approval.

An abstract 1-DoF hinge (one horizontal link, position actuator = P control, force limit) is driven by exactly the
C4/R Goal sequences (c4_commands.sampled, 20 Hz writes, start 1500) through a velocity profile of 469 ticks/s
(Profile Velocity 30 x 0.229 rpm).  Four variants:
  none           no gravity, no joint friction
  load           gravity on (constant-sign torque over +-13 deg)
  friction       joint Coulomb friction (frictionloss), no gravity
  load+friction  both
The magnitudes are NOT identified from MAX-E1: they are chosen so that the static offsets are about 5 ticks (load) and
about 4 ticks (friction), the order of the real 1500-level decomposition (mean 4.6, half-difference 3.2 ticks).
Holds are scored with the same definition as the frozen analysis (analyze_c4r.holds).
This can only show which mechanism FAMILIES produce the observed pattern; it does not identify the real cause.
Output: results/run_p8_mujoco_2026-12-12/p8_mechanisms.json (label MUJOCO_ENGINE_ABSTRACT_NOT_MAXE1).
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from pathlib import Path

import mujoco
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.c4_commands import C4_NAMES, COMMANDS, HOME, R_NAMES, sampled  # noqa: E402
from maxe1lab.models import DEG_PER_TICK  # noqa: E402

spec = importlib.util.spec_from_file_location('analyze_c4r', ROOT / 'scripts' / 'analyze_c4r.py')
A = importlib.util.module_from_spec(spec)
spec.loader.exec_module(A)

OUT = ROOT / 'results' / 'run_p8_mujoco_2026-12-12'
TICK_RAD = math.radians(DEG_PER_TICK)
PROFILE_TICKS_S = 30 * 0.229 * 360 / 60 / DEG_PER_TICK          # about 469 ticks/s
M, LC = 0.10, 0.10                                               # link mass (kg), centre of mass (m)
G_TORQUE = M * 9.81 * LC
LOAD_TICKS, FRICTION_TICKS, SAT_TICKS = 5.0, 4.0, 53.0           # static offsets; force limit at 53 ticks (PWM 265 / 5)
KP = G_TORQUE / (LOAD_TICKS * TICK_RAD)
FRICTION = KP * FRICTION_TICKS * TICK_RAD
INERTIA = M * (2 * LC) ** 2 / 3
DAMPING = 2 * math.sqrt(KP * INERTIA)                            # about critical
# MuJoCo frictionloss is a soft constraint: with the default solreffriction the joint creeps to the target within a
# 0.6 s hold (no settling error at all).  0.001 s (= 2 x timestep, the stiffest allowed) is used; the sensitivity of
# the friction variant to this solver setting is reported in the output.
SOLREF_FRICTION = "0.001 1"

XML = f"""<mujoco model="ABSTRACT_1DOF_NOT_MAXE1">
 <compiler angle="radian"/>
 <option timestep="0.0005" integrator="implicitfast" gravity="0 0 -9.81"/>
 <worldbody>
  <body name="link">
   <joint name="hinge" type="hinge" axis="0 1 0" damping="{DAMPING:.6f}" frictionloss="0"
          solreffriction="{SOLREF_FRICTION}"/>
   <geom type="capsule" fromto="0 0 0 {2 * LC} 0 0" size="0.01" mass="{M}"/>
  </body>
 </worldbody>
 <actuator>
  <position name="servo" joint="hinge" kp="{KP:.6f}" forcerange="{-KP * SAT_TICKS * TICK_RAD:.6f} {KP * SAT_TICKS * TICK_RAD:.6f}"
            forcelimited="true"/>
 </actuator>
</mujoco>"""


def simulate(model, name: str, gravity: bool, friction: bool) -> dict:
    model.opt.gravity[:] = (0, 0, -9.81) if gravity else (0, 0, 0)
    model.dof_frictionloss[0] = FRICTION if friction else 0.0
    data = mujoco.MjData(model)
    c = COMMANDS[name]
    t_grid = np.arange(0.0, c.duration + 1e-9, 0.05)
    goals = sampled(name, HOME, t_grid)
    # settle at HOME under the variant's load before t = 0 (as the real arm rests before torque on)
    data.qpos[0] = 0.0
    data.ctrl[0] = 0.0
    for _ in range(4000):
        mujoco.mj_step(model, data)
    data.time = 0.0
    prof = float(HOME)
    q = np.empty(len(t_grid))
    steps = int(round(0.05 / model.opt.timestep))
    for k, g in enumerate(goals):
        q[k] = HOME + data.qpos[0] / TICK_RAD
        for _ in range(steps):
            dmax = PROFILE_TICKS_S * model.opt.timestep
            prof += min(max(g - prof, -dmax), dmax)
            data.ctrl[0] = (prof - HOME) * TICK_RAD
            mujoco.mj_step(model, data)
    return {'t': t_grid, 'u': goals.astype(float), 'q': np.round(q), 'file': f'sim_{name}', 'session': 'SIM',
            'command': name}


def main() -> None:
    model = mujoco.MjModel.from_xml_string(XML)
    variants = {'none': (False, False), 'load': (True, False), 'friction': (False, True), 'load+friction': (True, True)}
    rep = {'label': 'MUJOCO_ENGINE_ABSTRACT_NOT_MAXE1', 'mujoco_version': mujoco.__version__,
           'note': 'Abstract hinge; magnitudes chosen, not identified. Shows mechanism families only; not the real cause.',
           'params': {'kp_Nm_per_rad': KP, 'frictionloss_Nm': FRICTION, 'damping': DAMPING, 'gravity_torque_Nm': G_TORQUE,
                      'load_ticks': LOAD_TICKS, 'friction_ticks': FRICTION_TICKS, 'profile_ticks_s': PROFILE_TICKS_S,
                      'force_limit_ticks': SAT_TICKS, 'solreffriction': SOLREF_FRICTION},
           'real_reference_C4': {'mean_down_ticks': 8.53, 'mean_up_ticks': 0.93,
                                 'level_1500': {'e_down': 7.86, 'e_up': 1.38}},
           'variants': {}}
    for v, (g, f) in variants.items():
        trials = [simulate(model, n, g, f) for n in list(C4_NAMES) + list(R_NAMES)]
        rows = A.holds([z for z in trials if z['command'] in C4_NAMES])
        dn = [r['err_ticks'] for r in rows if r['direction'] == 'down']
        up = [r['err_ticks'] for r in rows if r['direction'] == 'up']
        rep['variants'][v] = {'n_down': len(dn), 'n_up': len(up), 'mean_down_ticks': float(np.mean(dn)),
                              'mean_up_ticks': float(np.mean(up)), 'diff_ticks': float(np.mean(dn) - np.mean(up)),
                              'level_decomposition': A.level_decomposition(rows)['levels']}
        print(v, {k: round(x, 2) if isinstance(x, float) else x for k, x in rep['variants'][v].items()
                  if k != 'level_decomposition'}, flush=True)
    sens = {}
    for sr in ('default', '0.02 1', '0.005 1', '0.001 1'):
        xml = XML.replace(f'solreffriction="{SOLREF_FRICTION}"', '' if sr == 'default' else f'solreffriction="{sr}"')
        rows = A.holds([simulate(mujoco.MjModel.from_xml_string(xml), n, False, True) for n in C4_NAMES])
        sens[sr] = {'mean_down_ticks': float(np.mean([r['err_ticks'] for r in rows if r['direction'] == 'down'])),
                    'mean_up_ticks': float(np.mean([r['err_ticks'] for r in rows if r['direction'] == 'up']))}
    rep['friction_variant_sensitivity_to_solreffriction'] = sens
    print('sensitivity', sens, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / 'p8_mechanisms.json').write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print('saved', OUT / 'p8_mechanisms.json')


if __name__ == '__main__':
    main()
