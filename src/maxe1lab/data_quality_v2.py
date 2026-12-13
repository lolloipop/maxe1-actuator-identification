"""Strict provenance-aware real telemetry quality gate."""
from pathlib import Path
import pandas as pd
import numpy as np

def inspect_real_csv(path):
    df=pd.read_csv(path)
    cols={'elapsed_s','goal_position_raw','present_position_raw','status'}
    if not cols.issubset(df):raise ValueError(f'missing required columns {cols-set(df.columns)}')
    if len(df)<2:raise ValueError('Insufficient rows')
    t=df.elapsed_s.to_numpy(dtype=float);dt=np.diff(t)
    if not np.all(np.isfinite(dt)) or (dt<=0).any():raise ValueError('Non-monotonic timestamps')
    ok=df.status.astype(str).eq('ok').to_numpy()
    dynamic=(float(df.goal_position_raw.max()-df.goal_position_raw.min())>1 and
             float(df.present_position_raw.max()-df.present_position_raw.min())>1 and
             bool(ok.all()))
    return {'source':'REAL_HARDWARE_LOG','file':Path(path).name,
            'n_samples':int(len(df)),'n_ok':int(ok.sum()),'n_non_ok':int((~ok).sum()),
            'duration_s':float(t[-1]-t[0]),'mean_sample_interval_ms':float(1000*dt.mean()),
            'median_sample_interval_ms':float(1000*np.median(dt)),
            'min_sample_interval_ms':float(1000*np.min(dt)),
            'max_sample_interval_ms':float(1000*np.max(dt)),
            'approx_sample_hz':float(1/dt.mean()),
            'goal_span_ticks':float(df.goal_position_raw.max()-df.goal_position_raw.min()),
            'present_span_ticks':float(df.present_position_raw.max()-df.present_position_raw.min()),
            'dynamic_model_ready':bool(dynamic),
            'caution':'Status ok means all recorded read transactions succeeded; no packet-loss-rate estimate without attempts log.'}
