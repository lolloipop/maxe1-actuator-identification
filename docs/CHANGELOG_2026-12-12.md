# CHANGELOG 2026-12-12

## 00:04 C4/R pre-registration frozen (Claude Code, AI)
- Researcher accepted `results/run_2026-12-12_c4r_prereg/PREREGISTRATION_C4R_DRAFT.md` unchanged in chat ("ㅇㅇ").
- Saved as `PREREGISTRATION_C4R.md` (title and status block changed; body identical to the draft, checked with diff).
- `py scripts/analyze_c4r.py --freeze` -> `prereg_hash_c4r.json` (frozen_at_local 2026-12-12T00:04:01; prereg 1, code 8, params 1); `verify()` passes.
- No C4/R data existed at freezing. No hardware access.

## 01:05-02:05 C4/R sessions S1 and S2 recorded, frozen analysis run once (Claude Code, AI; researcher present)
- Researcher approvals in chat: read-only preflight ("ㅇㅇ"), CM-550 Manage-mode write ("ㅇㅇ"), then the whole day's plan
  ("오늘 모든 계획을 다 할거야"): 34 pre-registered runs on ID 1 + at most one re-record per excluded run, the S2 Manage-mode
  write, read-only checks. Driving any other joint was explicitly NOT included.
- 01:07:21 CM-550 ID 200 addr 21 := 2 (Manage), RAM. Preflight then 13/13 except start position (1869).
- Read-only position monitor (`maxe1_snapshot_logger_readonly.py`, torque 0 at start/end) while the researcher moved the arm by
  hand; captures saved in the session scratchpad, NOT under data/real (not experiment data). Range seen by hand: 743-1936.
- New `scripts/run_c4r_session.py`: sequencer for the frozen order; 30 s rest; stops on any non-completed run or unconfirmed
  torque-off; re-records an excluded run once. Calls only `maxe1_c4r_single_joint.py` (unchanged).
- S1 01:13-01:40: 19 attempts, 17 valid; small_steps and fast_sine excluded (PC time not strictly increasing), each re-recorded
  once, valid. S2 01:47-02:00 (same day; prereg said "12/13 if possible"): 17/17 valid. 0 aborts, torque-off confirmed every run,
  temperature 32-37 C, controller voltage 12.1 -> 11.6 V.
- Between sessions: servo power-cycle confirmed (Goal reset 1500 -> 1546 = Present); CM-550 mode stayed 2 (presumably USB-powered;
  unverified). Arm moved by hand 1546 -> 1480 before S2.
- `py scripts/analyze_c4r.py` run once -> `results/run_c4r/c4r_report.json`: H1 supported, H2 supported, H3 replicated,
  R1 reproduced. Korean summary: `outputs/weekend_2026-12-12/03_C4R_RESULTS_KR.md`.
- No frozen file modified.

## 02:05-02:15 Phase 6 and Phase 4 read-only steps (Claude Code, AI)
- 02:05 `hardware_readonly/maxe1_latency_bench_readonly.py` (READ only, torque 0) -> `data/real/latency_bench/latency_20261212_020606_REAL_HARDWARE_READONLY.json`:
  31-byte block read round trip mean 3.00 ms (p95 3.88), 4-byte position read 2.22 ms, 0/300 failures; paced 50 Hz read loop
  held (interval SD 0.67 ms sleep / 0.18 ms sleep+spin). The earlier 57600-bps wire-time estimate (9.72 ms per block read)
  does NOT match; reason not established. Goal-write timing not measured (needs torque on).
- 02:06 `maxe1_joint_finder_readonly.py --id 2` (90 s, READ only): ID 2 did not move (1808 throughout); no joint label entered.
- New `src/maxe1lab/multi_id_scan.py`, `hardware_readonly/maxe1_multi_id_scan_readonly.py` (READ only: addr 64 and 132 of IDs
  2-12), `tests/test_multi_id_scan.py` (7 tests; static no-write guard also covers the new file). 115 related tests passed.
