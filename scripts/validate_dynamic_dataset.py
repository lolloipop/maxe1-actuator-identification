"""Analyze candidate REAL CSV trials; never turns static data into dynamics claims."""
from pathlib import Path
import sys, argparse, json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from maxe1lab.data_quality_v2 import inspect_real_csv

def main():
    pa=argparse.ArgumentParser();pa.add_argument('directory',help='Folder containing original real CSV trial logs')
    pa.add_argument('--out',default='results/v2_real/dynamic_gate_report.json');a=pa.parse_args()
    files=sorted(Path(a.directory).glob('*.csv'))
    if not files:raise SystemExit('NO REAL DYNAMIC FILES: cannot evaluate actuator model')
    reports=[]
    for f in files:
        try:reports.append(inspect_real_csv(f))
        except Exception as exc:reports.append({'file':f.name,'valid':False,'error':repr(exc)})
    dynamic=[r for r in reports if r.get('dynamic_model_ready',False)]
    out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True)
    payload={'phase':'REAL_HARDWARE_LOG_QUALITY_GATE','n_files':len(files),'n_dynamic_qualified':len(dynamic),
             'enough_for_heldout_model_comparison':len(dynamic)>=6,'details':reports}
    out.write_text(json.dumps(payload,indent=2))
    print(json.dumps(payload,indent=2))
    if not dynamic:raise SystemExit(2)
if __name__=='__main__':main()
