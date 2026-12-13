"""Read-only safety and audit scaffolding. There is deliberately NO motor-write path."""
from dataclasses import dataclass
from typing import Sequence

@dataclass(frozen=True)
class CandidateSafety:
    joint_id:int
    approved_min_tick:int
    approved_max_tick:int
    approved_max_delta_tick:int
    max_duration_s:float
    verified_hardware_mapping:bool
    mechanical_support_checked:bool
    emergency_stop_checked:bool


def verify_candidate(ticks:Sequence[float], duration_s:float, safety:CandidateSafety)->dict:
    if not (safety.verified_hardware_mapping and safety.mechanical_support_checked and safety.emergency_stop_checked):
        raise PermissionError('No hardware action permitted: safety checklist incomplete')
    if not ticks or not (0 < duration_s <= safety.max_duration_s):raise ValueError('duration or commands invalid')
    if min(ticks)<safety.approved_min_tick or max(ticks)>safety.approved_max_tick:
        raise ValueError('Command outside verified safety tick range')
    if max((abs(a-b) for a,b in zip(ticks[1:],ticks[:-1])),default=0)>safety.approved_max_delta_tick:
        raise ValueError('Command step exceeds approved delta')
    return {'approved_candidate_only':True,'motor_writes_enabled':False,'user_confirmation_required':True}
