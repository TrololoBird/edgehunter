import asyncio
import inspect
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from config import CONFIG
from depth import BookState, DepthBook
from extdata import DERIBIT_TTL_SEC, ETF_FILE_TTL_SEC, ExternalData, REST_BOOK_FRESH_TTL_SEC
from journal import SignalJournal
from stats import _signal_rows
from webui import JournalReader
from zones import HOUR_MS, day_levels, session_windows


def test_tier0_scan_does_not_call_removed_anomaly_scorer():
    from indicators import TIER0_COLUMNS
    from scanner import Scanner
    from scorer import MarketEventScorer

    symbol = 'BTC/USDT:USDT'
    scanner = Scanner.__new__(Scanner)
    scanner.market_data = {symbol: SimpleNamespace(tier0_last_trigger=0.0, is_tier_0_anomaly=False, tier0={})}
    scanner._tier0_metrics = lambda _now_ms: {symbol: {key: None for key in TIER0_COLUMNS}}
    scanner.scorer = MarketEventScorer()

    asyncio.run(scanner._check_tier0())

    assert scanner.market_data[symbol].is_tier_0_anomaly is False
    assert scanner.market_data[symbol].tier0 is not None


def test_perform_scan_is_an_instance_method():
    from scanner import Scanner

    scanner = Scanner.__new__(Scanner)
    assert list(inspect.signature(scanner._perform_scan).parameters) == []


def test_hourly_history_settings_belong_to_timeframe_config():
    assert CONFIG.timeframe.h1_candles == 200
    assert CONFIG.timeframe.long_history_candles == 499


def test_enrichment_does_not_read_removed_ml_success_model(monkeypatch):
    import scanner as scanner_module
    from scanner import Scanner

    monkeypatch.setattr(scanner_module, 'trend_w_of', lambda *_args: None)
    monkeypatch.setattr(scanner_module, 'us_session', lambda *_args: None)
    scanner = Scanner.__new__(Scanner)
    scanner.journal = object()  # the journal has no success-model attribute after ML removal
    scanner.market_state = {}
    scanner._contexts = {}
    scanner._micro = {}
    scanner._cb_median = None
    scanner._btc_momentum = lambda: None
    scanner._shadow_coin = lambda _md: {}
    scanner._price_of = lambda _symbol: 100.0
    scanner._btc_bias = lambda: None
    scanner._positioning_features = lambda _symbol, _md: {}
    scanner._coinbase_premium = lambda _md: None
    scanner.ext = SimpleNamespace(market_view=lambda: {}, of=lambda _symbol: {}, kimchi=lambda *_args: None)
    scanner.fetcher = SimpleNamespace(
        icebergs=SimpleNamespace(features=lambda _symbol: {}),
        flow=SimpleNamespace(micro_features=lambda *_args: {}),
        whales=SimpleNamespace(flow=lambda *_args: None, whale_size=lambda _symbol: None),
        symbol_map=SimpleNamespace(by_key={}), depth=SimpleNamespace(metrics=lambda _symbol: None),
        deriv_snapshot=lambda _symbol: {'agg_oi_change_1h': None, 'agg_funding_8h': None,
                                        'agg_funding_kind': 'unknown', 'oi_venues': {}},
    )
    scanner.positioning = SimpleNamespace(ratios={}, hl_summary=lambda _symbol: {
        'hl_long_usd': 0.0, 'hl_short_usd': 0.0,
    })
    md = SimpleNamespace(d1=[], h4=[], w1=[], w1_ref=None, minute_klines=[], quote_volume_24h=0,
                         trades_subscribed=False, tier0={}, spot_symbol=None, basis=None, book_eaten=None,
                         funding_rate=None)
    scanner.market_data = {'BTC/USDT:USDT': md}
    sig = {}

    scanner._enrich('BTC/USDT:USDT', md, sig)

    assert 'p_mature' not in sig


