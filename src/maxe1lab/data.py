"""Data validation and unit handling. This module never commands hardware."""
from pathlib import Path
import numpy as np
import pandas as pd
TICK_TO_DEG=360.0/4096.0
REQUIRED=['elapsed_s','goal_position_raw','present_position_raw','status']

def audit_real_csv(path):
    df=pd.read_csv(path)
    missing=sorted(set(REQUIRED)-set(df.columns))
    if missing: raise ValueError(f'Missing columns: {missing}')
    t=pd.to_numeric(df.elapsed_s,errors='coerce').to_numpy(float)
    q=pd.to_numeric(df.present_position_raw,errors='coerce').to_numpy(float)
    u=pd.to_numeric(df.goal_position_raw,errors='coerce').to_numpy(float)
    good=(df.status.astype(str).str.lower().eq('ok')).to_numpy()
    dt=np.diff(t)
    # 2026-12-02 fix: failed-read rows (empty values) previously made timestamps_valid
    # False, turned min/max into NaN and reported voltage -2147483648 (NaN cast to int).
    timestamps_valid=bool(len(df)>1 and np.isfinite(t).all() and (dt>0).all())
    values_finite=bool(np.isfinite(u).all() and np.isfinite(q).all())
    fu,fq=u[np.isfinite(u)],q[np.isfinite(q)]
    span=lambda x: float(x.max()-x.min()) if len(x) else 0.0
    volt=pd.to_numeric(df.voltage_raw,errors='coerce').dropna() if 'voltage_raw' in df else pd.Series(dtype=float)
    return {
      'n_samples':int(len(df)), 'valid_samples':int(good.sum()),
      'read_success_fraction':float(good.mean()),'timestamps_valid':timestamps_valid,
      'all_values_finite':values_finite,
      'duration_s':float(t[-1]-t[0]), 'mean_dt_ms':float(dt.mean()*1000),
      'median_dt_ms':float(np.median(dt)*1000),'min_dt_ms':float(dt.min()*1000),
      'max_dt_ms':float(dt.max()*1000),'p95_dt_ms':float(np.percentile(dt,95)*1000),
      'effective_hz':float((len(df)-1)/(t[-1]-t[0])),
      'goal_min':float(fu.min()) if len(fu) else None, 'goal_max':float(fu.max()) if len(fu) else None,
      'present_min':float(fq.min()) if len(fq) else None,'present_max':float(fq.max()) if len(fq) else None,
      # unchanged conservative rule: any failed row still blocks training use
      'dynamic_model_training_supported':bool(timestamps_valid and values_finite and span(u)>10 and span(q)>10),
      'voltage_raw': sorted(volt.astype(int).unique().tolist()),
      'provenance':'REAL hardware telemetry; per-file conditions (torque state, motion) must be documented separately',
    }

def load_dynamic_trials(folder):
    trials=[]
    for fn in sorted(Path(folder).glob('*.csv')):
        d=pd.read_csv(fn)
        need=REQUIRED+['trial_id','command_family']
        missing=set(need)-set(d.columns)
        if missing: raise ValueError(f'{fn}: missing {sorted(missing)}')
        for trial_id, z in d.groupby('trial_id'):
            z=z.sort_values('elapsed_s')
            if not z.status.astype(str).str.lower().eq('ok').all():continue
            t=z.elapsed_s.to_numpy(float);u=z.goal_position_raw.to_numpy(float);q=z.present_position_raw.to_numpy(float)
            if len(z)<20 or (np.diff(t)<=0).any() or np.ptp(u)<10 or np.ptp(q)<10:continue
            trials.append({'id':str(trial_id),'family':z.command_family.iloc[0],'t':t,'u':u,'q':q})
    return trials
