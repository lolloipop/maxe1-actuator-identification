# MuJoCo execution status

- **Model supplied:** `hinge_servo_v2.xml` is an abstract 1-DoF single-link position-actuated MJCF model, not a MAX-E1 calibrated twin.
- **Script supplied:** `run_mujoco_v2.py` writes a goal / position / velocity CSV if `mujoco` is installed.
- **Validation performed in this environment:** Python source syntax via `compileall`; MJCF XML syntax via `xml.etree.ElementTree` only. MuJoCo runtime and physics response were **not** verified.
- **Reason:** `mujoco` not installed and package index inaccessible (2026-11-29).
- **To run on Windows:** `py -m pip install -r requirements-mujoco-optional.txt`, then `py simulation_mujoco_optional/run_mujoco_v2.py`.
- **Never claim:** this is measured robot data, a hardware-identified MAX-E1 twin, or policy transfer.

## Update 2026-12-12 (Claude Code, AI)
- MuJoCo 4.1.0 installed on the researcher's Windows PC (approved) and the runtime verified by running
  `p8_hinge_c4_mechanisms.py` (abstract hinge driven by the C4/R goal sequences). Still NOT a MAX-E1 twin; no sim-to-real.
