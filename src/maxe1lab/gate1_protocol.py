"""MAXE1-LOG/0: a declared line protocol for Route B (CM-550 task -> USB print -> PC).

STATUS: DESIGN_ONLY / UNVERIFIED_HARDWARE.  Nothing here has been observed on a real
CM-550.  This module never touches hardware; it only interprets text lines.

Documented facts this protocol relies on (ROBOTIS CM-550 e-Manual control table):
  * address 35  "Task Print Port" (RW, 0=BLE, 1=UART, 2=USB)
  * address 55  "Print Number LF" (W, 4 byte, range -32768 ~ 32767)
  * address 124 "millis" (R, 4 byte, 1 ms)
NOT documented (therefore treated as unknown and handled defensively):
  * exact text form of a printed number (assumed: optional sign + decimal digits),
  * the line terminator (accepted: LF, CR LF, or CR),
  * USB print throughput / buffering, and whether R+ Task must be attached.

Frame on the wire = 7 consecutive printed numbers, one per line:
    HEADER(-31111), seq, device_ms_mod, goal_raw, present_raw, motion_playing, checksum
  seq            frame counter modulo MODULUS (task increments by 1 per frame)
  device_ms_mod  CM-550 millis modulo MODULUS (keeps value inside the print range)
  checksum       C-style remainder of (seq + device_ms_mod + goal + present + playing)
                 by MODULUS.  For the non-negative values expected in position mode
                 C-style and Python remainders agree.
Goal and present are read by the task in two separate bus transactions, so they are
NOT an atomic snapshot; the gap between the reads is unknown.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Iterator, Optional

PROTOCOL_NAME = "MAXE1-LOG/0"
PROTOCOL_STATUS = "DESIGN_ONLY_UNVERIFIED_HARDWARE"
HEADER = -31111
MODULUS = 30000
PRINT_MIN, PRINT_MAX = -32768, 32767
PAYLOAD_FIELDS = ("seq", "device_ms_mod", "goal_position_raw", "present_position_raw",
                  "motion_playing", "checksum")
FRAME_LINES = 1 + len(PAYLOAD_FIELDS)
POSITION_MODE_RANGE = (0, 4095)
_INT_RE = re.compile(r"^[+-]?\d{1,6}$")

# Row status vocabulary (also used by the CSV writer and the validator)
OK = "ok"
CHECKSUM_MISMATCH = "checksum_mismatch"
FIELD_OUT_OF_RANGE = "field_out_of_range"
TRUNCATED_FRAME = "truncated_frame"
STALLED_FRAME = "stalled_frame"
ORPHAN_VALUE = "orphan_value"
MALFORMED_LINE = "malformed_line"


def c_remainder(value: int, modulus: int = MODULUS) -> int:
    """Remainder with truncation toward zero (C semantics), unlike Python's %."""
    return int(math.fmod(value, modulus))


def frame_checksum(seq: int, device_ms_mod: int, goal: int, present: int, playing: int) -> int:
    return c_remainder(seq + device_ms_mod + goal + present + playing)


def encode_frame(seq: int, device_ms_mod: int, goal: int, present: int, playing: int) -> list[int]:
    """Reference encoder (mirrors the workbench task).  Used for tests/fixtures only."""
    values = [HEADER, seq, device_ms_mod, goal, present, playing,
              frame_checksum(seq, device_ms_mod, goal, present, playing)]
    for v in values:
        if not PRINT_MIN <= v <= PRINT_MAX:
            raise ValueError(f"value {v} outside documented Print Number range")
    return values


@dataclass(frozen=True)
class Line:
    """One received text line.  host_t is the host monotonic time when its terminator
    arrived (None for text replays without timing)."""
    line_no: int
    text: str
    host_t: Optional[float]
    defect: Optional[str] = None  # e.g. 'non_ascii', 'overlong_line', 'incomplete_trailing_line'


@dataclass
class Event:
    """Output of the assembler: either a frame or an error record. Never discarded."""
    row_type: str                    # 'frame' | 'error'
    status: str
    detail: str = ""
    host_t: Optional[float] = None
    first_line_no: Optional[int] = None
    last_line_no: Optional[int] = None
    raw_lines: tuple[str, ...] = ()
    values: dict = field(default_factory=dict)


def classify_line(line: Line) -> tuple[Optional[int], Optional[str]]:
    """Return (integer, None) for a valid printed number, or (None, reason)."""
    if line.defect:
        return None, line.defect
    text = line.text.strip()
    if not _INT_RE.match(text):
        return None, "not_an_integer"
    value = int(text)
    if not PRINT_MIN <= value <= PRINT_MAX:
        return None, "outside_print_range"
    return value, None


