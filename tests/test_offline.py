import numpy as np
import pytest
from maxe1lab.data import audit_real_csv
from maxe1lab.synthetic import generate
from maxe1lab.models import rollout, fit_m1, metrics_deg
from maxe1lab.active import select_candidate,select_safe_proposal
from maxe1lab.adaptation import recovery_fraction
from pathlib import Path

def test_synthetic_and_fit():
    traces=[generate('step',80,seed=3),generate('sine',120,seed=2)]
    fit=fit_m1(traces)
    assert .025<=fit[0]<=5
    y=rollout(traces[0]['t'],traces[0]['u'],traces[0]['q'][0],'M1',fit)
    assert np.isfinite(y).all() and np.isfinite(metrics_deg(y,traces[0]['q'])['rmse_deg'])

def test_human_approval_gate():
    p=[generate('step',60,seed=0)]
    with pytest.raises(PermissionError):select_safe_proposal(p,[],set())
    prop=select_safe_proposal(p,[],{p[0]['id']})
    assert prop['commands_sent'] is False

def test_no_claims():
    assert recovery_fraction(2.,4.,3.)==.5
    assert recovery_fraction(4.,3.,2.) is None

def test_real_static_rejected():
    root=Path(__file__).resolve().parents[1]
    result=audit_real_csv(root/'data/real/maxe1_axis1_20261119_001030.csv')
    assert result['n_samples']==150
    assert result['dynamic_model_training_supported'] is False
    assert result['goal_min']==result['goal_max']==1503
