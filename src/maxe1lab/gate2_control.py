"""Gate 2 single-joint command logic (pure: no SDK import, no serial I/O).

DESIGN_ONLY - NOT RUN ON HARDWARE.  Written 2026-12-11 by Claude Code (AI).
Plan: outputs/real_robot_gate2_2026-12-11/01_GATE2_SAFETY_PLAN_DRAFT.md (draft, researcher review).

The hardware script injects three callables (read, read_block, raw_write).  This module
  * enforces a write allow-list (servo `axis_id` only; addresses 64/100/108/112/116; bounded values),
  * runs read-only preflight checks and refuses to write anything if one fails,
  * bounds every command plan to the approved band before the first write,
  * checks abort rules on every sample, and
  * always attempts Torque OFF (up to 3 times, verified by reading 64) on every exit path.
A software stop is NOT an emergency stop; the researcher's power switch is.
Register facts: ROBOTIS 2XL430-W250 / CM-550 e-Manual control tables (fetched 2026-12-11).
"""
from __future__ import annotations

import time
from dataclasses import asdict, dataclass
from typing import Callable, Optional, Sequence

import numpy as np

from .dxl_snapshot import BLOCK_LENGTH, BLOCK_START, SNAPSHOT_COLUMNS, TickUnwrapper, decode_block
from .synthetic import command as synthetic_command

CONTROLLER_ID = 200
A_DRIVE_MODE, A_OPERATING_MODE, A_TORQUE, A_HW_ERROR = 10, 11, 64, 70
A_GOAL_PWM, A_PROFILE_ACC, A_PROFILE_VEL, A_GOAL_POS = 100, 108, 112, 116
C_MODE, C_VOLTAGE = 21, 89
SIZES = {A_TORQUE: 1, A_GOAL_PWM: 2, A_PROFILE_ACC: 4, A_PROFILE_VEL: 4, A_GOAL_POS: 4}
ALERT_BIT = 0x80
DRIVE_MODE_TORQUE_ON_BY_GOAL_BIT = 0x08
POSITION_CONTROL_MODE = 3
MANAGE_MODE = 2

GATE1A_HAND_RANGE = (990, 1937)      # REAL 2026-12-11, ID 1 moved by hand without problems
APPROVED_AXIS_IDS = (1,)             # only the joint mapped in Gate 1a
HARD_CAPS = {'goal_pwm_max': 354,    # 40 % of PWM Limit 885 (0.113 %/unit)
             'profile_velocity_max': 60,   # 0.229 rpm/unit -> 13.7 rpm
             'profile_accel_max': 200,
             'amplitude_max': 160.0,       # ticks; largest synthetic-pool amplitude
             'duration_max_s': 30.0}

EXTRA_COLUMNS = ['phase', 'commanded_goal_raw', 'command_sent', 'write_status']
GATE2_COLUMNS = SNAPSHOT_COLUMNS + EXTRA_COLUMNS


class Gate2Refused(RuntimeError):
    """Raised before any write when configuration, plan or preflight is not acceptable."""


class WriteNotAllowed(RuntimeError):
    pass


@dataclass(frozen=True)
class Gate2Config:
    axis_id: int = 1
    band_lo: int = 1150
    band_hi: int = 1800
    goal_pwm: int = 265
    profile_velocity: int = 30
    profile_accel: int = 0
    interval_s: float = 0.05
    abort_margin_ticks: int = 20
    tracking_error_ticks: int = 150
    tracking_error_s: float = 0.5
    max_consecutive_comm_failures: int = 3
    temp_abort_c: int = 55
    temp_preflight_max_c: int = 45
    servo_volt_abort_0p1v: int = 108
    controller_volt_min_0p1v: int = 110
    goal_present_max_diff: int = 2
    other_ids: tuple = tuple(range(2, 13))

    def validate(self) -> None:
        bad = []
        if self.axis_id not in APPROVED_AXIS_IDS:
            bad.append(f'axis_id {self.axis_id} not approved')
        if not (GATE1A_HAND_RANGE[0] <= self.band_lo < self.band_hi <= GATE1A_HAND_RANGE[1]):
            bad.append(f'band {self.band_lo}..{self.band_hi} not inside Gate 1a range {GATE1A_HAND_RANGE}')
        if not 1 <= self.goal_pwm <= HARD_CAPS['goal_pwm_max']:
            bad.append('goal_pwm out of 1..cap')
        if not 1 <= self.profile_velocity <= HARD_CAPS['profile_velocity_max']:
            bad.append('profile_velocity out of 1..cap (0 = infinite is not allowed)')
        if not 0 <= self.profile_accel <= HARD_CAPS['profile_accel_max']:
            bad.append('profile_accel out of 0..cap')
        if not 0.02 <= self.interval_s <= 0.2:
            bad.append('interval_s out of 0.02..0.2')
        if self.axis_id in self.other_ids:
            bad.append('axis_id listed among other_ids')
        if bad:
            raise Gate2Refused('; '.join(bad))


