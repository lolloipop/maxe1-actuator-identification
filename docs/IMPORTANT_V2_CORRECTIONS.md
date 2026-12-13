# Critical corrections to v1

1. Prior adaptation benchmark was **confounded**: each selection method finished a different nominal selection history, then adapted from its own history. Its budget-0 score reused the nominal-history model but the actual changed-trial adaptation state was not common. The v2 adaptation starts from the **same exact common nominal history** per seed, applies the **same change**, and evaluates budget 0 from the actual common initial model before selecting adaptation experiments.
2. Prior `uniform` used `candidates[(iteration*3)%len(candidates)]`, a periodic index walk, not a meaningful coverage algorithm. v2 uses farthest-point selection in a predeclared feature space.
3. Prior `active` could select the **same candidate repeatedly**, creating avoidable redundancy. v2 removes selected candidates from all selectors, even baselines, with exactly one visit per candidate within a run.
4. Prior candidate objects contained simulated `q` labels, even though the selector currently only accessed the first point. v2 acquisition sees candidate `t,u,q0,family,id` only; oracle observations and held-out tests are never exposed to the acquisition function.
5. Prior methods regenerated observations with **method-dependent** random seeds; v2 uses a deterministic oracle for each candidate keyed to (scenario seed, phase, candidate ID), independent of method. Replications and independent test sets are distinct.
6. M1 tau ensemble is a heuristic bootstrap surrogate, not a well-calibrated epistemic posterior. Finite-difference trajectory sensitivity is a heuristic information proxy, NOT true Fisher information or information gain. Keep this terminology precise.
7. Any synthetic RMSE ranking depends on the toy simulator and input families and does NOT establish an improvement on the MAX-E1.
8. Original v1 reports and visualizations remain in `07_Original_Archive`; provenance is preserved; do not conflate v1 numbers with v2 rerun.
9. Physical robot commands are intentionally absent from v2 code. `safety.py` is a proposal checker, not an emergency-stop implementation; physical E-stop needs separate verification.
10. MuJoCo is optional and UNEXECUTED in this environment (library missing and package index unreachable). Physics-based SciPy `solve_ivp` numerical experiment is separate, labeled and executed.
