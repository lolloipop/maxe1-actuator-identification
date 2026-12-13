# CHANGELOG 2026-12-11 (Claude Code, AI)

- ADD `hardware_readonly/maxe1_joint_finder_readonly.py`: Gate 1a joint finder.
  - Same READ-only instructions as the snapshot logger.
  - On-screen and bell alert when the logged axis moves (>= 20 ticks within 0.5 s).
  - Mid-run Torque Enable re-read every 20 blocks; stops on a non-zero value or after 3 consecutive failed reads.
  - Asks the operator for the joint name and stores it in `.summary.json`.
  - Output name `gate1a_jointfind_axis{ID}_…`. NOT YET RUN ON HARDWARE.
- ADD `src/maxe1lab/joint_finder.py` (MotionDetector, guarded_reader; no SDK import).
- ADD `tests/test_joint_finder.py` (13 tests). The fake dynamixel_sdk is a SYNTHETIC TEST FIXTURE written only to pytest tmp_path.
- UNCHANGED: `maxe1_snapshot_logger_readonly.py`, `data/real/`, `robot_source/`, and all v5 files. No v5 evaluation seeds were run.
- Full suite: 236 passed.
- Docs: `outputs/real_robot_2026-12-10_gate1a/02_JOINT_FINDER_AUTO_DETECT.md`.

## 2026-12-11 later: first Gate 1a attempt (REAL, run by the researcher)
- Controller state: Bypass Port = USB, Mode = IDLE, App connected = False.
- Joint finder: ID 1 gave "There is no status packet!", so the run correctly ABORTed. No CSV was created.
- The console transcript is saved at `outputs/real_robot_2026-12-10_gate1a/session_logs/`.
- H1 (Bypass Port = BLE) is weakened for this state: the bypass was USB and the servo still did not answer.
- ADD `hardware_readonly/maxe1_controller_power_readonly.py`: READ-only diagnosis of ID 200. It reads addresses 22 (Dxl Power Switch), 23 (Error Code), 39 (Num of Dxl), 89 (Voltage), 90 (Temperature), 20 and 21. The addresses come from the CM-550 e-Manual, fetched 2026-12-11.
- ADD 1 test. Full suite: 238 passed.
- 10:24 power diagnosis (REAL, READ only):
  - Dxl Power Switch = 1, Error Code = 0, Voltage = 0.0 V, Num of Dxl = 0.
  - Interpretation, not yet confirmed: there is no battery/SMPS input voltage, so the controller is running on USB power only and the servos are unpowered. That would explain why ID 1 does not answer.
  - The 2026-11-19 static log showed a servo voltage of 11.2 V.
- Researcher's visual check (REAL, no packets sent):
  - With USB connected, the CM-550 status LED blinks green.
  - It keeps blinking green when the robot POWER switch is OFF.
  - Conclusion: the controller is powered by USB alone. Battery/SMPS input is absent or depleted, which is consistent with Voltage = 0.0 V.
  - The green LED colour under USB power therefore does NOT indicate the battery level.
  - Next step: the researcher connects a charged battery or a 12 V SMPS, then re-runs the power diagnosis.
- 10:28 after external power was connected (REAL, READ only): Voltage = 11.1 V, Dxl Power Switch = 1, Error = 0, Mode = IDLE, Bypass = USB. The power-supply cause is resolved. Num of Dxl = 0 is probably a value that is only refreshed by a scan, and no scan was triggered.
- ~10:35 joint finder via .bat (REAL): ID 1 still answered 'There is no status packet!' at 11.1 V, so it ABORTed and no CSV was created. ADD hardware_readonly/maxe1_bus_scan_readonly.py (READ from ID 200 + unicast PING of IDs 1..30) and the launcher outputs/real_robot_2026-12-10_gate1a/run_bus_scan.bat.
- 10:37 bus scan (REAL): DXL baud raw 3 (= 1 Mbps per the e-Manual), Dxl Power 1, 11.0 V, Mode 0 (IDLE), Bypass 2 (USB). No servo answered a PING on IDs 1..30.
  - New hypothesis H4 (unverified): the CM-550 bridges USB to the servos only in Manage mode. Mode was IDLE today.
  - Supporting history: on 2026-11-19 the Python reads succeeded right after R+ Task / R+ Manager had connected. The e-Manual says those tools auto-switch the controller to Manage mode.
  - The mode during the 11-19 session was not recorded.
