"""Receive-only capture pipeline for MAXE1-LOG/0 (Route B).  PC never transmits.

Layers (each testable without hardware):
  ByteSource   -> raw bytes (serial port, raw-capture replay, or plain-text replay)
  LineSplitter -> Line objects with host timestamps (LF, CRLF and CR accepted)
  FrameAssembler/SequenceTracker (gate1_protocol) -> frame / error events
  CaptureWriter -> CSV (one row per event, flushed immediately), raw JSONL, summary JSON

Timing caveat: host_t is when a chunk containing the line terminator was returned by
the OS.  USB buffering means host_t is NOT the sample time; the device clock field
(device_ms_mod) is the sampling clock.  No latency claim may be based on host_t.
"""
from __future__ import annotations

import csv
import hashlib
import json
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Iterator, Optional, Protocol

from . import gate1_protocol as P

MAX_LINE_BYTES = 64
SYNTHETIC_PREFIX = "OFFLINE_SYNTHETIC"
REAL_PROVENANCE = "REAL_HARDWARE_UNREVIEWED"
ALLOWED_PROVENANCE = {REAL_PROVENANCE, "OFFLINE_SYNTHETIC_TEST_FIXTURE",
                      "REPLAY_OF_REAL_CAPTURE"}

CSV_COLUMNS = [
    "session_id", "provenance", "protocol", "row_index", "row_type", "status", "detail",
    "seq", "seq_gap", "device_ms_mod", "device_elapsed_s", "elapsed_s", "host_elapsed_s",
    "axis_id", "goal_position_raw", "present_position_raw", "motion_playing",
    "checksum", "checksum_calc", "first_line_no", "last_line_no", "raw_lines",
]


# --------------------------------------------------------------------------- bytes -> lines
class LineSplitter:
    def __init__(self, max_line_bytes: int = MAX_LINE_BYTES) -> None:
        self.max_line_bytes = max_line_bytes
        self._buf = bytearray()
        self._pending_cr = False
        self._overlong = False
        self.line_no = 0

    def _emit(self, raw: bytes, host_t: Optional[float], defect: Optional[str] = None) -> P.Line:
        self.line_no += 1
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            text = raw.decode("ascii", errors="replace")
            defect = defect or "non_ascii"
        if defect is None and any(ord(c) < 32 and c not in "\t " for c in text):
            defect = "control_bytes"
        return P.Line(self.line_no, text, host_t, defect)

    def feed(self, chunk: bytes, host_t: Optional[float]) -> list[P.Line]:
        out: list[P.Line] = []
        for b in chunk:
            if self._pending_cr:
                self._pending_cr = False
                if b == 0x0A:      # CR LF: the line was already emitted at CR
                    continue
            if b in (0x0A, 0x0D):
                if self._overlong:
                    out.append(self._emit(bytes(self._buf[:self.max_line_bytes]), host_t,
                                          "overlong_line"))
                else:
                    out.append(self._emit(bytes(self._buf), host_t))
                self._buf.clear()
                self._overlong = False
                self._pending_cr = b == 0x0D
                continue
            if len(self._buf) < self.max_line_bytes:
                self._buf.append(b)
            else:
                self._overlong = True
        return out

    def flush(self, host_t: Optional[float]) -> list[P.Line]:
        if not self._buf and not self._overlong:
            return []
        line = self._emit(bytes(self._buf), host_t,
                          "overlong_line" if self._overlong else "incomplete_trailing_line")
        self._buf.clear()
        self._overlong = False
        return [line]


# --------------------------------------------------------------------------- byte sources
class ByteSource(Protocol):
    """Read-only source. read_chunk returns b'' on timeout; raises on fatal errors."""
    def read_chunk(self) -> bytes: ...
    def close(self) -> None: ...


class SerialReadOnlySource:
    """pyserial wrapper that deliberately exposes no write path.

    DTR/RTS are left at pyserial defaults, i.e. the same open behaviour as the
    dynamixel_sdk PortHandler used by the previously successful read-only probe.  The
    effect of DTR on the CM-550 is undocumented (UNVERIFIED).
    """

    def __init__(self, port: str, baudrate: int = 57600, timeout_s: float = 0.05) -> None:
        import serial  # lazy: offline tests and CI do not need pyserial
        self._ser = serial.Serial(port=port, baudrate=baudrate, timeout=timeout_s)

    def read_chunk(self) -> bytes:
        waiting = self._ser.in_waiting
        return self._ser.read(max(1, min(waiting, 4096)))

    def close(self) -> None:
        self._ser.close()


