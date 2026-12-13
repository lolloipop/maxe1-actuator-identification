# Algorithms, mathematical formulation, interfaces and ablation controls

## Variables

- Input: `u[k]` = hardware Goal Position register at monotonic time `t[k]`.
- Output: `q[k]` = Present Position register, when actual dynamic readback is available.
- Model estimate: `qhat[k]`; dynamics model parameters `theta`.
- Candidate motion: `a=(family,amplitude,duration,speed,initial_position)` preapproved by a physical safety gate.
- Safety set `A_safe` requires checked joint mechanical limits, support fixture, thermal/voltage and abort procedure. This is an **operator-defined set**, not a mathematically certified safe set.

## M0: ideal tracking, causal reference baseline

`qhat[k] = u[k]` (ideal instantaneous position actuator; baseline only).

## M1: first-order response model

`alpha_k = 1 - exp(-Delta_t[k]/tau)`

`qhat[k] = qhat[k-1] + alpha_k (u[k-1] - qhat[k-1])`, `tau>0`.

The implemented rapid `fit_m1` estimator uses a teacher-forced moment estimate to initialize effective `tau` and evaluates *open-loop trajectory rollouts* on held-out trials. Internal low-level servo controllers and input delay can make the estimated tau different from a physical motor time constant.

## M2: lag + discrete delay + deadzone + slew limit

`e = u[max(k-1-delay,0)]-qhat[k-1]`;

`dz_error = sign(e) max(|e|-deadzone,0)`;

`delta = clip(alpha*dz_error, -rate*Delta_t, +rate*Delta_t)`;

`qhat[k] = qhat[k-1]+delta`.

Parameters: effective time constant, integer-sample delay, deadzone in encoder ticks, rate bound in ticks/s. Identification requires **real moving trials**; stored static CSV is insufficient.

## Ensemble-based uncertainty and active acquisition

Fit B bootstrap response models from whole trials (not bootstrapping adjacent time samples). For motion candidate a, simulate predicted trajectories and compute:

`U(a) = mean_time Var_bootstrap[qhat(t|a)]`.

Define proxy cost, e.g. `C(a) = sum_k |u[k]-u[k-1]|` (NOT joules or motor torques). The acquisition proposal is:

`a* = argmax_{a in A_safe} [U(a) - lambda C(a)]`.

Pseudocode:

```
D <- shared initial trials
for b in 1..budget:
    ensemble <- bootstrap_fit(D)
    scores <- model_disagreement(ensemble, SAFE_APPROVED_POOL)
    proposal <- argmax(scores - lambda * declared_cost)
    if not human_approval(proposal): continue  # no motor command
    z <- obtain_real_robot_trial_with_timestamps(proposal)
    if schema_and_safety_quality_checks(z): D <- D union {z}
    evaluate_from_scratch_on_frozen_heldout_motion_families(D)
```

## Drift and adaptation

A basic uncalibrated heuristic tests `mean(E_new)>mean(E_nominal)+3 sd(E_nominal)`; significance and false-alarm rates must be evaluated experimentally. If drift is suspected, acquire b additional **approved** trials; measure `(RMSE_shift-RMSE_after)/(RMSE_shift-RMSE_nominal)` as a descriptive recovery ratio when denominator is positive. This is not guaranteed causal adaptation.

## Experiment comparison / ablation study

- Acquisition: Fixed, Random, Uniform/Grid and Proposed Active.
- Model: M0 vs M1 vs M2; ablate disagreement term, cost penalty and model ensemble size.
- Same D0, candidate pool, total execution cost or trial count, model structure, hyperparameter selection protocol, and **frozen independent test set**.
- Disjoint test motion families and independent trial sequences; no per-timestamp random shuffle of the same trajectory.
- Run-order blocking/thermal tracking, predeclared primary metric and confidence intervals.
- If active performs worse, report the failure; note the included SYNTHETIC benchmark already does.

## Inputs and outputs of reproducible code

- `scripts/analyze_real.py` <- existing real CSV + official keyframe CSV -> static evidence plots + `actual_telemetry_audit.json`.
- `scripts/run_synthetic.py` <- synthetic toy plant and seeded safe candidate pool -> learning curve, adaptation curve, selection trace and provenance JSON.
- `src/maxe1lab/models.py` <- dynamic trial arrays -> model parameters, predicted trajectories, RMSE/MAE/MAX (when measured dynamic data exist).
- `src/maxe1lab/active.py` <- fitted ensemble, candidate command sequences -> **proposal only**, no serial writes.
- `src/maxe1lab/adaptation.py` <- pre/post error sequences -> drift alert and recovery score.

## Analytical caveats

1. Predictive disagreement can select out-of-distribution candidate motions without genuinely improving test performance; the current synthetic selector underperforms.
2. A cost on motion variation is a **surrogate experimental effort**, not energy consumption.
3. Servo PWM and Present Load are estimates/commands, not calibrated measured torque or power.
4. Initial 10-Hz logger cadence does not resolve low-latency dynamics; record actual timing and uncertainty.
5. The abstract MuJoCo model is untested and not a digital twin of MAX-E1.