- 02:09 multi-ID scan 150 s: 11 IDs read, 0 failures, torque 0 at start/end and 5598 mid-run checks; no ID moved
  (range 0-1 tick). Joint mapping NOT done.
- New `scripts/explore_adaptation_p7.py` (EXPLORATORY_POSTHOC, after the confirmatory run).

## 02:30-03:00 Phase 4 scan, MuJoCo install, Phase 7 and Phase 8 (Claude Code, AI)
- Researcher approved ("ㅇㅇ") pip install of mujoco/imageio and a new scanner window.
- 02:30 multi-ID scan 180 s (READ only, torque 0 throughout, 6696 checks, 0 failures): ID 3 moved 2162-3519
  repeatedly; ID 4 moved 1828-2022 three times; IDs 5, 7 moved 12 ticks; others still. Joint name of ID 3: awaiting researcher.
- `py -m pip install "mujoco>=3.2,<5" "imageio>=2.30,<3"` -> mujoco 4.1.0 (plus glfw, pyopengl, websockets, mujoco-studio*).
- Phase 7 `scripts/explore_adaptation_p7.py` -> `results/run_p7_explore_2026-12-12/p7_adaptation.json` (EXPLORATORY_POSTHOC).
- Phase 8 `simulation_mujoco_optional/p8_hinge_c4_mechanisms.py` -> `results/run_p8_mujoco_2026-12-12/p8_mechanisms.json`
  (MUJOCO_ENGINE_ABSTRACT_NOT_MAXE1). Friction variant needed solreffriction 0.001 (default: zero settling error);
  sensitivity reported.
- Korean summary: `outputs/weekend_2026-12-12/04_P4_P6_P7_P8_RESULTS_KR.md`.

## 03:00-03:20 ID 3 identified; ID 3 drive code written, NOT run (Claude Code, AI)
- Researcher: ID 3 = left shoulder, forward/backward ("어깨: 팔을 앞뒤로"), moved "뒤쪽으로" -> backward taken as +ticks
  (scan 2162 -> 3519); UNVERIFIED sign.
- New `src/maxe1lab/axis3_config.py` (Gate2ConfigAxis3 subclass with ID-3 validation; frozen gate2_control.py untouched),
  `hardware_write_approved/maxe1_axis3_single_joint.py` (phrase `AX3-<STAGE>-ID3`), `tests/test_axis3.py` (35 passed),
  plan `outputs/weekend_2026-12-12/05_AXIS3_SAFETY_PLAN_KR.md`.
- `tests/test_hardware_write_approved.py` expected list now includes the new script (deliberate change; review).
- Related suites: 218 passed. Dry-run of all five ID 3 stages from 2600: pass.

## 03:13-03:30 ID 3 stages 0-3 run (researcher approved stages 0-2, then 3) (Claude Code, AI)
- Stage 0 read-only guide (ID 3, target 2560-2640): placed at 2630, stayed 68 s. Capture in scratchpad (not data/real).
- `data/real/axis3_incoming/`: A3_hold5 (03:15, PWM 0, no drift), A3_step30 (03:16; +30 commanded, +21 reached, PWM 45;
  researcher visually confirmed BACKWARD), A3_R_step110 / A3_R_sine110 / A3_R_pulse60 (03:17-03:21). 0 aborts; torque-off
  confirmed each run; 33-35 C; range 2518-2730.
- New `scripts/run_axis3_stage.py` (30 s rest + one stage) and `scripts/explore_axis3_p4.py` ->
  `results/run_p4_axis3_explore_2026-12-12/p4_axis3.json` (EXPLORATORY). A3_hold5 excluded by the frozen loader rule
  (PC time repeat). Mirrored view: M2b 0.270 deg vs M2 0.459 deg (4 recordings); raw view M2b 0.708 deg. Backward shortfall
  9.2 ticks (n 5), forward -1.0 (n 5).

