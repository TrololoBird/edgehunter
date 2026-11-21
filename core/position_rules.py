"""Small deterministic rules retained for managing persisted positions."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional, Tuple


def in_session(ts_ms: int, session: Tuple[str, ...]) -> bool:
    """Return whether a timestamp falls inside any configured local-time window."""
    from zoneinfo import ZoneInfo

    local = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).astimezone(ZoneInfo(session[0]))
    current = local.hour * 60 + local.minute
    for start, end in zip(session[1::2], session[2::2]):
        lo = int(start[:2]) * 60 + int(start[3:])
        hi = int(end[:2]) * 60 + int(end[3:])
        if lo == hi or (lo <= current < hi if lo < hi else (current >= lo or current < hi)):
            return True
    return False


def parabolic_sar_step(sar: float, ep: float, af: float, direction: int, high: float, low: float,
                       step: float = 0.02, cap: float = 0.2, prev_high: Optional[float] = None,
                       prev_low: Optional[float] = None) -> Tuple[float, float, float, bool]:
    """Advance one closed bar of the existing position SAR stop; a touch stops before the next SAR is computed."""
    if (direction > 0 and low <= sar) or (direction < 0 and high >= sar):
        return sar, ep, af, True
    if (direction > 0 and high > ep) or (direction < 0 and low < ep):
        ep, af = (high if direction > 0 else low), min(cap, af + step)
    nxt = sar + af * (ep - sar)
    if direction > 0:
        nxt = min(nxt, low, prev_low) if prev_low is not None else min(nxt, low)
    else:
        nxt = max(nxt, high, prev_high) if prev_high is not None else max(nxt, high)
    return nxt, ep, af, False


def turtle_trail_level(daily: list, days: int, direction: int) -> Optional[float]:
    """Return the persisted position's daily exit channel from closed candles."""
    if days <= 0 or len(daily) < days:
        return None
    rows = daily[-days:]
    return min(c[3] for c in rows) if direction > 0 else max(c[2] for c in rows)
