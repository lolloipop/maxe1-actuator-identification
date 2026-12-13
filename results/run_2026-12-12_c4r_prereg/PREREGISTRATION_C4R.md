# Pre-registration C4/R (FROZEN): fixed models on unseen waveforms, and reproducibility across two sessions

- **Status: FROZEN** on 2026-12-12. Written by Claude Code (AI). The researcher accepted the draft unchanged in chat ("ㅇㅇ"). There was no third-party review.
  - `prereg_hash_c4r.json` holds the SHA-256 of this file, the code and the parameter source, and the freeze time.
  - Self-registered: there is no external timestamp.
  - The draft `PREREGISTRATION_C4R_DRAFT.md` is kept unchanged. This file differs from it only in the title and this status block.
  - No C4/R data existed at freezing (`data/real/c4r_incoming/` absent).
- **Data label:** REAL_HARDWARE_COMMANDED_SINGLE_JOINT.
  - MAX-E1, servo ID 1 (right shoulder), robot lying on its back.
  - Same limits as REAL-v1/v2: Goal PWM 265, Profile Velocity 30, Profile Acceleration 0.
  - Same write path: `gate2_control.run`.

## 0. What was seen before drafting
Everything from REAL-v1, REAL-v2 and the post-hoc analyses, plus the Phase 1 audit of 2026-12-11 (`results/run_p1_audit_2026-12-11/`). The audit includes three exploratory findings:

1. **Settled-segment repeatability:** on settled samples, recordings of the same command differ by 0.07–0.09°. Over the full trajectory the difference is 0.22–0.24°.
2. **PWM at standstill:** Present PWM equals −5 × (q − u) at every hold.
3. **Settling error vs target:** the downward settling error correlates with the target position (r = 0.53, 21 holds).

The C4 waveforms were designed knowing all of this. The models are not changed.

## 1. Models (no refitting)
- M1, M2, M2a and M2b use the parameters stored in `results/run_real_v2/real_v2_report.json`. These were fitted on the 25 REAL-v1 training trials and are hashed at freezing.
- Prediction: open-loop rollout over the whole recorded command sequence, starting from the first measured position. Model code is the frozen `models.py`, `m2_identification.py` and `m2_asym.py`.
- None of the C4/R data is used to fit or tune anything.

## 2. Commands (`src/maxe1lab/c4_commands.py`, hashed)
**Pre-positioning (identical for every run, fixed 4.3 s):**
1. Ramp from the start to 1450 in 1.0 s.
2. Hold 0.8 s.
3. Ramp up to HOME = 1500 in 0.5 s.
4. Hold 2.0 s.

HOME is always reached moving up. The start must lie in 1500 ± 40, set by hand with torque off. Then comes the waveform w(t) relative to HOME, then 1.0 s at HOME.

**Evaluated window:** t ≥ 4.3 s (waveform plus final hold).

**C4: 8 waveforms, none used in training**

| Name | Content | Why |
|---|---|---|
| stair_mixed | levels 0, 25, 50, 100, 50, 0, −50, −100, −50, 0 (1.2 s each) | steps of 25/50 in both directions; levels +50, 0 and −50 are each approached from both sides |
| small_steps | ±10, ±20, ±40 from 0 (1.0 s each) | amplitudes below the trained 60–160 (deadzone regime) |
| chirp | 80 ticks, 0.1 → 1.0 Hz over 10 s | frequencies above the trained 0.35–0.5 Hz |
| multisine | 0.15 + 0.4 + 0.85 Hz, peak 100, tapered | broadband input |
| ramps | 50, 200, 100, 400, 25 tick/s with holds | constant-velocity tracking below and near the rate limit |
| random_steps | 13 fixed irregular levels, holds 0.45–1.2 s | steps that do not settle |
| slow_sine | 100 ticks, 0.2 Hz | lower frequency than training |
| fast_sine | 40 ticks, 1.2 Hz | delay and lag at higher frequency |

**R: 3 commands identical to C3**
- The waveforms of `step_amp110_dir-1`, `sine_amp110_dir-1` and `pulse_amp60_dir-1`, after pre-positioning.
- Each is recorded 3 times per session.

**Offline checks**
`c4_commands.check_all()` passes at both edges of the start window:
- offset from the start ≤ 150 ticks (gate2 cap 160)
- absolute range 1390–1610, inside the 1211–1667 already visited on 2026-12-11
- command jumps ≤ 155 ticks (largest jump already run: 160)
- duration ≤ 18.3 s (cap 30 s)

## 3. Sessions and order
- **Sessions:**
  - S1 on 2026-12-12 and S2 on 2026-12-13, if possible.
  - Each session begins after a full power-off/on.
  - A read-only pre-check is followed by the CM-550 Manage-mode write only if it is needed, as on 2026-12-11.