## 03:30-04:00 Paper v1.2 built from today's results (researcher asked "반영해줘") (Claude Code, AI)
- Outside research_repo: `outputs/paper_submission_2026-12-11/build/make_v1_2.py` -> `MAXE1_paper_v1.2.{pdf,docx,html}`
  (13 pp; verify_submission 154/154 numbers). v1.1 FINAL and IEEE files unchanged. `verify_submission.py` gained a v1.2 block.
- Numbers read from `results/run_c4r/c4r_report.json`, `results/run_p4_axis3_explore_2026-12-12/p4_axis3.json`,
  `results/run_p7_explore_2026-12-12/p7_adaptation.json`, `results/run_p8_mujoco_2026-12-12/p8_mechanisms.json`.
  No file in research_repo was changed by this step.
- 04:20 IEEE two-column v1.2 (`MAXE1_paper_v1.2_IEEE.{pdf,html}`, 10 pp, 154/154) after researcher approval;
  `build_ieee.py` got layout-only changes, and it still regenerates the v1.1 IEEE HTML byte-identically.

## 04:30-05:30 Phase 9 offline analysis and next-study plan (researcher asked for prioritised hardware studies) (Claude Code, AI)
- New `src/maxe1lab/compensation.py` (offline feed-forward: static bias, direction FF, preview, model inversion, tracking
  and safety metrics) + `tests/test_compensation.py` (6 passed; one expectation corrected from "halve" to "reduce" after
  the first run showed steps cannot be halved under the rate limit). Full suite: 416 passed.
- New `scripts/explore_physical_p9.py` -> `results/run_p9_offline_2026-12-12/p9_offline.json` (EXPLORATORY_POSTHOC, no new
  data): load/friction decomposition under a working P-controller model (ID1 all: G/Kp 4.48 [4.29, 4.69], F/Kp 3.85
  [3.65, 4.03] ticks), sign of the inferred load conflicts with gravity in the supine posture unless the arm touches the
  table or is past vertical -> zero-risk photo check proposed first; weak position dependence; measured C4 tracking RMSE
  1.48 deg vs 0.64 deg after a 0.118 s time shift (counterfactual); hold counterfactual direction FF 4.46 -> 1.02 ticks;
  model-plant simulation; sine gain/lag; dataset tally (71 ID1 recordings, 11,426 samples, 567.7 s).
- Frozen-file hashes checked unchanged after the run. No hardware access.
- Docs: `outputs/weekend_2026-12-12/06_PHYSICAL_AI_RESEARCH_PLAN_KR.md`, `07_AI_DISCLOSURE_DRAFT_KR.md` (IEEE policy text
  checked on the IEEE Author Center pages; disclosure not yet in the paper, awaiting researcher confirmation).
- 05:40 Researcher check (photos + answer, no motor activity): robot supine, both arms point toward the feet raised roughly
  20-30 deg off the table (photo estimate), no contact with table or torso; the direction called "backward" in the data
  (ID1 -ticks, ID3 +ticks) RAISES the arm against gravity. The `A_sign_note` in p9_offline.json (written before this check)
  is therefore superseded: the inferred load opposes raising, the sign expected for gravity. Exploratory: the
  position slopes of both directions are equal (+0.235 / +0.230 ticks per 100 ticks), matching a cos-gravity model at
  about 20 deg elevation at 1500 ticks. Not a causal test. Paper wording "backward/forward" to be revised to
  raising/lowering in v1.3. Plan 06 updated (sections 1.2, A2).

## Afternoon: P10 offline implementation (mechanism A1/A2/M/V + compensation B); researcher agreed to add M and V ("ㅇㅋ") (Claude Code, AI)
No hardware access. No P10 data exist. Nothing frozen. Frozen files unchanged (hash walk over all prereg_hash files:
only the known, documented differences -- REAL-v1 Amendment 1 and the v5 DRAFT -- none from this session).
- New (DESIGN_ONLY): `src/maxe1lab/p10_commands.py`, `hardware_write_approved/maxe1_p10_single_joint.py`,
  `scripts/run_p10_session.py`, `src/maxe1lab/p10_analysis.py`, `scripts/analyze_p10_b.py`, `scripts/analyze_p10_mech.py`.
