"""Offline active experiment design; never issues motor commands.

All acquisition functions inspect only public, approved candidate COMMANDS, never
candidate hidden measured responses or the held-out evaluation dataset.
"""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from .models import fit_m1, rollout

METHODS = ('fixed', 'random', 'uniform', 'disagreement', 'proposed')


def candidate_features(candidate: dict) -> np.ndarray:
    u = np.asarray(candidate['u'], dtype=float)
    t = np.asarray(candidate['t'], dtype=float)
    wave = {'step': 0.0, 'sine': 1.0, 'triangle': 2.0, 'pulse': 3.0}
    return np.array([float(wave[candidate['family']]) / 3.0,
                     (np.max(u) - np.min(u)) / 360.0,
                     np.sum(np.abs(np.diff(u))) / 4000.0,
                     float(t[-1]) / 4.0])


def _normalize(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=float)
    spread = float(np.ptp(v))
    return np.zeros_like(v) if spread < 1e-12 else (v - np.min(v)) / spread


def _ensemble_taus(observed: list[dict], *, seed: int, n_members: int = 9) -> np.ndarray:
    if not observed:
        return np.linspace(.10, .46, n_members)
    rng = np.random.default_rng(seed)
    taus = []
    for _ in range(n_members):
        batch = [observed[j] for j in rng.integers(0, len(observed), len(observed))]
        taus.append(fit_m1(batch)[0])
    taus = np.array(taus, dtype=float)
    if np.std(taus) < 1e-6:
        # Explicit model uncertainty floor for bootstrap degeneracy;
        # no claim of calibrated posterior probability.
        taus = taus * np.linspace(.96, 1.04, n_members)
    return taus


def acquisition_table(available: list[dict], observed: list[dict], selected: list[dict],
                      *, seed: int, alpha: float = .40, beta: float = .30,
                      diversity_weight: float = .24, cost_weight: float = .06) -> list[dict]:
    """Heuristic acquisition: disagreement + local sensitivity + diversity - cost.

    'information_proxy' is finite-difference trajectory sensitivity, *not*
    mutual information or an unbiased Fisher matrix estimate.
    """
    if not available:
        raise ValueError('No candidates in approved safe pool')
    taus = _ensemble_taus(observed, seed=seed)
    center = float(np.median(taus))
    matrix = np.stack([candidate_features(c) for c in available])
    used_features = np.stack([candidate_features(c) for c in selected]) if selected else None
    U, I, D, C = [], [], [], []
    for idx, cand in enumerate(available):
        t, u = cand['t'], cand['u']
        q0 = float(cand['q0'])  # available command config, not hidden observation
        preds = np.stack([rollout(t, u, q0, 'M1', [tau]) for tau in taus])
        U.append(float(np.mean(np.var(preds, axis=0))))
        bump = max(.01, center * .08)
        plus = rollout(t, u, q0, 'M1', [center + bump])
        minus = rollout(t, u, q0, 'M1', [max(.01, center - bump)])
        I.append(float(np.mean(((plus-minus)/(2*bump))**2)))
        D.append(float(np.min(np.linalg.norm(used_features-matrix[idx],axis=1))) if selected
                 else float(np.mean(np.linalg.norm(matrix-matrix[idx],axis=1))))
        C.append(float(np.sum(np.abs(np.diff(u))) / 1000.0 + t[-1] / 4.0))
    nU, nI, nD, nC = map(_normalize, (np.array(U), np.array(I), np.array(D), np.array(C)))
    score = alpha*nU + beta*nI + diversity_weight*nD - cost_weight*nC
    return [{'candidate_id': c['id'], 'uncertainty': float(U[i]),
             'information_proxy': float(I[i]), 'diversity': float(D[i]),
             'command_cost_proxy': float(C[i]), 'score': float(score[i]),
             'origin': 'OFFLINE_CANDIDATE_COMMANDS_ONLY'} for i, c in enumerate(available)]


def select(approved: list[dict], observed: list[dict], selected: list[dict],
           *, method: str, iteration: int, seed: int, weights: dict|None = None) -> tuple[dict, dict]:
    """Returns a PROPOSAL, not a motor command. Never executes on robot."""
    if method not in METHODS:
        raise ValueError(f'Unknown method {method}')
    seen = {c['id'] for c in selected}
    remaining = [c for c in approved if c['id'] not in seen]
    if not remaining:
        raise ValueError('Approved candidate pool exhausted; no replacement allowed')
    if any(not c.get('human_approved', False) for c in remaining):
        raise PermissionError('Every candidate must carry explicit offline human approval')
    if method == 'fixed':
        chosen = remaining[0]; table = []
    elif method == 'random':
        rng = np.random.default_rng(seed + iteration*149)
        chosen = remaining[int(rng.integers(len(remaining)))]; table=[]
    elif method == 'uniform':
        # Deterministic furthest-point selection in waveform/size/cost space.
        # unlike prior index-step implementation this explicitly maximizes coverage.
        pts = np.stack([candidate_features(c) for c in remaining])
        used = np.stack([candidate_features(c) for c in selected]) if selected else None
        if used is None:
            ix = int(np.argmax(np.linalg.norm(pts-pts.mean(axis=0),axis=1)))
        else:
            ix = int(np.argmax([np.min(np.linalg.norm(used-p,axis=1)) for p in pts]))
        chosen = remaining[ix];table=[]
    else:
        kw = dict(weights or {})
        if method == 'disagreement':kw.update(beta=0.,diversity_weight=0.,cost_weight=.06,alpha=1.)
        table = acquisition_table(remaining, observed, selected, seed=seed+iteration, **kw)
        chosen = remaining[int(np.argmax([x['score'] for x in table]))]
    return chosen, {'proposal_only': True, 'commands_sent': False,
                    'human_approval_required_at_execution': True,
                    'method':method,'selected_id':chosen['id'], 'scores':table}