- **Order:** fixed now, seeds 20261212 (S1) and 20261213 (S2) over the 17 runs. The repeat number is the order of appearance.
  - **S1:**
    1. R_step110 r1
    2. multisine
    3. small_steps
    4. R_step110 r2
    5. R_sine110 r1
    6. R_step110 r3
    7. R_sine110 r2
    8. fast_sine
    9. random_steps
    10. R_pulse60 r1
    11. ramps
    12. chirp
    13. R_pulse60 r2
    14. stair_mixed
    15. slow_sine
    16. R_pulse60 r3
    17. R_sine110 r3
  - **S2:**
    1. R_step110 r1
    2. stair_mixed
    3. R_sine110 r1
    4. slow_sine
    5. chirp
    6. fast_sine
    7. R_sine110 r2
    8. R_sine110 r3
    9. R_pulse60 r1
    10. R_step110 r2
    11. R_step110 r3
    12. ramps
    13. R_pulse60 r2
    14. small_steps
    15. R_pulse60 r3
    16. multisine
    17. random_steps
- **Recorded per run:**
  - start position (probe and run)
  - controller voltage (preflight)
  - servo voltage and temperature (every sample)
  - session, repeat and order
  - sampling intervals (PC clock and servo clock)
  - limits
- **Logger:** unchanged (`time.monotonic`, 50 ms target), so the data stay comparable with C1–C3. A faster logger is a separate, later study and is never mixed with this one.

## 4. Exclusions
- **Frozen rules of REAL-v1/v2:**
  - `stop_reason != plan_completed`
  - torque off not confirmed
  - valid samples < 95 %
  - dt CV > 0.25
  - time not strictly increasing
- **Start position** outside 1500 ± 40, or a change of more than 3 ticks between the read-only probe and the run.
- **Re-recording:** an excluded run is re-recorded once, under a new approval, in the same session. All attempts are reported, and the first valid recording is used.
- **Stopping:** a session stops if any run aborts for `hardware_alert`, `over_temperature`, `low_voltage`, `present_outside_band` or `tracking_error`.

## 5. Hypotheses and decision rules
**H1 (primary, C4): M2b predicts unseen waveforms better than M2.**
- Unit: the command. For each command, the RMSE on the evaluated window is averaged over its valid recordings (normally S1 and S2). This gives n = 8 paired differences M2b − M2.
- Report:
  - the mean
  - a bootstrap 95 % CI (10 000 resamples, seed 20261212)
  - a two-sided Wilcoxon signed-rank test (`zsplit`), with Holm correction over H1 and H2
- **Supported** if the mean < 0, the CI excludes 0 and p_Holm < 0.05.
- **Practical threshold:** the mean improvement is at least 10 % of M2's mean C4 RMSE. Otherwise the result is labelled "statistically supported, below practical threshold".
- **Not evaluable** if fewer than 6 commands have a valid recording.

**H2 (secondary, C4): M2a vs M2.** Same rules.

**H3 (C4): the asymmetry replicates on unseen waveforms.**
- Settling error q − u at the end of every hold of at least 0.6 s that starts inside the evaluated window. Measured as mean(after down) − mean(after up).
- The bootstrap resamples recordings, not individual holds.
- **Replicated** if the CI lower bound is above 3 ticks.

**R1 (reproducibility, R set): the M2b improvement is reproduced in both sessions.**
- **Per recording:** d = RMSE(M2b) − RMSE(M2) on the window.
- **Reproduced** if the mean d < 0 in each session and d < 0 in at least 80 % of the R recordings.
- **Reported alongside:**
  - the session means, their difference and the SD of d between repeats
  - effect size = mean d / SD between repeats
  - the repeat RMSE between recordings, within and between sessions, both full-window and settled-only
  - the model RMSE compared with the settled-only spread

**Descriptive context:** C4 RMSE vs C3 RMSE per model, per waveform, MAE, max |error|. RMSE values over different waveform sets are not directly comparable, so no rule is attached.

## 6. Exploratory (labelled; cannot support claims)
- **Level decomposition** for stair_mixed levels +50, 0 and −50:
  - mean of e_down and e_up (a direction-independent part)
  - half-difference (a direction-dependent part)
  - its dependence on the level
- Settled-only model errors.
- Servo-clock vs PC-clock time base.
- Present PWM and temperature over the session.

## 7. Not claimed under any outcome
- The physical cause of the asymmetry (gravity, friction, backlash, controller).
- Generality to other joints, postures, limits or robots.
- Anything about uncertainty-aware experiment selection, recalibration or sim-to-real.

## 8. Physical actions this plan needs (each approved separately at the time)
1. Power on and a read-only pre-check.
2. The Manage-mode write, if needed.
3. 17 runs per session (34 in total), each with its own phrase `C4R-<COMMAND>-<S1|S2>-R<k>-ID1`, plus at most one re-record per excluded run.