- 10:42 APPROVED WRITE (option A), run by Claude Code:
  - One write: ID 200 addr 21 := 2. Result: success, device error 0. Mode changed 0 -> 2. Bypass, Dxl Power and voltage were unchanged.
  - Scan right after the write: IDs 1..12 all answered PING, each with model 1090 and device error 0.
  - H4 is supported: in IDLE no servo answered, in Manage all 12 answered. Whether a power cycle returns the mode to IDLE has not been checked.
  - ADD `hardware_write_approved/` (README, mode script) and `tests/test_hardware_write_approved.py`. Full suite: 243 passed.
- After 10:42 (researcher report, REAL):
  - One beep, then the MODE LED turned red. This is consistent with Manage mode per the e-Manual.
  - Later, repeated beeping while the POWER/status LED alternated green/red. Claude advised power OFF and USB unplug.
  - Likely explanation, unverified: battery low-voltage alarm. The e-Manual status LED is green at 30-70% and red under 30% (low voltage alarm). The voltage read 11.0-11.1 V.
  - No joint motion has been reported so far; asked the researcher to confirm.
  - Next step: charge the battery or use a 12 V SMPS. Any repeat of the mode write needs a new approval.
- 11:00 second session (REAL, approved): After the power reconnect the mode was back to 0 (IDLE), so the RAM mode reverts on a power cycle. Voltage 11.4 V; Num of Dxl now 12. One write of addr 21 := 2 succeeded. IDs 1..12 answered PING. The researcher was then asked to run the joint finder.
- 11:00 joint finder (REAL; READ only; researcher moved the joint):
  - 1200/1200 ok. Torque 0 at start and end and at 60 mid-run checks.
  - ID 1 = right arm, raised backward (researcher), which gives a decreasing Present. Range 406 ticks.
  - Interval median 47 ms (CV 0.20). Rest noise SD 0.24 tick.
  - FINDING: Goal == Present at every sample with torque off, so the original QC fails 'goal_constant'.
