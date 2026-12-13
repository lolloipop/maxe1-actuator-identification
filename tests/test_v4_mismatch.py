"""Tests for the 2026-12-09 additions: mismatch oracles, v4 selectors, selection diagnostics and
the pre-registered v4 analysis functions.  OFFLINE_SYNTHETIC only; no hardware."""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
sys.path.insert(0, str(ROOT / 'scripts'))

from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab import selection_diagnostics as SD  # noqa: E402
from maxe1lab.acquisition_v3 import candidate_scores, stable_rng  # noqa: E402
from maxe1lab.oracles_v4 import CONDITIONS, generate_v4, simulate  # noqa: E402
from maxe1lab.selectors_v4 import METHODS_V4, model_free_pick, select_v4  # noqa: E402
from maxe1lab.synthetic import command, generate  # noqa: E402

T = np.arange(0, 3.201, .04)


def _pool():
    return [{'id': f'{f}_{a}', 'family': f, 'amp': a, 't': T, 'u': command(T, f, a), 'q0': 1503.,
             'human_approved': True} for f in ('step', 'sine', 'triangle', 'pulse') for a in (60, 110, 160)]


# ------------------------------------------------------------------ oracles
@pytest.mark.parametrize('family,amp,seed', [('step', 160, 1), ('sine', 160, 2), ('pulse', 60, 3),
                                              ('chirp', 135, 4), ('multi_step', 75, 5), ('triangle', 110, 6)])
def test_s0_reproduces_v3_oracle_exactly(family, amp, seed):
    a = generate(family, amp, seed=seed)
    b = generate_v4(CONDITIONS['S0_nominal'], family, amp, seed)
    assert np.array_equal(a['q'], b['q']) and np.array_equal(a['truth'], b['truth'])


def test_m2_truth_only_inside_model_class():
    # X1 is an OBSERVATION-model mismatch (quantised noise); its dynamics are inside M2
    for c in CONDITIONS.values():
        if c.group == 'structural_mismatch' and c.name != 'X1_quantized_lownoise':
            assert c.m2_truth is None, c.name
        else:
            assert c.m2_truth is not None, c.name
    assert len(CONDITIONS) == 12


def test_rate_limit_activity_matches_design_claims():
    cmds = [command(T, f, a) for f in ('step', 'sine', 'triangle', 'pulse', 'chirp', 'multi_step')
            for a in (60, 70, 75, 110, 135, 160)]
    for name in ('S1_rate_inactive', 'S3_slow_tau'):
        assert max(simulate(CONDITIONS[name], u)['rate_bound_frac'] for u in cmds) == 0.0, name
    assert simulate(CONDITIONS['S0_nominal'], command(T, 'sine', 160))['rate_bound_frac'] == 0.0
    assert simulate(CONDITIONS['S0_nominal'], command(T, 'step', 160))['rate_bound_frac'] > 0.0
    assert simulate(CONDITIONS['S2_rate_low'], command(T, 'sine', 160))['rate_bound_frac'] > 0.3


def test_noise_is_common_across_conditions_and_quantization_is_integer():
    a = generate_v4(CONDITIONS['S0_nominal'], 'sine', 110, 77)
    b = generate_v4(CONDITIONS['S3_slow_tau'], 'sine', 110, 77)
    np.testing.assert_allclose(a['q'] - a['truth'], b['q'] - b['truth'], atol=1e-9)
    q = generate_v4(CONDITIONS['X1_quantized_lownoise'], 'sine', 110, 77)['q']
    assert np.array_equal(q, np.round(q))


def test_accel_limit_and_backlash_properties():
    c = CONDITIONS['X5_accel_limit']
    y = simulate(c, command(T, 'step', 160))['y']
    v = np.diff(y) / .04
    assert np.all(np.abs(np.diff(v)) <= c.accel * .04 + 1e-6)
    assert np.all(np.abs(np.diff(np.concatenate([[0.0], v]))) <= c.accel * .04 + 1e-6)
    yb = simulate(CONDITIONS['X2_backlash'], command(T, 'step', 110))['y']
    y0 = simulate(CONDITIONS['S0_nominal'], command(T, 'step', 110))['y']
    assert np.max(np.abs(yb - y0)) <= CONDITIONS['X2_backlash'].backlash / 2 + 1e-9 + 1e-6


def test_second_order_overshoots():
    y = simulate(CONDITIONS['X3_second_order'], command(T, 'step', 60))['y']
    assert y.max() > 1503 + 60          # underdamped -> overshoot above the 60-tick target


