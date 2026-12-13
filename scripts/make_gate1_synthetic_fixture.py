"""Build the SYNTHETIC TEST FIXTURE for the Gate 1 Route B receiver.

THIS IS NOT ROBOT DATA.  It is a deterministic byte stream that follows the *declared*
MAXE1-LOG/0 protocol, with deliberately injected faults, so the parser, CSV error rows
and validator can be exercised offline.  The real CM-550 print format is undocumented.

Injected faults (and the rows they must produce):
  1. stream starts mid-frame (3 orphan values)            -> 3 x orphan_value
  2. one non-numeric text line                              -> malformed_line
  3. one frame with a corrupted checksum                    -> checksum_mismatch
  4. one frame missing its last line, then a new header     -> truncated_frame
  5. one frame never sent (lost)                            -> next frame seq_gap = 1
  6. one line containing a non-ASCII byte inside a frame    -> truncated_frame + malformed_line
                                                               + 3 x orphan_value
  7. mixed LF / CRLF / CR terminators, chunks split mid-line -> no error
  8. device millis wraps past 30000 ms                      -> unwrapped device time
  9. stream ends inside a frame                              -> truncated_frame
"""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab import gate1_protocol as P  # noqa: E402

DEFAULT_OUT = ROOT / "tests" / "fixtures" / "SYNTHETIC_TEST_FIXTURE_maxe1log0_raw.jsonl"
N_FRAMES = 60
PERIOD_MS = 100
# orphan_value: 3 at start + 3 values left over after the non-ASCII line in frame 30.
# missing_by_seq: frames 7 (bad checksum), 12 (truncated), 20 (lost), 30 (corrupt).
EXPECTED = {"ok": N_FRAMES - 4, "checksum_mismatch": 1, "truncated_frame": 3,
            "orphan_value": 6, "malformed_line": 2, "missing_by_seq": 4}


def synthetic_goal_present(k: int) -> tuple[int, int]:
    """Toy first-order lag response to a goal step (tau=0.3 s). Not a MAX-E1 model."""
    t = k * PERIOD_MS / 1000.0
    goal = 1503 if t < 1.0 else 1603
    present = 1503 if t < 1.0 else round(1603 - 100 * math.exp(-(t - 1.0) / 0.3))
    return goal, present


def build_lines() -> list[str]:
    lines = ["2048", "0", "1"]                     # fault 1: joined mid-frame
    ms0 = 28500                                    # fault 8: wraps after 15 frames
    for k in range(N_FRAMES):
        if k == 20:
            continue                               # fault 5: lost frame
        goal, present = synthetic_goal_present(k)
        playing = 1 if 10 <= k < 40 else 0
        vals = [str(v) for v in P.encode_frame(k % P.MODULUS, (ms0 + k * PERIOD_MS) % P.MODULUS,
                                                 goal, present, playing)]
        if k == 7:
            vals[-1] = str(int(vals[-1]) + 1)      # fault 3
        if k == 12:
            vals = vals[:-1]                       # fault 4 (next header truncates it)
        if k == 30:
            vals[3] = "15\xe903"                   # fault 6: non-ASCII byte in goal line
        lines.extend(vals)
        if k == 5:
            lines.append("R+ Task text")           # fault 2
    lines.extend([str(P.HEADER), "60", "123"])     # fault 9: ends mid-frame
    return lines


def build_chunks(lines: list[str]) -> list[tuple[float, bytes]]:
    terms = [b"\n", b"\r\n", b"\r"]
    blob = b"".join(l.encode("latin-1") + terms[i % 3] for i, l in enumerate(lines))
    chunks, i, t, size = [], 0, 1000.0, 5
    while i < len(blob):                           # fault 7: odd chunk sizes split lines
        chunks.append((round(t, 4), blob[i:i + size]))
        i += size
        size = 5 + (size * 7) % 23
        t += 0.013
    return chunks


def main(out: Path = DEFAULT_OUT) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    meta = {"type": "meta", "provenance": "OFFLINE_SYNTHETIC_TEST_FIXTURE",
            "protocol": P.PROTOCOL_NAME, "protocol_status": P.PROTOCOL_STATUS,
            "warning": "SYNTHETIC TEST FIXTURE - NOT ROBOT DATA",
            "generator": "scripts/make_gate1_synthetic_fixture.py", "expected": EXPECTED}
    # newline fixed to CRLF so the committed fixture is byte-identical on every OS
    # (2026-12-08: an independent Linux run failed the determinism test with LF output)
    with out.open("w", encoding="utf-8", newline="\r\n") as f:
        f.write(json.dumps(meta) + "\n")
        for t, data in build_chunks(build_lines()):
            f.write(json.dumps({"type": "chunk", "host_t": t, "hex": data.hex()}) + "\n")
    return out


if __name__ == "__main__":
    print(main())