- QC AMENDMENT (before the 20 s capture), in `src/maxe1lab/gate1a_qc.py`: new `amendment_2026_12_11` verdict replaces goal_constant with goal_mirrors_present_every_sample (+ clean mid-run torque checks when present). The original qc_pass is unchanged and still reported. Test added.
- ADD `outputs/real_robot_2026-12-10_gate1a/run_clean_record_id1_20s.bat` and `03_GATE1A_JOINTFIND_RESULT_2026-12-11.md`.
- Full suite: 244 passed.
- 11:09 20 s clean capture (REAL; READ only): 400/400 ok, torque 0/0, span 937 ticks (82 deg). Gate 1a NOT passed: max step 72 > 60 ticks (amended verdict). The original verdict also fails goal_constant. Criteria unchanged; a slower re-record is needed. Doc 04 added.
- 11:18 20 s clean capture #2 (REAL): 400/400, torque 0/0, max step 35, p99 46 deg/s, rest 6.5 s. Amended QC PASS; original QC fails only goal_constant. Gate 1a passed under the amended verdict; all attempts are reported. Doc 05 added.
- ADD outputs/real_robot_gate2_2026-12-11/01_GATE2_SAFETY_PLAN_DRAFT.md: DESIGN_ONLY draft safety plan for single-joint PC commands (ID 1). Uses 2XL430-W250 / CM-550 e-Manual facts fetched 2026-12-11 and Gate 1a measurements. Nothing was executed.
- G2-0 (DESIGN_ONLY, no robot): ADD src/maxe1lab/gate2_control.py, hardware_write_approved/maxe1_gate2_single_joint.py (requires per-stage approval phrase), hardware_readonly/maxe1_gate2_preflight_readonly.py, tests/test_gate2_control.py (18 tests, fake servo). The tests/test_hardware_write_approved.py expected file list was updated. Full suite 264 passed. Doc: outputs/real_robot_gate2_2026-12-11/02_G2-0_CODE_AND_TESTS.md
- 11:45 G2-pre attempt (REAL, READ only; mode write skipped because the mode was already 2): controller voltage 0.8 V, so the servos were unpowered (no reply). The preflight correctly FAILED and nothing was written. The researcher delegated the defaults ('나머지는 알아서'); no third-party review.
- G2-pre #2 (REAL, READ only): voltage 11.9 V; op mode 3; drive mode 0; HW error 0; torque 0; IDs 2-12 torque 0; Goal=Present=1938. FAIL only on start_leaves_room_for_plan (1938 is outside the 1150..1800 band). Nothing was written. The researcher will be asked to move the arm by hand to about 1500.
- G2-pre #3 (REAL, READ only): PASS for the hold plan. Present = Goal = 1245; 12.1 V; 30 C; all torque 0. Nothing was written.
- 12:03 G2-1 (REAL, explicitly approved, run by Claude Code): 6 writes, all ok, torque off confirmed. 100/100 samples. Present stayed at 1245 (no jump); PWM 0 and Load 0 throughout. Doc 03 added.
- G2-2 attempt 1 (approved): the preflight inside the script FAILED with start_leaves_room_for_plan (present 1919, was 1245 at the end of G2-1). Nothing was written. Asked the researcher whether the arm dropped after torque OFF or was moved by hand.
- 12:06 G2-2 (REAL, approved): after the arm was repositioned to 1264, three +-30-tick steps ran. 12 writes, 261/261 samples, torque off confirmed, no drop after torque off (1264). FIRST commanded-response data. Asymmetric steady-state error: -6..-7 ticks in the decreasing direction vs 0..-1 increasing. Doc 04 added.
- 13:51 G2-3 amplitude-60 batch (REAL, approved): step/sine/triangle/pulse, 4 runs. Each 84/84 samples, plan completed, torque off confirmed. Peak PWM <= 190. Temperature up to 34 C. The asymmetric undershoot in the decreasing direction is repeated. Doc 05 added (quality only; model fitting deferred until a real-data analysis pre-registration).
- 13:56-13:58 G2-3 amplitude 110+160 batch (REAL, approved): 8 runs, all completed, torque off confirmed, PWM <= 215, T <= 35 C. The full 12-command pool is now collected once. Present Velocity saturates at 30 = the configured Profile Velocity (known r ~ 469 tick/s). Doc 06 added.
- ADD the REAL-v1 pre-registration DRAFT (results/run_2026-12-11_real_prereg/) with data_manifest_C1.json (SHA-256 of 26 Gate 2 files). ADD real_trials.load_gate2_trial (u = commanded_goal_raw; pre-registered exclusions) + tests/test_real_gate2_loader.py (synthetic). Korean summary in outputs/real_robot_gate2_2026-12-11/07. No model has been fitted to real data. Full suite 269 passed.

