# SNIS dev-validation acceptance criteria — written BEFORE running the dev validation (2026-12-10)
Scope: dev seeds 5000–5002 only, OFFLINE_SYNTHETIC. Methods compared: `defensive` (DRAFT-1),
`adaptive1` (approved D2: one adaptation stage), `adaptive2` (alternative: two stages, for information).
No arm-vs-arm performance comparison is computed or inspected.

| ID | Check | Data | Accept if |
|---|---|---|---|
| V1 | low-ESS fraction (ESS < 200 after retry) per condition | full dev smoke, seeds 5000–5001, 12 conditions, all SNIS-using steps | <= 10 % in EVERY condition (incl. X3, N1) |
| V2 | Monte Carlo stability: SD over R = 5 independent SNIS streams of each posterior-mean coordinate, divided by the reference posterior SD | training sets reconstructed from DRAFT-1 dev eig_LL trajectories: conditions S0,S2,S4,N1,X1,X3,X5 x seeds 5000–5001 x sizes 1,2,4,8 trials (56 sets) | log-rate: median <= 0.05 and 95th pct <= 0.10 |
| V3 | bias vs a high-precision reference (4 adaptation stages, 100k draws per stage, pooled; usable only if reference ESS >= 5000) | same 56 sets | mean-over-streams |estimate - ref| / ref SD <= 0.10 for >= 95 % of (set, coordinate); SD ratio in [0.90, 1.10] for >= 95 % |
| V4 | decision sensitivity (D3): first pick of eig_CW and eig_CL across R = 3 SNIS streams (iteration 0); full 8-step eig_CW trajectory across the 3 streams | 12 conditions x seeds 5000–5002 | first-pick agreement (all 3 streams identical) >= 90 % of (condition, seed); median over (condition, seed) of the across-stream SD of AULC <= 1 % of that cell's mean AULC (= 0.2 x SESOI) |

If adaptive1 fails any of V1–V4, the evaluation is NOT run; the cause and alternatives are reported.
Reference-posterior limitation: the reference is itself importance sampling (not a grid / exact posterior);
exact posteriors are checked only on Gaussian toy problems in tests/test_v5_posterior.py.
