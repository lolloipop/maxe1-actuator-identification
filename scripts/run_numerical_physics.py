"""Run and plot REAL EXECUTED scipy numerical physics, never imply MAX-E1 identification."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import numpy as np,pandas as pd
from maxe1lab.physics_v2 import simulate

def main(out=Path('results/v2_numerical_physics')):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    t=np.linspace(0,4,401)
    nominal=np.where(t<.8,0.,np.where(t<2.6,.24,-.12))
    tests=[]
    for name,pars in [('nominal',{}),('higher_inertia',{'mass_scale':1.7}),('higher_friction',{'coulomb':.04})]:
        result=simulate(t,nominal,**pars)
        df=pd.DataFrame({'time_s':t,'goal_rad':result['goal_rad'],'q_rad':result['q_rad'],
                         'velocity_rad_s':result['dq_rad_s'],'origin':'NUMERICAL_PHYSICS_NOT_MAXE1',
                         'condition':name});df.to_csv(out/f'physics_{name}.csv',index=False)
        tests.append((name,result))
    import matplotlib;matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    fig,ax=plt.subplots(figsize=(8.3,4.6));ax.plot(t,nominal,'k--',label='Position target (rad)')
    for name,r in tests: ax.plot(t,r['q_rad'],label=name.replace('_',' '))
    ax.set(xlabel='Simulation time (s)',ylabel='Angle (radians)',title='Executed numerical physics / abstract 1-DoF servo')
    ax.grid(alpha=.25);ax.legend()
    fig.text(.5,.01,'NUMERICAL PHYSICS - Not measured MAX-E1; MuJoCo not used',ha='center',fontsize=9,weight='bold')
    fig.tight_layout(rect=(0,.035,1,1));fig.savefig(out/'numerical_physics_shift.png',dpi=220)
    fig.savefig(out/'numerical_physics_shift.svg');plt.close(fig)
    (out/'run_metadata.json').write_text(json.dumps({'engine':'scipy.integrate.solve_ivp','executed':True,
                'actual_hardware':False,'mujoco':False,'MAXE1_DIGITAL_TWIN':False,
                'conditions':['nominal','higher_inertia','higher_friction'],'config':'toy illustrative physical coefficients in physics_v2.py'},indent=2))
    print('Numerical physics executed:',len(t),'time points x',len(tests),'conditions')
if __name__=='__main__':main()