## 14:20 — REAL-v1 pre-registration FROZEN (Claude Code, AI)
- New: `scripts/analyze_real_v1.py`. It covers R1 (M0/M1/M2 on C2, bootstrap, Wilcoxon zsplit, Holm), R2 (known rate 469 tick/s, band [375, 563]) and R3 (7 selectors × seeds 0–29 replay, AULC, SESOI 5 %, no p-values). It has three modes: `--freeze`, a real mode (hash-verified, runs once) and `--fixture-dir` (SYNTHETIC).
- New: `tests/test_analyze_real_v1.py` (4 tests, synthetic Gate 2 fixtures only). On M2-generated synthetic data the MAP rate came out at 468.8 against the true 469. This is a code check, not evidence about the robot.
- Full suite: **274 passed**.
- `results/run_2026-12-11_real_prereg/PREREGISTRATION_REAL_v1.md` (FROZEN) was created from the draft. The draft is unchanged. The status block, the §6 checklist and the new §7 (implementation details) differ.
- `prereg_hash_real_v1.json`: frozen_at_local 2026-12-11T14:20:18. It holds the hashes of the pre-registration, 7 code files, D0 (2 files) and C1 (24 files, CSV + summary). `verify()` passes.
- C2 collection order (`default_rng(20261211).permutation(12)`):
  1. pulse110
  2. pulse160
  3. sine160
  4. triangle160
  5. step60
  6. pulse60
  7. sine110
  8. sine60
  9. triangle110
  10. triangle60
  11. step160
  12. step110
- **No model has been fitted to any real trial.** No C2 run has been recorded. v5 files are untouched; no v5 evaluation seed was run.

## 14:3x — Disclosure found after freezing: C1 start positions (Claude Code, AI)
- The first measured position of each C1 run, read from the files (no fitting):

  | C1 runs | Start position (ticks) |
  |---|---|
  | amp 60 (4 runs) | 1265–1272 |
  | amp 110 and amp 160 (8 runs) | 1492–1513 |

- The frozen pre-registration says C2 is collected with "the same start window (arm near 1500)". For the amp-60 commands, C2 (near 1500) will therefore start about 230 ticks (about 20°) away from C1 (about 1270).
- The protocol is not changed. This difference is reported in the R1–R3 results as a limitation, and in the exploratory C1-vs-C2 repeatability comparison.

## 14:28–14:30 — C2 collection (REAL_HARDWARE_COMMANDED_SINGLE_JOINT)
- Approved by the researcher ("오키 시작해") and run by Claude Code.
- Pre-check (READ only) passed:
  - Manage mode, 12.4 V, 27 °C.
  - Present position 1458 (window for amplitude 160: [1310, 1640]).
- Collection followed the frozen order. 12 of 12 runs ended with `plan_completed`.

  | Measure | Result |
  |---|---|
  | Torque off confirmed | every run |
  | Valid samples | 84–85 of 84–85 per run (100 %) |
  | Start position | 1459–1489 |
  | Peak PWM | ≤ 250 (cap 265) |
  | Temperature | ≤ 30 °C |
  | Excluded or repeated runs | none |

- Files: `data/real/gate2_incoming/gate2_G2-3_*_20261211_1429xx–1430xx_*`.
- Log: `outputs/real_robot_gate2_2026-12-11/session_logs/2026-12-11_C2pre_CLAUDE_RUN.txt` and `..._C2_batch_CLAUDE_RUN_console.txt`.
- Then: the confirmatory analysis was started once (`scripts/analyze_real_v1.py`, real mode).

## 14:3x — First analysis call refused; Amendment 1 (before any real fit)
- `analyze_real_v1.py` (real mode) stopped while loading: "missing C1/C2 trials".
  - No model was fitted and no result folder was written.
  - Console log: `outputs/real_robot_gate2_2026-12-11/session_logs/2026-12-11_REAL_v1_analysis_console.txt`.
- Two runs had timer stalls with duplicate timestamps. Both are excluded by the frozen loader and by the pre-registered CV > 0.25 rule:

  | Set | Run | dt CV | Largest gap |
  |---|---|---|---|
  | C1 | pulse60 (13:52:03) | 0.35 | 0.141 s |
  | C2 | sine110 (14:29:47) | 0.54 | 0.266 s |

- `time.monotonic` resolution on this PC is 15.625 ms (GetTickCount64). All other 24 runs have CV ≤ 0.23.
- The freeze did not check that C1 loads. This was an oversight by Claude Code.
- `AMENDMENT_REAL_v1_01.md` and `prereg_amend1_real_v1.json` were frozen at 14:38:20. The document says "about 14:45"; the json time is authoritative.
  - The only change is the script's C1 re-record handling and attempt limits.
  - The frozen script copy is kept: `analyze_real_v1_AS_FROZEN_20261211T142018.py.txt`.