# ------------------------------------------------------------------ selectors
def test_model_free_orders():
    p = _pool()
    used, order = [], []
    for _ in range(8):
        c = model_free_pick('max_step', p, used)
        used.append(c)
        order.append(c['id'])
    assert order[:6] == ['step_160', 'pulse_160', 'step_110', 'pulse_110', 'step_60', 'pulse_60']
    assert order[6] == 'sine_160'
    used = []
    first = model_free_pick('max_amplitude', p, used)
    assert first['id'] == 'sine_160'
    assert model_free_pick('max_amplitude', p, [first])['id'] == 'triangle_160'


def test_selectors_never_repeat_and_reject_unapproved():
    p = _pool()
    with pytest.raises(ValueError):
        model_free_pick('max_step', p, p)
    bad = [dict(c, human_approved=False) for c in p]
    with pytest.raises(PermissionError):
        model_free_pick('max_step', bad, [])
    with pytest.raises(ValueError):
        select_v4(p, None, [], method='oracle', iteration=0, seed=0, phase='x')
    assert set(METHODS_V4) == {'fixed', 'random', 'uniform', 'uncertainty', 'eig', 'max_step', 'max_amplitude'}


def test_v4_eig_equals_v3_eig():
    d0 = [generate('step', 70, seed=11)]
    fit = M.fit_m2_v3(d0)
    p = _pool()
    from maxe1lab.acquisition_v3 import select_v3
    a, _ = select_v4(p, fit, [], method='eig', iteration=0, seed=5, phase='v4_A')
    b, _ = select_v3(p, fit, [], method='eig', iteration=0, seed=5, phase='v4_A')
    assert a['id'] == b['id']


# ------------------------------------------------------------------ diagnostics
def test_diagnostic_scores_match_acquisition_scores():
    fit = M.fit_m2_v3([generate('step', 70, seed=12)])
    p = _pool()
    tab = candidate_scores(fit, p, stable_rng('t', 1))
    samples = M.sample_posterior(fit, 32, stable_rng('t', 1))
    for c, r in zip(p, tab):
        dec = SD.score_decomposition(fit, c, samples)
        assert dec['uncertainty'] == pytest.approx(r['uncertainty'], rel=1e-9, abs=1e-9)
        assert dec['eig'] == pytest.approx(r['eig'], rel=1e-9, abs=1e-9)


def test_rollout_flags_matches_model_prediction():
    th = [.21, 2, 5., 550.]
    c = _pool()[2]
    f = SD.rollout_flags(c['t'], c['u'], 1503., th)
    np.testing.assert_allclose(f['y'], M.predict(c, th), atol=1e-9)
    assert f['rate_saturated_frac'] > 0


# ------------------------------------------------------------------ analysis functions
def test_permutation_test_exact_and_zero_invariant():
    import analyze_v4_mismatch as A
    assert A.perm_test_mean(np.array([-1.0] * 5)) == pytest.approx(2 / 32)
    d = np.array([-.3, -.2, -.5, .1, -.4, -.25])
    assert A.perm_test_mean(d) == pytest.approx(A.perm_test_mean(np.concatenate([d, np.zeros(10)])))
    assert A.perm_test_mean(np.zeros(5)) == 1.0
    big = np.r_[-np.ones(20), np.ones(5)]
    assert A.perm_test_mean(big, ('t',)) < 0.01


def test_holm_and_practical_labels():
    import analyze_v4_mismatch as A
    adj = A.holm({'a': .01, 'b': .02, 'c': .5})
    assert adj == {'a': .03, 'b': .04, 'c': .5}
    r = {'mean_diff': -0.006, 'ci95_lo': -0.008, 'ci95_hi': -0.004, 'comparator_mean': 0.1}
    assert A.practical_label(r, .05) == 'practically relevant'
    r = {'mean_diff': -0.001, 'ci95_lo': -0.002, 'ci95_hi': 0.001, 'comparator_mean': 0.1}
    assert A.practical_label(r, .05) == 'practically equivalent'
    r = {'mean_diff': -0.002, 'ci95_lo': -0.009, 'ci95_hi': 0.004, 'comparator_mean': 0.1}
    assert A.practical_label(r, .05) == 'inconclusive about practical size'


