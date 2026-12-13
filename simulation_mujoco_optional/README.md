# Optional abstract MuJoCo one-hinge example (NOT MAX-E1)

- Included as **source only**, not executed or measured in this package (MuJoCo was not installed in the local environment).
- Model is an abstract 1-DOF hinge with arbitrary mass, damping and gains; **not fitted to physical MAX-E1**.
- You can optionally run `py -m pip install mujoco` and `py simulation_mujoco_optional/run_abstract_1dof.py` on a supported machine.
- This does not implement RL, sim-to-real, the 12-axis humanoid, or safe physical commands.
- Its main purpose is to show a possible future path for integration without mixing evidence levels.
