"""v4 selector set (pre-registered 2026-12-09).  Proposals only; never sends commands.

fixed, random, uniform        : v2 implementations, unchanged (via acquisition_v3.select_v3)
uncertainty, eig              : v3 implementations, unchanged (same 32 posterior samples)
max_step                      : model-free; largest single-sample command change |u[k]-u[k-1]|
                                first, ties -> larger peak-to-peak, then pool order.
                                (= the 12-08 exploratory 'max_slew' rule)
max_amplitude                 : model-free; largest peak-to-peak command first, ties -> pool order.
                                (= the 12-08 exploratory 'largest_ptp' rule)
The two model-free rules give a FIXED order that does not depend on data.
"""
from __future__ import annotations

import numpy as np

from .acquisition_v3 import select_v3

METHODS_V4 = ('fixed', 'random', 'uniform', 'uncertainty', 'eig', 'max_step', 'max_amplitude')
MODEL_FREE = ('max_step', 'max_amplitude')


def _key(method: str, cand: dict) -> tuple:
    u = np.asarray(cand['u'], float)
    ptp = float(np.ptp(u))
    if method == 'max_step':
        return (float(np.max(np.abs(np.diff(u)))), ptp)
    if method == 'max_amplitude':
        return (ptp, 0.0)
    raise ValueError(method)


def model_free_pick(method: str, approved: list[dict], selected: list[dict]) -> dict:
    seen = {c['id'] for c in selected}
    rem = [c for c in approved if c['id'] not in seen]
    if not rem:
        raise ValueError('Approved candidate pool exhausted; no replacement allowed')
    if any(not c.get('human_approved', False) for c in rem):
        raise PermissionError('Every candidate must carry explicit offline human approval')
    keys = [_key(method, c) for c in rem]
    best = max(range(len(rem)), key=lambda i: (keys[i], -i))        # ties -> earliest in pool
    return rem[best]


def select_v4(approved: list[dict], fit, selected: list[dict], *, method: str, iteration: int,
              seed: int, phase: str) -> tuple[dict, dict]:
    if method not in METHODS_V4:
        raise ValueError(f'Unknown method {method}')
    if method in MODEL_FREE:
        c = model_free_pick(method, approved, selected)
        return c, {'proposal_only': True, 'commands_sent': False,
                   'human_approval_required_at_execution': True, 'method': method,
                   'selected_id': c['id'], 'scores': []}
    return select_v3(approved, fit, selected, method=method, iteration=iteration, seed=seed, phase=phase)
