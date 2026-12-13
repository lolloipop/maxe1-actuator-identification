"""acquisition_m2b on OFFLINE_SYNTHETIC data only (no real file is read)."""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from maxe1lab import acquisition_m2b as B  # noqa: E402
from maxe1lab import m2_identification as M  # noqa: E402
from maxe1lab.gate2_control import pool_plan, step_plan  # noqa: E402
from maxe1lab.m2_asym import fit_asym, rollout_asym  # noqa: E402

TRUE_PHI = np.array([math.log(0.08), 2.0, math.log(469.0), 3.5])
LABEL = "OFFLINE_SYNTHETIC_TEST_FIXTURE"


def _trial(plan, seed, phi=TRUE_PHI, delay=1, noise=0.3, start=1450.0):
    rng = np.random.default_rng(seed)
    t = np.cumsum(np.r_[0.0, 0.047 + 0.004 * rng.standard_normal(int(plan.duration_s / 0.047))])
    u = np.round(start + np.array([plan.offset(x) for x in t]))
    q = rollout_asym(t, u, start, B.theta_from_phi(phi, delay)) + noise * rng.standard_normal(len(t))
    return {"id": plan.name, "t": t, "u": u, "q": np.round(q), "q0": start, "label": LABEL, "human_approved": True}


def test_batch_rollout_equals_reference_m2b_and_reduces_to_m2():
    rng = np.random.default_rng(0)
    tr = _trial(pool_plan("sine", 160, -1), 1)
    for _ in range(5):
        phi = B.clip_phi(TRUE_PHI + rng.normal(0, [0.5, 2, 0.3, 4]))[0]
        for d in (0, 1, 3):
            y = B.rollout_batch_m2b(tr["t"], tr["u"][None], np.array([1450.0]), phi, d)[0, 0]
            assert np.allclose(y, rollout_asym(tr["t"], tr["u"], 1450.0, B.theta_from_phi(phi, d)))
            phi0 = phi.copy()
            phi0[3] = 0.0                                   # b = 0  ->  exactly M2
            y0 = B.rollout_batch_m2b(tr["t"], tr["u"][None], np.array([1450.0]), phi0, d)[0, 0]
            assert np.allclose(y0, M.rollout_batch(tr["t"], tr["u"][None], np.array([1450.0]), phi0[:3], d)[0, 0])


def test_steady_state_offsets_follow_the_formula():
    t = np.arange(0, 4, 0.047)
    u = np.where((t > 0.5) & (t < 2.0), 1350.0, 1450.0)
    phi = np.array([math.log(0.03), 2.0, math.log(469.0), 3.5])
    y = B.rollout_batch_m2b(t, u[None], np.array([1450.0]), phi, 0)[0, 0]
    assert abs(y[np.searchsorted(t, 1.95)] - (1350 + 3.5 + 2.0)) < 0.2      # after down: u + b + dz
    assert abs(y[-1] - (1450 + 3.5 - 2.0)) < 0.2                            # after up:   u + b - dz


def test_score_formulas_match_independent_eigen_computation():
    rng = np.random.default_rng(3)
    for K, T, s in ((32, 80, 0.5), (8, 200, 2.0), (32, 10, 4.4)):
        Y = rng.normal(0, 3, (K, T)) + np.linspace(0, 5, T)
        unc, eig = B.scores_from_rollouts(Y, s)
        C = np.cov(Y, rowvar=False)                                     # [T, T] sample covariance
        lam = np.clip(np.linalg.eigvalsh(C), 0, None)
        assert math.isclose(unc, float(np.trace(C)), rel_tol=1e-9)
        assert math.isclose(eig, 0.5 * float(np.sum(np.log1p(lam / s ** 2))), rel_tol=1e-7)


def test_default_starts_identical_to_real_v2_learner():
    spec = importlib.util.spec_from_file_location("ex", ROOT / "scripts" / "explore_real_v1.py")
    ex = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ex)
    th = [0.02, 1, 1.3, 471.0]
    assert B.default_starts(th) == ex.starts_b(th)


@pytest.fixture(scope="module")
def small_fit():
    trials = [_trial(step_plan(30, 3, -1), 1), _trial(pool_plan("step", 160, -1), 2),
              _trial(pool_plan("sine", 110, -1), 3)]
    m2 = M.fit_m2_v3(trials)
    return trials, m2, B.fit_m2b(trials, m2.theta, delays=(0, 1, 2))


def test_fit_identical_to_m2_asym_learner(small_fit):
    trials, m2, f = small_fit
    ref = fit_asym(trials, "M2b", B.default_starts(m2.theta), delays=(0, 1, 2))
    assert np.allclose(f.theta, ref.theta) and math.isclose(f.sigma_ls, ref.sigma)
    assert f.delay == 1 and abs(f.theta[5] - 3.5) < 1.5 and abs(f.theta[2] - 2.0) < 1.5


def test_posterior_samples_valid_and_cov_positive_definite(small_fit):
    _, _, f = small_fit
    for d, (mu, cov) in f.laplace.items():
        assert np.all(np.linalg.eigvalsh(cov) > 0) and mu.shape == (4,)
    s = B.sample_posterior_m2b(f, 500, np.random.default_rng(0))
    P = np.array([p for _, p in s])
    assert np.all(P >= B.LO - 1e-12) and np.all(P <= B.HI + 1e-12)
    assert set(d for d, _ in s) <= set(f.laplace)


def test_scores_use_commands_only_and_are_reproducible(small_fit):
    _, _, f = small_fit
    cands = [_trial(pool_plan(fam, a, -1), 10 + i) for i, (fam, a) in
             enumerate([("step", 60), ("pulse", 160), ("triangle", 110)])]
    t1 = B.candidate_scores_m2b(f, cands, np.random.default_rng(7))
    hidden = [dict(c, q=c["q"] + 500) for c in cands]               # changing hidden responses changes nothing
    t2 = B.candidate_scores_m2b(f, hidden, np.random.default_rng(7))
    assert t1 == t2
    p1 = B.select_m2b(cands, f, [], method="eig", iteration=0, seed=3, phase="t")
    p2 = B.select_m2b(cands, f, [], method="eig", iteration=0, seed=3, phase="t")
    assert p1[0]["id"] == p2[0]["id"] and p1[1]["scores"] == p2[1]["scores"]
    with pytest.raises(PermissionError):
        B.select_m2b([dict(c, human_approved=False) for c in cands], f, [], method="eig", iteration=0, seed=0,
                     phase="t")
    with pytest.raises(ValueError):
        B.select_m2b(cands, f, cands, method="uncertainty", iteration=0, seed=0, phase="t")
    assert B.select_m2b(cands, f, [], method="max_step", iteration=0, seed=0, phase="t")[0]["id"] == \
        "pulse_amp160_dir-1"
