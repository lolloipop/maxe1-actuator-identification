"""Check a Gate 1 CSV (Route A snapshot or Route B MAXE1-LOG/0) against the exit criterion.

  py scripts/validate_gate1_capture.py <csv> --expect passive|commanded [--out report.json]
Exit code 0 = all checks pass, 2 = at least one check failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from maxe1lab.gate1_validate import validate_capture  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", type=Path)
    ap.add_argument("--expect", choices=["commanded", "passive"], required=True)
    ap.add_argument("--min-samples", type=int, default=20)
    ap.add_argument("--min-span-ticks", type=int, default=20)
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args(argv)
    rep = validate_capture(a.csv, a.expect, a.min_samples, a.min_span_ticks)
    text = json.dumps(rep, indent=2, ensure_ascii=False)
    print(text)
    out = a.out or a.csv.with_name(a.csv.stem + "_gate1_report.json")
    out.write_text(text + "\n", encoding="utf-8")
    return 0 if rep["gate1_pass"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
