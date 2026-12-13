"""Guards of the v5 runner (no benchmark cells are executed here)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / 'scripts' / f'{name}.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


B = _load('benchmark_v5_posterior')


def test_eval_refused_without_frozen_hash(tmp_path, monkeypatch):
    monkeypatch.setattr(B, 'OUT', tmp_path)
    with pytest.raises(SystemExit, match='not frozen'):
        B.verify_freeze()
    (tmp_path / 'prereg_hash_v5.json').write_text(json.dumps({'status': 'DRAFT', 'files': {}}))
    with pytest.raises(SystemExit, match="not 'FROZEN'"):
        B.verify_freeze()


def test_eval_refused_if_frozen_file_changed(tmp_path, monkeypatch):
    monkeypatch.setattr(B, 'OUT', tmp_path)
    files = {f: '0' * 64 for f in B.FROZEN_FILES}
    (tmp_path / 'prereg_hash_v5.json').write_text(json.dumps({'status': 'FROZEN', 'files': files}))
    with pytest.raises(SystemExit, match='CHANGED'):
        B.verify_freeze()


def test_seed_ranges_disjoint_from_v4_and_dev():
    assert set(B.EVAL_SEEDS).isdisjoint(range(2000, 2030)) and set(B.EVAL_SEEDS).isdisjoint(range(3000, 3010))
    assert max(B.EVAL_SEEDS) < B.DEV_MIN
    assert B.TAG not in ('v4mm',)


def test_validation_set_differs_from_test_set():
    assert set(B.VAL_SPEC).isdisjoint(B.TEST_SPEC)
    assert B.useed(4000, 'oracle_val', 'chirp_75') != B.useed(4000, 'test', 'chirp_75')


def test_pool_d0_test_identical_to_v4():
    B4 = _load('benchmark_v4_mismatch')
    assert B.TEST_SPEC == B4.TEST_SPEC
    assert [c['id'] for c in B.pool()] == [c['id'] for c in B4.pool('full')]
    assert B.BUDGET == B4.BUDGET


def test_m2_class_and_arms():
    assert len(B.M2_CLASS) == 8
    for a in ('eig_v4', 'eig_LL', 'eig_LW', 'eig_CL', 'eig_CW', 'max_step', 'oracle_center', 'oracle_first'):
        assert a in B.ARMS


def test_choose_deployable_arm_never_gets_truth(monkeypatch):
    seen = {}

    def fake(arm, cands, fit, hist, used, **kw):
        seen.update(kw, arm=arm)
        return cands[0], {'snis_ess': 1.0}
    monkeypatch.setattr(B.P, 'select_eig_arm', fake)
    B.choose('eig_CW', [{'id': 'x'}], None, [], [], 0, 4000, truth=[0.2, 2, 5, 550], first_oracle_id='x')
    assert 'truth' not in seen and set(seen) == {'seed', 'phase', 'iteration', 'arm'}
