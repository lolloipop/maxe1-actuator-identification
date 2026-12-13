"""SHA-256 manifest of every file under data/real (read-only).

Label: DERIVED_FROM_REAL_HARDWARE_LOGS (hashes only; no data are changed or created under data/real).

Usage (from research_repo/):
    py scripts/make_raw_manifest_2026_12_13.py            # write the manifest (refuses to overwrite)
    py scripts/make_raw_manifest_2026_12_13.py --check    # verify the files against an existing manifest

The manifest is written to results/final_2026-12-13/raw_data_manifest_sha256.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
RAW = REPO / "data" / "real"
OUT = REPO / "results" / "final_2026-12-13" / "raw_data_manifest_sha256.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_manifest(raw_dir: Path = RAW) -> dict[str, dict[str, object]]:
    files: dict[str, dict[str, object]] = {}
    for p in sorted(raw_dir.rglob("*")):
        if p.is_file():
            rel = p.relative_to(raw_dir).as_posix()
            files[rel] = {"sha256": sha256_file(p), "bytes": p.stat().st_size}
    return files


def check(manifest_path: Path = OUT, raw_dir: Path = RAW) -> list[str]:
    """Return a list of problems (empty if every listed file matches)."""
    recorded = json.loads(manifest_path.read_text(encoding="utf-8"))["files"]
    current = build_manifest(raw_dir)
    problems: list[str] = []
    for rel, meta in recorded.items():
        if rel not in current:
            problems.append(f"missing: {rel}")
        elif current[rel]["sha256"] != meta["sha256"]:
            problems.append(f"changed: {rel}")
    for rel in current:
        if rel not in recorded:
            problems.append(f"not in manifest: {rel}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify against the existing manifest")
    ap.add_argument("--force", action="store_true", help="overwrite an existing manifest")
    args = ap.parse_args()
    if args.check:
        problems = check()
        print("OK: all files match" if not problems else "\n".join(problems))
        return 0 if not problems else 1
    if OUT.exists() and not args.force:
        print(f"refusing to overwrite {OUT} (use --force)")
        return 2
    files = build_manifest()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "label": "DERIVED_FROM_REAL_HARDWARE_LOGS (SHA-256 of raw files; read-only)",
        "created": datetime.now().isoformat(timespec="seconds"),
        "root": "data/real",
        "n_files": len(files),
        "total_bytes": sum(int(m["bytes"]) for m in files.values()),
        "files": files,
    }, indent=1), encoding="utf-8")
    print(f"wrote {OUT} ({len(files)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
