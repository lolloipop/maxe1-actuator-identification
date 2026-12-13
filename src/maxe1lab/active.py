"""Offline experiment selection: no direct motor control, no network or serial writes."""
import numpy as np
from .models import fit_m1,rollout,metrics_deg

def estimate_tau_ensemble(trials,seed=0,n_members=9):
    if not trials:return [0.13,0.2,0.29,0.38]
    rng=np.random.default_rng(seed);out=[]
    for _ in range(n_members):
        batch=[trials[j] for j in rng.integers(0,len(trials),len(trials))]
        out.append(float(fit_m1(batch)[0]))
    return out

def uncertainty_score(trial,taus):
    arr=np.stack([rollout(trial['t'],trial['u'],trial['q'][0],'M1',[tau]) for tau in taus])
    return float(np.mean(np.std(arr,axis=0)**2))

def select_candidate(candidates,history,selector='active',iteration=0,seed=0,cost_weight=.06):
    if not candidates:raise ValueError('Empty approved candidate pool')
    if selector=='fixed':return candidates[iteration%len(candidates)],{'selector':'fixed'}
    if selector=='uniform':return candidates[(iteration*3)%len(candidates)],{'selector':'uniform'}
    if selector=='random':
        rng=np.random.default_rng(seed+iteration*7919)
        return candidates[int(rng.integers(len(candidates)))],{'selector':'random','random_seed':seed+iteration*7919}
    if selector!='active':raise ValueError(selector)
    taus=estimate_tau_ensemble(history,seed=seed+iteration)
    scores=[]
    for tr in candidates:
        variance=uncertainty_score(tr,taus)
        commanded_motion=np.sum(np.abs(np.diff(tr['u'])))
        # Cost is command variation proxy, not measured electrical power or safety proof.
        score=variance-cost_weight*commanded_motion
        scores.append(float(score))
    idx=int(np.argmax(scores))
    return candidates[idx],{'selector':'active','scores':scores,'ensemble_tau':taus,
                              'cost_type':'total absolute command variation; SYNTHETIC proxy'}

def select_safe_proposal(candidates,history,approved_set,seed=0):
    approved=[tr for tr in candidates if tr['id'] in approved_set]
    if not approved: raise PermissionError('No human-approved candidates. Never execute automatically.')
    proposed,info=select_candidate(approved,history,'active',seed=seed)
    return {'proposal_id':proposed['id'],'requires_human_approval':True,'commands_sent':False,'info':info}
