"""
A coin's market structure for the strategies, rebuilt after every closed 15m candle in the maps worker PROCESS
(pure Python: in threads it held the GIL and stalled the event loop):

- the level map (zones.build_raw on the 15m candles and the coin's 1h history) merged into zones;
- resting-stop pools of the higher timeframes with the time each formed: intact 1h swings, equal highs / lows,
  previous day / week, the day's extremes, the last completed sessions - minus those price traded through since;
- the coin's own 1h trend (close vs EMA and its slope) and its volatility state (last hour's ATR vs ATR14);
"""
import logging
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from config import CONFIG
from zones import HOUR_MS, RawLevel, Zone, build_raw, day_levels, equal_pools, equal_tolerance, merge, round_levels, swings

QUARTER_MS = 900_000
Pool = Tuple[float, int, str, int]          # (price, side +1 high / -1 low, label, formed at ms)


@dataclass
class Context:
    atr: float                               # ATR14 of the 15m candles
    recent_atr: float                        # ATR of the last recent_atr_candles 15m candles
    cut_ms: int                              # close time of the last closed 15m candle
    zones: List[Zone]                        # merged level map
    pools: List[Pool]                        # higher-timeframe resting-stop pools (as of the last candle's close)
    trend: int                               # the coin's 1h trend: +1 up, -1 down, 0 none
    tail: List[List[float]] = field(default_factory=list)   # the last 24 closed 15m candles

    @property
    def vol_ratio(self) -> float:
        return self.recent_atr / self.atr if self.atr else 1.0


def true_ranges(candles: Sequence[Sequence[float]]) -> List[float]:
    return [max(c[2], p[4]) - min(c[3], p[4]) for p, c in zip(candles, candles[1:])]


def recent_atr(candles_15m: Sequence[Sequence[float]]) -> float:
    # Wilder's ATR(recent_atr_candles) (the bot's one ATR) over the last 200 candles' true ranges
    from levels import wilder_of
    trs = true_ranges(candles_15m[-201:])
    n = CONFIG.strategies.recent_atr_candles
    return (wilder_of(trs, n) if len(trs) >= n else (sum(trs) / len(trs) if trs else 0.0)) or 0.0


def coin_trend(candles_1h: Sequence[Sequence[float]]) -> int:
    """+1 when the last close is above a rising EMA, -1 below a falling one, else 0."""
    cfg = CONFIG.strategies
    closes = [c[4] for c in candles_1h]
    if len(closes) < cfg.trend_ema + cfg.trend_slope_bars:
        return 0
    k = 2 / (cfg.trend_ema + 1)
    ema = [closes[0]]
    for c in closes[1:]:
        ema.append(ema[-1] + k * (c - ema[-1]))
    slope = ema[-1] - ema[-1 - cfg.trend_slope_bars]
    if closes[-1] > ema[-1] and slope > 0:
        return 1
    if closes[-1] < ema[-1] and slope < 0:
        return -1
    return 0


def weekly_ref(closes_1w: Sequence[float]) -> Optional[Tuple[float, float]]:
    """
    (EMA(trend_w_ema) of CLOSED weekly closes, std of their weekly log returns over the same number of weeks), or None
    with fewer weeks than the EMA's period (a young listing has no weekly trend yet).
    """
    import math
    n = CONFIG.strategies.trend_w_ema
    closes = [c for c in closes_1w if c > 0]
    if len(closes) < n + 1:
        return None
    k = 2 / (n + 1)
    ema = closes[0]
    for c in closes[1:]:
        ema += k * (c - ema)
    rets = [math.log(b / a) for a, b in zip(closes[-n - 1:-1], closes[-n:])]
    mean = sum(rets) / len(rets)
    std = (sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)) ** 0.5
    return (ema, std) if std > 0 else None


def trend_w_of(ref: Optional[Tuple[float, float]], price: Optional[float]) -> Optional[float]:
    """The price's distance from the weekly EMA in weekly standard deviations (+ above, - below)."""
    import math
    if not ref or not price or price <= 0:
        return None
    return math.log(price / ref[0]) / ref[1]


