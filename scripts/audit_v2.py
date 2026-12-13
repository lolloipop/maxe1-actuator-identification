from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from maxe1lab.data_quality_v2 import inspect_real_csv
p=Path(__file__).resolve().parents[1]
a=inspect_real_csv(p/'data/real/maxe1_axis1_20261119_001030.csv')
out=p/'results/v2_real';out.mkdir(exist_ok=True,parents=True)
# newline='\n': identical bytes on Windows and Linux (2026-12-02 fix; was CRLF on Windows)
with open(out/'actual_telemetry_audit_v2.json','w',encoding='utf-8',newline='\n') as fh:fh.write(json.dumps(a,indent=2))
print(json.dumps(a,indent=2))
