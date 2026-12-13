"""Pure logic for the Gate 1a joint-finder (no SDK import, no serial I/O; testable offline).

* MotionDetector: flags the moment the logged axis starts moving (Present range within a short
  window >= threshold), so the operator does not have to watch numbers.  One event per movement
  episode; the episode ends after `quiet_s` without motion.
* guarded_reader: wraps a block reader and re-reads Torque Enable every `every` blocks.  Any value
  other than 0 raises TorqueNotOff; `max_check_failures` consecutive failed torque reads raise
  TorqueUnconfirmed.  Both are READ-side checks; this is not an emergency stop.
Written 2026-12-11 by Claude Code (AI).  NOT YET RUN ON HARDWARE.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Optional, Sequence

DEFAULT_THRESHOLD_TICKS = 20      # ~1.76 deg at 4096 ticks/rev; same value as validate_gate1 'present_changes'


@dataclass
class MotionEvent:
    elapsed_s: float
    delta_ticks: int          # last - first present within the detection window
    direction: str            # 'increase' | 'decrease'
    present_raw: int


@dataclass
class MotionDetector:
    threshold_ticks: int = DEFAULT_THRESHOLD_TICKS
    window_s: float = 0.5
    quiet_s: float = 1.0
    events: list[MotionEvent] = field(default_factory=list)
    baseline_raw: Optional[int] = None
    min_raw: Optional[int] = None
    max_raw: Optional[int] = None

    def __post_init__(self) -> None:
        if self.threshold_ticks <= 0 or self.window_s <= 0 or self.quiet_s < 0:
            raise ValueError('threshold_ticks and window_s must be > 0, quiet_s >= 0')
        self._win: deque[tuple[float, int]] = deque()
        self._in_motion = False
        self._last_motion_t = float('-inf')

    def update(self, t: float, present: int) -> Optional[MotionEvent]:
        if self.baseline_raw is None:
            self.baseline_raw = present
        self.min_raw = present if self.min_raw is None else min(self.min_raw, present)
        self.max_raw = present if self.max_raw is None else max(self.max_raw, present)
        self._win.append((t, present))
        while self._win and t - self._win[0][0] > self.window_s:
            self._win.popleft()
        vals = [p for _, p in self._win]
        moving = max(vals) - min(vals) >= self.threshold_ticks
        if moving:
            self._last_motion_t = t
            if not self._in_motion:
                self._in_motion = True
                delta = present - self._win[0][1]
                ev = MotionEvent(round(t, 4), delta, 'increase' if delta >= 0 else 'decrease', present)
                self.events.append(ev)
                return ev
        elif self._in_motion and t - self._last_motion_t >= self.quiet_s:
            self._in_motion = False
        return None

    def summary(self) -> dict:
        first = self.events[0] if self.events else None
        return {
            'motion_detected': bool(self.events),
            'n_motion_episodes': len(self.events),
            'first_motion_elapsed_s': first.elapsed_s if first else None,
            'first_motion_direction': first.direction if first else None,
            'present_range_ticks': (self.max_raw - self.min_raw) if self.min_raw is not None else None,
            'threshold_ticks': self.threshold_ticks,
            'events': [vars(e) for e in self.events],
        }


class TorqueNotOff(RuntimeError):
    def __init__(self, value: int, n_checks: int) -> None:
        super().__init__(f'Torque Enable read {value} (not 0) at mid-run check #{n_checks}')
        self.value = value


class TorqueUnconfirmed(RuntimeError):
    pass


BlockResult = tuple[Optional[Sequence[int]], Optional[str]]
TorqueResult = tuple[Optional[int], str]


def guarded_reader(read_block: Callable[[], BlockResult], read_torque: Callable[[], TorqueResult], *,
                   every: int = 20, max_check_failures: int = 3,
                   stats: Optional[dict] = None) -> Callable[[], BlockResult]:
    """Return a reader that, before every `every`-th block read, re-reads Torque Enable."""
    if every < 1 or max_check_failures < 1:
        raise ValueError('every and max_check_failures must be >= 1')
    st = stats if stats is not None else {}
    st.update({'torque_checks': 0, 'torque_check_failures': 0})
    state = {'n': 0, 'fail_run': 0}

    def reader() -> BlockResult:
        state['n'] += 1
        if state['n'] % every == 0:
            v, why = read_torque()
            st['torque_checks'] += 1
            if v is None:
                st['torque_check_failures'] += 1
                state['fail_run'] += 1
                if state['fail_run'] >= max_check_failures:
                    raise TorqueUnconfirmed(f'{state["fail_run"]} consecutive torque reads failed: {why}')
            else:
                state['fail_run'] = 0
                if v != 0:
                    raise TorqueNotOff(v, st['torque_checks'])
        return read_block()

    return reader