def _swings_with_ts(candles: Sequence[Sequence[float]], width: int, bar_ms: int) -> List[Pool]:
    """Shared fractal swing candidates with their formation time; invalidation is projected by the caller."""
    from core.card_rules import body_break_since
    levels = swings(candles, width, 'swing_1h', '1h', include_broken=True)
    return [(level.price, level.side, level.label, level.created_at)
            for level in levels
            if body_break_since(candles, level.created_at, level.price, level.side, 2) is None]


def liquidity_pools(h1_before: Sequence[Sequence[float]], c15_hour: Sequence[Sequence[float]], atr: float,
                    now_ms: int, symbol: Optional[str] = None, d1: Sequence = ()) -> List[Pool]:
    """
    Resting-stop pools as of `now_ms` from closed 1h candles plus the 15m candles of the running hour: intact 1h swings
    of the last sweep_swing_hours, equal highs / lows among them, previous day / week, the day's extremes and the last
    completed sessions; a pool price traded through after it formed is taken and dropped.
    """
    cfg = CONFIG.strategies
    recent_1h = [c for c in h1_before if c[0] >= now_ms - cfg.sweep_swing_hours * HOUR_MS]
    pools = _swings_with_ts(recent_1h, CONFIG.zones.swing_width_1h, HOUR_MS)
    from core.card_rules import body_break_since
    swing_levels = [RawLevel(p, 'swing_1h', lab, side, ts=formed, created_at=formed,
                              status='broken' if body_break_since(
                                  recent_1h, formed, p, +1 if side > 0 else -1, 2) is not None else 'intact')
                    for p, side, lab, formed in pools]
    formed_of = {(p, side): f for p, side, _, f in pools}
    for level in equal_pools(swing_levels, recent_1h, atr, symbol):
        group = [f for (p, side), f in formed_of.items() if side == level.side and abs(p - level.price) <= equal_tolerance(symbol, level.price, atr)]
        pools.append((level.price, level.side, level.label, max(group) if group else now_ms))
    # The running hour as one partial 1h candle, so the day's extremes include it
    hourly = list(h1_before)
    if c15_hour:
        hourly.append([c15_hour[0][0], c15_hour[0][1], max(c[2] for c in c15_hour), min(c[3] for c in c15_hour),
                       c15_hour[-1][4], 0.0, 0.0])
    # the daily candles complete the previous week the 1h history may only partly hold (eng-74)
    for level, formed in day_levels(hourly, now_ms, with_ts=True, candles_1d=[c for c in d1 if c[0] + 86_400_000 <= now_ms]):
        pools.append((level.price, level.side, level.label, formed))
    # Round numbers: their stops re-gather after price last traded through them (that candle's end = "formed")
    if hourly:
        last = hourly[-1][4]
        for price in round_levels(last, CONFIG.zones.round_span_atr * atr):
            crossed = [c for c in hourly if c[3] <= price <= c[2]]
            formed = int(crossed[-1][0]) + HOUR_MS if crossed else int(hourly[0][0])
            pools.append((price, +1 if price > last else -1, f"round {price:g}", formed))
    # A wick through a pool is a probe and keeps the level alive for a reaction.  Drop it only after two complete
    # working-TF bodies have accepted beyond the level (Prizrak PP); this prevents a one-bar spike from turning the
    # same level into an INVALID setup on the next scan.
    # Pools are levels of the closed 1h map.  The current 15m fragments are not interchangeable 1h bodies: mixing them
    # made one 1h body plus one 15m body look like a two-body PP and invalidated a live level prematurely.
    history = list(h1_before)
    out = []
    for price, side, label, formed in pools:
        later = [c for c in history if c[0] >= formed]
        from core.card_rules import body_break_since
        if body_break_since(later, formed, price, +1 if side > 0 else -1, 2) is not None:
            continue
        out.append((price, side, label, formed))
    return out


