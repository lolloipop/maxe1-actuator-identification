# Gate 1 changelog — 2026-12-02 (Claude Code, offline only)

No COM port was opened, no packet sent, no task downloaded, no robot state changed.
Environment: Windows, Python 3.11.4; `pytest` installed from requirements.txt.

## Added
- `src/maxe1lab/gate1_protocol.py` — MAXE1-LOG/0 declared frame protocol + resyncing parser (DESIGN_ONLY).
- `src/maxe1lab/gate1_capture.py` — receive-only serial/replay capture, raw JSONL, per-event CSV, summary.
- `src/maxe1lab/gate1_validate.py`, `scripts/validate_gate1_capture.py` — Gate 1 exit-criterion check.
- `src/maxe1lab/dxl_snapshot.py` — Route A single-READ block (116..146) decode + polling loop.
- `hardware_readonly/maxe1_snapshot_logger_readonly.py` — Gate 1a READ-only logger (NOT RUN).
- `hardware_readonly/maxe1_controller_state_readonly.py` — CM-550 bypass/mode READ check (NOT RUN).
- `scripts/gate1_receive.py`, `scripts/make_gate1_synthetic_fixture.py`.
- `tests/fixtures/SYNTHETIC_TEST_FIXTURE_maxe1log0_raw.jsonl` (synthetic, fault-injected).
- `tests/test_gate1_protocol.py`, `tests/test_gate1_capture.py`, `tests/test_dxl_snapshot_and_safety.py`.
- `results/gate1_offline_fixture/` — OFFLINE_SYNTHETIC replay demo outputs.
- Workspace: `workbench/make_streamlog_task.py`, `workbench/MAXE1_Research_StreamLog_UNVERIFIED.tsk3`,
  `outputs/MAXE1_Research_StreamLog_UNVERIFIED.diff`, `outputs/GATE1_FEASIBILITY_REVIEW.md`,
  `outputs/GATE1_USER_INSTRUCTIONS_KR.md`.

## Fixed
- `src/maxe1lab/data.py::audit_real_csv`: failed-read rows produced `voltage_raw=-2147483648`,
  `timestamps_valid=False` and NaN min/max; generic provenance text claimed "torque disabled" for
  any CSV. Training-eligibility rule unchanged. Output for the real static CSV unchanged.
- `scripts/audit_v2.py`: wrote CRLF on Windows, breaking the manifest hash; now LF. Restored the
  original `results/v2_real/actual_telemetry_audit_v2.json` bytes (sha256 e5eaa313…9637).

## Test results
- Before changes: `py -m pytest -q` → 20 passed.
- After changes: `py -m pytest -q` → 105 passed (20 existing + 85 new; 35 of the new cases are a
  parametrized "no DYNAMIXEL write instruction in this file" static scan).
- `py scripts/audit_v2.py` → identical audit (150 rows, 14.907 s, 9.995 Hz, dynamic_model_ready=false).
