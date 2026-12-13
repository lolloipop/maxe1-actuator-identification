# Physical experiment: safety gate and only-required user tasks

**Do not send motor writes using the current code.** This repository contains offline experiment selection and previous read-only SDK probes only. Start only after a supervisor or the researcher checks the joint and fixture.

## Priority 1: one synchronized dynamic trial

1. Preserve the original official `.tsk3` and `.mtn3` files. The research USB-print `.tsk3` has **not** been compiled/executed safely and must not be flashed as-is.
2. Set up a stable support so that an isolated arm axis can move without dropping the humanoid, twisting cables, or colliding with legs/floor.
3. Confirm physical servo **axis ID**, rotational direction, current actual position, joint stops, goal limits, torque state, battery and thermal condition. **Existing log confirms axis 1 while torque OFF only**. Do not infer safe bounds from 0-4095 device limits.
4. Decide communication mode **before** any actuation: either (A) isolated SDK control + read under validated controller route; or (B) R+ Task internal goal/actual values printed to USB while original behavior is preserved. Former SDK direct read during live iPhone-app task failed; avoid concurrent access assumptions.
5. Have a physical stop/recovery method ready. Approve only one very small, deliberately slow movement once safe range is physically measured and verified.
6. Record command-sent time, Goal Position and Present Position with monotonically increasing timestamps; save both success and failure rows, record firmware/task versions.
7. Do not analyze model latency below the sampling resolution; initial 10Hz is only an observed logger setting.

**Success criterion:** one full CSV of 20+ samples with changing Goal and Present, a known trial ID and family, positive timestamp differences, failure rate reported, no unsafe robot behavior. **If not met:** mark as blocked; do not invent a trajectory.

## Data schema (minimum)

```csv
trial_id,command_family,elapsed_s,goal_position_raw,present_position_raw,status
```

Extra useful fields: axis_id, present_pwm_raw, present_load_raw, present_velocity_raw, voltage_raw, temperature_raw, trial_run_index, command_sent_time_s, logger/source version.

## Priority 2: fair 3-motion dataset

After gate 1: 10-20 safe short trials spanning step, sine, and triangle-like slow goal patterns. Hold out complete trial families. Each policy starts from the same D0 and has the same allowed candidate pool, equal experimental budget, and independent fixed tests; report seed and trial order. Include safe aborts as failures.

## Priority 3: adaptive change

Only after validating the baseline: deliberately change an allowed **speed or initial posture** (not weight by default) and compare fixed/random/uniform/active additional-trial choices. Any load attachment requires separate engineering approval.

## What the user alone must do

Physically secure the robot; confirm joint mapping and safe limits; approve and execute validated robot trials; provide source CSV and video/photo. The software scripts, plots, model training, statistics and documents can be generated offline.
