"""SYNTHETIC: batch simulator of the P10 runs for design checks (power, false-positive rate).  NOT REAL DATA.
Written 2026-12-12 by Claude Code (AI).

Simulates R replicates of one run at once (numpy over replicates, 1 ms steps), emulating the frozen gate2 loop:
at loop time t_k the integer goal round(start + offset(t_k)) is written (applied by the servo after `latency_s`), and the
block is read at t_k + comm.  The trial dicts it returns have the keys of the P10 loader, so the frozen-to-be analysis
functions run on them unchanged.  `p10_fixture.PlantBus` uses the same force law (`Mech.load`, `Mech.friction`,
`Mech.drive`) through the real gate2 code; a test checks that both paths agree.

The plant is a phenomenological servo: rate-limited trajectory (Profile Velocity), proportional drive clipped at the
Goal PWM, an external load and Coulomb friction, overdamped motion.  Several *competing* mechanisms can be switched on,
so the analyses can be checked on plants where H_GF is false:
  gravity  : load (G0 + G_per_gram*mass) * cos(theta(q)) / cos(theta(1500)), theta = arm elevation (robot supine,
             decreasing ticks raises the arm on ID 1)
  offset_c : a constant load independent of position and mass (e.g. an internal torque offset)
  spring   : a restoring load -spring_k*(q - spring_q0)/100 (e.g. cable or elastic element)
  F_asym   : direction-dependent friction (more when raising), no load needed
  mu_load  : friction that grows with the load
  soft_sat : drive saturates smoothly (tanh) instead of clipping, so a lower Goal PWM also lowers the gain
All numbers are hand-chosen; they describe hypotheses, not the robot.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace

import numpy as np

from . import p10_commands as P

KP = 5.0
DEG_PER_TICK = 360.0 / 4096
RATE_PER_VEL_UNIT = 469.0 / 30.0


@dataclass(frozen=True)
class Mech:
    # loads (ticks of position error at Kp = 5 PWM units per tick), positive = towards increasing ticks (lowering)
    G0: float = 4.5
    theta1500_deg: float = 20.0
    G_per_gram: float = 0.06
    offset_c: float = 0.0
    spring_k: float = 0.0
    spring_q0: float = 1500.0
    # friction (ticks)
    F: float = 3.9
    F_asym: float = 0.0
    F_per_100_ticks: float = 0.0
    mu_load: float = 0.0
    F_move_sd: float = 0.8
    F_run_sd: float = 0.2
    # variation between sessions and drift over the runs of a session
    session_G_sd: float = 0.0
    session_F_sd: float = 0.0
    drift_G_per_run: float = 0.0
    # servo and measurement
    tau_s: float = 0.03
    latency_s: float = 0.0
    rate_scale: float = 1.0
    soft_sat: bool = False
    noise_ticks: float = 0.3
    interval_s: float = 0.05
    jitter_sd: float = 0.009          # real C4R runs: dt CV median 0.19 (Windows 15.6 ms timer)
    stall_p: float = 0.0
    comm_s: tuple = (0.003, 0.008)
    probe_shift_p: float = 0.03
    start_spread: float = 0.5           # fraction of the start range used (centred)

    def with_(self, **kw) -> 'Mech':
        return replace(self, **kw)

    # ------------------------------------------------------------------------------------------------- force law
    def load(self, q, mass_g, g_shift=0.0):
        th = np.radians(self.theta1500_deg + (1500.0 - q) * DEG_PER_TICK)
        grav = (self.G0 + g_shift + self.G_per_gram * mass_g) * np.cos(th) / math.cos(math.radians(self.theta1500_deg))
        return grav + self.offset_c - self.spring_k * (q - self.spring_q0) / 100.0

    def friction(self, q, net, f_cur, load):
        f = f_cur + self.F_per_100_ticks * (q - 1500.0) / 100.0 + self.mu_load * np.abs(load)
        f = f + np.where(net < 0, self.F_asym, -self.F_asym)
        return np.maximum(f, 0.0)

    def drive(self, e, lim):
        """PWM units from the position error e = traj - q."""
        if self.soft_sat:
            return lim * np.tanh(KP * e / lim)
        return np.clip(KP * e, -lim, lim)


def step(m: Mech, q, traj, goal, f_cur, lim, vmax, mass_g, g_shift, dt):
    """One integration step for arrays of replicates; returns (q, traj, pwm)."""
    traj = traj + np.clip(goal - traj, -vmax * dt, vmax * dt)
    pwm = m.drive(traj - q, lim)
    ld = m.load(q, mass_g, g_shift)
    net = pwm / KP + ld
    f = m.friction(q, net, f_cur, ld)
    move = np.abs(net) > f
    q = np.where(move, q + (net - np.sign(net) * f) / m.tau_s * dt, q)
    return q, traj, pwm


# ------------------------------------------------------------------------------------------------------ batch runs
_TRACE_CACHE: dict = {}


def _trace(name, cond, probe):
    key = (name, cond, int(probe))
    if key not in _TRACE_CACHE:
        _, _, u = P.command_trace(P.COMMANDS[name], cond, float(probe))
        _TRACE_CACHE[key] = u
    return _TRACE_CACHE[key]


def simulate_batch(m: Mech, name: str, cond: P.Condition, rng: np.random.Generator, R: int,
                   g_shift=None, f_shift=None, starts=None) -> list[dict]:
    """R replicates of one run.  g_shift / f_shift: per-replicate session (+ drift) shifts of G0 and F."""
    cmd = P.COMMANDS[name]
    dur = P.duration(cmd)
    lo, hi = cmd.start_range
    if starts is None:
        half = (hi - lo) * m.start_spread / 2
        mid = (lo + hi) / 2
        starts = np.round(rng.uniform(mid - half, mid + half, R)).astype(int)
    probes = starts - rng.choice([-1, 0, 1], R, p=[m.probe_shift_p / 2, 1 - m.probe_shift_p, m.probe_shift_p / 2]) \
        if m.probe_shift_p > 0 else starts.copy()
    g_shift = np.zeros(R) if g_shift is None else np.asarray(g_shift, float)
    f_run = m.F + rng.normal(0, m.F_run_sd, R) + (np.zeros(R) if f_shift is None else np.asarray(f_shift, float))
    # loop times (gate2 schedule with jitter / stalls) and the goals sent
    nmax = int(dur / 0.02) + 4
    dts = m.interval_s + rng.normal(0, m.jitter_sd, (R, nmax)) if m.jitter_sd > 0 else np.full((R, nmax), m.interval_s)
    if m.stall_p > 0:
        dts = dts + (rng.random((R, nmax)) < m.stall_p) * 0.1
    dts = np.clip(dts, 0.02, 0.3)
    tk = np.concatenate([np.zeros((R, 1)), np.cumsum(dts, axis=1)[:, :-1]], axis=1)
    valid = tk <= dur
    goals = np.zeros((R, nmax))
    for r in range(R):
        u = _trace(name, cond, probes[r])
        idx = np.clip(np.round(tk[r] / P.DT_GRID).astype(int), 0, len(u) - 1)
        goals[r] = np.round(starts[r] + (u[idx] - probes[r]))
    tw = np.where(valid, tk + m.latency_s, np.inf)
    comm = rng.uniform(*m.comm_s, (R, nmax))
    tr = np.where(valid, tk + comm, np.inf)
    ar = np.arange(R)
    iw = np.zeros(R, int)
    ir = np.zeros(R, int)
    q = starts + rng.uniform(-0.4, 0.4, R)
    traj = q.copy()
    goal = starts.astype(float)
    f_cur = f_run.copy()
    lim = float(cond.goal_pwm)
    vmax = RATE_PER_VEL_UNIT * cond.profile_velocity * m.rate_scale
    mass = float(cond.mass_g)
    q_out = np.full((R, nmax), np.nan)
    pwm_out = np.full((R, nmax), np.nan)
    dt = 0.001
    t_end = float(np.max(np.where(np.isfinite(tr), tr, 0))) + dt
    n_steps = int(t_end / dt) + 1
    pwm = np.zeros(R)
    for i in range(n_steps):
        now = i * dt
        wi = np.minimum(iw, nmax - 1)
        wm = (now >= tw[ar, wi]) & (iw < nmax)
        if wm.any():
            newg = goals[ar[wm], wi[wm]]
            changed = newg != goal[wm]
            if changed.any():
                idx = ar[wm][changed]
                f_cur[idx] = np.maximum(0.5, f_run[idx] + rng.normal(0, m.F_move_sd, idx.size))
            goal[wm] = newg
            iw[wm] += 1
        q, traj, pwm = step(m, q, traj, goal, f_cur, lim, vmax, mass, g_shift, dt)
        ri = np.minimum(ir, nmax - 1)
        rm = (now >= tr[ar, ri]) & (ir < nmax)
        if rm.any():
            q_out[ar[rm], ri[rm]] = np.round(q[rm] + rng.normal(0, m.noise_ticks, rm.sum()))
            pwm_out[ar[rm], ri[rm]] = np.round(pwm[rm])
            ir[rm] += 1
    out = []
    for r in range(R):
        k = valid[r] & np.isfinite(q_out[r])
        t = tk[r][k]
        dtt = np.diff(t)                      # elapsed time is written with 4 decimals, as gate2 writes it (below)
        cv = float(dtt.std() / dtt.mean())
        out.append({'t': np.round(t - t[0], 4), 'u': goals[r][k], 'q': q_out[r][k], 'pwm': pwm_out[r][k],
                    'start': int(starts[r]), 'probe': int(probes[r]), 'dt_cv': cv, 'excluded': cv > 0.25})
    return out


def simulate_study(m: Mech, study: str, R: int, seed: int, sessions=None, max_rerecords: int = 1) -> list[list[dict]]:
    """R replicates of a whole study in its frozen order (scripts/run_p10_session.py schedule), with the loader's
    dt-CV exclusion and up to max_rerecords re-records of an excluded run (1 = the rule of the first 1000-replicate
    run; 3 = revision-2 rule for exclusions on measurement quality).  Returns, per replicate, the used trial dicts."""
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location('run_p10_session',
                                                  Path(__file__).resolve().parents[2] / 'scripts' / 'run_p10_session.py')
    ses = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ses)
    sessions = sessions or {'A1': ('S1', 'S2'), 'B': ('S1', 'S2')}.get(study, ('S1',))
    rng = np.random.default_rng(seed)
    reps: list[list[dict]] = [[] for _ in range(R)]
    for s in sessions:
        gs = rng.normal(0, m.session_G_sd, R) if m.session_G_sd > 0 else np.zeros(R)
        fs = rng.normal(0, m.session_F_sd, R) if m.session_F_sd > 0 else np.zeros(R)
        for idx, name, cond, k in ses.schedule(study, s):
            g = gs + m.drift_G_per_run * (idx - 1)
            runs = simulate_batch(m, name, cond, rng, R, g, fs)
            for _ in range(max_rerecords):                            # re-record (new run, same conditions)
                bad = [r for r in range(R) if runs[r]['excluded']]
                if not bad:
                    break
                again = simulate_batch(m, name, cond, rng, len(bad), g[bad], fs[bad])
                for j, r in enumerate(bad):
                    runs[r] = again[j]
            for r in range(R):
                z = runs[r]
                if z['excluded']:
                    continue
                label = cond.label(study)
                z.update(experiment=study, command=name, label=label, session=s, repeat=k,
                         condition={'goal_pwm': cond.goal_pwm, 'profile_velocity': cond.profile_velocity,
                                    'mass_g': cond.mass_g, 'comp': cond.comp},
                         file=f'sim_{study}_{s}_{idx:02d}_{name}_{label}_r{k}', stamp=f'{idx:04d}', id=name)
                reps[r].append(z)
    return reps


__all__ = ['Mech', 'step', 'simulate_batch', 'simulate_study', 'KP']
