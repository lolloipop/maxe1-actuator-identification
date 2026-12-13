"""MAXE1-LOG/0 parser tests.  All inputs are SYNTHETIC; they test code, not the robot."""
import pytest

from maxe1lab import gate1_protocol as P


def lines(values, t0=0.0, dt=0.001, start_no=1):
    return [P.Line(start_no + i, str(v), t0 + i * dt) for i, v in enumerate(values)]


def run(values, **kw):
    asm, trk = P.FrameAssembler(**kw), P.SequenceTracker()
    out = []
    for ln in (values if values and isinstance(values[0], P.Line) else lines(values)):
        for ev in asm.feed(ln):
            trk.update(ev)
            out.append(ev)
    for ev in asm.finish():
        out.append(ev)
    return out, asm


def test_round_trip_single_frame():
    evs, _ = run(P.encode_frame(5, 1234, 1503, 1490, 1))
    assert len(evs) == 1 and evs[0].status == P.OK and evs[0].row_type == "frame"
    v = evs[0].values
    assert (v["seq"], v["device_ms_mod"], v["goal_position_raw"], v["present_position_raw"],
            v["motion_playing"]) == (5, 1234, 1503, 1490, 1)


def test_checksum_uses_c_remainder_for_negative_sums():
    assert P.c_remainder(-30001) == -1          # Python's % would give 29999
    assert P.frame_checksum(0, 0, -50, 10, 0) == -40


def test_encoder_rejects_values_outside_documented_print_range():
    with pytest.raises(ValueError):
        P.encode_frame(0, 0, 40000, 0, 0)


def test_checksum_mismatch_kept_as_error_row():
    vals = P.encode_frame(1, 100, 1500, 1500, 0)
    vals[-1] += 1
    evs, _ = run(vals)
    assert [e.status for e in evs] == [P.CHECKSUM_MISMATCH]
    assert evs[0].raw_lines[0] == str(P.HEADER)


def test_orphans_before_first_header_and_resync():
    evs, _ = run([7, 8] + P.encode_frame(0, 0, 1, 2, 0))
    assert [e.status for e in evs] == [P.ORPHAN_VALUE, P.ORPHAN_VALUE, P.OK]


def test_new_header_truncates_partial_frame():
    evs, _ = run(P.encode_frame(0, 0, 1, 2, 0)[:4] + P.encode_frame(1, 100, 1, 2, 0))
    assert [e.status for e in evs] == [P.TRUNCATED_FRAME, P.OK]
    assert len(evs[0].raw_lines) == 4


def test_malformed_line_breaks_frame_and_is_recorded():
    raw = [str(v) for v in P.encode_frame(0, 0, 1, 2, 0)]
    raw[3] = "1x5"
    evs, _ = run([P.Line(i + 1, s, 0.0) for i, s in enumerate(raw)])
    assert [e.status for e in evs][:2] == [P.TRUNCATED_FRAME, P.MALFORMED_LINE]
    assert all(e.status == P.ORPHAN_VALUE for e in evs[2:])
    # every non-blank input line appears in exactly one event
    assert sum(len(e.raw_lines) for e in evs) == len(raw)


def test_blank_lines_ignored_but_counted():
    seq = [P.Line(1, "", 0.0)] + lines(P.encode_frame(0, 0, 1, 2, 0), start_no=2)
    evs, asm = run(seq)
    assert [e.status for e in evs] == [P.OK] and asm.blank_lines == 1


def test_whitespace_and_plus_sign_accepted():
    raw = [f"  +{v} " if v >= 0 else f" {v}" for v in P.encode_frame(3, 9, 10, 11, 0)]
    evs, _ = run([P.Line(i, s, 0.0) for i, s in enumerate(raw)])
    assert evs[0].status == P.OK


def test_stalled_frame_detected():
    vals = P.encode_frame(0, 0, 1, 2, 0)
    ls = lines(vals[:3]) + [P.Line(4 + i, str(v), 5.0 + i * 0.001) for i, v in enumerate(vals[3:])]
    evs, _ = run(ls, stall_timeout_s=1.0)
    assert evs[0].status == P.STALLED_FRAME
    assert all(e.status == P.ORPHAN_VALUE for e in evs[1:])


def test_field_range_and_position_warning():
    evs, _ = run(P.encode_frame(0, 0, 1, 2, 5))
    assert evs[0].status == P.FIELD_OUT_OF_RANGE and "motion_playing" in evs[0].detail
    evs, _ = run(P.encode_frame(0, 0, 5000, 2, 0))
    assert evs[0].status == P.OK and "outside_0_4095" in evs[0].detail


def test_sequence_gap_and_device_clock_unwrap():
    stream = (P.encode_frame(0, 29900, 1, 1, 0) + P.encode_frame(1, 0, 1, 1, 0)
              + P.encode_frame(3, 200, 1, 1, 0))
    evs, _ = run(stream)
    assert [e.values["seq_gap"] for e in evs] == [0, 0, 1]
    assert [e.values["device_elapsed_s"] for e in evs] == [0.0, 0.1, 0.3]


def test_seq_reset_flagged():
    evs, _ = run(P.encode_frame(10, 0, 1, 1, 0) + P.encode_frame(0, 100, 1, 1, 0))
    assert "seq_reset" in evs[1].detail


def test_long_host_gap_marks_unwrap_ambiguous():
    a = lines(P.encode_frame(0, 100, 1, 1, 0), t0=0.0)
    b = lines(P.encode_frame(1, 200, 1, 1, 0), t0=40.0, start_no=8)
    evs, _ = run(a + b)
    assert "clock_unwrap_ambiguous" in evs[1].detail
    assert evs[1].values["device_elapsed_s"] == pytest.approx(40.0, abs=0.01)


def test_stream_end_inside_frame():
    evs, _ = run(P.encode_frame(0, 0, 1, 2, 0)[:5])
    assert [e.status for e in evs] == [P.TRUNCATED_FRAME]
