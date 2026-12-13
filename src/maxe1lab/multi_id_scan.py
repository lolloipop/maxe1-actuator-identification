"""Offline logic for the READ-ONLY multi-ID joint scanner (Phase 4 joint mapping).

Written 2026-12-12 by Claude Code (AI).  No I/O here: the hardware script feeds samples in.
A servo counts as "moving" when its Present Position differs from its value about `lookback_s` earlier
by more than `threshold_ticks`.  Consecutive moving samples form an episode.
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field


@dataclass
class IdTrack:
    first: int | None = None
    lo: int | None = None
    hi: int | None = None
    history: deque = field(default_factory=deque)  # (t, position)
    moving: bool = False
    episodes: list = field(default_factory=list)   # [start_s, end_s, lo, hi]
    n_ok: int = 0
    n_fail: int = 0


class MultiIdMotion:
    def __init__(self, ids: list[int], threshold_ticks: int = 20, lookback_s: float = 1.0) -> None:
        if threshold_ticks < 1 or lookback_s <= 0:
            raise ValueError("bad detector settings")
        self.ids = list(ids)
        self.threshold = threshold_ticks
        self.lookback = lookback_s
        self.tracks = {i: IdTrack() for i in self.ids}

    def update(self, sid: int, t: float, pos: int | None) -> str | None:
        """Feed one sample; returns 'start' / 'end' when an episode starts or ends, else None."""
        tr = self.tracks[sid]
        if pos is None:
            tr.n_fail += 1
            return None
        tr.n_ok += 1
        if tr.first is None:
            tr.first = tr.lo = tr.hi = pos
        tr.lo, tr.hi = min(tr.lo, pos), max(tr.hi, pos)
        tr.history.append((t, pos))
        while tr.history and t - tr.history[0][0] > self.lookback:
            tr.history.popleft()
        span = max(p for _, p in tr.history) - min(p for _, p in tr.history)
        now_moving = span > self.threshold
        event = None
        if now_moving and not tr.moving:
            tr.episodes.append([t, t, pos, pos])
            event = "start"
        if tr.episodes and (now_moving or tr.moving):
            ep = tr.episodes[-1]
            if now_moving:
                ep[1], ep[2], ep[3] = t, min(ep[2], pos), max(ep[3], pos)
        if tr.moving and not now_moving:
            event = "end"
        tr.moving = now_moving
        return event

    def summary(self) -> dict:
        out = {}
        for sid, tr in self.tracks.items():
            out[str(sid)] = {
                "n_ok": tr.n_ok, "n_fail": tr.n_fail, "first_position": tr.first,
                "min": tr.lo, "max": tr.hi,
                "range_ticks": None if tr.lo is None else tr.hi - tr.lo,
                "episodes": [{"start_s": round(a, 2), "end_s": round(b, 2), "min": lo, "max": hi}
                             for a, b, lo, hi in tr.episodes],
            }
        order = sorted(((ep[0], sid) for sid, tr in self.tracks.items() for ep in tr.episodes))
        out["_motion_order"] = [{"start_s": round(t, 2), "id": sid} for t, sid in order]
        return out
