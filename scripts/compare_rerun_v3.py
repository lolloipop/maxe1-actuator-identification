"""Compare a full from-source re-run of the v3 benchmark with the saved 2026-12-06 results.

Checks row/selection identity and numeric agreement, then re-applies the pre-registered verdicts
to the re-run (via audit_statistics_v3.analyse) so that both runs can be compared verdict by verdict.
OFFLINE_SYNTHETIC only.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import audit_statistics_v3 as S  # noqa: E402

OLD = ROOT / 'results/run_2026-12-06/v3_synthetic'
NEW = ROOT / 'results/run_2026-12-08_audit/v3_full_rerun'
KEY = ['seed', 'regime', 'method', 'budget']


def main() -> int:
    a, b = pd.read_csv(OLD / 'curves_PER_SEED_SYNTHETIC.csv'), pd.read_csv(NEW / 'curves_PER_SEED_SYNTHETIC.csv')
    pa, pb = (pd.read_csv(d / 'selected_candidates_SYNTHETIC.csv') for d in (OLD, NEW))
    m = a.merge(b, on=KEY, suffixes=('_old', '_new'))
    num = ['heldout_rmse_deg', 'abs_log_tau_err', 'delay_correct', 'abs_deadzone_err', 'abs_log_rate_err',
           'n_train_trials']
    th_old = np.array([json.loads(x) for x in m.theta_old])
    th_new = np.array([json.loads(x) for x in m.theta_new])
    pm = pa.merge(pb, on=KEY, suffixes=('_old', '_new'))
    rep = {'label': 'v3 full re-run (final code, 2026-12-08) vs saved results (2026-12-06)',
           'rows_old_new_matched': [len(a), len(b), len(m)],
           'max_abs_diff': {c: float((m[c + '_old'] - m[c + '_new']).abs().max()) for c in num},
           'theta_max_abs_diff': float(np.abs(th_old - th_new).max()),
           'pre_model_hash_equal': bool((m.pre_model_hash_old.fillna('') == m.pre_model_hash_new.fillna('')).all()),
           'selections_matched': [len(pa), len(pb), len(pm)],
           'selections_identical': int((pm.candidate_id_old == pm.candidate_id_new).sum())}
    ok = (len(a) == len(b) == len(m) and len(pa) == len(pb) == len(pm) == rep['selections_identical']
          and rep['theta_max_abs_diff'] < 1e-9 and max(rep['max_abs_diff'].values()) < 1e-9)
    rep['reproduced_within_1e-9'] = bool(ok)
    va = S.analyse(S.endpoint(a, 'A_scarce', range(1, 9)))
    vb = S.analyse(S.endpoint(b, 'A_scarce', range(1, 9)))
    rep['primary_verdicts'] = {o: {'saved': va[o]['preregistered_verdict'], 'rerun': vb[o]['preregistered_verdict'],
                                   'p_holm_saved': va[o]['preregistered_test']['adjusted'],
                                   'p_holm_rerun': vb[o]['preregistered_test']['adjusted']} for o in S.BASE}
    (NEW / 'RERUN_COMPARISON.json').write_text(json.dumps(rep, indent=1) + '\n')
    print(json.dumps(rep, indent=1))
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
