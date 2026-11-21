"""Small deterministic helpers used while restoring and managing legacy cards.

These functions do not generate setups or place orders. Candle rows are
``[open_time, open, high, low, close, ...]`` and must be closed bars.
"""
from __future__ import annotations

from typing import Iterable, Optional, Sequence


TF_MINUTES = {'1m': 1, '5m': 5, '15m': 15, '1h': 60, '4h': 240, '1d': 1440, '1w': 10080}


def _body(candle: Sequence[float]) -> tuple[float, float]:
    return min(float(candle[1]), float(candle[4])), max(float(candle[1]), float(candle[4]))


def full_body_beyond(candle: Sequence[float], level: float, direction: int) -> bool:
    """True when the *whole* candle body closed beyond ``level`` in ``direction``.

    A wick alone is intentionally not a break.  Requiring the open and close on the same side is the probe/PP
    distinction from the course and prevents one-minute spikes from invalidating a higher-timeframe level.
    """
    if direction not in (-1, 1) or level is None:
        return False
    lo, hi = _body(candle)
    return lo > float(level) if direction > 0 else hi < float(level)


def body_break_confirmed(candles: Sequence[Sequence[float]], level: float, direction: int,
                         confirmations: int = 2) -> bool:
    """Return whether the last ``confirmations`` closed bodies all broke ``level``."""
    n = max(2, int(confirmations or 2))
    if len(candles) < n:
        return False
    return all(full_body_beyond(c, level, direction) for c in candles[-n:])


def body_break_since(candles: Iterable[Sequence[float]], since_ms: int, level: float, direction: int,
                     confirmations: int = 2) -> Optional[float]:
    """First close time of a confirmed full-body break after ``since_ms``; ``None`` if not confirmed."""
    bars = [c for c in candles if int(c[0]) >= int(since_ms)]
    n = max(2, int(confirmations or 2))
    for i in range(n - 1, len(bars)):
        if all(full_body_beyond(c, level, direction) for c in bars[i - n + 1:i + 1]):
            return float(bars[i][0])
    return None


def classify_interaction(candles: Sequence[Sequence[float]], level: float, direction: int,
                         confirmations: int = 2) -> str:
    """Classify the latest level interaction as ``probe``, ``pp_break`` or ``none``.

    ``probe`` means a wick crossed the level but the next one or two closed bodies returned to the original side.  It is
    a valid level reaction, not an invalidation.  ``pp_break`` requires full-body acceptance for the configured count.
    """
    if body_break_confirmed(candles, level, direction, confirmations):
        return 'pp_break'
    if not candles:
        return 'none'
    # A long level is probed by a wick *below* support; a short level is probed by a wick *above* resistance.
    # The previous implementation inverted these sides and labelled ordinary continuation candles as probes.
    crossed = any((float(c[3]) < level if direction > 0 else float(c[2]) > level) for c in candles)
    returned = any((float(c[4]) >= level if direction > 0 else float(c[4]) <= level) for c in candles[-2:])
    return 'probe' if crossed and returned else 'none'


def trap_detected(candles: Sequence[Sequence[float]], entry_level: float, direction: int,
                  confirmations: int = 2) -> bool:
    """A confirmed full-body break against the position, used to arm a BE exit on the retest."""
    return body_break_confirmed(candles, entry_level, -int(direction), confirmations)


def target_timeframe_allowed(entry_tf: str, target_tf: str) -> bool:
    """A target may be on the entry timeframe or a higher one, never on an LTF."""
    e, t = TF_MINUTES.get(str(entry_tf), 0), TF_MINUTES.get(str(target_tf), 0)
    return bool(e and t and t >= e)
