# MuJoCo extension boundary

A full MAX-E1 URDF/MJCF and validated rigid-body/contact model are **not** available in this package. There is **no successful MuJoCo/MAX-E1 sim-to-real experiment**. The reproducible offline experiment in `run_synthetic.py` uses a deliberately simplified numerical first-order servo plant, not MuJoCo.

Optional future direction: independently model one actuated hinge in MuJoCo, characterize response with its built-in position servo, fit the same M1/M2 models and compare under identical commands. Only then start measuring MAX-E1 link geometry, inertia and parallel-leg kinematic constraints. Domain randomization and RL policies are **future work** and are not application evidence.