@dataclass(frozen=True)
class Plan:
    stage: str
    name: str
    duration_s: float
    offset: Callable[[float], float]      # ticks relative to the start position

    def max_abs_offset(self) -> float:
        t = np.arange(0.0, self.duration_s + 1e-9, 0.001)
        return float(max(abs(self.offset(float(x))) for x in t))


def hold_plan(seconds: float = 5.0) -> Plan:
    return Plan('G2-1', f'hold_{seconds:g}s', seconds, lambda t: 0.0)


def step_plan(amplitude: float = 30.0, reps: int = 3, direction: int = -1) -> Plan:
    """Each repetition: 1 s at start, 1.5 s at direction*amplitude, 1.5 s back at start; then 1 s rest."""
    if direction not in (-1, 1):
        raise ValueError('direction must be -1 or +1')

    def off(t: float) -> float:
        k, r = divmod(t, 4.0)
        if k >= reps:
            return 0.0
        return direction * amplitude if 1.0 <= r < 2.5 else 0.0
    return Plan('G2-2', f'step{int(amplitude)}x{reps}_dir{direction:+d}', 4.0 * reps + 1.0, off)


def pool_plan(family: str, amplitude: float, direction: int = -1) -> Plan:
    """Same waveform as the synthetic candidate pool (synthetic.command, 3.2 s), centred on the
    start position, followed by 1 s at the start position."""
    if direction not in (-1, 1):
        raise ValueError('direction must be -1 or +1')
    synthetic_command(0.0, family, amplitude, center=0.0)  # raises for unknown family

    def off(t: float) -> float:
        if t > 3.2:
            return 0.0
        return direction * float(synthetic_command(t, family, amplitude, center=0.0))
    return Plan('G2-3', f'{family}_amp{int(amplitude)}_dir{direction:+d}', 4.2, off)


ReadFn = Callable[[int, int, int], tuple]          # (id, addr, size) -> (value|None, err|None, dev_err)
BlockFn = Callable[[int], tuple]                    # (id) -> (bytes|None, err|None, dev_err)
WriteFn = Callable[[int, int, int, int], tuple]     # (id, addr, size, value) -> (ok, err|None, dev_err)


class SafeWriter:
    """The only path to raw_write.  Anything outside the allow-list raises WriteNotAllowed."""

    def __init__(self, raw_write: WriteFn, cfg: Gate2Config) -> None:
        self._raw, self.cfg, self.log = raw_write, cfg, []

    def _check(self, dxl_id: int, addr: int, value: int) -> None:
        c = self.cfg
        if dxl_id != c.axis_id:
            raise WriteNotAllowed(f'write to ID {dxl_id} not allowed')
        ok = {A_TORQUE: value in (0, 1),
              A_GOAL_PWM: 1 <= value <= min(c.goal_pwm, HARD_CAPS['goal_pwm_max']),
              A_PROFILE_VEL: 1 <= value <= min(c.profile_velocity, HARD_CAPS['profile_velocity_max']),
              A_PROFILE_ACC: 0 <= value <= HARD_CAPS['profile_accel_max'],
              A_GOAL_POS: c.band_lo <= value <= c.band_hi}
        if addr not in ok:
            raise WriteNotAllowed(f'address {addr} not in allow-list')
        if not ok[addr]:
            raise WriteNotAllowed(f'value {value} not allowed at address {addr}')

    def write(self, dxl_id: int, addr: int, value: int) -> tuple:
        value = int(value)
        self._check(dxl_id, addr, value)
        res = self._raw(dxl_id, addr, SIZES[addr], value)
        self.log.append({'id': dxl_id, 'addr': addr, 'value': value, 'ok': bool(res[0]), 'err': res[1]})
        return res


