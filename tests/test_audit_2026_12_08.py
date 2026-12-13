"""Regression tests for the 2026-12-08 audit additions (OFFLINE_SYNTHETIC, no hardware)."""
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import audit_statistics_v3 as S  # noqa: E402
import benchmark_v3 as B  # noqa: E402
import exploratory_amplitude_baselines as E  # noqa: E402


@pytest.mark.parametrize('method,first', [('largest_ptp', 'sine_160'), ('max_slew', 'step_160')])
def test_amplitude_heuristics_order_and_no_replacement(method, first):
    pool, used = B.pool(), []
    for _ in range(len(pool)):
        used.append(E.heuristic_pick(method, pool, used))
    ids = [c['id'] for c in used]
    assert ids[0] == first and len(set(ids)) == len(pool)
    with pytest.raises(ValueError):
        E.heuristic_pick(method, pool, used)


def test_amplitude_heuristic_refuses_unapproved():
    pool = B.pool()
    pool[3]['human_approved'] = False
    with pytest.raises(PermissionError):
        E.heuristic_pick('largest_ptp', pool, [])


def test_holm_matches_textbook_example():
    h = S.holm({'a': 0.01, 'b': 0.04, 'c': 0.03, 'd': 0.20})
    assert [h[k]['adjusted'] for k in 'acbd'] == pytest.approx([0.04, 0.09, 0.09, 0.20])
    assert h['d']['multiplier'] == 1                 # largest p is never inflated


def test_signflip_exact_small_case():
    p, how = S.signflip(np.array([1.0, 1.0, 1.0, 0.0]))
    assert how.startswith('exact') and p == pytest.approx(2 / 8)   # zeros inert, 2 of 8 sign patterns


def test_primary_p_value_reproduced_from_saved_csv():
    import pandas as pd
    cv = pd.read_csv(ROOT / 'results/run_2026-12-06/v3_synthetic/curves_PER_SEED_SYNTHETIC.csv')
    res = S.analyse(S.endpoint(cv, 'A_scarce', range(1, 9)))
    u = res['uncertainty']
    assert (u['n_eig_better'], u['n_tied'], u['n_eig_worse']) == (11, 14, 5)
    assert u['preregistered_test']['adjusted'] == pytest.approx(0.0581, abs=5e-5)
    assert u['preregistered_test']['multiplier'] == 1
    assert u['preregistered_verdict'] == 'no evidence of a difference'


def test_fixture_generator_writes_crlf_on_every_os(tmp_path):
    import make_gate1_synthetic_fixture as g
    data = g.main(tmp_path / 'f.jsonl').read_bytes()
    assert data.count(b'\r\n') == data.count(b'\n') > 0