- Tests: 276 passed (2 new amendment tests on synthetic data).
- Pending, each with its own approval: C2 re-record of sine110 (arm near 1500) and C1 re-record of pulse60 (arm near 1270, saved under `c1_rerecord/`).

## 14:41 — C2 re-record of sine110 (once), approved ("응")
- A first launch from the wrong working folder failed before the port was opened. Nothing was sent.
- Pre-check (READ only) passed: present position 1488.
- Run `gate2_G2-3_sine_amp110_dir-1_axis1_20261211_144135`:

  | Measure | Result |
  |---|---|
  | Stop reason | `plan_completed` |
  | Samples | 84 of 84 |
  | Torque off | confirmed |
  | dt CV | 0.20 |
  | Start position | 1489 |
  | Loader | passes (load only, no fit) |

- Next: C1 re-record of pulse60 near 1270. The arm must be moved by hand, and the run needs separate approval.

## 14:43 — C1 re-record of pulse60 (once, Amendment 1), approved ("함" after the arm was moved)
- Pre-check (READ only) passed: present position 1285. The target was about 1270 (original 1272); the run was allowed only within [1210, 1340].
- Run `c1_rerecord/gate2_G2-3_pulse_amp60_dir-1_axis1_20261211_144347`:

  | Measure | Result |
  |---|---|
  | Stop reason | `plan_completed` |
  | Samples | 84 of 84 |
  | Torque off | confirmed |
  | dt CV | 0.20 |
  | Loader | passes |

- The confirmatory analysis was then started (run 2 of the script; run 1 stopped while loading, before any fit).

## 15:00:58 — REAL-v1 confirmatory analysis (run once) — results
- Output: `results/run_2026-12-11_real_v1/`. Summary: `outputs/real_robot_gate2_2026-12-11/09_REAL_v1_CONFIRMATORY_RESULT_2026-12-11.md`.
- **R1:** M2 better than M1 (−0.62°, CI [−0.88, −0.37], Holm p 0.00098, 12/12) and than M0 (−1.72°).
- **R2:** pass. MAP rate 468.8 tick/s against the known 469.
  - The value is a lattice point; the identical value in the synthetic fixture was checked and comes from the same deterministic lattice, not a data mix-up.
  - τ is at its lower bound of 0.02 s. σ̂ = 4.4 ticks.
- **R3:** EIG − max_step = practically worse (+0.059°). EIG − random = inconclusive. EIG − uncertainty = equivalent. uniform has the lowest AULC (descriptive only).

## 15:19 — REAL-v1 exploratory analyses (§5), labelled EXPLORATORY
- New files:
  - `src/maxe1lab/m2_asym.py` (M2a asymmetric deadzone, M2b deadzone + bias; reduces exactly to M2)
  - `tests/test_m2_asym.py` (3 tests, synthetic)
  - `scripts/explore_real_v1.py`
- Output: `results/run_2026-12-11_real_v1_exploratory/`. Summary: `outputs/real_robot_gate2_2026-12-11/10_REAL_v1_EXPLORATORY_RESULT_2026-12-11.md`.
- Findings:
  - Steady-state error after a downward move is +7–8 ticks; after an upward move it is about 0.
  - On C2, mean RMSE drops from 0.414° (M2) to 0.289° (M2a) and 0.272° (M2b); M2a and M2b are each lower in 12/12 trials. Post hoc.
  - The σ floor is inactive. Delay is 1 sample, clearly identified. τ is at its lower bound in every fit, so it is not identifiable.
  - Leave-one-family-out within C1 keeps the order M2a < M2 < M1 for all families.
  - C1-vs-C2 repeatability is 0.224°.
- Full test suite: **281 passed**.