def pools_before(candles_15m: Sequence[Sequence[float]], candles_1h: Sequence[Sequence[float]], atr: float,
                 at_ms: int, symbol: Optional[str] = None, d1: Sequence = ()) -> List[Pool]:
    """The pools as they stood when the candle opening at `at_ms` started."""
    hour = at_ms // HOUR_MS * HOUR_MS
    h1_before = [c for c in candles_1h if c[0] + HOUR_MS <= hour]
    c15_hour = [c for c in candles_15m if hour <= c[0] < at_ms]
    return liquidity_pools(h1_before, c15_hour, atr, at_ms, symbol, d1)


def merge_candles(older: Sequence[Sequence[float]], newer: Sequence[Sequence[float]], cut_ms: int,
                  bar_ms: int) -> List[List[float]]:
    """A long history (REST, refreshed hourly) with the newer closed candles on top, only bars closed by `cut_ms`."""
    merged = {int(c[0]): list(c) for c in older}
    merged.update({int(c[0]): list(c) for c in newer})
    return [merged[t] for t in sorted(merged) if t + bar_ms <= cut_ms]


def hours_from(candles_15m: Sequence[Sequence[float]], h1: Sequence[Sequence[float]], cut_ms: int) -> List[List[float]]:
    """Closed 1h candles up to `cut_ms`; an hour REST has not published yet is built from its four 15m candles."""
    out = {int(c[0]): list(c) for c in h1 if c[0] + HOUR_MS <= cut_ms}
    by_hour: Dict[int, List] = {}
    for c in candles_15m:
        hour = int(c[0]) // HOUR_MS * HOUR_MS
        if hour not in out and hour + HOUR_MS <= cut_ms:
            by_hour.setdefault(hour, []).append(c)
    for hour in sorted(by_hour):
        q = sorted(by_hour[hour], key=lambda c: c[0])
        # audit F05: the four quarters exactly (a count of 4 accepted :00 / :15 / :15 / :45)
        if [int(c[0]) for c in q] == [hour + i * 900_000 for i in range(4)]:
            out[hour] = [hour, q[0][1], max(c[2] for c in q), min(c[3] for c in q), q[-1][4],
                        sum(c[5] for c in q), sum(c[6] for c in q),
                        sum(c[7] for c in q) if all(len(c) > 7 and c[7] is not None for c in q) else float('nan')]
    return [out[t] for t in sorted(out)]


def bars_4h(h1: Sequence[Sequence[float]], cut: int) -> List[List[float]]:
    """eng-84: complete 4h candles [ts, o, h, l, c, quote_vol, taker_buy, base_vol] built from the closed 1h candles up
    to `cut` (the 4h REST loop lags the close; the hour's own candles are already merged in `hours_from`). audit C09:
    the base volume (field 7) is summed, NaN when any hour lacks it (the reader then falls back to quote / HLC3)."""
    size = 4 * HOUR_MS
    nan = float('nan')
    out: List[List[float]] = []
    n = 0

    def fld(c, i):
        v = c[i] if len(c) > i else None
        return float(v) if v is not None else nan
    for c in h1:
        if int(c[0]) + HOUR_MS > cut:
            break
        start = int(c[0]) // size * size
        vol = float(c[5]) if len(c) > 5 and c[5] is not None else 0.0
        if out and out[-1][0] == start and int(c[0]) != start + n * HOUR_MS:
            n = -99                            # audit F05: a repeated / skipped hour - the group is no candle
            continue
        if out and out[-1][0] == start:
            b = out[-1]
            b[2], b[3], b[4], b[5] = max(b[2], c[2]), min(b[3], c[3]), c[4], b[5] + vol
            b[6] += fld(c, 6)
            b[7] += fld(c, 7)
            n += 1
        else:
            if out and n != 4:
                out.pop()                      # an incomplete 4h group (a gap): not a candle
            out.append([start, c[1], c[2], c[3], c[4], vol, fld(c, 6), fld(c, 7)])
            n = 1 if int(c[0]) == start else -99  # the first hour must start on the bucket's boundary
    if out and (n != 4 or out[-1][0] + size > cut):
        out.pop()
    return out


_BAR_DONE: Dict[Tuple[Optional[str], str], int] = {}


