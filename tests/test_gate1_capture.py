"""Receiver/CSV tests with SYNTHETIC byte streams and fake sources (no serial port)."""
import csv
import json
import sys
from pathlib import Path

import pytest

from maxe1lab import gate1_capture as C
from maxe1lab import gate1_protocol as P
from maxe1lab.gate1_validate import validate_capture

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "SYNTHETIC_TEST_FIXTURE_maxe1log0_raw.jsonl"
SYN = "OFFLINE_SYNTHETIC_TEST_FIXTURE"


class FakeSource:
    """Scripted chunks; b'' = read timeout; Exception instance = raised once."""
    def __init__(self, script, clock):
        self.script, self.clock, self.closed, self.writes = list(script), clock, False, 0

    def read_chunk(self):
        if not self.script:
            raise EOFError
        item = self.script.pop(0)
        self.clock.t += 0.05
        if isinstance(item, BaseException):  # includes KeyboardInterrupt
            raise item
        return item

    def close(self):
        self.closed = True


class FakeClock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def frame_bytes(*args, term=b"\r\n"):
    return b"".join(str(v).encode() + term for v in P.encode_frame(*args))


def read_rows(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


# ----------------------------------------------------------------------------- splitter
@pytest.mark.parametrize("term", [b"\n", b"\r\n", b"\r"])
def test_splitter_terminators(term):
    sp = C.LineSplitter()
    out = sp.feed(b"12" + term + b"-5" + term, 1.0)
    assert [l.text for l in out] == ["12", "-5"]


def test_splitter_crlf_split_across_chunks_is_one_terminator():
    sp = C.LineSplitter()
    out = sp.feed(b"12\r", 1.0) + sp.feed(b"\n34\n", 2.0)
    assert [(l.text, l.host_t) for l in out] == [("12", 1.0), ("34", 2.0)]


def test_splitter_partial_line_gets_time_of_terminator():
    sp = C.LineSplitter()
    assert sp.feed(b"15", 1.0) == []
    out = sp.feed(b"03\n", 1.5)
    assert out[0].text == "1503" and out[0].host_t == 1.5


def test_splitter_overlong_non_ascii_and_trailing():
    sp = C.LineSplitter(max_line_bytes=8)
    out = sp.feed(b"1" * 20 + b"\n" + b"1\xff2\n" + b"7", 0.0) + sp.flush(1.0)
    assert [l.defect for l in out] == ["overlong_line", "non_ascii", "incomplete_trailing_line"]


# ----------------------------------------------------------------------------- run loop
def test_live_style_run_writes_frames_errors_timeout_and_summary(tmp_path):
    clock = FakeClock()
    script = [frame_bytes(0, 0, 1500, 1500, 0)[:9], frame_bytes(0, 0, 1500, 1500, 0)[9:],
              b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"",
              b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"",
              b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"", b"",
              b"garbage\n", frame_bytes(1, 100, 1500, 1520, 1), b"-31111\n4\n"]
    src = FakeSource(script, clock)
    w = C.CaptureWriter(tmp_path, "t1", SYN, axis_id=1)
    s = C.run_capture(src, w, clock=clock, silence_timeout_s=2.0)
    rows = read_rows(w.paths.csv)
    statuses = [r["status"] for r in rows]
    assert statuses == ["ok", "no_data_timeout", "malformed_line", "ok", "truncated_frame"]
    assert src.closed and s["stop_reason"] == "end_of_input"
    assert s["frames_ok"] == 2 and s["error_rows"] == 3
    assert rows[3]["elapsed_s"] == "0.100" and rows[3]["present_position_raw"] == "1520"
    assert json.loads(w.paths.summary.read_text())["csv_sha256"]


def test_source_error_row_then_stop(tmp_path):
    clock = FakeClock()
    src = FakeSource([frame_bytes(0, 0, 1, 1, 0), OSError("USB unplugged")], clock)
    w = C.CaptureWriter(tmp_path, "t2", SYN, axis_id=1)
    s = C.run_capture(src, w, clock=clock)
    assert s["stop_reason"] == "source_error"
    assert [r["status"] for r in read_rows(w.paths.csv)] == ["ok", "source_error"]
    assert src.closed


def test_keyboard_interrupt_flushes_partial_frame(tmp_path):
    clock = FakeClock()
    src = FakeSource([frame_bytes(0, 0, 1, 1, 0)[:12], KeyboardInterrupt()], clock)
    w = C.CaptureWriter(tmp_path, "t3", SYN, axis_id=1)
    s = C.run_capture(src, w, clock=clock)
    assert s["stop_reason"] == "operator_interrupt"
    # 12 bytes = "-31111\r\n0\r\n0": two complete lines + an unterminated "0"
    rows = read_rows(w.paths.csv)
    assert [r["status"] for r in rows] == ["truncated_frame", "malformed_line"]
    assert rows[1]["detail"] == "incomplete_trailing_line"


def test_max_seconds_stops_live_loop(tmp_path):
    clock = FakeClock()
    src = FakeSource([b""] * 1000, clock)
    w = C.CaptureWriter(tmp_path, "t4", SYN, axis_id=1)
    s = C.run_capture(src, w, clock=clock, max_seconds=1.0, silence_timeout_s=0.5)
    assert s["stop_reason"] == "max_seconds"
    assert [r["status"] for r in read_rows(w.paths.csv)] == ["no_data_timeout"]


# ----------------------------------------------------------------------------- guards
def test_synthetic_output_refused_under_data_real(tmp_path):
    with pytest.raises(PermissionError):
        C.CaptureWriter(tmp_path / "data" / "real" / "x", "s", SYN, axis_id=1)


def test_unknown_provenance_refused(tmp_path):
    with pytest.raises(ValueError):
        C.CaptureWriter(tmp_path, "s", "REAL_DYNAMIC_VALIDATED", axis_id=1)


def test_writer_never_overwrites(tmp_path):
    C.CaptureWriter(tmp_path, "same", SYN, axis_id=1).close({})
    with pytest.raises(FileExistsError):
        C.CaptureWriter(tmp_path, "same", SYN, axis_id=1)


def test_serial_source_has_no_write_path():
    assert not any(hasattr(C.SerialReadOnlySource, n) for n in ("write", "send", "writelines"))


# ----------------------------------------------------------------------------- fixture e2e
def test_fixture_replay_matches_declared_expectations(tmp_path):
    src = C.RawReplaySource(FIXTURE)
    assert src.meta["provenance"] == SYN and "NOT ROBOT DATA" in src.meta["warning"]
    exp = src.meta["expected"]
    w = C.CaptureWriter(tmp_path, "fx", SYN, axis_id=1)
    s = C.run_capture(src, w)
    for k in ("ok", "checksum_mismatch", "truncated_frame", "orphan_value", "malformed_line"):
        assert s["status_counts"].get(k, 0) == exp[k], k
    rep = validate_capture(w.paths.csv, expect="commanded")
    assert rep["frames_missing_by_seq"] == exp["missing_by_seq"]
    assert rep["checks"]["time_strictly_increasing"] and rep["gate1_pass"]
    assert any("SYNTHETIC" in x for x in rep["warnings"])
    # device clock wrapped (28500 -> 30000) yet elapsed is continuous: 59 frames * 0.1 s
    assert rep["duration_s"] == pytest.approx(5.9)


def test_fixture_generator_is_deterministic(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import make_gate1_synthetic_fixture as g
    out = g.main(tmp_path / "f.jsonl")
    assert out.read_bytes() == FIXTURE.read_bytes()


def test_text_replay_without_host_time(tmp_path):
    p = tmp_path / "pasted.txt"
    p.write_bytes(frame_bytes(0, 0, 1, 1, 0, term=b"\n") + frame_bytes(1, 100, 1, 3, 0, term=b"\n"))
    w = C.CaptureWriter(tmp_path, "tx", SYN, axis_id=1)
    s = C.run_capture(C.TextReplaySource(p), w, use_host_time=False)
    rows = read_rows(w.paths.csv)
    assert s["frames_ok"] == 2 and rows[1]["host_elapsed_s"] == "" and rows[1]["elapsed_s"] == "0.100"


def test_cli_replay_runs(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import gate1_receive
    assert gate1_receive.main(["--replay-raw", str(FIXTURE), "--out-dir", str(tmp_path),
                               "--session-id", "cli"]) == 0
    assert list(tmp_path.glob("gate1_cli_OFFLINE_SYNTHETIC_TEST_FIXTURE.csv"))


def test_cli_live_refuses_without_confirmation(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import gate1_receive
    assert gate1_receive.main(["--live", "--port", "COM_DOES_NOT_EXIST"]) == 3
