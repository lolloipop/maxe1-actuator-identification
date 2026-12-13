# Amendment 1 to PREREGISTRATION_REAL_v1 (frozen 2026-12-11 14:20:18)

- Written: 2026-12-11, about 14:45, by Claude Code (AI). Self-registered; there is no external timestamp.
- **When:** after C2 collection and **before any model was fitted to real data**.
- **What has been computed so far:** the first analysis call stopped while loading files, before any fit, and wrote no result folder. Only the following were computed from the files: per-file sampling statistics (dt CV, max dt, duplicate timestamps) and start/end positions.

## Trigger
The first real-mode run of `scripts/analyze_real_v1.py` refused to start: "missing C1/C2 trials". Two runs fail the frozen loader:

| Set | Run | Loader message | dt CV | Largest gap |
|---|---|---|---|---|
| C1 | `pulse_amp60_dir-1`, 13:52:03 | "time not strictly increasing" | 0.35 | 0.141 s |
| C2 | `sine_amp110_dir-1`, 14:29:47 | "time not strictly increasing" | 0.54 | 0.266 s |

- Under the pre-registered rule (sampling CV > 0.25) both runs are excluded anyway.
- Cause:
  - The PC loop stalled for 0.14 s and 0.27 s, and the next samples were logged in quick succession.
  - The logger's `time.monotonic()` has about 15.6 ms resolution on this PC, so those samples got identical timestamps.
  - All 24 other C1/C2 runs have CV ≤ 0.23 and no duplicate timestamps.
- The C1 exclusion was not caught at freezing: the freeze checked hashes and counts, not loadability. **This is an oversight by Claude Code.**

## Change
Pre-registered rule (§1): "An excluded run is re-recorded **once** under a new approval, and all attempts are reported."

**C2 sine 110**
- The frozen script already handles this case: it uses the first non-excluded C2 run recorded after freezing.
- No change is needed. It is re-recorded once, with the arm near 1500 as in the other C2 runs.

**C1 pulse 60**
- The frozen script reads C1 only from the 12 hashed files, so it could not apply the rule. Amendment 1 changes `scripts/analyze_real_v1.py` only, as follows:
  1. A C1 re-record is stored in `data/real/gate2_incoming/c1_rerecord/`. It is never visible to the C2 search, which is a non-recursive glob of the top folder.
  2. For each command, C1 uses the frozen file if it passes the loader; otherwise it uses the re-record.
  3. `check_attempts` refuses to run if:
     - any C1 command other than an excluded one is re-recorded;
     - any command is re-recorded more than once;
     - any C2 command has more than 2 attempts.
  4. The report includes `c1_log` (all C1 attempts) as well as `c2_log`.
  5. `verify()` accepts exactly one changed script hash. That hash is recorded in `prereg_amend1_real_v1.json`, together with this document's hash and the frozen hash it replaces.
- **The re-record targets the excluded run's condition:** start near 1270 (the original 1272; the other C1 amp-60 runs started at 1265–1272). The arm is placed by hand, so the start is approximate; the actual start position is reported.

## Unchanged
- Every hypothesis, metric, decision rule, seed, the SESOI, the exclusion criteria and the learner/selector code.
- The C2 order and all other data.
- The frozen script is kept as `analyze_real_v1_AS_FROZEN_20261211T142018.py.txt` (SHA-256 identical to the frozen hash).

## Consequences to report with the results
- The C1 pulse-60 trial was recorded about one hour after the other C1 runs and after the C2 runs.
- The C1–C2 start-position difference for amplitude 60 (about 1270 vs about 1480) remains, as disclosed in the CHANGELOG.
- **Logger finding (not changed now, to keep the recording procedure identical):** a timer stall can produce duplicate timestamps. A future logger should use `time.perf_counter()`.
