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

## OI development update

- Replaced portfolio-wide polling barrier with independently scheduled symbol workers; concurrency stays bounded at eight REST calls.
- Five attempts with exponential delay/jitter; cancellation stops every worker; unexpected failures are reported rather than discarded.
- Poll telemetry exposes attempts, success, next deadline and error. Missing timestamp is `NOT_POLLED`, not age since Unix epoch.
- OI buffer holds 512 samples, and REST seed cannot overwrite an existing live sample.
- Hourly OI uses causal endpoints with baseline tolerance 5m and endpoint tolerance 3m. Five minutes of coverage cannot masquerade as one hour.
- Confirmation selects a covered Binance window first, then a covered Bybit window; levels from separate venues are never spliced. Source and endpoint timestamps are journal metadata.
- Empty/nonfinite/nonpositive OI replies cannot update successful-fetch timestamps.
- Corrected candle freshness: a closed hourly candle is not stale simply because the next hour has not closed yet.

Additional isolated scenarios passed: future OI excluded, shortened/stale windows rejected, seed/live precedence, primary/fallback selection, blocked symbol not delaying a healthy symbol, cancellation cleanup, intermediate-close freshness for 1m/1h/4h/1d.

Remaining OI work: persistent restart cache/backfill for OI, endpoint provenance for exchange server timestamps, strategy-by-strategy OI requirements (the current OI_EXPECT registry is not evidence of canonical need), and staging SLA/load measurement. No live restart was performed.

## Durable OI cache

Binance native OI is persisted to a separate SQLite WAL cache with venue/symbol/timestamp keys, receipt time and live/history provenance. Workers restore the last day from disk; REST history seeds are persisted. Historical values cannot replace live values at the same timestamp. Future/nonpositive/nonfinite samples are rejected. Three-day retention is enforced on each symbol write.

Isolated persistence scenarios passed: reopened database restores samples, venue isolation, live-over-history precedence, future timestamp rejection. Candle-cache connections are now explicitly closed (SQLite connection context alone commits but does not close).

Not yet complete: persistence for fallback venues, causal server timestamp capture, long-outage OI gap recovery and end-to-end staging validation.

## OI outage recovery

Hour-window validation now rejects internal gaps exceeding six minutes (five-minute history cadence plus one-minute tolerance). Live endpoints cannot hide an outage. Each worker repairs missing baseline/endpoint/internal coverage through the history seed path, throttled to one recovery attempt per symbol per five minutes. Baseline and worker seed requests are coalesced per symbol; shutdown cancels pending seed tasks. Recovery outcome/error is exposed in poll telemetry.

Verified: complete five-minute history accepted; two hour endpoints without interior data rejected; missing interior buckets rejected; 20 concurrent seed calls issue one download and restore a covered hour. Ruff, compileall and precheck pass. Live remains unchanged.
