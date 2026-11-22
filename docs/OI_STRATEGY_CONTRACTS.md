# OI dependencies in the current dev profile

The 23 enabled strategy IDs are listed below. This table distinguishes detector
inputs from the generic one-hour entry confirmation. It describes the code, not
whether a signal has been validated for live trading.

| Strategy IDs | Direct OI dependency |
| --- | --- |
| `pump_start` | Positive five-minute OI change, alongside positive spot delta, at detection (`strategies/pump.py`). |
| `oi_build` | Its own native Binance series and 5m history for the Pring calculation (`strategies/loopside.py`, `strategies/oi_build.py`). The one-hour confirmation fallback cannot substitute for this detector's history. |
| `dump_start` | Five-minute OI describes the event in the journal; the detector does not require its sign. |
| `pump_top` | Five-minute OI is descriptive in the detector. Rising OI with positive spot delta yields `pt_squeeze`, currently configured for shadow only. |
| `continuation` | Its pullback plan has no independent OI condition. The Tier-0 impulse path can use an OI anomaly among its upstream inputs. |
| `breakout` | Turtle detector has no OI condition. Generic OI stays analytical and is excluded from automatic promotion. |
| `wyckoff`, `cascade`, `sweep`, `silver_bullet`, `po3`, `supply_demand`, `value_area`, `auction`, `trendline_break`, `trendline_touch`, `bollinger_wm`, `bollinger_method3`, `bollinger_method1`, `orb`, `connors`, `dump_bounce`, `cup_handle` | No direct OI test in these detectors. The shared level map can include historical OI as context. |

The shared one-hour reading is computed from existing in-memory series; an entry
does not issue a separate exchange request. `OI_EXPECT` is the directional
hypothesis recorded by that reading. The static dev profile has no configured
mandatory entry confirmations. If a rule is explicitly configured or promoted
from journal evidence, absent OI blocks that entry with `no_oi_data`, and OI
moving against the rule blocks it with `no_oi`. Optional missing readings stay
visible in the journal with the source and coverage details and do not veto.

## Candle and flow inputs

These are inputs at the detector call sites, before common entry checks.
The counts below identify the local caller's threshold; they are not a
recommendation to change the common readiness rule.

| Strategy IDs | Detector inputs |
| --- | --- |
| `continuation` | An impulse or scored phase and a pullback; uses the 15m leg and level map. The upstream impulse can use derivatives flow. |
| `wyckoff` | Closed 4h ranges assembled from 1h and evaluated on the 4h close. |
| `cascade` | Liquidation activity, final 1m candles and the shared context ATR. |
| `sweep` | Closed 15m candle and pre-existing liquidity pools (15m, 1h and daily); correlated 15m for SMT when available. |
| `silver_bullet` | New York window; final 1m resampled to 5m, older 15m session bars, previous daily high/low if available. |
| `breakout` | At least 60 daily candles in the caller; current day's final 1m and earlier 15m bars for a fresh touch. |
| `supply_demand` | At least 40 closed 4h candles, 1h entry logic, daily range context when available. |
| `value_area`, `auction` | Closed 15m OHLCV for prior and current session profiles, evaluated at 30m boundaries. |
| `trendline_break`, `trendline_touch` | At least 30 closed 1h bars in the caller. |
| `bollinger_wm`, `bollinger_method3` | At least 60 closed 4h bars assembled from 1h. |
| `bollinger_method1` | At least 146 native closed 4h bars in the caller. |
| `orb` | Final 1m opening range, session clock, optional fresh live price and daily context. |
| `connors` | At least 202 daily candles; runs within two hours of the daily close. |
| `pump_start`, `dump_start`, `pump_top` | At least 120 final 1m candles at the shared call site; 15m volume or volatility context. Pump and dump starts also inspect taker flow and the 24h price range. |
| `dump_bounce` | At least 190 closed 1h bars in the caller and a known eligible volume rank. |
| `cup_handle` | At least 120 daily candles in the caller; weekly/daily pattern spans are checked by the detector. |
| `po3` | London window, final 1m resampled to 5m, and prior daily levels when present. |
| `oi_build` | Final 1m price, 15m price context, BTC comparison for non-BTC symbols, and the Binance OI series described above. |

The call sites are `strategies/structure.py`, `strategies/loopside.py` and
`strategies/detect.py`. The separate common readiness gate in `fetcher.py`
requires 500 contiguous, fresh bars on all six intervals. Therefore an
instrument can pass universe admission (the default minimum listing age is
nine days) while being too young for the common daily requirement, even for
a detector with no daily minimum. The gate is still enforced. When the
exchange's listing timestamp and available candles show the complete
post-listing range, the status now identifies this case and avoids fetching
the same impossible depth repeatedly. A real gap or stale tail still
triggers recovery.
