"""Regression tests for the raw-data SHA-256 manifest (offline, read-only)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "make_raw_manifest_2026_12_13.py"
MANIFEST = REPO / "results" / "final_2026-12-13" / "raw_data_manifest_sha256.json"


def _load():
    spec = importlib.util.spec_from_file_location("raw_manifest", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_manifest_detects_change_missing_and_extra(tmp_path: Path) -> None:
    mod = _load()
    raw = tmp_path / "raw"
    (raw / "sub").mkdir(parents=True)
    (raw / "a.csv").write_text("t,q\n0,1\n", encoding="utf-8")
    (raw / "sub" / "b.csv").write_text("t,q\n0,2\n", encoding="utf-8")
    man = tmp_path / "m.json"
    man.write_text(json.dumps({"files": mod.build_manifest(raw)}), encoding="utf-8")
    assert mod.check(man, raw) == []
    (raw / "a.csv").write_text("t,q\n0,9\n", encoding="utf-8")
    (raw / "sub" / "b.csv").unlink()
    (raw / "c.csv").write_text("x\n", encoding="utf-8")
    problems = mod.check(man, raw)
    assert "changed: a.csv" in problems
    assert "missing: sub/b.csv" in problems
    assert "not in manifest: c.csv" in problems


@pytest.mark.skipif(not MANIFEST.exists(), reason="manifest not generated")
def test_raw_data_unchanged_since_final_manifest() -> None:
    mod = _load()
    assert mod.check() == []
