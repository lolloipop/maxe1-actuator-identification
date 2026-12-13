# Core mathematical description and evaluation protocol

## Observation model

At sample time `t[k]`: commanded target `u[k]` (raw Goal Position), encoder reading `q[k]` (raw Present Position), measured timestamps, and optional velocity/PWM/load/voltage/IMU channels. Output only read during actual hardware operation in the future. Raw tick-to-deg conversion uses 360/4096 degree per tick; joint angles require physical zero/axis direction mapping first.

## M0 ideal tracking

`q_hat[k] = u[k]`. This assumes instant tracking; useful baseline but intentionally unrealistic for transient motion.

## M1 first-order servo response

`q_hat[k] = q_hat[k-1] + (1-exp(-dt[k]/tau)) * (u[k-1] - q_hat[k-1])`.

`tau>0` is an **effective response constant**; internal proprietary servo control means it is not a uniquely identified motor mechanical constant. For efficient fitting, teacher-forced regression estimates `alpha = sum e[k]*dq[k] / sum e[k]^2`; `tau = -dt / ln(1-alpha)`. Robust rollout evaluation must be on independent complete trials, not memorized teacher-forced points.

## M2 delayed, deadzone and velocity-limited response

`reference = u[max(0, k-1-delay_samples)]`;
`e = sign(reference - q_hat[k-1]) * max(|reference - q_hat[k-1]| - deadzone_ticks,0)`;
`dq = clip((1-exp(-dt/tau))*e, -max_rate*dt, max_rate*dt)`;
`q_hat[k] = q_hat[k-1]+dq`. Parameters tau, integer delay, deadzone and slew bound. v2 reuses original offline fitter (`models.fit_m2`) and was evaluated **on synthetic data only**.

## Active experiment selection

Pool: human-approved **commands** `a=(family,amplitude,time,offset)`. Hidden outcome `q(a)` must be generated or observed **only after selection**.

Candidate uncertainty `U(a)=mean_k Var_m [qhat_m[k;a]]` using bootstrap-fitted tau ensembles. Approximate local sensitivity proxy `I(a)=mean_k[(qhat(tau+eps)-qhat(tau-eps))/(2 eps)]^2`. Diversity `D(a)` = min Euclidean distance in predeclared candidate feature space to past selection. Cost proxy `C(a)` = commanded total position variation + duration, **not electrical energy**.

Normalized score (heuristic): `S(a)=alpha*norm(U)+beta*norm(I)+delta*norm(D)-gamma*norm(C)`. Use only remaining approved candidate pool. `I(a)` is a heuristic trajectory-sensitivity measure; NOT formal Fisher information or rigorous Bayesian information gain. No motor auto execution.

## Recalibration

`D0` same nominal initial training data across all selection methods. `Dcommon` = common nominal pretraining additional candidates, identical for **every** method; environment shifts (synthetic tau, delay, deadzone, speed). Evaluate `M(Dcommon)` on changed-condition held-out test at exact **budget=0**. Then acquire new shifted trials using method-specific candidate selection, re-fit the same M1 model and evaluate again at budgets 1..8. Never inherit separate nominal-history method pretraining into changed-condition adaptation.

A basic sliding absolute-error drift monitor and weighted recent-trial fitting exist in `drift_v2.py` with unit tests, but **not yet validated on hardware as an autonomous adaptation system**.

## Splits and costs

- Training pool: step, sine, triangle, pulse. Test families: chirp, multi-step (no candidates from those families).
- Each synthetic world seed defines an independent initial set, deterministic candidate ID oracle noise and held-out trials. Every method shares the same seed's world/test/initial state.
- Fixed, random, farthest-point Uniform, disagreement, combined Proposed share 12 allowed candidates, no replacement, exactly 8 acquisitions.
- Timing proxy: waveform total commanded raw-tick travel and duration. True hardware motion/time/energy costs unavailable, therefore **time-weighted and energy-weighted performance is not supported** by current results.
- Summary: mean and Student-t 95% CI across 20 simulator seeds. Paired bootstrap on seed-wise differences across methods. CIs do not include systematic model misspecification or unknown real noise.
- Ablation: 10 simulator seeds, only actually implemented score components; run after benchmark, do not use as test-set hyperparameter tuning.
- Separate M0/M1/M2: 6 simulator seeds x 4 frozen held-out trials, each model fit train only. One-step (injecting observed previous q) and full open-loop rollout (prediction chained from first q) are **different tasks**; report both.

## Key failure mode and next investigation

Proposed acquisition picked the same nominal candidates as plain disagreement under this pool for the primary 20-seed benchmark. Combined information/diversity/cost heuristic did not improve the nominal RMSE. Even in shifted condition, it underperformed plain disagreement. The success of a more complex acquisition function must be demonstrated with **prospectively selected candidate pool and validation protocol**, not by retrospectively tuning scores to show a win.

## Real-world limits

The first dynamic controlled joint is not yet mapped/experimentally approved. Static `1503` raw tick value is NOT an authorized safe range. Do not turn on torque, move joints or download program based on this mathematical description. A real robot safety gate, controller-mode conflict resolution and reliable joint ID mapping remain prerequisites.