class FrameAssembler:
    """Resynchronising state machine: lines -> frame/error events.

    Rules: every non-blank line ends up in exactly one event (frame or error), so the
    CSV preserves all received evidence.  Blank lines are counted but produce no row.
    """

    def __init__(self, stall_timeout_s: float = 1.0) -> None:
        self.stall_timeout_s = stall_timeout_s
        self._buf: list[tuple[Line, int]] = []
        self.blank_lines = 0

    def _flush_partial(self, status: str, detail: str) -> Iterator[Event]:
        if self._buf:
            lines = [ln for ln, _ in self._buf]
            yield Event("error", status, detail, lines[-1].host_t, lines[0].line_no,
                        lines[-1].line_no, tuple(ln.text for ln in lines))
            self._buf = []

    def feed(self, line: Line) -> Iterator[Event]:
        if not line.defect and line.text.strip() == "":
            self.blank_lines += 1
            return
        value, reason = classify_line(line)
        if reason is not None:
            yield from self._flush_partial(TRUNCATED_FRAME, f"interrupted by {reason} line")
            yield Event("error", MALFORMED_LINE, reason, line.host_t, line.line_no,
                        line.line_no, (line.text,))
            return
        assert value is not None
        if value == HEADER:
            yield from self._flush_partial(TRUNCATED_FRAME, "new header before frame complete")
            self._buf = [(line, value)]
            return
        if not self._buf:
            yield Event("error", ORPHAN_VALUE, "value outside any frame", line.host_t,
                        line.line_no, line.line_no, (line.text,))
            return
        prev_t = self._buf[-1][0].host_t
        if prev_t is not None and line.host_t is not None and \
                line.host_t - prev_t > self.stall_timeout_s:
            yield from self._flush_partial(STALLED_FRAME,
                                           f"gap {line.host_t - prev_t:.3f}s inside frame")
            yield Event("error", ORPHAN_VALUE, "value after stalled frame", line.host_t,
                        line.line_no, line.line_no, (line.text,))
            return
        self._buf.append((line, value))
        if len(self._buf) == FRAME_LINES:
            yield self._complete()

    def finish(self) -> Iterator[Event]:
        yield from self._flush_partial(TRUNCATED_FRAME, "stream ended inside frame")

    def _complete(self) -> Event:
        lines = [ln for ln, _ in self._buf]
        nums = [v for _, v in self._buf][1:]
        self._buf = []
        vals = dict(zip(PAYLOAD_FIELDS, nums))
        calc = frame_checksum(vals["seq"], vals["device_ms_mod"], vals["goal_position_raw"],
                              vals["present_position_raw"], vals["motion_playing"])
        vals["checksum_calc"] = calc
        status, detail = OK, ""
        if calc != vals["checksum"]:
            status, detail = CHECKSUM_MISMATCH, f"rx={vals['checksum']} calc={calc}"
        else:
            problems = []
            if not 0 <= vals["seq"] < MODULUS:
                problems.append("seq")
            if not 0 <= vals["device_ms_mod"] < MODULUS:
                problems.append("device_ms_mod")
            if vals["motion_playing"] not in (0, 1):
                problems.append("motion_playing")
            if problems:
                status, detail = FIELD_OUT_OF_RANGE, ",".join(problems)
        if status == OK:
            lo, hi = POSITION_MODE_RANGE
            outside = [k for k in ("goal_position_raw", "present_position_raw")
                       if not lo <= vals[k] <= hi]
            if outside:  # kept as ok: extended-position mode is possible but unconfirmed
                detail = "warning:outside_0_4095:" + ",".join(outside)
        return Event("frame", status, detail, lines[-1].host_t, lines[0].line_no,
                     lines[-1].line_no, tuple(ln.text for ln in lines), vals)


class SequenceTracker:
    """Adds seq_gap and unwrapped device time to valid frames (mutates event.values).

    device_ms_mod wraps every MODULUS ms (30 s).  Unwrapping assumes consecutive valid
    frames are < MODULUS ms apart; if host time shows a larger gap, the frame is flagged
    'clock_unwrap_ambiguous' and the device clock is re-anchored on host time.
    """

    def __init__(self, ambiguity_s: float = 0.8 * MODULUS / 1000.0) -> None:
        self.ambiguity_s = ambiguity_s
        self._last_seq: Optional[int] = None
        self._last_ms: Optional[int] = None
        self._last_host: Optional[float] = None
        self._elapsed_ms = 0

    def update(self, ev: Event) -> None:
        if ev.row_type != "frame" or ev.status != OK:
            return
        v = ev.values
        flags = []
        if self._last_seq is None:
            v["seq_gap"] = 0
            self._elapsed_ms = 0
        else:
            gap = (v["seq"] - self._last_seq - 1) % MODULUS
            v["seq_gap"] = gap
            if v["seq"] == 0 and self._last_seq != MODULUS - 1:
                flags.append("seq_reset")
            delta = (v["device_ms_mod"] - self._last_ms) % MODULUS
            host_gap = (ev.host_t - self._last_host) if (ev.host_t is not None and
                                                         self._last_host is not None) else None
            if host_gap is not None and host_gap > self.ambiguity_s:
                flags.append("clock_unwrap_ambiguous")
                delta = int(round(host_gap * 1000))
            if delta == 0:
                flags.append("device_time_not_advancing")
            self._elapsed_ms += delta
        v["device_elapsed_s"] = self._elapsed_ms / 1000.0
        self._last_seq, self._last_ms, self._last_host = v["seq"], v["device_ms_mod"], ev.host_t
        if flags:
            ev.detail = ";".join(filter(None, [ev.detail, *flags]))
