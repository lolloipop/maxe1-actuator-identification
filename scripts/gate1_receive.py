"""Gate 1 Route B receiver CLI (MAXE1-LOG/0).  RECEIVE-ONLY: never writes to the port.

Offline modes (safe, no hardware):
  py scripts/gate1_receive.py --replay-raw tests/fixtures/SYNTHETIC_TEST_FIXTURE_maxe1log0_raw.jsonl
  py scripts/gate1_receive.py --replay-text pasted_output_monitor.txt --provenance REPLAY_OF_REAL_CAPTURE
Live mode (ONLY in an approved session; see outputs/GATE1_USER_INSTRUCTIONS_KR.md):
  py scripts/gate1_receive.py --live --port COM3 --seconds 60 --axis-id 1 --i-confirm-approved-session
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab import gate1_capture as C  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--live", action="store_true", help="listen on a serial port (receive-only)")
    src.add_argument("--replay-raw", type=Path, help="raw JSONL capture to re-parse")
    src.add_argument("--replay-text", type=Path, help="plain text (e.g. pasted monitor output)")
    ap.add_argument("--port", default="COM3")
    ap.add_argument("--baud", type=int, default=57600,
                    help="USB CDC may ignore this; CM-550 print baud is undocumented")
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--silence-timeout", type=float, default=2.0)
    ap.add_argument("--axis-id", type=int, default=1,
                    help="must equal RLog_ID in the task; recorded as metadata")
    ap.add_argument("--provenance", default=None)
    ap.add_argument("--session-id", default=None)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--i-confirm-approved-session", action="store_true")
    a = ap.parse_args(argv)

    session = a.session_id or datetime.now().strftime("%Y%m%d_%H%M%S")
    if a.live:
        if not a.i_confirm_approved_session:
            print("Refusing to open the port without --i-confirm-approved-session.")
            return 3
        if not 1 <= a.seconds <= 600:
            ap.error("--seconds must be 1..600")
        provenance = a.provenance or C.REAL_PROVENANCE
        out_dir = a.out_dir or ROOT / "data" / "real" / "gate1_incoming"
        source = C.SerialReadOnlySource(a.port, a.baud)
        meta = {"mode": "live", "port": a.port, "baud": a.baud}
        use_host_time = True
        print(f"RECEIVE-ONLY on {a.port}. Nothing is transmitted. Ctrl+C to stop.")
    elif a.replay_raw:
        source = C.RawReplaySource(a.replay_raw)
        provenance = a.provenance or source.meta.get("provenance", "OFFLINE_SYNTHETIC_TEST_FIXTURE")
        if provenance == C.REAL_PROVENANCE:
            provenance = "REPLAY_OF_REAL_CAPTURE"
        out_dir = a.out_dir or ROOT / "results" / "gate1_replay"
        meta = {"mode": "replay_raw", "input": str(a.replay_raw)}
        use_host_time = True
    else:
        if not a.provenance:
            ap.error("--replay-text needs --provenance (OFFLINE_SYNTHETIC_TEST_FIXTURE or "
                     "REPLAY_OF_REAL_CAPTURE)")
        source = C.TextReplaySource(a.replay_text)
        provenance = a.provenance
        out_dir = a.out_dir or ROOT / "results" / "gate1_replay"
        meta = {"mode": "replay_text", "input": str(a.replay_text),
                "note": "no host timing in text replay; device clock only"}
        use_host_time = False

    writer = C.CaptureWriter(out_dir, session, provenance, a.axis_id, meta)
    summary = C.run_capture(source, writer, max_seconds=a.seconds if a.live else None,
                            silence_timeout_s=a.silence_timeout, use_host_time=use_host_time)
    print(json.dumps({k: summary[k] for k in ("provenance", "rows", "frames_ok", "error_rows",
                                              "status_counts", "stop_reason")}, indent=2))
    print(f"CSV: {writer.paths.csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
