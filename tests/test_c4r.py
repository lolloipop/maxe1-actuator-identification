"""Offline tests for the C4/R design: command checks, the frozen Gate 2 write path on a SYNTHETIC fake servo,
the write script's refusals, and the analysis on SYNTHETIC fixtures.  No port, no robot."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from maxe1lab.c4_commands import (APPROACH, C4_NAMES, COMMANDS, HOME, R_NAMES, START_WINDOW, T_PRE,  # noqa: E402
                                  check, check_all, plan_for)
from maxe1lab.gate2_control import pool_plan  # noqa: E402


def _load(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


G2 = _load(ROOT / 'tests' / 'test_gate2_control.py', 'g2_fake')          # FakeServoBus, _run
FIX = _load(ROOT / 'scripts' / 'make_c4r_synthetic_fixture.py', 'c4r_fixture')
AN = _load(ROOT / 'scripts' / 'analyze_c4r.py', 'analyze_c4r')
SCRIPT = ROOT / 'hardware_write_approved' / 'maxe1_c4r_single_joint.py'


def test_all_commands_pass_offline_checks():
    r = check_all()
    assert r['pass'], {k: v['checks'] for k, v in r['commands'].items() if not v['pass']}
    assert len(C4_NAMES) == 8 and len(R_NAMES) == 3


@pytest.mark.parametrize('start', [HOME - START_WINDOW - 1, HOME + START_WINDOW + 1])
def test_start_outside_window_fails(start):
    assert not check('chirp', start)['pass']


@pytest.mark.parametrize('name', list(COMMANDS))
def test_home_is_reached_from_below_and_waveform_starts_there(name):
    c = COMMANDS[name]
    for s in (HOME - START_WINDOW, HOME + START_WINDOW):
        assert c.target(0.0, s) == s
        assert c.target(1.5, s) == APPROACH < HOME
        assert c.target(T_PRE - 0.01, s) == HOME
        assert abs(c.target(T_PRE, s) - HOME - c.w(0.0)) < 1e-9
        assert c.target(c.duration, s) == HOME


@pytest.mark.parametrize('name,family,amp', [('R_step110', 'step', 110), ('R_sine110', 'sine', 110),
                                             ('R_pulse60', 'pulse', 60)])
def test_r_waveforms_equal_the_c3_waveforms(name, family, amp):
    c, p = COMMANDS[name], pool_plan(family, float(amp), -1)
    for t in np.arange(0, 4.2, 0.01):
        assert abs(c.w(t) - p.offset(t)) < 1e-9


@pytest.mark.parametrize('name', list(COMMANDS))
@pytest.mark.parametrize('start', [HOME - START_WINDOW, HOME, HOME + START_WINDOW])
def test_frozen_gate2_write_path_runs_every_command_on_fake_servo(name, start):
    bus = G2.FakeServoBus(start)
    s, rows = G2._run(bus, plan_for(name, start))
    assert s['stop_reason'] == 'plan_completed' and s['torque_off']['confirmed_off'] is True
    assert {(i, a) for i, a, _ in bus.writes} <= {(1, 64), (1, 100), (1, 108), (1, 112), (1, 116)}
    goals = [v for i, a, v in bus.writes if a == 116]
    assert min(goals) >= 1390 and max(goals) <= 1610
    assert bus.mem[(1, 64)] == 0


def test_write_script_refuses_without_exact_phrase_and_dry_run_opens_no_port():
    for extra in ([], ['--approve', 'yes'], ['--approve', 'C4R-CHIRP-S1-R1-ID1']):   # last: --session missing
        r = subprocess.run([sys.executable, str(SCRIPT), '--command', 'chirp', '--port', 'COM_DOES_NOT_EXIST', *extra],
                           capture_output=True, text=True, timeout=60)
        assert r.returncode == 3 and 'Refusing' in r.stdout
    r = subprocess.run([sys.executable, str(SCRIPT), '--command', 'R_step110', '--session', 'S1', '--repeat', '4',
                        '--approve', 'C4R-R_STEP110-S1-R4-ID1'], capture_output=True, text=True, timeout=60)
    assert r.returncode == 3
    r = subprocess.run([sys.executable, str(SCRIPT), '--dry-run', '--command', 'chirp', '--start', '1500'],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0 and json.loads(r.stdout)['pass'] is True


def test_fixture_refuses_data_real(tmp_path):
    with pytest.raises(SystemExit):
        FIX.make(ROOT / 'data' / 'real' / 'c4r_incoming')


def _analyse(tmp_path, truth):
    FIX.make(tmp_path, truth, seed=1)
    out = tmp_path / 'out'
    r = subprocess.run([sys.executable, str(ROOT / 'scripts' / 'analyze_c4r.py'), '--fixture-dir', str(tmp_path),
                        '--out', str(out)], capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stderr
    return json.loads((out / 'c4r_report.json').read_text(encoding='utf-8'))


def test_analysis_on_offset_truth_supports_m2b_and_replicates_asymmetry(tmp_path):
    rep = _analyse(tmp_path, 'M2b_like')
    assert rep['label'] == 'SYNTHETIC_FIXTURE' and rep['n_used'] == 34
    assert rep['C4']['H1_H2']['H1_M2b_minus_M2']['verdict'] == 'supported'
    assert rep['C4']['H3']['verdict'] == 'replicated'
    assert rep['R']['R1_verdict'] == 'reproduced'


def test_analysis_on_symmetric_truth_does_not_support_m2b(tmp_path):
    rep = _analyse(tmp_path, 'M2_like')
    assert rep['C4']['H1_H2']['H1_M2b_minus_M2']['verdict'] == 'not supported'
    assert rep['C4']['H3']['verdict'] == 'not replicated'


def test_exclusions_start_window_and_moved_start(tmp_path):
    rng = np.random.default_rng(0)
    (tmp_path / 'S1').mkdir()
    FIX.write_capture(tmp_path / 'S1', 'chirp', 'S1', 1, HOME + START_WINDOW + 5, FIX.TRUTHS['M2b_like'], rng,
                      '20261212_100000')
    FIX.write_capture(tmp_path / 'S1', 'ramps', 'S1', 1, 1500, FIX.TRUTHS['M2b_like'], rng, '20261212_100100',
                      probe=1490)
    FIX.write_capture(tmp_path / 'S1', 'fast_sine', 'S1', 1, 1500, FIX.TRUTHS['M2b_like'], rng, '20261212_100200')
    trials, log = AN.load_session(tmp_path / 'S1', None)
    assert [z['command'] for z in trials] == ['fast_sine']
    reasons = ' '.join(e.get('excluded', '') for e in log)
    assert 'outside' in reasons and 'moved' in reasons