- New (SYNTHETIC): `src/maxe1lab/p10_fixture.py` (H_GF plant behind a fake bus, run through the frozen
  `gate2_control.run`; refuses data/real), `scripts/simulate_p10_power.py` -> `results/p10_power_synthetic_2026-12-12/`.
- New tests: `tests/test_p10.py` (30). Edited existing files (review please): `tests/test_hardware_write_approved.py`
  (expected list + one test for the P10 runner), `hardware_write_approved/README.md` (one row),
  `src/maxe1lab/compensation.py` (my file from 05:00: `hold_end`, `tracking_metrics(end_guard_s=0.0)` default keeps the
  old behaviour).
- Pre-registration DRAFTS (internal self-registration, not frozen): `results/run_2026-12-12_p10_prereg/
  PREREGISTRATION_P10_B.md`, `PREREGISTRATION_P10_MECH.md`.
- Design defects found by the synthetic end-to-end runs and fixed before any approval:
  1. A1: at low Goal PWM the raising part of the pre-positioning stalls, so a start below HOME never reached HOME ->
     A1 start range 1460..1500 (at/above HOME), waveform lowers first, only moves with >= 15 ticks to go are counted.
  2. A1: near the threshold the outcome varies move to move -> threshold = where the completed fraction reaches 0.5;
     5 cycles instead of 3.
  3. A2: 4 runs could not resolve the predicted G change (integer ticks, hold scatter) -> 12 runs, ascending and
     descending level orders balanced, primary test G(hi) - G(lo) per recording (Welch).
  4. M: 6 runs gave too wide a CI for "F unchanged" -> 12 runs (ABCCBA twice).
  5. A2_hi start window 1620+-30 would be refused by gate2 preflight at 1650 -> +-25; `check()` now tests this rule.
  6. Analysis target: gate2 applies the plan to its own start read, the plan is built from the probe -> levels shift
     by (start - probe) (0 in 40 of 41 real runs so far); `target_of` now includes it.
  7. Hold error of previewed commands was read after the next move had begun (B2 looked 7 ticks WORSE than B0 on the
     synthetic plant) -> every hold is evaluated >= 0.12 s before its last sample, all conditions alike.
  8. `analyze_p10_b.py` H3 used a wrong key (crash) -> fixed.
- p9 C(ii) (exploratory, already recorded) used the last hold sample for previewed commands; its preview hold values
  equal the raw ones (3.222 vs 3.223 ticks), so no material effect is visible. p9 JSON not edited.
- 16:49 Synthetic design check (20 replicates; hand-chosen plant; not robot data): A1 all 1.00; A2 H-A2b 0.75 at 0.25 per
  100 ticks, 1.00 at 0.40, 0.00 under the null; H-A2a 0.00 when F has a slope; M H-M1 0.95-1.00, null 0.10 (2/20).
  "F unchanged with mass" (H-M2) was met in only 45-70 % of replicates where F did not change -> demoted to a reported
  estimate in the draft and in `analyze_p10_mech.py` before any approval. Full suite: 454 passed (before this edit).

## Evening: P10 pre-freeze review (revision 2 of both drafts; still DRAFT, NOT FROZEN; no hardware)
Requested by the researcher: B ablation, >= 1000-replicate design check with nuisance variation and competing plants,
phenomenological naming, safety review of low PWM / unverified range / added mass, statistics rules, priority P0-P5.
- B redesigned as a 2x2 factorial B0 / BP (planned-trajectory preview) / BD (M2b direction offsets) / BPD; B3 dropped.
  Primary P1, P2 = BPD - BP (RMSE per target; hold error per step-target x session cluster), Holm over 2; secondary
  S1-S4 (Holm over 4); non-inferiority N1-N4 (max error, overshoot, margin 2 ticks); sensitivity windows and hold
  guards with a robustness flag; 8 targets (B_steps2, B_mixed new), 64 runs, block-balanced Latin square.
  `analyze_p10_b.py` rewritten; adds per-target P2 means (sessions of one target are not independent).
