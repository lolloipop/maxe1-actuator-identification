"""NUMERICAL PHYSICS SIMULATION of abstract 1-DoF servo; not a MAX-E1 digital twin."""
import numpy as np
from scipy.integrate import solve_ivp

def simulate(command_t, command_q, *, inertia=.002, damping=.035, coulomb=.016,
             stiffness=.20, mass_scale=1.0, t_extra=0.0):
    t=np.asarray(command_t,float);u=np.asarray(command_q,float)
    if len(t)!=len(u) or (np.diff(t)<=0).any():raise ValueError('timestamps must increase')
    inertia=float(inertia*mass_scale)
    if inertia<=0:raise ValueError('Positive inertia required')
    def dynamics(tt,y):
        target=float(np.interp(tt,t,u))
        err=target-y[0]
        torque=np.clip(stiffness*err,-.12,.12)
        friction=damping*y[1]+coulomb*np.tanh(y[1]/.02)
        return [y[1],(torque-friction)/inertia]
    sol=solve_ivp(dynamics,(t[0],t[-1]),[u[0],0.],t_eval=t,rtol=1e-7,atol=1e-9,max_step=.005)
    if not sol.success:raise RuntimeError(sol.message)
    return {'t':t,'goal_rad':u,'q_rad':sol.y[0],'dq_rad_s':sol.y[1],
            'torque_proxy_Nm':np.clip(stiffness*(u-sol.y[0]),-.12,.12),
            'origin':'NUMERICAL_PHYSICS_SIMULATION','maxe1_identified':False}
