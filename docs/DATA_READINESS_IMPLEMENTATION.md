# Data readiness implementation — development only

No live deployment or restart has been performed for this change.

Implemented:
- Raw candle cache in separate SQLite WAL database, keyed by exchange/market/symbol/timeframe.
- Incremental warm requests from the last stored candle, full reload for insufficient depth or internal cache gaps.
- Five network attempts with exponential delay and jitter through existing REST budget gate.
- Baseline failure no longer marks `baseline_ready` successful.
- Bounded per-symbol recovery for 1m/5m/15m/1h/4h/1d with 500 closed-bar coverage.
- API reports chart coverage separately from scanner readiness; chart shows progress and pause status.
- New setup detection and entry decisions wait for readiness. Existing position management remains active.
- Timestamp-based stale detection continues between recovery passes.
- Main 15m baseline increased to 501 raw bars; exchange OI-history request remains capped at 500.

Validation performed without live requests:
- Cache read/write, exchange-market isolation, upsert and incremental-request start timestamp.
- Coverage depth, stale data, gap detection and exclusion of forming candles.
- Waiting entry remains paused while an entered position still reaches management.
- Ruff F/E9, compileall, key imports, deployment precheck and JavaScript syntax.

Release blockers still requiring implementation/measurement:
- Single-owner scheduling/coalescing of overlapping baseline and history loads.
- Full strategy-specific depth (including long cup/handle window) and spot/OI readiness contracts.
- OI scheduler redesign, endpoint-window validation, venue fallback/provenance.
- Explicit young-listing classification instead of repeated depth requests.
- HTTP left-scroll history pagination and recovery status updates without reopening chart.
- Global outage handling, bounded cache retention/disk budget, complete release/rollback procedure.
- Cold/warm readiness timing, memory/CPU/network budgets and 15-minute observation in isolated staging.

A green import/precheck is not evidence of end-to-end readiness correctness.
