"""v2: common-initial-model, common-noise, held-out-family SYNTHETIC benchmark.

This is not MAX-E1 identification. No hardware writes. Candidate actual q values are
only created by oracle AFTER the selector proposes candidate ID.
"""
from __future__ import annotations
import argparse, csv, hashlib, json, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import numpy as np
import pandas as pd
from maxe1lab.synthetic import generate,command
from maxe1lab.models import fit_m1,rollout,metrics_deg
from maxe1lab.acquisition_v2 import METHODS,select
from maxe1lab.statistics_v2 import summary_ci,paired_difference


def unique_seed(seed: int, phase: str, candidate: str) -> int:
    raw=f'v2|{seed}|{phase}|{candidate}'.encode()
    return int(hashlib.sha256(raw).hexdigest()[:8],16)


def pool():
    t=np.arange(0,3.201,.04)
    return [{'id':f'{f}_{a}','family':f,'amp':a,'t':t,'u':command(t,f,a),
             'q0':1503., 'human_approved':True} for f in ('step','sine','triangle','pulse') for a in (60,110,160)]


def oracle(seed:int, phase:str, candidate:dict, changed:bool):
    return generate(candidate['family'],candidate['amp'],seed=unique_seed(seed,phase,candidate['id']),changed=changed)


def heldout(seed:int,changed:bool):
    # Entire input families excluded from all candidate experiment pools
    return [generate(f,a,seed=unique_seed(seed,'test_changed' if changed else 'test_nominal',f'{f}_{a}'),changed=changed)
            for f in ('chirp','multi_step') for a in (75,135)]


def score(train:list[dict],test:list[dict]):
    theta=fit_m1(train)
    return float(np.mean([metrics_deg(rollout(z['t'],z['u'],z['q'][0],'M1',theta),z['q'])['rmse_deg'] for z in test]))