def preflight(read: ReadFn, read_block: BlockFn, cfg: Gate2Config, plan: Optional[Plan]) -> dict:
    """READ-only checks.  Returns {'pass': bool, 'checks': {...}, 'values': {...}}."""
    cfg.validate()
    v, chk = {}, {}

    def rd(i, a, s):
        val, err, dev = read(i, a, s)
        return None if (err or dev) else val

    v['controller_mode'] = rd(CONTROLLER_ID, C_MODE, 1)
    v['controller_voltage_0p1v'] = rd(CONTROLLER_ID, C_VOLTAGE, 1)
    v['operating_mode'] = rd(cfg.axis_id, A_OPERATING_MODE, 1)
    v['drive_mode'] = rd(cfg.axis_id, A_DRIVE_MODE, 1)
    v['hardware_error'] = rd(cfg.axis_id, A_HW_ERROR, 1)
    v['torque_enable'] = rd(cfg.axis_id, A_TORQUE, 1)
    data, err, dev = read_block(cfg.axis_id)
    blk = decode_block(data) if (data is not None and not err and not (dev or 0) & ALERT_BIT) else None
    v['block'] = blk
    v['others_torque'] = {i: rd(i, A_TORQUE, 1) for i in cfg.other_ids}
    need = plan.max_abs_offset() if plan is not None else 0.0
    v['plan_max_abs_offset'] = need
    chk['controller_in_manage_mode'] = v['controller_mode'] == MANAGE_MODE
    chk['controller_voltage_ok'] = (v['controller_voltage_0p1v'] or 0) >= cfg.controller_volt_min_0p1v
    chk['position_control_mode'] = v['operating_mode'] == POSITION_CONTROL_MODE
    chk['drive_mode_no_torque_on_by_goal'] = (v['drive_mode'] is not None
                                              and not v['drive_mode'] & DRIVE_MODE_TORQUE_ON_BY_GOAL_BIT)
    chk['no_hardware_error'] = v['hardware_error'] == 0
    chk['torque_off_at_start'] = v['torque_enable'] == 0
    chk['block_read_ok'] = blk is not None
    chk['others_torque_off'] = all(x == 0 for x in v['others_torque'].values())
    chk['plan_amplitude_within_cap'] = need <= HARD_CAPS['amplitude_max']
    chk['plan_duration_within_cap'] = plan is None or plan.duration_s <= HARD_CAPS['duration_max_s']
    if blk is not None:
        p = blk['present_position_raw']
        chk['goal_equals_present'] = abs(blk['goal_position_raw'] - p) <= cfg.goal_present_max_diff
        chk['start_leaves_room_for_plan'] = cfg.band_lo + need <= p <= cfg.band_hi - need
        chk['temperature_ok'] = blk['temperature_raw'] <= cfg.temp_preflight_max_c
        v['required_start_window'] = [cfg.band_lo + need, cfg.band_hi - need]
    else:
        chk['goal_equals_present'] = chk['start_leaves_room_for_plan'] = chk['temperature_ok'] = False
    return {'pass': all(chk.values()), 'checks': chk, 'values': v,
            'failed': [k for k, x in chk.items() if not x]}


