"""Offline drift detection and measurement-budget recovery metrics; no robot control."""
import numpy as np

def drift_detect(reference_errors,new_errors,alpha=3.0):
    ref=np.asarray(reference_errors,float);new=np.asarray(new_errors,float)
    if len(ref)<2 or len(new)<1:raise ValueError('Insufficient observations')
    threshold=float(np.mean(ref)+alpha*np.std(ref,ddof=1))
    return {'drift_detected':bool(np.mean(new)>threshold), 'reference_mean':float(np.mean(ref)),
            'new_mean':float(np.mean(new)),'threshold':threshold,'criterion':'mean(new) > mean(ref)+3sd(ref)'}

def recovery_fraction(pre_rmse,shift_rmse,adapt_rmse):
    gap=shift_rmse-pre_rmse
    return None if gap<=0 else float((shift_rmse-adapt_rmse)/gap)