## REAL-v2 pre-registration DRAFT (not frozen)
- `results/run_2026-12-11_real_v2_prereg/PREREGISTRATION_REAL_v2_DRAFT.md`. Korean summary: `outputs/real_robot_gate2_2026-12-11/11_REAL_PREREG_v2_DRAFT_요약.md`.
- Plan:
  - H1: M2b vs M2 on a new-session C3, trained on all 25 REAL-v1 trials.
  - H2: M2a vs M2.
  - H3: replicate the down/up asymmetry (> 3 ticks).
- No analysis script yet. No hardware action.

## REAL-v2 analysis code (not frozen) and report draft
- New:
  - `scripts/analyze_real_v2.py` (H1 M2b vs M2, H2 M2a vs M2, Holm over 2, 10 % practical bar, H3 asymmetry replication; `--freeze` loads all 25 training files first)
  - `tests/test_analyze_real_v2.py` (4 tests, synthetic only)
- Read-only check on real files (no fitting): the training-set selection returns 25 files and all of them load.
- C3 order (seed 202612112): triangle60, triangle110, pulse160, step160, sine160, pulse60, sine60, pulse110, triangle160, step60, step110, sine110.
- Report draft (Korean): `outputs/real_robot_gate2_2026-12-11/12_REAL_실측연구_보고서_초안_2026-12-11.md`.
- REAL-v2 is **not frozen**; it waits for the researcher's go-ahead.

## 15:36:57 — REAL-v2 pre-registration FROZEN
- The researcher accepted the draft ("ㅇㅇ동결헤").
- `PREREGISTRATION_REAL_v2.md` was created from the draft. The draft is unchanged; only the status block, the checklist and §8 differ.
- `prereg_hash_real_v2.json` holds the hashes of 1 pre-registration, 7 code files and 50 training files (25 CSV + 25 summary). All 25 training trials loaded before freezing. `verify()` passes.
- C3 has not been collected. No hardware action was taken.

## 15:4x — REAL-v2 C3 collection (REAL_HARDWARE_COMMANDED_SINGLE_JOINT)
- **Session:** the researcher cycled the robot power switch, which power-cycles the servos. USB stayed connected, so the controller stayed on: mode was still 2 and no mode write was needed.
  - Recorded the same day as REAL-v1. The pre-registration allows this ("different day if possible"); it is reported as a limitation.
- **Pre-check (READ only):** mode 2, 12.2 V, 24 °C, present position 1378.
- **Runs:** 12 of 12 `plan_completed`, torque off confirmed for each, and every file passed the loader immediately after its run.

  | Measure | Result |
  |---|---|
  | dt CV | 0.17–0.22 |
  | Peak PWM | ≤ 255 (cap 265) |
  | Temperature | ≤ 28 °C |
  | Start position | 1378–1396 |

- **Start-position difference:** inside every command's window, but about 100 ticks (about 9°) lower than in C2 (1459–1489). Reported as a limitation.
- **Files:** `data/real/gate2_incoming/c3/`.
- Then: the REAL-v2 analysis was started once.

## 15:48:39 — REAL-v2 confirmatory analysis (run once) — results
- Summary: `outputs/real_robot_gate2_2026-12-11/14_REAL_v2_CONFIRMATORY_RESULT_2026-12-11.md`.
- **H1** (M2b − M2): −0.096°, CI [−0.132, −0.060], Holm p 0.00098, 12/12, above the practical bar of 0.036° → **supported**.
- **H2** (M2a − M2): −0.093°, 11/12 → **supported**.
- **H3** (down − up): 7.4 ticks, CI [6.6, 8.2] > 3 → **replicated**.
- Limitations: same day (servo power cycle only); C3 started about 9° lower than C2; one joint.

## 16:0x — Verification, robustness review and offline selection design (researcher request; no hardware)
- `scripts/verify_real_integrity_v2.py` (read-only) → `results/run_real_v2_verification/`:
  - 39 files checked; the only failures are the 2 known excluded runs.
  - Leakage: none. Refitting on T alone reproduces M1/M2/M2a/M2b exactly.
  - C3 SHA-256 manifest recorded for the first time.
