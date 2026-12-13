"""Create academic-quality vector flow diagrams and real-data charts."""
import sys, json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import numpy as np,pandas as pd
import matplotlib;matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch,FancyArrowPatch
from maxe1lab.data_quality_v2 import inspect_real_csv
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'figures/v2';OUT.mkdir(parents=True,exist_ok=True)
NAVY='#16273D';TEAL='#007E87';GREY='#5E6B79';ORANGE='#AD6A00';LIGHT='#EDF2F5';RED='#A43F34'
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'svg.fonttype':'none'})

def diagram(name,title,panels,subtitle='Stages are either VERIFIED, IMPLEMENTED OFFLINE, or PLANNED'):
    n=len(panels);w=max(11,n*2.5)
    fig,ax=plt.subplots(figsize=(w,3.45));ax.set_xlim(0,n);ax.set_ylim(0,1);ax.axis('off')
    fig.patch.set_facecolor('white');ax.text(0,.96,title,fontsize=17,weight='bold',color=NAVY,va='top')
    for k,(main,sub,stage) in enumerate(panels):
        x=k+.045;col=TEAL if stage=='VERIFIED' else (ORANGE if stage=='PLANNED' else NAVY)
        rect=FancyBboxPatch((x,.20),.90,.52,boxstyle='round,pad=.018,rounding_size=.027',linewidth=1.3,edgecolor=col,facecolor=LIGHT)
        ax.add_patch(rect)
        ax.text(x+.45,.58,main,color=NAVY,size=11,weight='bold',ha='center',va='center')
        ax.text(x+.45,.44,sub,color=GREY,size=8.8,ha='center',va='center')
        ax.text(x+.45,.27,stage,color=col,size=8.0,ha='center',va='center',weight='bold')
        if k<n-1:ax.add_patch(FancyArrowPatch((k+.952,.46),(k+1.034,.46),arrowstyle='-|>',mutation_scale=14,lw=1.4,color=NAVY))
    ax.text(.01,.08,subtitle,color=GREY,fontsize=8.7)
    for ext in ('png','svg','pdf'):fig.savefig(OUT/f'{name}.{ext}',dpi=240,bbox_inches='tight')
    plt.close(fig)

diagram('Fig01_EndToEnd_Research_Architecture','Research architecture / MAX-E1 and offline algorithms',[
 ('ROBOTIS MAX-E1','12 actuated axes','VERIFIED'),('CM-550 / USB','COM3, 57600 baud','VERIFIED'),
 ('Raw telemetry','150 static samples','VERIFIED'),('Dynamics + pool','M0/M1/M2; candidates','IMPLEMENTED'),
 ('Active selection','Human approval gate','IMPLEMENTED'),('Real validation','Dynamic data needed','PLANNED')])
diagram('Fig02_Active_Experiment_Selection','Candidate selection and information-gathering loop',[
 ('Initial trials','Common D0','IMPLEMENTED'),('Model ensemble','Bootstrap tau','IMPLEMENTED'),
 ('Acquisition','U + sensitivity + coverage','IMPLEMENTED'),('Approval','No auto motor writes','IMPLEMENTED'),
 ('Observation','Synthetic oracle only','IMPLEMENTED'),('Refit + score','Held-out trials','IMPLEMENTED')])
diagram('Fig03_Adaptation_Evaluation','Controlled recalibration under changed dynamics',[
 ('Same model','Identical initial history','IMPLEMENTED'),('Condition shift','Higher delay / inertia','IMPLEMENTED'),
 ('Budget 0','Same 1.622 deg mean','IMPLEMENTED'),('Acquire trials','Same allowed pool','IMPLEMENTED'),
 ('Re-estimate','Identical M1 fit','IMPLEMENTED'),('Recovery curve','Held-out family RMSE','IMPLEMENTED')])
diagram('Fig04_Safety_First_Hardware_Gate','Hardware measurement gate / no arbitrary actuation',[
 ('Map joint ID','Physical axis + sign','PLANNED'),('Support robot','Mechanical and E-stop','PLANNED'),
 ('Read-only test','COM3 SDK verified','VERIFIED'),('Logger conflict','Task vs SDK unresolved','PLANNED'),
 ('Synchronous CSV','Goal / present / time','PLANNED')])
diagram('Fig05_Hardware_Data_Flow','Hardware communication and provenance',[
 ('PC / Python','SDK via USB','VERIFIED'),('CM-550','ID 200','VERIFIED'),
 ('2XL430 module','ID 1 responding','VERIFIED'),('Registers','Goal/position/PWM','VERIFIED'),
 ('Raw CSV','Static 150 rows','VERIFIED')])
diagram('Fig06_Study_Protocol','Protocol: no test leakage; equal candidate budget',[
 ('Train D0','Shared calibration','IMPLEMENTED'),('Selection','5 comparison methods','IMPLEMENTED'),
 ('Test family','Chirp/multi-step unseen','IMPLEMENTED'),('Paired seeds','20 independent seeds','IMPLEMENTED'),
 ('95% CI','Student-t / bootstrap','IMPLEMENTED')])

df=pd.read_csv(ROOT/'data/real/maxe1_axis1_20261119_001030.csv')
t=df.elapsed_s.to_numpy();fig,ax=plt.subplots(figsize=(8.3,4.4))
ax.plot(t,df.goal_position_raw,label='Goal position [raw ticks]',lw=2)
ax.plot(t,df.present_position_raw,label='Present position [raw ticks]',linestyle='--',lw=2)
ax.set(xlabel='Elapsed logging time (s)',ylabel='Encoder ticks',title='MAX-E1 real hardware: static telemetry (torque OFF)')
ax.grid(alpha=.25);ax.legend();fig.text(.5,.008,'REAL HARDWARE: 150 samples; constant values; cannot identify dynamics',ha='center',fontsize=9,weight='bold')
fig.tight_layout(rect=[0,.04,1,1]);fig.savefig(OUT/'Fig07_Real_Static_Trace.png',dpi=230);fig.savefig(OUT/'Fig07_Real_Static_Trace.svg');plt.close(fig)
fig,ax=plt.subplots(figsize=(8.3,4.4));interval=np.diff(t)*1000
ax.hist(interval,bins=16,edgecolor='white');ax.axvline(np.mean(interval),linestyle='--',color=RED,label=f'Mean {np.mean(interval):.2f} ms')
ax.set(xlabel='Interval between recorded samples (ms)',ylabel='Count',title='MAX-E1 real hardware: recorded sampling jitter');ax.grid(axis='y',alpha=.2);ax.legend()
fig.tight_layout();fig.savefig(OUT/'Fig08_Real_Sampling_Histogram.png',dpi=230);fig.savefig(OUT/'Fig08_Real_Sampling_Histogram.svg');plt.close(fig)
print('Saved figures to',OUT)
