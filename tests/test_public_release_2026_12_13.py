"""Regression tests for the public-release copy builder (offline; temporary folders only)."""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / "scripts" / "make_public_release_2026_12_13.py"


def _load():
    spec = importlib.util.spec_from_file_location("public_release", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


def test_anonymise_windows_and_gitbash_paths() -> None:
    mod = _load()
    # built from pieces so that this test file itself contains no literal home path
    c, users = "C:", "Users"
    text = (c + "\\" + users + "\\someone\\proj\\a.py and " + c + "/" + users + "/someone/x and /c/"
            + users + "/someone/y and " + c + "\\\\" + users + "\\\\someone\\\\z")
    new, n = mod.anonymise(text)
    assert n == 4
    assert "someone" not in new
    assert new.count("<HOME>") == 4


def test_workspace_path_collapses_and_cp949_log_is_handled(tmp_path: Path) -> None:
    mod = _load()
    line = "C:" + "\\Users\\someone\\Cloud\\folder name\\MAXE1_ClaudeCode_Workspace\\research_repo\\x.py:78: warning"
    new, n = mod.anonymise(line)
    assert new.startswith("<WORKSPACE>\\research_repo") and "Cloud" not in new and n == 1
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src)
    (src / "results" / "cp.log").write_bytes(("C:" + "\\Users\\someone\\폴더\\MAXE1_ClaudeCode_Workspace\\a\n").encode("cp949"))
    report = mod.build(src, dst)
    assert report["anonymised"]["results/cp.log"]["encoding"] == "cp949"
    assert mod.verify(src, dst, report, ["someone"]) == []


def test_exclusion_rules() -> None:
    mod = _load()
    assert mod.excluded("src/maxe1lab/__pycache__/m.cpython-311.pyc")
    assert mod.excluded("data/command_reference/all_motion_pages.csv")
    assert mod.excluded("results/real/bravo_109h_command_heatmap.png")
    assert mod.excluded("results/v2_numerical_physics/demo.mp4")
    assert mod.excluded(".github/workflows/tests.yml")
    assert not mod.excluded("data/real/gate2_incoming/x.csv")
    assert not mod.excluded("results/real/actual_goal_vs_position.png")


def _tree(root: Path) -> None:
    (root / "data" / "real").mkdir(parents=True)
    (root / "data" / "real" / "a.csv").write_text("t,q\n0,1\n", encoding="utf-8")
    (root / "data" / "command_reference").mkdir(parents=True)
    (root / "data" / "command_reference" / "m.csv").write_text("x\n", encoding="utf-8")
    (root / "results").mkdir()
    (root / "results" / "run.log").write_text("cwd C:" + "\\Users\\someone\\repo\n", encoding="utf-8")
    (root / "README.md").write_text("readme\n", encoding="utf-8")


def test_build_and_verify_clean_copy(tmp_path: Path) -> None:
    mod = _load()
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src)
    report = mod.build(src, dst)
    assert "data/command_reference/m.csv" in report["excluded"]
    assert "results/run.log" in report["anonymised"]
    assert "someone" not in (dst / "results" / "run.log").read_text(encoding="utf-8")
    assert (dst / "data" / "real" / "a.csv").read_bytes() == (src / "data" / "real" / "a.csv").read_bytes()
    assert mod.verify(src, dst, report, ["someone"]) == []


def test_verify_flags_private_term_secret_and_hash_reference(tmp_path: Path) -> None:
    mod = _load()
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src)
    h = hashlib.sha256((src / "results" / "run.log").read_bytes()).hexdigest()
    (src / "results" / "frozen.json").write_text(json.dumps({"run.log": h}), encoding="utf-8")
    (src / "notes.md").write_text("contact: private-handle\n" + "api" + "_key = abc\n", encoding="utf-8")
    report = mod.build(src, dst)
    problems = mod.verify(src, dst, report, ["private-handle"])
    assert any("private term #1" in p for p in problems)
    assert any("secret-like" in p for p in problems)
    assert any("referenced by hash" in p for p in problems)


def test_raw_data_needing_anonymisation_is_refused(tmp_path: Path) -> None:
    mod = _load()
    src, dst = tmp_path / "src", tmp_path / "dst"
    _tree(src)
    (src / "data" / "real" / "b.csv").write_text("path,C:" + "\\Users\\someone\\x\n", encoding="utf-8")
    try:
        mod.build(src, dst)
    except SystemExit as e:
        assert "refusing" in str(e)
    else:
        raise AssertionError("expected refusal")