class RawReplaySource:
    """Replays a raw JSONL capture ({"host_t": float, "hex": str} per chunk)."""

    def __init__(self, path: Path) -> None:
        self.meta: dict = {}
        self._chunks: list[tuple[float, bytes]] = []
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            rec = json.loads(line)
            if rec.get("type") == "meta":
                self.meta = rec
            elif rec.get("type") == "chunk":
                self._chunks.append((float(rec["host_t"]), bytes.fromhex(rec["hex"])))
        self._i = 0
        self.current_t: float = self._chunks[0][0] if self._chunks else 0.0

    def read_chunk(self) -> bytes:
        if self._i >= len(self._chunks):
            raise EOFError
        self.current_t, data = self._chunks[self._i]
        self._i += 1
        return data

    def close(self) -> None:
        pass


class TextReplaySource:
    """Plain text pasted from the R+ Task Program Output Monitor: no host timing."""

    def __init__(self, path: Path) -> None:
        self._data = Path(path).read_bytes()
        self._done = False

    def read_chunk(self) -> bytes:
        if self._done:
            raise EOFError
        self._done = True
        return self._data

    def close(self) -> None:
        pass


# --------------------------------------------------------------------------- writer
def _assert_output_location(out_dir: Path, provenance: str) -> None:
    if provenance not in ALLOWED_PROVENANCE:
        raise ValueError(f"unknown provenance {provenance!r}")
    parts = [p.lower() for p in Path(out_dir).resolve().parts]
    in_data_real = any(a == "data" and b == "real" for a, b in zip(parts, parts[1:]))
    if provenance != REAL_PROVENANCE and in_data_real:
        raise PermissionError("non-real data must never be written under data/real/")


@dataclass
class SessionPaths:
    csv: Path
    raw: Path
    summary: Path


