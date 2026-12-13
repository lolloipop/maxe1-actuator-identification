"""Pre-specified v5 decision rules (DRAFT-2) on SYNTHETIC TEST FIXTURES (hand-made tables)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
_s = importlib.util.spec_from_file_location('a5', ROOT / 'scripts/analyze_v5_posterior.py')
A = importlib.util.module_from_spec(_s)
_s.loader.exec_module(A)


def _r(ps, worse=False):
    return {'practically_superior': ps, 'verdict': 'target higher error' if worse else 'x'}


def test_h6_categories():
    assert A.h6_category([_r(True)] * 6 + [_r(False)] * 6)[0] == 'FULL SUCCESS'
    assert A.h6_category([_r(True)] * 2 + [_r(False)] * 10)[0] == 'PARTIAL SUCCESS'
    assert A.h6_category([_r(True)] * 7 + [_r(False, True)])[0].startswith('MIXED')
    assert A.h6_category([_r(False)] * 12)[0] == 'FAILURE'
    assert A.h6_category([_r(True)] * 7)[0].startswith('INCONCLUSIVE')


def test_tick_tier():
    t = A.TICK_DEG
    assert A.tick_tier(0.05 * t) == '< 0.1 tick'
    assert A.tick_tier(-0.5 * t) == '0.1-1 tick'
    assert A.tick_tier(2 * t) == '>= 1 tick'


def test_f3_sign_test_counts_only_discordant_picks():
    seeds = range(10)
    rows, one = [], []
    for s in seeds:
        ll, cw = 'a', ('b' if s < 8 else 'a')            # 8 discordant seeds
        rows += [{'condition': 'S0_nominal', 'seed': s, 'arm': 'eig_LL', 'budget': 1, 'candidate_id': ll},
                 {'condition': 'S0_nominal', 'seed': s, 'arm': 'eig_CW', 'budget': 1, 'candidate_id': cw}]
        one += [{'condition': 'S0_nominal', 'seed': s, 'candidate_id': 'a', 'test_rmse_deg': 0.10},
                {'condition': 'S0_nominal', 'seed': s, 'candidate_id': 'b', 'test_rmse_deg': 0.05 if s < 7 else 0.2}]
    r = A.f3_first_pick(pd.DataFrame(rows), pd.DataFrame(one))[0]
    assert r['first_pick_changed'] == 8 and r['discordant_with_rmse_difference'] == 8
    assert r['cw_pick_better'] == 7 and r['ll_pick_better'] == 1
    assert np.isclose(r['p_raw'], 0.0703125)


def test_mcnemar_exact():
    m = A.mcnemar(np.array([0, 0, 0, 1, 1]), np.array([1, 1, 1, 1, 0]))
    assert (m['b_only'], m['a_only'], m['both']) == (3, 1, 1)


def test_f3_ties_between_different_picks_are_excluded():
    rows, one = [], []
    for s in range(6):
        rows += [{'condition': 'S0_nominal', 'seed': s, 'arm': 'eig_LL', 'budget': 1, 'candidate_id': 'a'},
                 {'condition': 'S0_nominal', 'seed': s, 'arm': 'eig_CW', 'budget': 1, 'candidate_id': 'b'}]
        one += [{'condition': 'S0_nominal', 'seed': s, 'candidate_id': 'a', 'test_rmse_deg': 0.1},
                {'condition': 'S0_nominal', 'seed': s, 'candidate_id': 'b', 'test_rmse_deg': 0.1 if s < 2 else 0.05}]
    r = A.f3_first_pick(pd.DataFrame(rows), pd.DataFrame(one))[0]
    assert r['first_pick_changed'] == 6 and r['discordant_ties_excluded'] == 2
    assert r['discordant_with_rmse_difference'] == 4 and r['cw_pick_better'] == 4
