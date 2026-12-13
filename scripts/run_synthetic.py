"""REPRODUCIBLE SYNTHETIC demonstration only. NO REAL ROBOT data are used."""
from pathlib import Path
import sys, json, argparse
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import numpy as np
import pandas as pd
from maxe1lab.synthetic import generate
from maxe1lab.models import fit_m1,rollout,metrics_deg
from maxe1lab.active import select_candidate
from maxe1lab.adaptation import drift_detect,recovery_fraction

def evaluate(train,tests):
    tau=fit_m1(train)[0] if train else .25
    return float(np.mean([metrics_deg(rollout(x['t'],x['u'],x['q'][0],'M1',[tau]),x['q'])['rmse_deg'] for x in tests]))

def main():
    a=argparse.ArgumentParser();a.add_argument('--out',default='results/synthetic');a.add_argument('--budget',type=int,default=9);a.add_argument('--seeds',type=int,default=3);v=a.parse_args()
    out=Path(v.out);out.mkdir(parents=True,exist_ok=True)
    selectors=('fixed','random','uniform','active');records=[];selected=[]; adaptation=[]
    for seed in range(v.seeds):
        initial=[generate('step',65,seed=1600+seed),generate('sine',80,seed=1700+seed)]
        candidates=[generate(f,amp,seed=2000+seed*10+i) for i,(f,amp) in enumerate((f,amp) for f in ('step','sine','triangle','pulse') for amp in (50,100,150))]
        # Independent withheld family/amplitudes never used as selection candidates
        test=[generate(f,a,seed=3000+seed*30+j) for j,(f,a) in enumerate((f,a) for f in ('sine','triangle','pulse') for a in (60,125))]
        # Changed dynamics tests. Same test set across methods per seed.
        changed_test=[generate(f,a,seed=4000+seed*30+j,changed=True) for j,(f,a) in enumerate((f,a) for f in ('sine','triangle') for a in (65,135))]
        for strategy in selectors:
            hist=initial.copy()
            pre=evaluate(hist,test);post_shift=evaluate(hist,changed_test)
            records.append({'seed':seed,'method':strategy,'budget':0,'heldout_rmse_deg':pre,'origin':'SYNTHETIC'})
            for k in range(v.budget):
                proposed,info=select_candidate(candidates,hist,strategy,iteration=k,seed=seed)
                # The approved safe candidate pool is simulated. No hardware actuation.
                # Generate a fresh noisy SYNTHETIC observation per acquired trial; never recycle an identical measurement.
                new_measurement=generate(proposed['family'],int(max(proposed['u'])-1503),
                                         seed=8000+seed*10000+k*41+selectors.index(strategy),changed=False)
                new_measurement['id']=f'{strategy}_seed{seed}_trial{k+1}'
                hist.append(new_measurement)
                selected.append({'seed':seed,'method':strategy,'budget':k+1,'selected_id':proposed['id'],
                                 'family':proposed['family'],'amplitude_ticks':int(max(proposed['u'])-1503),'origin':'SYNTHETIC'})
                records.append({'seed':seed,'method':strategy,'budget':k+1,
                                'heldout_rmse_deg':evaluate(hist,test),'origin':'SYNTHETIC'})
            # Adaptation is separate: same acquisition schedule, changed dynamics.
            adapted=hist.copy()
            adaptation.append({'seed':seed,'method':strategy,'budget':0,'changed_rmse_deg':post_shift,'origin':'SYNTHETIC'})
            changed_candidates=[generate(f,amp,seed=5000+seed*10+i,changed=True) for i,(f,amp) in enumerate((f,amp) for f in ('step','sine','triangle','pulse') for amp in (50,100,150))]
            # Note adaptation baseline uses equal existing nominal data + changed selected points
            for k in range(min(v.budget,6)):
                pt,info=select_candidate(changed_candidates,adapted,strategy,iteration=k,seed=seed+10)
                changed_obs=generate(pt['family'],int(max(pt['u'])-1503),
                                    seed=9000+seed*10000+k*41+selectors.index(strategy),changed=True)
                changed_obs['id']=f'{strategy}_changed_seed{seed}_trial{k+1}'
                adapted.append(changed_obs)
                adaptation.append({'seed':seed,'method':strategy,'budget':k+1,
                                   'changed_rmse_deg':evaluate(adapted,changed_test),'origin':'SYNTHETIC'})
    pd.DataFrame(records).to_csv(out/'selection_learning_curves_SYNTHETIC.csv',index=False)
    pd.DataFrame(adaptation).to_csv(out/'adaptation_curves_SYNTHETIC.csv',index=False)
    pd.DataFrame(selected).to_csv(out/'selected_experiments_SYNTHETIC.csv',index=False)
    tr=generate('step',120,seed=123)
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    palette={'fixed':'#718096','random':'#447bb5','uniform':'#d59b31','active':'#16846e'}
    for filename,table,y,title in [
        ('selection_curves_SYNTHETIC.png',pd.DataFrame(records),'heldout_rmse_deg','Synthetic benchmark: held-out motion prediction'),
        ('adaptation_curves_SYNTHETIC.png',pd.DataFrame(adaptation),'changed_rmse_deg','Synthetic benchmark: adaptation to changed dynamics')]:
        fig,ax=plt.subplots(figsize=(8.5,4.1))
        for strategy in selectors:
            s=table[table.method==strategy].groupby('budget')[y].agg(['mean','std']).fillna(0)
            x=s.index.to_numpy();mean=s['mean'].to_numpy();std=s['std'].to_numpy()
            ax.plot(x,mean,marker='o',ms=3,label=strategy.title(),lw=2,color=palette[strategy]);ax.fill_between(x,mean-std,mean+std,alpha=.10,color=palette[strategy])
        ax.set(xlabel='Additional experiments (count)',ylabel='Prediction RMSE (deg)',title=title)
        ax.legend(ncol=4,fontsize=9,loc='upper right');ax.grid(alpha=.2)
        fig.text(.99,.005,'SYNTHETIC ONLY - NOT MAX-E1 HARDWARE RESULTS',ha='right',color='#ad3030',fontsize=9,weight='bold')
        fig.tight_layout(rect=[0,.035,1,.99]);fig.savefig(out/filename,dpi=210);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8,3.8))
    train=[generate('step',80,seed=1),generate('sine',90,seed=2)]
    tau=fit_m1(train)
    ax.plot(tr['t'],tr['q'],lw=2,label='Simulated measured response')
    ax.plot(tr['t'],tr['u'],ls='--',alpha=.7,label='Synthetic goal')
    ax.plot(tr['t'],rollout(tr['t'],tr['u'],tr['q'][0],'M1',tau),label='M1 prediction')
    ax.set(xlabel='Time (s)',ylabel='Raw encoder-like ticks',title='Synthetic single-axis motion model')
    ax.grid(alpha=.2);ax.legend(fontsize=9);fig.text(.99,.005,'SYNTHETIC - illustrative dynamics, no physical robot',ha='right',color='#ad3030',fontsize=9,weight='bold')
    fig.tight_layout(rect=[0,.035,1,.99]);fig.savefig(out/'synthetic_trace.png',dpi=210);plt.close(fig)
    import csv
    with (out/'synthetic_sample_trace.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow(['source','elapsed_s','goal_raw','synthetic_position_raw'])
        w.writerows([('SYNTHETIC',t,u,q) for t,u,q in zip(tr['t'],tr['u'],tr['q'])])
    summary=pd.DataFrame(records).query('budget == @v.budget').groupby('method').heldout_rmse_deg.agg(['mean','std','count']).round(5).to_dict('index')
    metadata={'source':'SYNTHETIC; generated numerical toy servo model','not_real_maxe1':True,
              'experiment_budget':v.budget,'n_independent_seeds':v.seeds,
              'model':'First-order system with deadzone, delay, slew limit and Gaussian noise',
              'baseline_comparison':summary,
              'caution':'Synthetic method ranking does not prove proposed method works on physical MAX-E1. No automatic motor writes.'}
    (out/'simulation_metadata.json').write_text(json.dumps(metadata,indent=2,ensure_ascii=False))
    print(json.dumps(metadata,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
