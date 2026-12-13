"""Offline held-out motion evaluation for MAX-E1 servo identification.

This program does not connect to the robot or command actuators.
It requires MULTIPLE dynamic CSV trials, including `trial_id` and `command_family`,
with columns `elapsed_s`, `goal_position_raw`, `present_position_raw`, `status`.

Models:
 M0: ideal actuator (q_hat = goal)
 M1: first-order lag, tau fitted on train trials only
 M2: first-order lag + integer-step command delay + dead zone + slew limit

It evaluates an entire *unseen command family* (open-loop rollout), not
random samples of the same trajectory, to prevent easy train/test leakage.

Usage:
python evaluate_models.py --input data/trials --holdout-family triangle --out results

Inputs may be a directory of CSV files or a single combined CSV. CSV filenames
can be arbitrary, but the required group columns must be present.
"""
import argparse, json, warnings
from pathlib import Path
import numpy as np
import pandas as pd
from scipy.optimize import minimize, differential_evolution
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DEG_PER_TICK = 360.0 / 4096.0
NEEDED = ["trial_id", "command_family", "elapsed_s", "goal_position_raw", "present_position_raw", "status"]


def read_inputs(p):
    p=Path(p)
    paths = sorted(p.glob('*.csv')) if p.is_dir() else [p]
    if not paths: raise ValueError("No CSV files found")
    data=[]
    for path in paths:
        x=pd.read_csv(path)
        missing=set(NEEDED)-set(x.columns)
        if missing: raise ValueError(f"{path.name} missing: {sorted(missing)}")
        data.append(x)
    z=pd.concat(data,ignore_index=True)
    z=z[z.status.astype(str).str.lower().eq('ok')].copy()
    for c in ["elapsed_s", "goal_position_raw", "present_position_raw"]:
        z[c]=pd.to_numeric(z[c],errors='coerce')
    z=z.dropna(subset=["elapsed_s", "goal_position_raw", "present_position_raw"])
    trials=[]
    for ident, sub in z.groupby('trial_id',sort=True):
        if sub.command_family.nunique()!=1: raise ValueError(f"mixed family in {ident}")
        sub=sub.sort_values('elapsed_s')
        if len(sub)<20 or not (np.diff(sub.elapsed_s)>0).all(): continue
        u=sub.goal_position_raw.to_numpy(float); q=sub.present_position_raw.to_numpy(float)
        if np.ptp(u)<10 or np.ptp(q)<10: continue
        trials.append({"id":str(ident),"family":str(sub.command_family.iloc[0]),"t":sub.elapsed_s.to_numpy(float),"u":u,"q":q})
    if len(trials)<6: raise ValueError("Need at least 6 valid moving trials (>=20 samples and >=10 ticks goal+position range each).")
    return trials


def predict(trial,kind,theta=None):
    t,u,q=trial['t'],trial['u'],trial['q']
    if kind=='M0':return u.copy()
    if kind=='M1': tau=float(theta[0]); delay=0; dead=0.; rate=1e9
    else: tau,delay,dead,rate=theta; delay=int(round(delay))
    y=np.empty_like(q);y[0]=q[0]
    for k in range(1,len(y)):
        d=max(t[k]-t[k-1],1e-5)
        target=u[max(k-1-delay,0)]
        err=target-y[k-1]
        effective=np.sign(err)*max(abs(err)-dead,0)
        diff=(1-np.exp(-d/max(tau,1e-3)))*effective
        y[k]=y[k-1]+np.clip(diff,-rate*d,rate*d)
    return y


def rmse_deg(trial,pred):return float(np.sqrt(np.mean((trial['q']-pred)**2))*DEG_PER_TICK)


def train(trials):
    def m1_loss(v): return np.mean([rmse_deg(tr,predict(tr,'M1',v))**2 for tr in trials])
    a=minimize(m1_loss,[0.25],bounds=[(0.03,8)],method='L-BFGS-B')
    tau=float(a.x[0])
    def m2_loss(x):
        vals=[tau,round(x[0]),x[1],x[2]]
        return np.mean([rmse_deg(tr,predict(tr,'M2',vals))**2 for tr in trials])
    # Explicit random seed; fitted delay is 0-3 samples (not time) and must be interpreted cautiously.
    b=differential_evolution(m2_loss,bounds=[(0,3.49),(0,70),(10,2000)],seed=42,popsize=6,maxiter=60,polish=False,workers=1)
    return {"M1":[tau],"M2":[tau,int(round(b.x[0])),float(b.x[1]),float(b.x[2])],"M0":None}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--input',required=True)
    ap.add_argument('--holdout-family',required=True)
    ap.add_argument('--out',default='results')
    args=ap.parse_args()
    trials=read_inputs(args.input)
    train_tr=[tr for tr in trials if tr['family']!=args.holdout_family]
    test_tr=[tr for tr in trials if tr['family']==args.holdout_family]
    if len(train_tr)<4 or len(test_tr)<2: raise ValueError('Need >=4 training and >=2 held-out trial recordings; keep whole trajectories separate.')
    params=train(train_tr)
    out=Path(args.out);out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for tr in test_tr:
        for m in ['M0','M1','M2']:
            p=predict(tr,m,params[m]); rows.append({'trial_id':tr['id'],'family':tr['family'],'model':m,'rmse_deg':rmse_deg(tr,p)})
    res=pd.DataFrame(rows)
    res.to_csv(out/'heldout_results.csv',index=False)
    summary=res.groupby('model').rmse_deg.agg(['mean','std','count']).reset_index()
    summary.to_csv(out/'summary.csv',index=False)
    json.dump({'train_trials':len(train_tr),'test_trials':len(test_tr),'holdout_family':args.holdout_family,'params':params,'note':'All numbers from actual input CSV; no synthetic or substituted data.'},(out/'model_config.json').open('w',encoding='utf8'),ensure_ascii=False,indent=2)
    tr=test_tr[0]
    fig,ax=plt.subplots(figsize=(9,3.5))
    ax.plot(tr['t'],tr['q']*DEG_PER_TICK,label='Measured position',lw=2)
    ax.plot(tr['t'],tr['u']*DEG_PER_TICK,label='Goal position',ls=':',alpha=.7)
    for m in ['M1','M2']:
        ax.plot(tr['t'],predict(tr,m,params[m])*DEG_PER_TICK,label=f'{m} predicted')
    ax.set(xlabel='Trial elapsed time (s)',ylabel='Servo position (degrees, relative encoder scale)',title=f'Held-out trial {tr["id"]}')
    ax.grid(alpha=.25);ax.legend(fontsize=8,ncol=4)
    fig.tight_layout();fig.savefig(out/'heldout_prediction.png',dpi=190);plt.close(fig)
    print(summary.to_string(index=False));print('Saved:',out.resolve())

if __name__=='__main__':main()