def run(*,out:Path,seeds:int,budget:int):
    out.mkdir(parents=True,exist_ok=True)
    if budget>len(pool()):raise ValueError('Budget exceeds pool (without replacement)')
    records=[]; adapt=[]; selected=[]; acquisitions=[]
    candidates=pool()
    for seed in range(seeds):
        nominal_initial=[generate(f,a,seed=unique_seed(seed,'init',f+'_'+str(a))) for f,a in (('step',70),('sine',100),('triangle',140))]
        nominal_test=heldout(seed,False)
        shifted_test=heldout(seed,True)
        # Adaptation uses one COMMON pre-shift model for ALL strategies. Never branch from each method's unique history.
        common_pre_shift=nominal_initial + [oracle(seed,'common_pretrain',c,False) for c in (candidates[0],candidates[5],candidates[10])]
        common_shift_score=score(common_pre_shift,shifted_test)
        for method in METHODS:
            history=list(nominal_initial)
            used=[]
            records.append({'seed':seed,'method':method,'budget':0,'heldout_rmse_deg':score(history,nominal_test),
                            'provenance':'SYNTHETIC_NUMERICAL'})
            for step in range(1,budget+1):
                proposal,trace=select(candidates,history,used,method=method,iteration=step-1,seed=seed)
                # Observe newly requested trial ONLY after selection; deterministic per candidate+scenario seed
                measurement=oracle(seed,'nominal',proposal,False)
                history.append(measurement); used.append(proposal)
                selected.append({'seed':seed,'phase':'nominal','method':method,'budget':step,
                                 'candidate_id':proposal['id'],'command_family':proposal['family'],
                                 'amplitude_ticks':proposal['amp'],'origin':'SYNTHETIC'})
                records.append({'seed':seed,'method':method,'budget':step,'heldout_rmse_deg':score(history,nominal_test),
                                'provenance':'SYNTHETIC_NUMERICAL'})
                for r in trace['scores']:
                    acquisitions.append({'seed':seed,'phase':'nominal','method':method,'budget':step,**r})
            # Fresh and COMMON adaptation initialization, regardless of nominal strategy
            adapted=list(common_pre_shift); used=[]
            adapt.append({'seed':seed,'method':method,'budget':0,'changed_rmse_deg':common_shift_score,
                          'provenance':'SYNTHETIC_NUMERICAL','common_initial_model':True})
            for step in range(1,budget+1):
                proposal,trace=select(candidates,adapted,used,method=method,iteration=step-1,seed=seed+50000)
                adapted.append(oracle(seed,'changed',proposal,True)); used.append(proposal)
                selected.append({'seed':seed,'phase':'adaptation','method':method,'budget':step,
                                 'candidate_id':proposal['id'],'command_family':proposal['family'],
                                 'amplitude_ticks':proposal['amp'],'origin':'SYNTHETIC'})
                adapt.append({'seed':seed,'method':method,'budget':step,'changed_rmse_deg':score(adapted,shifted_test),
                              'provenance':'SYNTHETIC_NUMERICAL','common_initial_model':True})
                for r in trace['scores']:
                    acquisitions.append({'seed':seed,'phase':'adaptation','method':method,'budget':step,**r})
    selected=pd.DataFrame(selected);records=pd.DataFrame(records);adapt=pd.DataFrame(adapt)
    records.to_csv(out/'learning_curves_PER_SEED_SYNTHETIC.csv',index=False)
    adapt.to_csv(out/'adaptation_curves_PER_SEED_SYNTHETIC.csv',index=False)
    selected.to_csv(out/'selected_candidates_SYNTHETIC.csv',index=False)
    pd.DataFrame(acquisitions).to_csv(out/'acquisition_scores_SYNTHETIC.csv',index=False)
    stats=summary_ci(records,'heldout_rmse_deg'); a_stats=summary_ci(adapt,'changed_rmse_deg')
    stats.to_csv(out/'learning_summary_95CI_SYNTHETIC.csv',index=False)
    a_stats.to_csv(out/'adaptation_summary_95CI_SYNTHETIC.csv',index=False)
    diffs={}
    for meth in METHODS:
        if meth=='proposed':continue
        diffs[meth]=paired_difference(records,'proposed',meth,budget)['mean_rmse_difference_deg']
    paired={m:paired_difference(records,'proposed',m,budget) for m in METHODS if m!='proposed'}
    paired_a={m:paired_difference(adapt,'proposed',m,budget,'changed_rmse_deg') for m in METHODS if m!='proposed'}
    # Safety/fairness assertions (hard failure, not prose-only)
    assert selected.groupby(['seed','phase','method']).candidate_id.nunique().eq(budget).all()
    assert adapt[adapt.budget.eq(0)].groupby('seed').changed_rmse_deg.nunique().eq(1).all()
    assert records[records.budget.eq(0)].groupby('seed').heldout_rmse_deg.nunique().eq(1).all()
    meta={'label':'SYNTHETIC NUMERICAL SERVO; NOT MAX-E1 MEASUREMENTS','seeds':seeds,'budget':budget,
          'candidate_count':len(candidates),'independent_test_families':['chirp','multi_step'],
          'adaptation_common_pre_shift_history':True,'adaptation_budget0_common_across_methods':True,
          'selection_never_accesses_candidate_q':True,'no_repeated_candidates':True,
          'method_effect_final_rmse_proposed_minus_baselines':paired,
          'adaptation_effect_proposed_minus_baselines':paired_a,
          'ablation_status':'not run; no ablation claims','limitations':['toy dynamics, not MAX-E1',
            'M1 model misspecified by delay and deadzone','bootstrap ensemble is heuristic','candidate pool small',
            'independent synthetic seeds do not replicate independent physical sessions',
            't confidence intervals describe variation over simulator seeds only'],
          'claim':'Outcome may support or contradict proposed acquisition. No post-hoc manipulation.'}
    (out/'benchmark_metadata.json').write_text(json.dumps(meta,indent=2))
    print(json.dumps({'n_seeds':seeds,'budget':budget,
        'learning_final':stats[stats.budget.eq(budget)][['method','mean','ci95_low','ci95_high']].round(5).to_dict('records'),
        'adaptation_final':a_stats[a_stats.budget.eq(budget)][['method','mean','ci95_low','ci95_high']].round(5).to_dict('records')},indent=2))
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    for t,col,title,fn in ((stats,'heldout_rmse_deg','Unseen command-family prediction / synthetic','learning_curves_SYNTHETIC.png'),
                          (a_stats,'changed_rmse_deg','Environment-shift recalibration / synthetic','adaptation_curves_SYNTHETIC.png')):
        fig,ax=plt.subplots(figsize=(9,4.8))
        for meth in METHODS:
            s=t[t.method.eq(meth)]
            ax.plot(s.budget,s['mean'],marker='.',label=meth)
            ax.fill_between(s.budget.to_numpy(),s.ci95_low.to_numpy(),s.ci95_high.to_numpy(),alpha=.11)
        ax.set(xlabel='Additional acquired experiments (count)',ylabel='Unseen-family rollout RMSE (deg)',title=title)
        ax.grid(alpha=.25);ax.legend(ncol=5,fontsize=8)
        fig.text(.5,.012,'SYNTHETIC ONLY - Not an experiment on MAX-E1 hardware',ha='center',fontsize=9,weight='bold')
        fig.tight_layout(rect=(0,.035,1,1));fig.savefig(out/fn,dpi=220);fig.savefig(out/fn.replace('.png','.svg'));plt.close(fig)
    return meta

if __name__=='__main__':
    pa=argparse.ArgumentParser();pa.add_argument('--out',default='results/v2_synthetic')
    pa.add_argument('--seeds',type=int,default=12);pa.add_argument('--budget',type=int,default=8)
    args=pa.parse_args();run(out=Path(args.out),seeds=args.seeds,budget=args.budget)
