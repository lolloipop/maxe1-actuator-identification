"""ONLY real measured CSV and ROBOTIS motion-command reference, no fake performance curves."""
import argparse, sys, json
from pathlib import Path
import numpy as np,pandas as pd
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from maxe1lab.data import audit_real_csv

def main():
    a=argparse.ArgumentParser();a.add_argument('--repo',default=str(Path(__file__).resolve().parents[1]));args=a.parse_args()
    root=Path(args.repo);out=root/'results/real';out.mkdir(parents=True,exist_ok=True)
    infile=root/'data/real/maxe1_axis1_20261119_001030.csv'
    d=pd.read_csv(infile);audit=audit_real_csv(infile)
    (out/'actual_telemetry_audit.json').write_text(json.dumps(audit,indent=2,ensure_ascii=False),encoding='utf8')
    t=d.elapsed_s.to_numpy(float)
    fig,ax=plt.subplots(figsize=(8.4,3.6))
    ax.plot(t,d.goal_position_raw,label='Goal Position (observed register)',lw=2)
    ax.plot(t,d.present_position_raw,'--',label='Present Position (observed register)',lw=2)
    ax.set(xlabel='Elapsed time (s)',ylabel='Raw encoder ticks',title='REAL MAX-E1 telemetry: static torque-off trace (ID 1)')
    ax.grid(alpha=.25);ax.legend(fontsize=9)
    fig.text(.99,.006,'REAL hardware | static trace, NOT a dynamic system-identification result',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.035,1,1]);fig.savefig(out/'actual_goal_vs_position.png',dpi=220);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8.4,3.6))
    dt=np.diff(t)*1000
    ax.hist(dt,bins=np.arange(dt.min()-1,dt.max()+2,3),alpha=.85,edgecolor='white')
    ax.axvline(dt.mean(),lw=2,ls='--',color='#ad6120',label=f'Mean {dt.mean():.1f} ms')
    ax.set(xlabel='Inter-sample interval (ms)',ylabel='Count',title='REAL MAX-E1 telemetry: sampling interval distribution');ax.legend();ax.grid(axis='y',alpha=.2)
    fig.text(.99,.006,'REAL hardware | 150 samples | logger settings, not maximum bus performance',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.035,1,1]);fig.savefig(out/'actual_sampling_interval_hist.png',dpi=220);plt.close(fig)
    fig,ax=plt.subplots(figsize=(8.4,3.6))
    ax.step(t,d.status.eq('ok').astype(int),where='post',lw=2)
    ax.set(xlabel='Elapsed time (s)',ylabel='Read status (1=ok)',title='REAL MAX-E1 telemetry: read-success status',ylim=(-.1,1.2));ax.grid(alpha=.2)
    fig.text(.99,.006,'REAL hardware | command/servo dynamics were not excited',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.035,1,1]);fig.savefig(out/'actual_read_status.png',dpi=220);plt.close(fig)
    # Raw register value chart is not a physically calibrated torque/energy chart.
    fig,ax=plt.subplots(figsize=(8.4,3.6))
    for key in ['present_velocity_raw','present_pwm_raw','present_load_raw']:
        ax.plot(t,d[key],label=key.replace('_raw',''),lw=1.8)
    ax.set(xlabel='Elapsed time (s)',ylabel='Raw register value (mixed units)',title='REAL MAX-E1 telemetry: velocity / PWM / estimated load, all zero')
    ax.grid(alpha=.2);ax.legend(fontsize=9)
    fig.text(.99,.006,'REAL hardware | different register units shown only to document static zeros',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.035,1,1]);fig.savefig(out/'actual_static_other_channels.png',dpi=220);plt.close(fig)
    b=pd.read_csv(root/'data/command_reference/bravo_109H_command_keyframes.csv',encoding='utf-8-sig')
    joint=[c for c in b.columns if c.startswith('joint_')]
    fig,ax=plt.subplots(figsize=(10.6,4.6))
    im=ax.imshow(b[joint].to_numpy(float).T,aspect='auto',cmap='coolwarm',vmin=-175,vmax=175)
    ax.set(xticks=range(len(b)),xticklabels=[f'{int(f)}\n({ts:.1f}s)' for f,ts in zip(b.frame,b.nominal_time_s)],
           yticks=range(12),yticklabels=[f'Joint {k:02d}' for k in range(1,13)],xlabel='Keyframes / nominal time',title='ROBOTIS .mtn3 COMMAND DATA: Bravo 109H (NOT measured angles)')
    fig.colorbar(im,ax=ax,shrink=.86,label='Target pose angle (deg)')
    fig.text(.99,.005,'OFFICIAL MOTION FILE ONLY - planned target poses, never physical encoder data',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.03,1,1]);fig.savefig(out/'bravo_109h_command_heatmap.png',dpi=220);plt.close(fig)
    fig,ax=plt.subplots(figsize=(9.2,3.9))
    for i in range(4): ax.plot(b.nominal_time_s,b[f'joint_{i+1:02d}_deg'],marker='o',lw=2,label=f'Arm joint ID {i+1}')
    ax.set(xlabel='Keyframe nominal time (s)',ylabel='Commanded angle (deg)',title='ROBOTIS .mtn3 COMMAND DATA: Bravo 109H arm targets')
    ax.grid(alpha=.2);ax.legend(ncol=4,fontsize=9)
    fig.text(.99,.005,'OFFICIAL COMMAND TARGETS (NOT actual robot motion measurements)',ha='right',fontsize=8,color='#a04427')
    fig.tight_layout(rect=[0,.03,1,1]);fig.savefig(out/'bravo_arm_keyframes_reference.png',dpi=220);plt.close(fig)
    print(json.dumps(audit,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