class CaptureWriter:
    def __init__(self, out_dir: Path, session_id: str, provenance: str, axis_id: int,
                 meta: Optional[dict] = None, write_raw: bool = True) -> None:
        _assert_output_location(out_dir, provenance)
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"gate1_{session_id}_{provenance}"
        self.paths = SessionPaths(out_dir / f"{stem}.csv", out_dir / f"{stem}_raw.jsonl",
                                  out_dir / f"{stem}_summary.json")
        for p in (self.paths.csv, self.paths.raw, self.paths.summary):
            if p.exists():
                raise FileExistsError(f"refusing to overwrite {p}")
        self.session_id, self.provenance, self.axis_id = session_id, provenance, axis_id
        self._csv_f = self.paths.csv.open("w", newline="", encoding="utf-8-sig")
        self._csv = csv.DictWriter(self._csv_f, fieldnames=CSV_COLUMNS)
        self._csv.writeheader()
        self._raw_f = self.paths.raw.open("w", encoding="utf-8") if write_raw else None
        self.meta = {"type": "meta", "session_id": session_id, "provenance": provenance,
                     "protocol": P.PROTOCOL_NAME, "protocol_status": P.PROTOCOL_STATUS,
                     "axis_id": axis_id,
                     "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     **(meta or {})}
        if self._raw_f:
            self._raw_f.write(json.dumps(self.meta, ensure_ascii=False) + "\n")
        self.rows = 0
        self.status_counts: dict[str, int] = {}
        self._t0: Optional[float] = None

    def raw(self, host_t: float, chunk: bytes) -> None:
        if self._raw_f and chunk:
            self._raw_f.write(json.dumps({"type": "chunk", "host_t": round(host_t, 6),
                                          "hex": chunk.hex()}) + "\n")
            self._raw_f.flush()

    def event(self, ev: P.Event) -> None:
        if ev.host_t is not None and self._t0 is None:
            self._t0 = ev.host_t
        v = ev.values
        host_elapsed = (ev.host_t - self._t0) if (ev.host_t is not None and
                                                  self._t0 is not None) else None
        row = {c: "" for c in CSV_COLUMNS}
        row.update({
            "session_id": self.session_id, "provenance": self.provenance,
            "protocol": P.PROTOCOL_NAME, "row_index": self.rows, "row_type": ev.row_type,
            "status": ev.status, "detail": ev.detail, "axis_id": self.axis_id,
            "host_elapsed_s": "" if host_elapsed is None else f"{host_elapsed:.6f}",
            "first_line_no": ev.first_line_no if ev.first_line_no is not None else "",
            "last_line_no": ev.last_line_no if ev.last_line_no is not None else "",
            "raw_lines": "|".join(ev.raw_lines),
        })
        for k in ("seq", "seq_gap", "device_ms_mod", "goal_position_raw",
                  "present_position_raw", "motion_playing", "checksum", "checksum_calc"):
            if k in v:
                row[k] = v[k]
        if "device_elapsed_s" in v:
            row["device_elapsed_s"] = f"{v['device_elapsed_s']:.3f}"
            row["elapsed_s"] = row["device_elapsed_s"]  # sampling clock = device clock
        self._csv.writerow(row)
        self._csv_f.flush()
        self.rows += 1
        self.status_counts[ev.status] = self.status_counts.get(ev.status, 0) + 1

    def close(self, extra: dict) -> dict:
        self._csv_f.close()
        if self._raw_f:
            self._raw_f.close()
        frames_ok = self.status_counts.get(P.OK, 0)
        summary = {**self.meta, "type": "summary", "rows": self.rows,
                   "status_counts": self.status_counts, "frames_ok": frames_ok,
                   "error_rows": self.rows - frames_ok,
                   "error_row_fraction": (self.rows - frames_ok) / self.rows if self.rows else None,
                   "csv_sha256": hashlib.sha256(self.paths.csv.read_bytes()).hexdigest(),
                   "raw_sha256": (hashlib.sha256(self.paths.raw.read_bytes()).hexdigest()
                                  if self.paths.raw.exists() else None),
                   **extra}
        self.paths.summary.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")
        return summary


# --------------------------------------------------------------------------- run loop
def run_capture(source: ByteSource, writer: CaptureWriter, *,
                clock: Callable[[], float] = time.monotonic,
                max_seconds: Optional[float] = None,
                silence_timeout_s: float = 2.0,
                stall_timeout_s: float = 1.0,
                use_host_time: bool = True) -> dict:
    """Pump bytes until EOF, max_seconds, Ctrl+C or a fatal source error.

    A 'no_data_timeout' error row is written once per silent period, and a
    'source_error' row if the port fails (e.g. USB unplugged).  Partial frames at the end
    are written as 'truncated_frame'.  Always closes the source and writes a summary.
    """
    splitter = LineSplitter()
    assembler = P.FrameAssembler(stall_timeout_s=stall_timeout_s)
    tracker = P.SequenceTracker()

    def now() -> float:
        # replay uses the recorded host times; live capture uses the injected clock
        if isinstance(source, RawReplaySource):
            return source.current_t
        return clock()

    start = now()
    last_data = start
    silence_reported = False
    stop_reason = "unknown"
    total_bytes = 0

    def handle(lines: Iterable[P.Line]) -> None:
        for line in lines:
            for ev in assembler.feed(line):
                tracker.update(ev)
                writer.event(ev)

    try:
        while True:
            if max_seconds is not None and now() - start >= max_seconds:
                stop_reason = "max_seconds"
                break
            try:
                chunk = source.read_chunk()
            except EOFError:
                stop_reason = "end_of_input"
                break
            t = now()
            if chunk:
                total_bytes += len(chunk)
                writer.raw(t, chunk)
                last_data, silence_reported = t, False
                handle(splitter.feed(chunk, t if use_host_time else None))
            elif not silence_reported and t - last_data >= silence_timeout_s:
                writer.event(P.Event("error", "no_data_timeout",
                                     f"no bytes for {t - last_data:.2f}s", t))
                silence_reported = True
    except KeyboardInterrupt:
        stop_reason = "operator_interrupt"
    except Exception as exc:  # serial.SerialException etc. -- preserve evidence, then stop
        stop_reason = "source_error"
        writer.event(P.Event("error", "source_error", repr(exc), now()))
    finally:
        t_end = now()
        handle(splitter.flush(t_end if use_host_time else None))
        for ev in assembler.finish():
            writer.event(ev)
        try:
            source.close()
        finally:
            summary = writer.close({"stop_reason": stop_reason, "bytes_received": total_bytes,
                                    "lines_received": splitter.line_no,
                                    "blank_lines": assembler.blank_lines,
                                    "host_capture_s": round(t_end - start, 3)})
    return summary


def iter_frames(csv_path: Path) -> Iterator[dict]:
    with Path(csv_path).open(encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)
