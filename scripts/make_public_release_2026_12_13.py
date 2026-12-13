"""Build a sanitised public copy of this repository (local only; nothing is uploaded).

Label: release tooling. The source repository is only read; all changes happen in the copy.

What the copy leaves out
  * caches (__pycache__, .pytest_cache, *.pyc) and media (*.mp4)
  * files derived from ROBOTIS original motion files (data/command_reference/, results/real/bravo_*)
What the copy changes
  * local Windows / Git-Bash home paths in text files are replaced by <HOME>
    (raw CSVs under data/real are never altered; the script stops if one would need it)
Checks after copying
  * no secret-like strings, no local home paths, and none of the private terms given with
    --private-terms (a file kept outside the repository) in any text file of the copy
  * no altered file is referenced by a SHA-256 hash elsewhere in the repository (frozen records stay valid)
  * data/real in the copy is byte-identical to the source

Usage (from research_repo/):
    py scripts/make_public_release_2026_12_13.py [--dst PATH] [--force]
A report is written next to the copy (not inside it): <dst>/../release_report.json
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_DST = REPO.parent / "outputs" / "final_2026-12-13" / "github_release" / "maxe1-actuator-identification"

EXCLUDE_DIRS = {"__pycache__", ".pytest_cache", ".git", ".venv", ".ipynb_checkpoints"}
# .github/workflows: pushing workflow files needs an extra token scope, and the old CI file is not maintained.
EXCLUDE_GLOBS = ["*.pyc", "*.mp4", "data/command_reference/*", "results/real/bravo_*", ".github/workflows/*",
                 "paper/*/*.aux", "paper/*/*.bbl", "paper/*/*.blg", "paper/*/main.log"]
TEXT_SUFFIXES = {".py", ".md", ".json", ".jsonl", ".txt", ".log", ".csv", ".yml", ".yaml", ".ini",
                 ".tex", ".bib", ".xml", ".cff", ".gitignore", ".svg"}

HOME_PATH = re.compile(r"(?:[A-Za-z]:(?:\\\\|\\|/)+|/[a-z]/)Users(?:\\\\|\\|/)+[^\\/\s\"'<>|]+")
SECRET_PATTERN = re.compile(r"(?i)(api[_-]?key\s*[:=]|secret\s*[:=]|passw(or)?d\s*[:=]|bearer\s+[a-z0-9]|"
                    r"BEGIN (RSA|OPENSSH|EC|PRIVATE)|ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})")


def load_private_terms(path: Path | None) -> list[str]:
    """Private identifiers to search for, one per line, kept in a file OUTSIDE the repository."""
    if path is None:
        return []
    return [t.strip() for t in path.read_text(encoding="utf-8").splitlines() if t.strip() and not t.startswith("#")]


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def excluded(rel: str) -> bool:
    parts = rel.split("/")
    if any(part in EXCLUDE_DIRS for part in parts):
        return True
    return any(fnmatch.fnmatch(rel, g) for g in EXCLUDE_GLOBS)


def is_text(p: Path) -> bool:
    return p.suffix.lower() in TEXT_SUFFIXES or p.name == ".gitignore"


# A home path followed (on the same line) by the project folder collapses to <WORKSPACE>.
WORKSPACE_PATH = re.compile(HOME_PATH.pattern + r"[^\n]*?MAXE1_ClaudeCode_Workspace")


def decode(raw: bytes) -> tuple[str, str]:
    """Decode text bytes; Windows tools sometimes write cp949 instead of UTF-8. latin-1 never fails."""
    for codec in ("utf-8", "cp949", "latin-1"):
        try:
            return raw.decode(codec), codec
        except UnicodeDecodeError:
            continue
    raise AssertionError("unreachable")


def anonymise(text: str) -> tuple[str, int]:
    text, n1 = WORKSPACE_PATH.subn("<WORKSPACE>", text)
    text, n2 = HOME_PATH.subn("<HOME>", text)
    return text, n1 + n2


def build(src: Path, dst: Path) -> dict:
    report: dict = {"source": "research_repo", "excluded": [], "anonymised": {}, "copied": 0}
    for p in sorted(src.rglob("*")):
        rel = p.relative_to(src).as_posix()
        if p.is_dir():
            continue
        if excluded(rel):
            report["excluded"].append(rel)
            continue
        out = dst / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        if is_text(p):
            raw = p.read_bytes()
            text, codec = decode(raw)
            new, n = anonymise(text)
            if n:
                if rel.startswith("data/real/"):
                    raise SystemExit(f"raw data file would need anonymising, refusing: {rel}")
                out.write_bytes(new.encode(codec))
                report["anonymised"][rel] = {"replacements": n, "encoding": codec,
                                             "sha256_source": hashlib.sha256(raw).hexdigest()}
            else:
                shutil.copy2(p, out)
        else:
            shutil.copy2(p, out)
        report["copied"] += 1
    return report


def verify(src: Path, dst: Path, report: dict, private_terms: list[str] = ()) -> list[str]:
    problems: list[str] = []
    private = [re.compile(re.escape(t), re.I) for t in private_terms]
    hashes = {m["sha256_source"]: rel for rel, m in report["anonymised"].items()}
    for p in dst.rglob("*"):
        if not p.is_file() or not is_text(p):
            continue
        rel = p.relative_to(dst).as_posix()
        text, _ = decode(p.read_bytes())
        if HOME_PATH.search(text):
            problems.append(f"local path left: {rel}")
        for i, pat in enumerate(private):
            if pat.search(text):
                problems.append(f"private term #{i + 1} found: {rel}")
        m = SECRET_PATTERN.search(text)
        if m:
            problems.append(f"secret-like string '{m.group(0)}': {rel}")
        for h, arel in hashes.items():
            if h in text:
                problems.append(f"anonymised file {arel} is referenced by hash in {rel}")
    for p in (src / "data" / "real").rglob("*"):
        if p.is_file():
            q = dst / "data" / "real" / p.relative_to(src / "data" / "real")
            if not q.exists() or sha256(q) != sha256(p):
                problems.append(f"raw file differs or missing: {p.relative_to(src).as_posix()}")
    return problems


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dst", type=Path, default=DEFAULT_DST)
    ap.add_argument("--force", action="store_true", help="replace an existing copy at --dst")
    ap.add_argument("--private-terms", type=Path, help="file (outside the repo) listing private strings to search for")
    a = ap.parse_args()
    dst = a.dst.resolve()
    if dst == REPO or REPO in dst.parents:
        print("refusing: destination is inside the source repository")
        return 2
    if dst.exists():
        if not a.force:
            print(f"refusing to overwrite {dst} (use --force)")
            return 2
        if not (dst / "README.md").exists() or not (dst / "data" / "real").exists():
            print(f"refusing to delete {dst}: it does not look like a previous release copy")
            return 2
        shutil.rmtree(dst)
    dst.mkdir(parents=True)
    report = build(REPO, dst)
    problems = verify(REPO, dst, report, load_private_terms(a.private_terms))
    report["problems"] = problems
    (dst.parent / "release_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"copied {report['copied']} files, excluded {len(report['excluded'])}, anonymised {len(report['anonymised'])}")
    print("OK: no problems found" if not problems else "\n".join(problems))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
