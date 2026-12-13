"""Paired-seed bootstrap and descriptive statistics, no p-hacking or cherry picking."""
import numpy as np
import pandas as pd

def summary_ci(df, value, group=('method','budget')):
    rows=[]
    for keys,x in df.groupby(list(group),sort=True):
        v=x[value].to_numpy(dtype=float); n=len(v)
        sd=float(np.std(v,ddof=1)) if n>1 else float('nan')
        # Approximate Student t confidence intervals; also provide raw per-seed rows.
        from scipy.stats import t
        half=float(t.ppf(.975,n-1)*sd/np.sqrt(n)) if n>1 else float('nan')
        keys=(keys,) if not isinstance(keys,tuple) else keys
        rows.append({**dict(zip(group,keys)),'mean':float(v.mean()),'sd':sd,
                     'n_seeds':n,'ci95_low':float(v.mean()-half),
                     'ci95_high':float(v.mean()+half)})
    return pd.DataFrame(rows)

def paired_difference(df, method_a='proposed', method_b='random', budget=None, value='heldout_rmse_deg'):
    part=df if budget is None else df[df.budget==budget]
    piv=part.pivot(index='seed',columns='method',values=value)
    z=(piv[method_a]-piv[method_b]).dropna().to_numpy(dtype=float)
    if not len(z):raise ValueError('No paired samples')
    rng=np.random.default_rng(850)
    bs=np.mean(rng.choice(z,(5000,len(z)),replace=True),axis=1)
    return {'method_a':method_a,'method_b':method_b,'n_paired_seeds':len(z),
            'mean_rmse_difference_deg':float(z.mean()),
            'bootstrap_ci95_deg':list(map(float,np.quantile(bs,[.025,.975]))),
            'direction':'negative means method_a has lower error'}