def test_depth_top_returns_no_levels_for_stale_synced_book():
    book = DepthBook()
    state = BookState()
    state.synced = True
    state.recv = 90.0
    state.ts_ms = 90_000
    state.bids = {99.0: 2.0}
    state.asks = {101.0: 3.0}
    book.books['BTC'] = state

    assert book.top('BTC', now=100.0) == ([(99.0, 2.0)], [(101.0, 3.0)])
    assert book.top('BTC', now=100.0 + CONFIG.depth.stale_sec + 1) == ([], [])


def _insert_signal(journal, *, symbol, ts_ms, group='TEST', quality=1, failed=0, incomplete=0, ret=0.0,
                   kind='anomaly', outcome=None, outcome_h=None):
    cur = journal.conn.execute(
        "INSERT INTO signals(ts_ms, symbol, kind, group_key, direction, price, data_quality_ok, eval_failed, "
        "eval_incomplete, ret_15m, outcome, outcome_h) VALUES (?, ?, ?, ?, 1, 100, ?, ?, ?, ?, ?, ?)",
        (ts_ms, symbol, kind, group, quality, failed, incomplete, ret, outcome, outcome_h),
    )
    journal.conn.commit()
    return cur.lastrowid


def test_incomplete_life_window_is_marked_and_excluded_from_outcome_stats(tmp_path):
    journal = SignalJournal(str(tmp_path / 'life.sqlite'))
    try:
        ts_ms = int(time.time() * 1000) // 60_000 * 60_000 - 10 * 60_000
        signal_id = _insert_signal(journal, symbol='BTC/USDT:USDT', ts_ms=ts_ms, kind='entry',
                                   outcome='TP1', outcome_h=8, ret=0.02)
        t0 = -(-ts_ms // 60_000) * 60_000
        rows = [[t0, 100, 102, 99, 101], [t0 + 2 * 60_000, 101, 103, 100, 102]]
        journal._store_life({'id': signal_id, 'ts_ms': ts_ms}, rows, minutes=3)
        stored = journal.conn.execute(
            'SELECT outcome, outcome_h, eval_incomplete, ret_15m, mfe_4h FROM signals WHERE id = ?',
            (signal_id,),
        ).fetchone()
        assert stored == ('TP1', CONFIG.journal.outcome_life_h, 1, 0.02, None)
        assert journal._pending_life(10) == []
    finally:
        journal.close()


class _FakeResponse:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def text(self):
        yesterday = (datetime.now(timezone.utc) - timedelta(days=1)).strftime('%m/%d/%Y')
        return f'DATE,CLOSE\n{yesterday},20.0\n'


class _FakeSession:
    def get(self, _url):
        return _FakeResponse()


def test_external_context_expires_and_missing_etf_file_invalidates_snapshot(tmp_path, monkeypatch):
    import extdata

    source = ExternalData(SimpleNamespace())
    source._set_market('dvol_btc', 70.0, now=100.0)
    assert source.market_view(now=100.0 + DERIBIT_TTL_SEC - 1)['dvol_btc'] == 70.0
    assert source.market_view(now=100.0 + DERIBIT_TTL_SEC + 1)['dvol_btc'] is None

    source._set_coin('BTC/USDT:USDT', 'okx_book_imb', 0.25, now=100.0)
    source._set_coin('BTC/USDT:USDT', 'funding_spread', 0.01, now=100.0)
    assert source.of('BTC/USDT:USDT', now=100.0 + REST_BOOK_FRESH_TTL_SEC + 1)['okx_book_imb'] is None
    assert source.of('BTC/USDT:USDT', now=100.0 + 901)['funding_spread'] is None

    etf_file = tmp_path / 'etf_flows.json'
    flow_date = (datetime.now(timezone.utc) - timedelta(days=3)).strftime('%Y-%m-%d')
    etf_file.write_text(json.dumps({flow_date: 123.0}), encoding='utf-8')
    monkeypatch.setattr(extdata, 'ETF_FILE', str(etf_file))
    source._session = _FakeSession()
    async def fake_json(_url):
        return {'data': [{'value': '55'}]}
    source._json = fake_json

    async def exercise_file_lifecycle():
        await source._slow_macro()
        assert source.market_view()['etf_flow_1d'] == 123.0
        etf_file.unlink()
        await source._slow_macro()
        assert source.market_view()['etf_flow_1d'] is None

    asyncio.run(exercise_file_lifecycle())
    assert source.market_view(now=time.time() + ETF_FILE_TTL_SEC + 1)['etf_flow_1d'] is None


def test_deribit_failure_clears_values_from_the_last_successful_refresh():
    source = ExternalData(SimpleNamespace())
    responses = [
        {'result': {'data': [[0, 0, 0, 0, 20.0], [1, 0, 0, 0, 25.0]]}},
        {'result': [{'instrument_name': 'BTC-30DEC26-100000-P', 'open_interest': 4.0},
                    {'instrument_name': 'BTC-30DEC26-100000-C', 'open_interest': 2.0}]},
    ]

    async def success_then_failure(_url):
        if responses:
            return responses.pop(0)
        raise TimeoutError('simulated Deribit timeout')

    source._json = success_then_failure

    async def exercise():
        await source.refresh_deribit()
        assert source.market_view()['dvol_btc'] == 25.0
        assert source.market_view()['pc_oi_btc'] == 2.0
        await source.refresh_deribit()
        view = source.market_view()
        assert view['dvol_btc'] is None
        assert view['dvol_chg_1h'] is None
        assert view['pc_oi_btc'] is None

    asyncio.run(exercise())


def test_performance_and_anomaly_stats_exclude_degraded_or_incomplete_rows(tmp_path):
    path = str(tmp_path / 'stats.sqlite')
    journal = SignalJournal(path)
    journal.conn.row_factory = sqlite3.Row
    now_ms = int(time.time() * 1000)
    try:
        _insert_signal(journal, symbol='GOOD/USDT:USDT', ts_ms=now_ms, group='FLOW', quality=1, ret=0.01)
        _insert_signal(journal, symbol='BAD/USDT:USDT', ts_ms=now_ms + 1, group='FLOW', quality=0, ret=0.50)
        _insert_signal(journal, symbol='GAP/USDT:USDT', ts_ms=now_ms + 2, group='FLOW', quality=1,
                       incomplete=1, ret=0.70)
        _insert_signal(journal, symbol='FAIL/USDT:USDT', ts_ms=now_ms + 3, group='FLOW', quality=1,
                       failed=1, ret=-0.40)
        assert [r['symbol'] for r in _signal_rows(journal.conn, 0)] == ['GOOD/USDT:USDT']
        assert [r['symbol'] for r in _signal_rows(journal.conn, 0, include_degraded=True)] == [
            'GOOD/USDT:USDT', 'BAD/USDT:USDT']
    finally:
        journal.close()

    reader = JournalReader(path)
    clean = reader.anomaly_stats(24)
    assert len(clean) == 1
    assert clean[0]['n'] == clean[0]['n_15m'] == 1
    assert clean[0]['avg_15m'] == 0.01
    assert clean[0]['hit_15m'] == 1.0
    assert clean[0]['n_4h'] == 0 and clean[0]['avg_4h'] is None
    assert reader.anomaly_stats(24, include_degraded=True)[0]['n'] == 2


def test_session_levels_require_every_hour_in_the_session_window():
    now = 1_767_888_000_000  # 2026-01-08 12:00 UTC
    sessions = session_windows(now)
    assert sessions
    name, start, end = sessions[0]

    def candle(ts):
        return [ts, 100.0, 102.0, 98.0, 100.0, 1.0]

    complete = [candle(ts) for ts in range(start, end, HOUR_MS)]
    labels = {level.label for level in day_levels(complete, now)}
    assert {f'{name} high', f'{name} low'} <= labels

    missing_ts = start + HOUR_MS
    incomplete = [row for row in complete if row[0] != missing_ts]
    labels = {level.label for level in day_levels(incomplete, now)}
    assert not {f'{name} high', f'{name} low'} & labels
