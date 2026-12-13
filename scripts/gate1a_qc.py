"""Gate 1a QC report (OFFLINE; reads a CSV file only - never opens a serial port).

Usage (research_repo/):
  py scripts/gate1a_qc.py data/real/gate1_incoming/gate1a_axis1_<stamp>_REAL_HARDWARE_UNREVIEWED.csv
The report is written to results/gate1a_qc/<csv stem>.qc.json (the raw capture is not modified).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.gate1a_qc import qc_passive_capture  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    src = Path(argv[0])
    rep = qc_passive_capture(src)
    out = ROOT / 'results' / 'gate1a_qc'
    out.mkdir(parents=True, exist_ok=True)
    dst = out / f'{src.stem}.qc.json'
    if dst.exists():
        dst = out / f'{src.stem}.qc.{len(list(out.glob(src.stem + ".qc*.json")))}.json'
    dst.write_text(json.dumps(rep, indent=2, default=float) + '\n', encoding='utf-8')
    print(json.dumps({k: rep[k] for k in ('file', 'label', 'qc_pass', 'failed_checks', 'warnings')},
                     indent=2, ensure_ascii=False))
    print(f'report: {dst}')
    return 0 if rep['qc_pass'] else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
