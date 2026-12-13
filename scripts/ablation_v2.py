"""Selective ablations on actually implemented acquisition terms (SYNTHETIC only)."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import pandas as pd,numpy as np
from benchmark_v2 import pool,oracle,heldout,unique_seed,score
from maxe1lab.synthetic import generate
from maxe1lab.acquisition_v2 import select
from maxe1lab.statistics_v2 import summary_ci

VARIANTS={
 'full':{},
 'without_uncertainty':{'alpha':0.},
 'without_sensitivity_proxy':{'beta':0.},
 'without_diversity':{'diversity_weight':0.},
 'without_cost':{'cost_weight':0.},
}

def main(out=Path('results/v2_synthetic'),seeds=10,budget=8):
    out=Path(out);out.mkdir(parents=True,exist_ok=True);rows=[];pick=[]
    cands=pool()
    for seed in range(seeds):
        initial=[generate(f,a,seed=unique_seed(seed,'init',f+'_'+str(a))) for f,a in (('step',70),('sine',100),('triangle',140))]
        test=heldout(seed,False)
        for tag,weights in VARIANTS.items():
            hist=list(initial); selected=[]
            rows.append({'seed':seed,'variant':tag,'budget':0,'rmse_deg':score(hist,test),'origin':'SYNTHETIC'})
            for k in range(1,budget+1):
                choice,_=select(cands,hist,selected,method='proposed',iteration=k-1,seed=seed,weights=weights)
                selected.append(choice);hist.append(oracle(seed,'nominal',choice,False))
                pick.append({'seed':seed,'variant':tag,'budget':k,'choice':choice['id']})
                rows.append({'seed':seed,'variant':tag,'budget':k,'rmse_deg':score(hist,test),'origin':'SYNTHETIC'})
    df=pd.DataFrame(rows);df.to_csv(out/'acquisition_ablation_PER_SEED_SYNTHETIC.csv',index=False)
    pd.DataFrame(pick).to_csv(out/'acquisition_ablation_CHOICES.csv',index=False)
    summary=summary_ci(df,'rmse_deg',group=('variant','budget'))
    summary.to_csv(out/'acquisition_ablation_SUMMARY_SYNTHETIC.csv',index=False)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(9,4.5))
    for tag in VARIANTS:
        s=summary[summary.variant.eq(tag)]
        ax.plot(s.budget,s['mean'],label=tag.replace('_',' '))
        ax.fill_between(s.budget.to_numpy(),s.ci95_low.to_numpy(),s.ci95_high.to_numpy(),alpha=.12)
    ax.set(xlabel='Additional synthetic trials',ylabel='Unseen-family rollout RMSE (deg)',title='Acquisition component ablation / synthetic')
    ax.grid(alpha=.2);ax.legend(fontsize=8)
    fig.text(.5,.012,'SYNTHETIC ONLY - not MAX-E1 hardware',ha='center',fontsize=9,weight='bold')
    fig.tight_layout(rect=[0,.035,1,1]);fig.savefig(out/'acquisition_ablation_SYNTHETIC.png',dpi=220);fig.savefig(out/'acquisition_ablation_SYNTHETIC.svg');plt.close(fig)
    print(summary[summary.budget.eq(budget)][['variant','mean','ci95_low','ci95_high']].round(5).to_string(index=False))
if __name__=='__main__':main()
