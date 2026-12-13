"""Online-ish error drift screening, offline-only; statistical calibration needed for real use."""
import numpy as np

class SlidingErrorMonitor:
    """Threshold on window mean absolute errors; NOT calibrated safe-stop mechanism."""
    def __init__(self, reference_errors,window=15,threshold_quantile=.99):
        ref=np.abs(np.asarray(reference_errors,float))
        if len(ref)<max(2,window*2):raise ValueError('Need 2+ full reference windows')
        self.window=window; self.ref=ref
        window_means=np.convolve(ref,np.ones(window)/window,'valid')
        self.threshold=float(np.quantile(window_means,threshold_quantile))
        self.errors=[]

    def update(self,err):
        self.errors.append(abs(float(err)))
        if len(self.errors)<self.window:return {'alert':False,'ready':False}
        recent=float(np.mean(self.errors[-self.window:]))
        return {'alert':bool(recent>self.threshold),'ready':True,
                'recent_mean_abs_error':recent,'threshold':self.threshold}


def weighted_m1_fit(trials,decay=.85):
    """Recent-trial weighted first-order teacher-forced regression (effective tau)."""
    if not 0<decay<=1:raise ValueError('decay in (0,1]')
    if not trials:raise ValueError('No training trials')
    numer=denom=0.;all_dt=[]
    n=len(trials)
    for i,tr in enumerate(trials):
        e=np.asarray(tr['u'][:-1])-np.asarray(tr['q'][:-1]);dq=np.diff(tr['q']);w=decay**(n-1-i)
        numer+=w*float(np.dot(e,dq));denom+=w*float(np.dot(e,e))
        all_dt.extend(np.diff(tr['t']).tolist())
    if denom<=1e-10:return [0.25]
    alpha=float(np.clip(numer/denom,.005,.9))
    return [float(np.clip(-np.median(all_dt)/np.log(1-alpha),.025,5.))]
