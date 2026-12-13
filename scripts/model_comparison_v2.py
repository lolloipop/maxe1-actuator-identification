"""SYNTHETIC M0/M1/M2 teacher forced vs open-loop; honest matched split."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import pandas as pd,numpy as np
from maxe1lab.synthetic import generate
from maxe1lab.models import fit_m1,fit_m2,rollout,metrics_deg

def one_step(z,kind,theta):
    t,u,q=z['t'],z['u'],z['q'];o=np.empty(len(t));o[0]=q[0]
    if kind=='M0':return u.copy()
    tau=float(theta[0]);delay=int(round(theta[1])) if kind=='M2' else 0
    dead=float(theta[2]) if kind=='M2' else 0.
    speed=float(theta[3]) if kind=='M2' else float('inf')
    for k in range(1,len(t)):
        dt=t[k]-t[k-1];e=u[max(0,k-1-delay)]-q[k-1]
        e=np.sign(e)*max(abs(e)-dead,0.0)
        o[k]=q[k-1]+np.clip((1-np.exp(-dt/max(tau,1e-5)))*e,-speed*dt,speed*dt)
    return o

def main(out:Path,seeds:int=6):
    out.mkdir(parents=True,exist_ok=True);all_rows=[];fits=[]
    for seed in range(seeds):
        training=[generate(f,a,seed=500+seed*100+i) for i,(f,a) in enumerate((f,a) for f in ('step','sine','triangle') for a in (70,110,150))]
        testing=[generate(f,a,seed=90000+seed*100+i) for i,(f,a) in enumerate((f,a) for f in ('chirp','multi_step') for a in (75,135))]
        params={'M0':[],'M1':fit_m1(training),'M2':fit_m2(training,maxiter=12)}
        fits.append({'seed':seed,'tau_M1':params['M1'][0],
                     'tau_M2':params['M2'][0],'delay_samples_M2':params['M2'][1],
                     'deadzone_ticks_M2':params['M2'][2],'maxspeed_ticks_s_M2':params['M2'][3]})
        for z in testing:
            for m,theta in params.items():
                for mode,pred in [('one_step',one_step(z,m,theta)),
                                  ('open_loop',rollout(z['t'],z['u'],z['q'][0],m,theta))]:
                    all_rows.append({'seed':seed,'heldout_family':z['family'],'amplitude_ticks':int(np.ptp(z['u'])),
                      'model':m,'eval_mode':mode,'origin':'SYNTHETIC',**metrics_deg(pred,z['q'])})
    df=pd.DataFrame(all_rows);df.to_csv(out/'model_comparison_PER_TRIAL_SYNTHETIC.csv',index=False)
    pd.DataFrame(fits).to_csv(out/'fit_parameters_PER_SEED_SYNTHETIC.csv',index=False)
    agg=df.groupby(['model','eval_mode']).agg(mean_rmse_deg=('rmse_deg','mean'),sd_rmse_deg=('rmse_deg','std'),
                                              mean_mae_deg=('mae_deg','mean'),n_trials=('rmse_deg','size')).reset_index()
    agg.to_csv(out/'model_comparison_SUMMARY_SYNTHETIC.csv',index=False)
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    modes=['one_step','open_loop'];models=['M0','M1','M2']
    fig,ax=plt.subplots(figsize=(7,4.5))
    for i,mode in enumerate(modes):
        z=agg[agg.eval_mode.eq(mode)].set_index('model').loc[models]
        ax.bar(np.arange(3)+(-.19 if i==0 else .19),z.mean_rmse_deg,width=.34,label=mode)
    ax.set_xticks(np.arange(3),models);ax.set(ylabel='Held-out family RMSE (deg)',title='M0/M1/M2 on synthetic unseen command families')
    ax.legend();ax.grid(axis='y',alpha=.25);fig.text(.5,.005,'SYNTHETIC only. Not MAX-E1 actuator results.',ha='center',weight='bold',fontsize=9)
    fig.tight_layout(rect=(0,.035,1,1));fig.savefig(out/'M0_M1_M2_comparison_SYNTHETIC.png',dpi=210);fig.savefig(out/'M0_M1_M2_comparison_SYNTHETIC.svg');plt.close(fig)
    print(agg.to_string(index=False))
if __name__=='__main__':
    pa=argparse.ArgumentParser();pa.add_argument('--seeds',type=int,default=6);pa.add_argument('--out',default='results/v2_synthetic');a=pa.parse_args()
    main(Path(a.out),a.seeds)