def test_experiments_to_threshold():
    import analyze_v4_mismatch as A
    rows = []
    for m, curve in (('eig', [.5, .2, .105, .1, .1, .1, .1, .1]), ('max_step', [.5, .5, .5, .5, .5, .5, .5, .5]),
                     ('fixed', [.1, .5, .1, .1, .1, .1, .1, .1])):
        for b, v in enumerate([.9] + curve):
            rows.append({'condition': 'S0_nominal', 'pool': 'full', 'seed': 1, 'method': m, 'budget': b,
                         'heldout_rmse_deg': v, 'floor_rmse_deg': .1})
    ep = A.per_seed_endpoints(pd.DataFrame(rows)).set_index('method')
    assert ep.loc['eig', 'n_reach'] == 3          # 0.105 <= 0.11 from budget 3 onward
    assert ep.loc['max_step', 'n_reach'] == A.CENSORED
    assert ep.loc['fixed', 'n_reach'] == 3        # must STAY below threshold, b1 alone is not enough
    assert ep.loc['eig', 'aulc'] == pytest.approx(np.mean([.5, .2, .105, .1, .1, .1, .1, .1]))


def test_benchmark_pool_and_noise_streams():
    import benchmark_v4_mismatch as B
    assert len(B.pool('full')) == 12 and len(B.pool('capped')) == 10
    assert {'step_160', 'pulse_160'}.isdisjoint(c['id'] for c in B.pool('capped'))
    a = B.oracle(CONDITIONS['S0_nominal'], 5, 'cand', 'sine', 160)
    b = B.oracle(CONDITIONS['S2_rate_low'], 5, 'cand', 'sine', 160)
    np.testing.assert_allclose(a['q'] - a['truth'], b['q'] - b['truth'], atol=1e-9)
    assert B.useed(5, 'cand', 'sine_160') != B.useed(5, 'test', 'sine_160')


# ------------------------------------------------------------------ Gate 1a passive-trace guard
def _route_a_csv(tmp_path, name, goal, present, torque=None):
    import json
    rows = ['sample_index,elapsed_s,status,tick_unwrapped_ms,goal_position_raw,present_position_raw']
    rows += [f'{i},{0.1 * i:.3f},ok,{100 * i},{g},{p}' for i, (g, p) in enumerate(zip(goal, present))]
    p = tmp_path / name
    p.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    if torque is not None:
        p.with_suffix('.summary.json').write_text(json.dumps({'torque_enable_start': torque[0],
                                                               'torque_enable_end': torque[1]}))
    return p


def test_gate1a_passive_trace_is_refused_as_actuator_data(tmp_path):
    """SYNTHETIC test fixture: a hand-moved, torque-OFF trace must never become an M2 training trial."""
    from maxe1lab.real_trials import PassiveTraceError, load_gate1_trial, load_passive_trace
    n = 40
    hand = 1503 + 30 * np.sin(np.linspace(0, 3, n))
    p = _route_a_csv(tmp_path, 'gate1a_fixture.csv', [1503] * n, np.round(hand), torque=(0, 0))
    with pytest.raises(PassiveTraceError, match='torque was OFF'):
        load_gate1_trial(p)
    tr = load_passive_trace(p)
    assert tr['label'] == 'REAL_PASSIVE_MANUAL_TORQUE_OFF' and 'u' not in tr and tr['goal_constant']
    assert 'NOT actuator-response' in tr['use']
    p2 = _route_a_csv(tmp_path, 'no_sidecar.csv', [1503] * n, np.round(hand))
    with pytest.raises(PassiveTraceError, match='torque state unknown'):
        load_gate1_trial(p2)
    with pytest.raises(ValueError):
        load_passive_trace(p2)
    p3 = _route_a_csv(tmp_path, 'torque_on_but_constant_goal.csv', [1503] * n, np.round(hand), torque=(1, 1))
    with pytest.raises(PassiveTraceError, match='command constant'):
        load_gate1_trial(p3)
    with pytest.raises(ValueError):
        load_passive_trace(p3)


def test_independent_verifier_matches_frozen_analysis_functions():
    import analyze_v4_mismatch as A
    import verify_v4_confirmatory as V
    rng = np.random.default_rng(3)
    for n in (5, 12, 16):
        d = np.round(rng.normal(-0.2, 1, n), 3)
        d[:2] = 0.0
        p_ind, kind = V.perm_indep(d)
        assert kind == 'exact' and p_ind == pytest.approx(A.perm_test_mean(d), abs=1e-12)
    p = {'a': .01, 'b': .04, 'c': .03, 'd': .5}
    ref = A.holm(p)
    assert V.holm_indep(list(p.values())) == pytest.approx([ref[k] for k in p])
