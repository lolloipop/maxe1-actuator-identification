"""SYNTHETIC 1-DOF servo environment. Not a MAX-E1 or MuJoCo hardware validation."""
import numpy as np

def command(t,family,amplitude=110.,center=1503.):
    t=np.asarray(t,float)
    if family=='step': return center+amplitude*(t>=.9)-amplitude*(t>=2.5)
    if family=='sine':return center+amplitude*np.sin(2*np.pi*.5*t)
    if family=='triangle':return center+amplitude*2/np.pi*np.arcsin(np.sin(2*np.pi*.35*t))
    if family=='pulse':return center+amplitude*((t>.55)&(t<1.15))
    if family=='chirp':return center+amplitude*np.sin(2*np.pi*(.16*t+.14*t*t))
    if family=='multi_step':return center+amplitude*(.7*(t>=.7)-1.35*(t>=1.55)+.65*(t>=2.6))
    raise ValueError(family)

def generate(family,amplitude=110.,seed=0,changed=False,dt=.04,duration=3.2,source='SYNTHETIC'):
    if source!='SYNTHETIC':raise ValueError('Simulation must be labelled SYNTHETIC')
    rng=np.random.default_rng(seed);t=np.arange(0,duration+dt/2,dt);u=command(t,family,amplitude)
    true=np.empty_like(u);true[0]=1503.
    tau=.21 if not changed else .34;dead=5 if not changed else 12;rate=550 if not changed else 360
    delay=2 if not changed else 3
    for k in range(1,len(t)):
        ref=u[max(k-1-delay,0)]
        e=ref-true[k-1]
        e=np.sign(e)*max(0.,abs(e)-dead)
        step=(1-np.exp(-dt/tau))*e
        true[k]=true[k-1]+np.clip(step,-rate*dt,rate*dt)
    q=true+rng.normal(0,0.7,len(u))
    return {'id':f'{family}_amp{int(amplitude)}_seed{seed}', 'family':family,'t':t,'u':u,'q':q,
            'truth':true,'condition':'changed' if changed else 'nominal','provenance':'SYNTHETIC'}
