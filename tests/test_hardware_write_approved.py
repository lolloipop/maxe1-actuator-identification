"""The write-capable folder must contain only the reviewed, single-purpose writes."""
from __future__ import annotations

import ast
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
W = ROOT / "hardware_write_approved"


def _write_calls(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
            and any(s in n.func.attr for s in ("write", "Write", "reg", "sync", "Sync", "bulk", "Bulk",
                                                "reboot", "factoryReset", "action", "clear"))
            and n.func.attr not in ("write_text",)]


def test_only_expected_scripts_exist():
    assert sorted(p.name for p in W.glob("*.py")) == ["maxe1_axis3_single_joint.py",     # added 2026-12-12, NOT run
                                                       "maxe1_c4r_single_joint.py",       # added 2026-12-11; run 2026-12-12
                                                       "maxe1_cm550_set_manage_mode.py",
                                                       "maxe1_gate2_single_joint.py",
                                                       "maxe1_p10_single_joint.py"]       # added 2026-12-12, NOT run


def test_c4r_script_writes_nothing_the_gate2_script_does_not():
    names = lambda f: {c.func.attr for c in _write_calls(W / f)}
    assert names("maxe1_c4r_single_joint.py") <= names("maxe1_gate2_single_joint.py")
    src = (W / "maxe1_c4r_single_joint.py").read_text(encoding="utf-8")
    assert "Gate2Config()" in src and "run(read, read_block, raw_write" in src


def test_p10_script_writes_nothing_the_gate2_script_does_not():
    names = lambda f: {c.func.attr for c in _write_calls(W / f)}
    assert names("maxe1_p10_single_joint.py") <= names("maxe1_gate2_single_joint.py")
    src = (W / "maxe1_p10_single_joint.py").read_text(encoding="utf-8")
    assert "run(read, read_block, raw_write" in src and "cond.config()" in src and "allowed_conditions" in src


def test_mode_script_has_exactly_one_write_to_id200_addr21_value2():
    p = W / "maxe1_cm550_set_manage_mode.py"
    calls = _write_calls(p)
    assert len(calls) == 1 and calls[0].func.attr == "write1ByteTxRx"
    args = [ast.unparse(x) for x in calls[0].args]
    assert args == ["port", "CONTROLLER_ID", "MODE_ADDR", "MANAGE"]
    src = p.read_text(encoding="utf-8")
    assert "CONTROLLER_ID = 200" in src and "MODE_ADDR = 21" in src and "MANAGE = 2" in src


def test_mode_script_refuses_without_exact_phrase():
    p = W / "maxe1_cm550_set_manage_mode.py"
    for extra in ([], ["--approve", "yes"]):
        r = subprocess.run([sys.executable, str(p), "--port", "COM_DOES_NOT_EXIST", *extra],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and "Refusing" in r.stdout
