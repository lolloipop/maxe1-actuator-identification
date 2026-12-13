import numpy as np
import pytest
from maxe1lab.acquisition_v2 import select,acquisition_table,candidate_features
from maxe1lab.closed_loop_safety import CandidateSafety, verify_candidate
from maxe1lab.physics_v2 import simulate
from maxe1lab.data_quality_v2 import inspect_real_csv
from maxe1lab.statistics_v2 import paired_difference
from maxe1lab.models import fit_m1,rollout
from maxe1lab.synthetic import generate
from pathlib import Path


def pool():
    from maxe1lab.synthetic import command
    t=np.linspace(0,3.2,81)
    return [{'id':f'{fam}_{amp}','family':fam,'t':t,'u':command(t,fam,amp),'q0':1503.,'human_approved':True} for fam in ('step','sine','triangle','pulse') for amp in (60,100,140)]

@pytest.mark.parametrize('selector',['fixed','random','uniform','disagreement','proposed'])
def test_candidate_selection_unique(selector):
    p=pool(); selected=[]
    obs=[generate('step',80,seed=1),generate('sine',100,seed=2)]
    for k in range(5):
        c,metadata=select(p,obs,selected,method=selector,iteration=k,seed=11)
        assert c not in selected;assert metadata['commands_sent'] is False
        selected.append(c)
    assert len({x['id'] for x in selected})==5

def test_selector_never_uses_hidden_labels():
    p=pool();obs=[generate('sine',100,seed=3)]
    c,meta=select(p,obs,[],method='proposed',iteration=0,seed=4)
    assert c['id']
    assert all('q' not in x for x in p)

def test_safety_rejects_unverified():
    c=CandidateSafety(1,1400,1600,40,3,False,True,True)
    with pytest.raises(PermissionError): verify_candidate([1503,1510],2,c)

def test_safety_rejects_bounds():
    c=CandidateSafety(1,1400,1600,40,3,True,True,True)
    with pytest.raises(ValueError): verify_candidate([1503,1670],2,c)

def test_safety_pass_no_motor_write():
    c=CandidateSafety(1,1400,1600,40,3,True,True,True)
    assert not verify_candidate([1503,1520],2,c)['motor_writes_enabled']

def test_physics_not_identified():
    t=np.linspace(0,1,100);u=np.linspace(0,.2,100)
    r=simulate(t,u)
    assert len(r['q_rad'])==len(t) and not r['maxe1_identified']

def test_real_data_quality_rejects_static():
    root=Path(__file__).resolve().parents[1]
    a=inspect_real_csv(root/'data/real/maxe1_axis1_20261119_001030.csv')
    assert a['n_samples']==150 and not a['dynamic_model_ready']

def test_invalid_timestamp():
    with pytest.raises(ValueError):rollout([0,0],[0,1],0,'M1',[.2])

def test_model_fit_reasonable_on_synthetic():
    z=[generate('step',120,seed=i) for i in range(3)]
    assert 0.025<=fit_m1(z)[0]<=5.

def test_exhausted_pool():
    with pytest.raises(ValueError): select(pool(),[],pool(),method='uniform',iteration=10,seed=0)

def test_drift_threshold_detects_shift():
    from maxe1lab.drift_v2 import SlidingErrorMonitor
    ref=np.ones(90)*.1 + np.linspace(0,.005,90)
    m=SlidingErrorMonitor(ref,window=10)
    r={}
    for _ in range(11):r=m.update(1.1)
    assert r['alert'] is True

def test_weighted_fit():
    from maxe1lab.drift_v2 import weighted_m1_fit
    z=[generate('sine',90,seed=i,changed=i>3) for i in range(6)]
    assert 0.025<=weighted_m1_fit(z,.8)[0]<=5
