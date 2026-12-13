# hardware_write_approved/ — scripts that WRITE to the robot (kept apart from hardware_readonly/)

Each script here writes exactly what its docstring says, once, and only with an exact approval phrase.
Running a script requires the researcher's explicit approval for that single run.
Never added here: ID / baud / EEPROM writes, firmware, or task download.

| Script | Write | Status when written | Status as of 2026-12-13 |
|---|---|---|---|
| `maxe1_cm550_set_manage_mode.py` | CM-550 (ID 200) address 21 Mode Number := 2 (Manage), RAM, 1 byte | Approved 2026-12-11 (researcher chose option "A" in chat) | Run 2026-12-11 |
| `maxe1_gate2_single_joint.py` | Servo ID 1 only: 64 Torque Enable, 100 Goal PWM, 108 Profile Acceleration, 112 Profile Velocity, 116 Goal Position (RAM). Allow-list and bounds are enforced in `src/maxe1lab/gate2_control.py`. | Not approved, not run; each stage (G2-1/2/3) and each run needs its own approval phrase | **Run 2026-12-11** (hold, D0, C1, C2, C3 incl. excluded and re-recorded runs), each run approved individually |
| `maxe1_c4r_single_joint.py` | Same writes and limits as `maxe1_gate2_single_joint.py` (through `gate2_control.run`); command shapes from `src/maxe1lab/c4_commands.py` (pre-position to 1500 from below, then a C4 or R waveform). | Written 2026-12-11, not approved; each run needs `C4R-<COMMAND>-<S1/S2>-R<k>-ID1` | **Run 2026-12-12** (sessions S1 and S2, 36 attempts) after the researcher approved the day's plan in chat |
| `maxe1_axis3_single_joint.py` | Servo ID 3 (left shoulder) only: same addresses through `gate2_control.run`; limits in `src/maxe1lab/axis3_config.py` (Goal Position 2300..2950, Goal PWM 265, Profile Velocity 30). | Written 2026-12-12, not approved; each stage needs `AX3-<STAGE>-ID3`; plan `outputs/weekend_2026-12-12/05_AXIS3_SAFETY_PLAN_KR.md` | **Run 2026-12-12** (5 runs: hold, three 30-tick steps, mirrored R commands; exploratory) |
| `maxe1_p10_single_joint.py` | Servo ID 1 only: same addresses through `gate2_control.run`. Per condition only Goal PWM (A1: 25..265, never above 265) or Profile Velocity (V: 15/30/45, cap 60) differ, both through the SafeWriter; commands from `src/maxe1lab/p10_commands.py`. | Written 2026-12-12 | **NOT approved, NOT run.** Pre-registration drafts in `results/run_2026-12-12_p10_prereg/` are DRAFT, not frozen. Moved to future work. |

The run counts above come from the session logs and `results/final_2026-12-13/final_quantification.json` (81 torque-on attempts in total).
