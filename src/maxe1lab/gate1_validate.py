"""Gate 1 acceptance check for Route A snapshot CSVs and Route B MAXE1-LOG/0 CSVs.

Criteria (from docs/CLAUDE_RESEARCH_HANDOFF_2026-12-02.md section 5 exit criterion):
  >= 20 valid samples; sampling clock strictly increasing; Present changes;
  Goal changes (commanded mode) or stays constant (passive, torque-off hand motion);
  error rate and sample-interval statistics reported.  The report never upgrades the
  provenance written in the file.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd


def _schema(df: pd.DataFrame) -> str:
    if "protocol" in df.columns and "row_type" in df.columns:
        return "route_b_maxe1log0"
    if "tick_unwrapped_ms" in df.columns:
        return "route_a_snapshot"
    raise ValueError("unrecognised Gate 1 CSV schema")


def validate_capture(path: Path, expect: str = "commanded", min_samples: int = 20,
                     min_span_ticks: int = 20, warn_error_fraction: float = 0.10) -> dict:
    if expect not in ("commanded", "passive"):
        raise ValueError("expect must be 'commanded' or 'passive'")
    df = pd.read_csv(path, encoding="utf-8-sig", dtype=str, keep_default_na=False)
    schema = _schema(df)
    if schema == "route_b_maxe1log0":
        ok = df[(df.row_type == "frame") & (df.status == "ok")]
        time_col = "device_elapsed_s"
        provenance = sorted(set(df.provenance)) if len(df) else []
    else:
        ok = df[df.status == "ok"]
        time_col = "elapsed_s"
        provenance = ["REAL_HARDWARE_UNREVIEWED (from filename)"
                      if "REAL_HARDWARE" in Path(path).name else "UNLABELLED"]
    n_rows, n_ok = len(df), len(ok)
    report: dict = {"file": Path(path).name, "schema": schema, "expect": expect,
                    "provenance_in_file": provenance, "rows": n_rows, "valid_samples": n_ok,
                    "error_rows": n_rows - n_ok,
                    "error_fraction": (n_rows - n_ok) / n_rows if n_rows else None,
                    "error_status_counts": df[df.status != "ok"].status.value_counts().to_dict()}
    checks: dict[str, bool] = {"enough_valid_samples": n_ok >= min_samples}
    warnings: list[str] = []
    if n_ok >= 2:
        t = ok[time_col].astype(float).to_numpy()
        g = ok.goal_position_raw.astype(float).to_numpy()
        q = ok.present_position_raw.astype(float).to_numpy()
        dt = np.diff(t)
        checks["time_strictly_increasing"] = bool(np.all(dt > 0))
        goal_span, pres_span = float(np.ptp(g)), float(np.ptp(q))
        checks["present_changes"] = pres_span >= min_span_ticks
        if expect == "commanded":
            checks["goal_changes"] = goal_span >= min_span_ticks
        else:
            checks["goal_constant_while_passive"] = goal_span == 0
        report.update({
            "duration_s": float(t[-1] - t[0]),
            "goal_span_ticks": goal_span, "present_span_ticks": pres_span,
            "goal_span_deg_encoder_scale": goal_span * 360 / 4096,
            "present_span_deg_encoder_scale": pres_span * 360 / 4096,
            "interval_ms": {"mean": float(dt.mean() * 1000), "median": float(np.median(dt) * 1000),
                            "min": float(dt.min() * 1000), "max": float(dt.max() * 1000),
                            "p95": float(np.percentile(dt, 95) * 1000)},
        })
        if schema == "route_b_maxe1log0" and "seq_gap" in ok:
            gaps = ok.seq_gap.replace("", "0").astype(int)
            report["frames_missing_by_seq"] = int(gaps.sum())
            if gaps.sum():
                warnings.append("sequence gaps: frames were lost between task and PC")
        flagged = ok[ok.detail.str.contains("clock_unwrap_ambiguous|seq_reset|outside_0_4095",
                                            regex=True)] if "detail" in ok else ok.iloc[0:0]
        if len(flagged):
            warnings.append(f"{len(flagged)} valid frames carry timing/range flags; inspect 'detail'")
    else:
        checks["time_strictly_increasing"] = False
        checks["present_changes"] = False
    if report["error_fraction"] and report["error_fraction"] > warn_error_fraction:
        warnings.append(f"error fraction above {warn_error_fraction:.0%}")
    if any("SYNTHETIC" in p for p in provenance):
        warnings.append("SYNTHETIC input: a pass here says nothing about the robot")
    report["checks"] = checks
    report["warnings"] = warnings
    report["gate1_pass"] = all(checks.values())
    report["note"] = ("raw ticks x 360/4096 is encoder scale only; joint sign/offset/limits "
                      "unknown. host timestamps are not command timestamps.")
    return report
