"""Optional MuJoCo execution on USER MACHINE with mujoco installed. UNEXECUTED here."""
from pathlib import Path
import argparse,csv
import numpy as np

def main():
    import mujoco  # intentionally optional
    p=Path(__file__).with_name('hinge_servo_v2.xml')
    m=mujoco.MjModel.from_xml_path(str(p));d=mujoco.MjData(m)
    out=Path(__file__).resolve().parents[1]/'results'/'v2_mujoco_optional';out.mkdir(parents=True,exist_ok=True)
    rows=[]
    for i in range(2000):
        t=d.time; target=.2 if t>=.8 and t<2.8 else 0.
        d.ctrl[0]=target
        mujoco.mj_step(m,d)
        rows.append({'time_s':d.time,'goal_rad':target,'present_rad':float(d.qpos[0]),
                     'present_velocity_rad_s':float(d.qvel[0]),'source':'MUJOCO_ABSTRACT_NOT_MAXE1'})
    with (out/'mujoco_single_joint.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0].keys());w.writeheader();w.writerows(rows)
    print('Saved',len(rows),'MuJoCo samples')
if __name__=='__main__':main()
