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
