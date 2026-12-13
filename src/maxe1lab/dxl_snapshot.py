"""Route A: one-transaction READ of a contiguous 2XL430-W250 RAM block (no hardware here).

The old probe read Goal, Present, Velocity, PWM, Load and Voltage in six separate
transactions, so Goal and Present were never from the same instant.  Reading
addresses 116..146 in ONE Protocol 2.0 READ instruction returns all fields from a
single status packet, plus the servo's own Realtime Tick.

Address provenance:
  116 Goal Position, 124 Present PWM, 126 Present Load, 128 Present Velocity,
  132 Present Position, 144 Present Input Voltage: used by the previously executed
  read-only probe on the real robot (REAL_STATIC success) and listed in the e-Manual.
  120 Realtime Tick, 122 Moving, 123 Moving Status, 136/140 trajectories,
  146 Present Temperature: e-Manual (fetched via summary; page text not verbatim-checked)
  -> flagged 'doc_summary' below; verify on the 2XL430-W250 e-Manual before relying.
This module contains NO write function and no SDK import.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional, Sequence

BLOCK_START = 116
BLOCK_END = 146                      # inclusive (Present Temperature, 1 byte)
BLOCK_LENGTH = BLOCK_END - BLOCK_START + 1   # 31 bytes
TORQUE_ENABLE_ADDR = 64
REALTIME_TICK_MODULUS = 32768        # 0..32767 ms, then resets to 0 (doc_summary)


@dataclass(frozen=True)
class FieldSpec:
    name: str
    address: int
    size: int
    signed: bool
    provenance: str  # 'probe_verified' | 'doc_summary'


FIELDS: tuple[FieldSpec, ...] = (
    FieldSpec("goal_position_raw", 116, 4, True, "probe_verified"),
    FieldSpec("realtime_tick_ms", 120, 2, False, "doc_summary"),
    FieldSpec("moving", 122, 1, False, "doc_summary"),
    FieldSpec("moving_status", 123, 1, False, "doc_summary"),
    FieldSpec("present_pwm_raw", 124, 2, True, "probe_verified"),
    FieldSpec("present_load_raw", 126, 2, True, "probe_verified"),
    FieldSpec("present_velocity_raw", 128, 4, True, "probe_verified"),
    FieldSpec("present_position_raw", 132, 4, True, "probe_verified"),
    FieldSpec("velocity_trajectory_raw", 136, 4, True, "doc_summary"),
    FieldSpec("position_trajectory_raw", 140, 4, True, "doc_summary"),
    FieldSpec("voltage_raw", 144, 2, False, "probe_verified"),
    FieldSpec("temperature_raw", 146, 1, False, "doc_summary"),
)

SNAPSHOT_COLUMNS = ["sample_index", "elapsed_s", "wall_time", "axis_id", "status", "detail",
                    "tick_unwrapped_ms"] + [f.name for f in FIELDS]


def _le(data: Sequence[int], offset: int, size: int, signed: bool) -> int:
    value = 0
    for i in range(size):
        b = data[offset + i]
        if not 0 <= b <= 255:
            raise ValueError(f"byte out of range at offset {offset + i}: {b}")
        value |= b << (8 * i)
    if signed and value >= 1 << (8 * size - 1):
        value -= 1 << (8 * size)
    return value


def decode_block(data: Sequence[int]) -> dict[str, int]:
    """Decode the 31-byte little-endian block starting at address 116."""
    if len(data) != BLOCK_LENGTH:
        raise ValueError(f"expected {BLOCK_LENGTH} bytes, got {len(data)}")
    return {f.name: _le(data, f.address - BLOCK_START, f.size, f.signed) for f in FIELDS}


def encode_block(values: dict[str, int]) -> list[int]:
    """Inverse of decode_block; used ONLY to build synthetic test fixtures."""
    out = [0] * BLOCK_LENGTH
    for f in FIELDS:
        v = values.get(f.name, 0)
        if v < 0:
            v += 1 << (8 * f.size)
        for i in range(f.size):
            out[f.address - BLOCK_START + i] = (v >> (8 * i)) & 0xFF
    return out


class TickUnwrapper:
    """Unwraps the servo's 15-bit millisecond tick.  Valid only while consecutive
    successful samples are < 32.767 s apart (true for any interval used here)."""

    def __init__(self) -> None:
        self._last: Optional[int] = None
        self.total = 0

    def update(self, tick: int) -> int:
        if self._last is not None:
            self.total += (tick - self._last) % REALTIME_TICK_MODULUS
        self._last = tick
        return self.total


# read_block() -> (bytes or None, error text or None); sdk-specific code lives in the
# hardware_readonly script, so this loop is testable with a fake reader.
BlockReader = Callable[[], tuple[Optional[Sequence[int]], Optional[str]]]


def poll_snapshots(read_block: BlockReader, write_row: Callable[[dict], None], *,
                   axis_id: int, seconds: float, interval_s: float,
                   clock: Callable[[], float] = time.monotonic,
                   sleep: Callable[[float], None] = time.sleep,
                   wall: Callable[[], str] = lambda: time.strftime("%Y-%m-%dT%H:%M:%S"),
                   max_consecutive_failures: int = 20) -> dict:
    """Fixed-rate polling. Every attempt yields a row (ok or read_failed), so the
    failure rate is measurable -- unlike the old probe, which could not count attempts."""
    if interval_s < 0.02:
        raise ValueError("interval below 20 ms is not supported for this logger")
    unwrap = TickUnwrapper()
    start = clock()
    next_t = start
    n = ok = consecutive_fail = 0
    stop_reason = "duration_reached"
    while clock() - start < seconds:
        t = clock() - start
        data, err = read_block()
        row = {c: "" for c in SNAPSHOT_COLUMNS}
        row.update({"sample_index": n, "elapsed_s": f"{t:.4f}", "wall_time": wall(),
                    "axis_id": axis_id})
        if err is None and data is not None:
            try:
                vals = decode_block(data)
                row.update(vals)
                row["tick_unwrapped_ms"] = unwrap.update(vals["realtime_tick_ms"])
                row["status"] = "ok"
                ok += 1
                consecutive_fail = 0
            except ValueError as exc:
                row["status"], row["detail"] = "decode_failed", str(exc)
                consecutive_fail += 1
        else:
            row["status"], row["detail"] = "read_failed", err or "no data"
            consecutive_fail += 1
        write_row(row)
        n += 1
        if consecutive_fail >= max_consecutive_failures:
            stop_reason = "too_many_consecutive_failures"
            break
        next_t += interval_s
        delay = next_t - clock()
        if delay > 0:
            sleep(delay)
    return {"attempts": n, "ok": ok, "failed": n - ok,
            "failure_fraction": (n - ok) / n if n else None, "stop_reason": stop_reason}
