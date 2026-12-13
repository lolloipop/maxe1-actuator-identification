"""Causal low-order position-actuator models, with teacher-forcing vs rollout distinguished."""
import numpy as np
from scipy.optimize import minimize, differential_evolution
DEG_PER_TICK=360.0/4096.0

def rollout(t,u,q0,kind='M1',theta=None):
    t=np.asarray(t,float);u=np.asarray(u,float)
    if len(t)!=len(u) or len(t)<2 or not (np.diff(t)>0).all():raise ValueError('Time must be strictly increasing')
    if kind=='M0':return u.copy()
    if kind=='M1':tau=float(theta[0]);delay=0;dz=0.;speed=np.inf
    elif kind=='M2':tau,delay,dz,speed=theta;delay=int(round(delay))
    else:raise ValueError(kind)
    y=np.empty_like(u);y[0]=q0
    for k in range(1,len(u)):
        dt=t[k]-t[k-1];ref=u[max(k-1-delay,0)];e=ref-y[k-1]
        e=np.sign(e)*max(abs(e)-dz,0.0)
        y[k]=y[k-1]+np.clip((1-np.exp(-dt/max(tau,1e-5)))*e,-speed*dt,speed*dt)
    return y

def squared_error(trials,kind,theta):
    return float(np.mean([np.mean((rollout(tr['t'],tr['u'],tr['q'][0],kind,theta)-tr['q'])**2) for tr in trials]))

def fit_m1(trials):
    """Fast teacher-forced moment estimate; validated with separate open-loop rollouts.

    Delay/deadzone mean the resulting tau is an effective response parameter,
    not a separately identified motor time constant.
    """
    top=0.;bottom=0.;mean_dt=[]
    for tr in trials:
        q=np.asarray(tr['q'],float);u=np.asarray(tr['u'],float);t=np.asarray(tr['t'],float)
        e=u[:-1]-q[:-1];dq=np.diff(q)
        top+=float(np.dot(e,dq));bottom+=float(np.dot(e,e))
        mean_dt.extend(np.diff(t).tolist())
    if bottom<=1e-8:return [.25]
    alpha=float(np.clip(top/bottom,.005,.9))
    dt=float(np.median(mean_dt))
    tau=float(-dt/np.log(1-alpha))
    return [float(np.clip(tau,.025,5.))]

def fit_m2(trials,maxiter=32):
    """v2 M2 fitter -- KNOWN DEFECTIVE (audit 2026-12-06), kept unchanged so v2 results
    stay reproducible. tau is frozen at the biased M1 estimate, delay is limited to <=2
    samples and the differential-evolution budget is tiny: on 9 synthetic trials it reached
    SSE 54.2 vs 0.52 at the true parameters. Use m2_identification.fit_m2_v3 instead."""
    m1=fit_m1(trials)
    def loss(v):return squared_error(trials,'M2',[m1[0],int(round(v[0])),v[1],v[2]])
    res=differential_evolution(loss,[(0,2.49),(0.,60.),(40.,3000.)],seed=17,maxiter=maxiter,popsize=5,polish=False)
    return [m1[0],int(round(res.x[0])),float(res.x[1]),float(res.x[2])]

def metrics_deg(pred,actual):
    err=(np.asarray(pred)-np.asarray(actual))*DEG_PER_TICK
    return {'rmse_deg':float(np.sqrt(np.mean(err*err))),'mae_deg':float(np.mean(np.abs(err))),
            'max_error_deg':float(np.max(np.abs(err)))}
