"""Regression tests for scripts/make_portfolio_figures_2026_12_13.py (written by Claude Code, AI)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'scripts' / 'make_portfolio_figures_2026_12_13.py'


def _mod():
    spec = importlib.util.spec_from_file_location('portfolio_figs', SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_plotted_values_reproduce_headline_numbers():
    m = _mod()
    s = m.check(m.load())
    assert round(s['C3']['M2b'], 3) == 0.267 and round(s['C3']['M1'], 3) == 1.043
    assert round(s['C4']['M2'], 3) == 0.473 and round(s['C4']['M2b'], 3) == 0.273
    assert round(100 * (1 - s['C3']['M2b'] / s['C3']['M1']), 1) == 74.4
    assert round(100 * (1 - s['C4']['M2b'] / s['C4']['M2']), 1) == 42.3
    assert s['R'] == {'n': 18, 'better': 18}


def test_check_rejects_altered_values():
    m = _mod()
    d = m.load()
    pc = d['per_command_rmse'].copy()
    pc.loc[pc['set'] == 'C3', 'M2b'] += 0.01
    d['per_command_rmse'] = pc
    with pytest.raises(AssertionError):
        m.check(d)
