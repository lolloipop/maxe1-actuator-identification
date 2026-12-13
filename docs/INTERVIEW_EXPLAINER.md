# RIRO Lab interview guide: explain the research without exaggerating it

**Q: What research problem are you addressing?**
A: "Low-cost humanoids do not always expose torque sensors or easily accessible real-time joint telemetry. I am investigating how to identify a low-order position-servo response and choose informative but safe calibration trials with fewer physical interactions."

**Q: What did you personally do on the robot?**
A: "I connected MAX-E1 via CM-550 USB/COM3, used a Protocol 2.0 read-only Python SDK probe to record a 150-sample static trace and verified the acquisition timing. I am still working on synchronous telemetry during motion. The code and reports were prepared with substantial AI assistance, and I review their logic and results before claiming personal implementation."

**Q: Why is static data inadequate for SysID?**
A: "When u and q are constant and torque is off, many tau, delay and friction parameters produce the same prediction. The system is unexcited, so dynamic parameters are not identifiable. I need input variation and time-aligned responses."

**Q: What were the v1 benchmark mistakes?**
A: "Different selection methods started adaptation from different nominal histories. That confounded the comparison. Uniform sampling was a periodic list index, and candidate repeats were possible. v2 shares initial states, uses held-out families and no replacement, and records full per-seed traces."

**Q: Did your algorithm win?**
A: "Not unequivocally. In 20-seed synthetic tests after eight additional trials, proposed nominal RMSE 0.7513° is worse than fixed 0.7491°, though better than random 0.7614°. In shifted adaptation proposed 0.9402° improves over fixed/random, but disagreement alone is better at 0.9385°. This suggests my information and diversity terms need calibration rather than uncritical stacking."

**Q: Is your 'Fisher information' formal?**
A: "No. The current code uses finite-difference trajectory sensitivity to effective tau. It is not a proven Fisher matrix or mutual information estimator. A more principled derivation would account for sensor noise covariance and multiple identifiable model parameters."

**Q: Why compare one-step and rollout?**
A: "One-step feeds the measured previous q to predict the next state, which masks accumulating model error. Open-loop rollout propagates predictions and tests whether the learned dynamics can support a simulator."

**Q: How is this relevant to RIRO?**
A: "RIRO's Sling2Sim2Real highlights reducing destructive or expensive real interactions through calibration. Robot foundation models and learning-based control would also benefit from better identified low-cost actuator models. My work is much smaller in scope, but focuses on experimental validity and the real-to-simulation interface."

**Q: What is the next critical step?**
A: "Time-synchronized joint Goal/Present data while moving a physically mapped and supported actuator. Until that works, the real improvement claims are untested."
