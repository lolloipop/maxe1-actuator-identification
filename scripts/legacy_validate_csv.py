"""Validate MAX-E1 position-servo telemetry (offline; NEVER accesses robot).

USAGE
python validate_csv.py data.csv

Output is a JSON printout. A static trace is explicitly rejected as dynamic
system identification evidence. No models are fitted by this script.
"""
import argparse
import json
import numpy as np
import pandas as pd

REQUIRED = ("elapsed_s", "goal_position_raw", "present_position_raw", "status")
OPTIONAL = ("present_velocity_raw", "present_pwm_raw", "present_load_raw", "voltage_raw")


def validate(path):
    df = pd.read_csv(path)
    miss = [c for c in REQUIRED if c not in df.columns]
    if miss:
        raise ValueError("Missing columns: " + ", ".join(miss))
    time = pd.to_numeric(df.elapsed_s, errors="coerce").to_numpy()
    goal = pd.to_numeric(df.goal_position_raw, errors="coerce").to_numpy()
    pos = pd.to_numeric(df.present_position_raw, errors="coerce").to_numpy()
    dt = np.diff(time)
    ok = (df.status.astype(str).str.strip().str.lower() == "ok").to_numpy()
    good = np.isfinite(time).all() and np.isfinite(goal).all() and np.isfinite(pos).all() and (dt > 0).all()
    result = {
        "samples": int(len(df)),
        "all_required_numeric_valid": bool(good),
        "samples_status_ok": int(ok.sum()),
        "fraction_status_ok": float(ok.mean()) if len(ok) else None,
        "duration_s": round(float(time[-1] - time[0]), 4) if len(time) >= 2 else None,
        "median_interval_ms": round(float(np.median(dt) * 1000), 2) if len(dt) else None,
        "p95_interval_ms": round(float(np.quantile(dt, 0.95) * 1000), 2) if len(dt) else None,
        "goal_range_ticks": float(np.ptp(goal)) if len(goal) else None,
        "present_range_ticks": float(np.ptp(pos)) if len(pos) else None,
        "unique_goal_values": int(np.unique(goal).size),
        "unique_present_values": int(np.unique(pos).size),
        "available_columns": list(df.columns),
    }
    # 10 ticks = 0.88 degrees, only a minimal data variation check, NOT a safety threshold.
    result["dynamic_identification_ready"] = bool(good and ok.mean() > 0.95 and np.ptp(goal) >= 10 and np.ptp(pos) >= 10)
    if not result["dynamic_identification_ready"]:
        result["reason"] = "Static / insufficient movement / failed telemetry. Do not fit actuator dynamics or report sim-to-real improvement."
    return result

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    args = ap.parse_args()
    print(json.dumps(validate(args.csv_path), ensure_ascii=False, indent=2))
