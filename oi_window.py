"""Causal open-interest windows with explicit endpoint coverage."""
import math


def window_reading(samples, since_ms, until_ms, start_tolerance_ms=300_000, end_tolerance_ms=180_000):
    """Use samples at/before each endpoint, never future points or a shorter window.

    Historical seed may be sampled every five minutes. A baseline may precede
    the requested start by at most five minutes; the endpoint must be within
    three minutes. Report the actual timestamps so duration is inspectable.
    """
    result = {'change': None, 'start_ms': None, 'end_ms': None, 'reason': None}
    if until_ms <= since_ms:
        return dict(result, reason='invalid_window')
    points = {}
    for ts, value in samples:
        try:
            ts, value = float(ts), float(value)
            if math.isfinite(ts) and math.isfinite(value) and value > 0 and ts <= until_ms:
                points[ts] = value
        except (TypeError, ValueError, OverflowError):
            continue
    starts = [t for t in points if t <= since_ms]
    if not starts:
        return dict(result, reason='missing_baseline')
    start, end = max(starts), max(points)
    result.update(start_ms=start, end_ms=end)
    if since_ms-start > start_tolerance_ms:
        return dict(result, reason='stale_baseline')
    if until_ms-end > end_tolerance_ms:
        return dict(result, reason='stale_endpoint')
    if end <= start or end-start < until_ms-since_ms-end_tolerance_ms:
        return dict(result, reason='insufficient_duration')
    timestamps = sorted(t for t in points if start <= t <= end)
    if any(b-a > 360_000 for a, b in zip(timestamps, timestamps[1:])):
        return dict(result, reason='internal_gap')
    result['change'] = points[end]/points[start]-1
    return result