- `scripts/posthoc_real_v2_robustness.py` (POST-HOC, no new fits) → `results/run_real_v2_posthoc_robustness/`:
  - Family- and amplitude-cluster bootstrap: H1 interval stays below 0.
  - Repeatability: C1–C2 0.224°, C2–C3 0.235°, C1–C3 0.243°.
  - Down-offset vs position: r = 0.46 (n = 18).
  - C2 vs C3 improvement: same sign in 12/12 commands.
- Documents:
  - `outputs/real_robot_gate2_2026-12-11/15_원본검증_누수검사_강건성_보고서_2026-12-11.md`
  - `16_오프라인_실험선택_설계안_M2_vs_M2b_2026-12-11.md`
  - `17_PAPER_v0.4_REAL_결과반영_초안_2026-12-11.md` (paper v0.3 unchanged)
  - `results/run_real_sel_v1_prereg/PREREGISTRATION_REAL_SEL_v1_DRAFT.md` (not frozen, nothing run)
- No raw data or frozen analysis was modified. No hardware connection.

## 17:25 Submission manuscript v1.0 (Claude Code, AI)
- New folder `outputs/paper_submission_2026-12-11/`: PDF (11 pp., Edge headless), DOCX (Word COM), HTML source, 4 figures + data CSVs, 9 equation images, references.md, PRE_SUBMISSION_CHECK.md, build/verify scripts.
- Figures read existing result JSONs and REAL CSVs only; Fig. 1 predictions use parameters stored in `results/run_real_v2/real_v2_report.json` (no refit).
- Verification: 75/75 numbers in the PDF match result JSONs; no "49 runs"; refs [1]-[14] all cited; 78 raw Gate 2 files and 58 REAL-v2 frozen hashes unchanged.
- No code, raw data or frozen analysis modified; no hardware access.

## 17:50 Final review -> manuscript v1.1 (Claude Code, AI)
- v1.0 kept unchanged; new `MAXE1_paper_v1.1.{pdf,docx,html}` from `build/paper_src_v1.1.html`.
- Changes: D0 description corrected (three 30-tick down-and-back steps, read from raw CSV), ToddlerBot sentence aligned with PMLR abstract, AI/contribution paragraph without editorial brackets, all 14 references completed (authors/pages/DOIs; [7] Kang authors from arXiv API; unverified Holm issue removed), Appendix A on new page.
- Reference lookups (Crossref, arXiv, PMLR, RSS, OpenAlex, OpenLibrary, UW MINDS, ROBOTIS e-Manual) saved in `outputs/paper_submission_2026-12-11/build/refcheck/`.
- Re-verified: 75/75 numbers match result JSONs; refs 1-14 all cited; no "49". Remaining: author/affiliation placeholders (2), venue format unknown. Report: `FINAL_REVIEW_v1.1.md`.

## 17:48 Manuscript v1.1 FINAL (Claude Code, AI)
- Note: the previous entry's time label "17:50" should read ~17:35 (v1.1 files were written at 17:35).
- New `outputs/paper_submission_2026-12-11/MAXE1_paper_v1.1_FINAL.{pdf,docx,html}` (10 pp) from `build/paper_src_FINAL.html`; v1.0 and v1.1 PDF/DOCX unchanged.
- Author block filled with author-supplied details; AI/contribution paragraph removed at the author's request, section renamed "Data and Code Availability".
- Text: run-to-run variability no longer presented as a lower bound; start-position shift C2->C3 (63-111 ticks, 5.5-9.8 deg, mean 7.8 deg, from frozen posthoc `start_positions`) added to Discussion/Limitations/abstract; corrected 6.4 (offset correlates with commanded hold target position, not start position - matches frozen JSON key `down_offset_vs_target_position`); [12] unverified end page removed.
- Layout: margins/spacing tightened, Appendix A table column widths fixed, no forced page break; Fig. 4 floor label moved (`build/make_figures.py`, data unchanged).
- Verified: 75/75 numbers, refs 1-14 cited, no placeholders/AI text, raw-data hashes 78/78 and REAL-v2 frozen hashes 58/58 OK. Report: `FINAL_SUBMISSION_CHECK.md`.