def build_context(candles_15m: Sequence[Sequence[float]], candles_1h: Sequence[Sequence[float]], atr: float,
                  zones: List[Zone], now_ms: float, symbol: Optional[str] = None,
                  d1: Sequence[Sequence[float]] = ()) -> Optional[Context]:
    if not candles_15m or not atr:
        return None
    cut = int(candles_15m[-1][0]) + QUARTER_MS
    if cut > now_ms:
        return None  # the supplied ATR and last candle are not yet observable
    closed_1h = [c for c in candles_1h if c[0] + HOUR_MS <= cut]
    ctx = Context(atr=atr, recent_atr=recent_atr(candles_15m), cut_ms=cut, zones=zones,
                  pools=pools_before(candles_15m, candles_1h, atr, cut, symbol, d1), trend=coin_trend(closed_1h),
                  tail=[list(c) for c in candles_15m[-24:]])
    return ctx


PART_COLUMNS = ['timestamp', 'open', 'high', 'low', 'close', 'quote_volume', 'taker_delta', 'atr', 'volume']


def part_candles(part) -> Tuple[List[List[float]], Optional[float]]:
    """A symbol's closed 15m frame (Polars) -> candles [ts, o, h, l, c, quote_vol, taker_buy, base_vol] and its latest
    ATR (base_vol NaN where the frame has none: never estimated from quote)."""
    if part is None or part.is_empty():
        return [], None
    cols = ['timestamp', 'open', 'high', 'low', 'close', 'quote_volume', 'taker_delta']
    has_base = 'volume' in part.columns
    rows = part.select(cols + (['volume'] if has_base else [])).rows()
    # [ts, o, h, l, c, quote, taker buy quote, base volume (None when the frame has none)]
    candles = [[r[0], r[1], r[2], r[3], r[4], r[5] or 0.0, ((r[5] or 0.0) + (r[6] or 0.0)) / 2,
                r[7] if has_base else None] for r in rows]
    atr = part['atr'][-1] if 'atr' in part.columns else None
    return candles, atr


def build_maps(jobs: List[tuple]) -> Dict[str, tuple]:
    """
    Worker PROCESS: candle-derived level maps and generic market context for many coins. A job contains closed
    candles, higher-timeframe history and observed flow inputs; it returns {symbol: (raw levels, Context or None)}.
    """
    out: Dict[str, tuple] = {}
    for job in jobs:
        symbol, part, h1, card_1h, oi_1h, liq_events, now_ms, candles_4d, with_context = job[:9]
        d1 = job[9] if len(job) > 9 else []
        h4 = job[10] if len(job) > 10 else []
        w1 = job[11] if len(job) > 11 else []
        day_pocs = job[12] if len(job) > 12 else []
        try:
            candles, atr = part_candles(part)
            if not candles or not atr:
                continue
            # Estimated liquidations need the 1h OI history (card coins); swings / day / week / sessions use 8 days
            candles_1h = h1 if len(h1) >= len(card_1h) else card_1h
            profile = candles_4d or candles_1h[-96:]
            raw = build_raw(candles, candles_1h, oi_1h, liq_events, atr, now_ms, candles_4d=profile, candles_1d=d1,
                            candles_4h=h4, candles_1w=w1, day_pocs=day_pocs, symbol=symbol)
            if with_context:
                context = build_context(candles, candles_1h, atr, merge(raw, atr, symbol=symbol), now_ms, d1=d1)
            else:
                context = None
        except Exception as e:
            # a coin without a map has no levels / pools / events: say so instead of dropping it silently (the worker
            # process has no logging config: WARNING goes to its stderr, the bot's console)
            logging.getLogger(__name__).warning(f"Level map of {symbol} failed: {type(e).__name__} {e}", exc_info=True)
            # ...and to the bot's log through the main process (the worker's stderr is only the console: a map that
            # kept failing left the coin on a stale map without one line in scanner.log)
            import traceback
            out.setdefault('__errors__', []).append(f"{symbol}: {type(e).__name__} {e} | "
                                                    f"{traceback.format_exc(limit=-3).strip().splitlines()[-3:]}")
            continue
        out[symbol] = (raw, context)
    return out