def run(read: ReadFn, read_block: BlockFn, raw_write: WriteFn, write_row: Callable[[dict], None],
        cfg: Gate2Config, plan: Plan, *, clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        wall: Callable[[], str] = lambda: time.strftime('%Y-%m-%dT%H:%M:%S')) -> dict:
    """Preflight -> configure -> torque on -> follow plan -> torque off (always)."""
    pre = preflight(read, read_block, cfg, plan)
    summary: dict = {'config': asdict(cfg), 'plan': {'stage': plan.stage, 'name': plan.name,
                     'duration_s': plan.duration_s, 'max_abs_offset': pre['values']['plan_max_abs_offset']},
                     'preflight': {k: pre[k] for k in ('pass', 'checks', 'failed')},
                     'preflight_values': {k: x for k, x in pre['values'].items() if k != 'block'},
                     'writes_attempted': False}
    if not pre['pass']:
        summary['stop_reason'] = 'preflight_failed_no_write'
        return summary
    w = SafeWriter(raw_write, cfg)
    ax = cfg.axis_id
    start = int(pre['values']['block']['present_position_raw'])
    summary.update(writes_attempted=True, start_position=start)
    stop_reason, n, ok_rows = 'plan_completed', 0, 0
    torque_written = False
    try:
        # Goal Position is NOT written before torque-on: with torque off the servo mirrored
        # Goal to Present (REAL, Gate 1a), and preflight required |Goal - Present| <= 2 ticks.
        for addr, val in ((A_GOAL_PWM, cfg.goal_pwm), (A_PROFILE_VEL, cfg.profile_velocity),
                          (A_PROFILE_ACC, cfg.profile_accel)):
            okw, err, _ = w.write(ax, addr, val)
            back, rerr, _ = read(ax, addr, SIZES[addr])
            if not okw or rerr or back != val:
                stop_reason = f'configure_failed_addr{addr}'
                return summary
        torque_written = True
        okw, err, _ = w.write(ax, A_TORQUE, 1)
        back, rerr, _ = read(ax, A_TORQUE, 1)
        if not okw or back != 1:
            stop_reason = 'torque_on_not_confirmed'
            return summary
        unwrap = TickUnwrapper()
        t0 = clock()
        next_t, last_sent, fails, track_since = t0, None, 0, None
        while True:
            t = clock() - t0
            if t > plan.duration_s:
                break
            target = int(round(start + plan.offset(t)))
            row = {c: '' for c in GATE2_COLUMNS}
            row.update(sample_index=n, elapsed_s=f'{t:.4f}', wall_time=wall(), axis_id=ax,
                       phase=plan.stage, commanded_goal_raw=target, command_sent=0)
            if target != last_sent:
                okw, err, _ = w.write(ax, A_GOAL_POS, target)
                row['command_sent'], row['write_status'] = 1, 'ok' if okw else f'fail:{err}'
                if okw:
                    last_sent = target
            data, err, dev = read_block(ax)
            abort = None
            if data is None or err:
                row['status'], row['detail'] = 'read_failed', err or 'no data'
                fails += 1
                if fails >= cfg.max_consecutive_comm_failures:
                    abort = 'comm_failures'
            elif dev:
                row['status'], row['detail'] = 'device_error', f'dev_err={dev}'
                abort = 'hardware_alert'
            else:
                fails = 0
                vals = decode_block(data)
                row.update(vals)
                row['tick_unwrapped_ms'] = unwrap.update(vals['realtime_tick_ms'])
                row['status'] = 'ok'
                ok_rows += 1
                p = vals['present_position_raw']
                if not cfg.band_lo - cfg.abort_margin_ticks <= p <= cfg.band_hi + cfg.abort_margin_ticks:
                    abort = 'present_outside_band'
                elif vals['temperature_raw'] >= cfg.temp_abort_c:
                    abort = 'over_temperature'
                elif vals['voltage_raw'] < cfg.servo_volt_abort_0p1v:
                    abort = 'low_voltage'
                if abs(vals['position_trajectory_raw'] - p) > cfg.tracking_error_ticks:
                    track_since = t if track_since is None else track_since
                    if t - track_since >= cfg.tracking_error_s and abort is None:
                        abort = 'tracking_error'
                else:
                    track_since = None
            write_row(row)
            n += 1
            if abort:
                stop_reason = abort
                break
            next_t += cfg.interval_s
            delay = next_t - clock()
            if delay > 0:
                sleep(delay)
    except KeyboardInterrupt:
        stop_reason = 'operator_interrupt'
    except WriteNotAllowed as exc:
        stop_reason = f'write_not_allowed: {exc}'
    finally:
        off = {'attempts': 0, 'confirmed_off': None}
        if torque_written:
            for _ in range(3):
                off['attempts'] += 1
                w.write(ax, A_TORQUE, 0)
                back, rerr, _ = read(ax, A_TORQUE, 1)
                if back == 0 and not rerr:
                    off['confirmed_off'] = True
                    break
            else:
                off['confirmed_off'] = False
        summary.update(stop_reason=stop_reason, samples=n, ok_samples=ok_rows, torque_off=off,
                       writes=w.log, writes_count=len(w.log))
    return summary