## 18:11 IEEE two-column layout (Claude Code, AI)
- New `outputs/paper_submission_2026-12-11/MAXE1_paper_v1.1_IEEE.{pdf,html}` (US Letter, 2 x 3.5 in columns, 8 pp) built by `build/build_ieee.py` from `build/paper_src_FINAL.html`; text and numbers unchanged (layout only: Roman section numbers, TABLE I captions, appendix before references, Table V transposed).
- Column-width figures/equations in `figures/ieee/`, `figures/eq_ieee/` (same data; `build/make_figures_ieee.py`, `build/make_equations_ieee.py`).
- Verified 75/75 numbers, refs 1-14 cited, all fonts embedded (Type 3 "∈" fixed), all pages inspected. Page limit vs CFP unresolved (body ~6.5 pp).

## 18:23 IEEE Appendix A table re-layout (Claude Code, AI)
- `build/build_ieee.py` now generates a column-friendly Appendix A table (path line + indented function line, grouped result files, breaks only after "/"); same files/functions as the FINAL table (asserted at build). Removed `word-break: break-all` mid-word breaks.
- Checked: table width = column width (336 px), no cell overflow (DOM), no ink outside margins or in the column gap (pixels), 75/75 numbers, fonts Type0. A4 FINAL unchanged.

## 18:31 A4 FINAL Appendix A table re-layout (Claude Code, AI)
- Same table layout moved into `build/paper_src_FINAL.html` (shared by A4 and IEEE builds); `build_ieee.py` now only adds "/" break points; `build_paper.py` adds inline styles to this table so Word keeps the layout.
- `MAXE1_paper_v1.1_FINAL.{pdf,html,docx}` rebuilt: 11 pp (was 10; table now flows across pages with a repeated header). Text before the appendix unchanged; IEEE PDF text unchanged. 75/75 numbers; all appendix tokens present in PDF and DOCX. Previous files kept in `build/prev_FINAL_before_appx_relayout/`.

## Late evening: weekend plan, Phase 1 audit, C4/R design (Claude Code, AI). No hardware access.
- New `scripts/audit_p1_weekend.py` -> `results/run_p1_audit_2026-12-11/`: inventory (40 captures = 1 hold + 39 motion runs; 37 used; 2 excluded), sampling (PC clock quantised to 15.625 ms; servo clock median 50 ms), reproduction of all C3 numbers from stored parameters and by refit (exact), leakage checks, EXPLORATORY settled-only repeatability (0.07-0.09 deg vs 0.22-0.24 deg full trajectory) and time-base checks. An earlier same-day "noise floor 0.165 deg" estimate was withdrawn (invalid; see p1_audit.json `correction`).
- New `scripts/explore_mechanism_p5.py` -> `results/run_p5_explore_2026-12-11/` (EXPLORATORY): Present PWM = -5.000 x (q - u) at all 51 holds.
- New design, NOT run: `src/maxe1lab/c4_commands.py` (8 unseen C4 waveforms + 3 R repeats, offline safety checks), `hardware_write_approved/maxe1_c4r_single_joint.py` (same write path/limits as Gate 2, per-run approval phrase), `hardware_readonly/maxe1_latency_bench_readonly.py` (read-only, approval phrase), `scripts/analyze_c4r.py` (+ `--freeze`), `scripts/make_c4r_synthetic_fixture.py` (SYNTHETIC, refuses data/real), `results/run_2026-12-12_c4r_prereg/PREREGISTRATION_C4R_DRAFT.md` (DRAFT, not frozen).
- Tests: new `tests/test_c4r.py`; `tests/test_hardware_write_approved.py` list updated for the new (unapproved) write script. Full suite 357 passed before the last edits; affected tests 63 passed after.
- Frozen code, raw data and earlier results unchanged.