- MECH: G/F renamed c/h (phenomenological, from encoder error); competing-mechanism table; A1 two sessions (S2
  reversed), H-A1b/H-A1c primary, H-A1a secondary; A1 stopped runs are counted (moves finished before the stop),
  the move in progress is listed, all-attempts sensitivity (`study_a1(used, stopped)`); per-recording completed
  fractions (moves of one run are correlated). `load_stopped` records repeat/condition/stamp; holds carry start_s/end_s.
- A2 (range to 1745, beyond the visited 1667) and M (added load) set ON HOLD pending physical checks listed in the
  draft (MECH §9.3, §9.4) and explicit approval.
- New synthetic simulator `src/maxe1lab/p10_fastsim.py` (vectorised over replicates; competing mechanisms; gate2 loop
  emulation); `p10_fixture.PlantBus` uses its force law. Default sampling jitter SD 9 ms (real C4R dt CV median 0.19).
  Fix found by the new agreement test: fast-sim times are now rounded to 4 decimals as gate2 writes `elapsed_s`
  (unrounded cumulative sums put samples just past a target jump; RMSE 0.45 vs 0.32 deg on a jitter-free run).
  The 1000-replicate run had already started with the unrounded version; every scenario has jitter > 0, so a sample
  exactly at a jump has probability ~0 and the results are not affected (stated, not re-run).
- `scripts/simulate_p10_power.py` v2: 34 scenarios with the expected correct decision, 1000 replicates each ->
  `results/p10_power_synthetic_2026-12-12/p10_power_v2.json` (v1, 20 replicates, kept).
- `tests/test_p10.py` rewritten for the new design (new: metric against r not u, known offset / hysteresis / delay,
  hold guard, Latin-square balance, A1 S2 reversal, fast-sim vs gate2-fixture agreement, dt-CV flag, A1 stopped-run
  rule). Runner docstring example `--comp B2` -> `BD`. Fixture docstring updated.
- Plan 06 §0.2 added.
- 12-12 23:51 1000-replicate run finished (34 scenarios). Two design defects it exposed, fixed before approval:
  1. One re-record left 20 % of the noisy B replicates "incomplete" (sampling irregularity alone; 4 of 81 real gate2
     runs have dt CV > 0.25) -> up to 3 re-records for measurement-quality exclusions (`run_p10_session.MAX_REREC`,
     `p10_fastsim.simulate_study(max_rerecords)`, `simulate_p10_power.py --max-rerecords`); safety stops unchanged
     (the runner stops; the researcher re-records once). Rerun of the 5 "+nuisance" scenarios ->
     `p10_power_v2_rerecord3.json` (B incomplete 0.20 -> 0.001).
  2. H-V1 used the largest two-sample slope: biased by read noise, correct in 68 % of noisy replicates -> OLS slope over
     10-90 % of each move (`p10_analysis.move_rate`; the old value is kept as a description). V rerun ->
     `p10_power_v2_V_moverate.json` (0.994).
  Power tables and a pre-data "reading" written into both drafts (MECH §8, B §9). Notable: A1 cannot separate gravity /
  torque offset / direction-dependent friction (>= 0.996 alike); A2 at 20 deg with nuisance 0.58; B N1 (max error
  BPD - BP) non-inferior in only 0.31-0.60 even on the model plant (offset switching at reversals).
- New tests: session re-record / stop behaviour, `move_rate` on a known speed. Frozen-hash check: unchanged except
  the known REAL-v1 Amendment 1 (12-11 14:32) and v5 DRAFT (12-10) files.
