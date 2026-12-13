"""OPTIONAL, NOT RUN in this package: requires `pip install mujoco`.
Not a fitted MAX-E1 motor model. No real-robot control.
"""
from pathlib import Path
import csv
import numpy as np
try:
    import mujoco
except ImportError as exc:
    raise SystemExit('MuJoCo not installed. Optional extension: pip install mujoco') from exc
HERE=Path(__file__).resolve().parent
model=mujoco.MjModel.from_xml_path(str(HERE/'single_hinge_ABSTRACT.xml'))
data=mujoco.MjData(model)
out=HERE/'ABSTRACT_mujoco_1dof_not_maxe1.csv'
with out.open('w',newline='') as f:
    writer=csv.writer(f);writer.writerow(['origin','time_s','goal_rad','position_rad'])
    while data.time<4.0:
        u=0.4*np.sin(2*np.pi*0.5*data.time)
        data.ctrl[0]=u
        mujoco.mj_step(model,data)
        writer.writerow(['ABSTRACT_MUJOCO_NOT_MAXE1',round(data.time,5),float(u),float(data.qpos[0])])
print('Saved optional abstract MuJoCo demonstration',out)
