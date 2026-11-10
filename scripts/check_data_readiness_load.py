"""Run with python -m scripts.check_data_readiness_load; no exchange traffic."""
import asyncio
from collections import Counter
import json
import os
import resource
import tempfile
import time
from types import SimpleNamespace

from config import CONFIG
from fetcher import DataFetcher, MarketData
from history_coverage import TF_MS
from oi_cache import OiCache


async def run():
    n = CONFIG.exchange.max_pairs + CONFIG.exchange.smallcap_max
    keys = [f'T{i}/USDT:USDT' for i in range(n)]
    slow = keys[0]
    markets = {key: {'id': f'T{i}USDT', 'info': {}} for i, key in enumerate(keys)}
    f = DataFetcher.__new__(DataFetcher)
    f.futures_exchange = SimpleNamespace(id='binance', markets=markets, market=markets.__getitem__)
    f.markets = {key: MarketData(symbol=key, baseline_ready=True) for key in keys}
    f.venue_derivs = {}
    f._running = True
    calls, busy, peak = Counter(), Counter(), Counter()
    lag = []

    async def rest(exchange, method, q, **options):
        bucket = 'candles' if method == 'fapiPublicGetKlines' else 'oi_history'
        calls[bucket] += 1
        busy[bucket] += 1
        peak[bucket] = max(peak[bucket], busy[bucket])
        try:
            await asyncio.sleep(.005)
            now = int(time.time()*1000)
            if bucket == 'oi_history':
                end = now // 300_000 * 300_000
                return [{'timestamp': t, 'sumOpenInterest': 100}
                        for t in range(end-288*300_000, end+1, 300_000)]
            step = TF_MS[q['interval']]
            end = now // step * step
            start = q.get('startTime', end-(q['limit']-1)*step)
            return [[t, 10, 12, 9, 11, 7, t+step-1, 77, 1, 4, 44]
                    for t in range(start, min(end+step, start+q['limit']*step), step)]
        finally:
            busy[bucket] -= 1

    async def open_interest(key):
        calls[key] += 1
        busy['oi_live'] += 1
        peak['oi_live'] = max(peak['oi_live'], busy['oi_live'])
        try:
            await asyncio.sleep(.005)
            return None if key == slow and calls[key] < 5 else 110
        finally:
            busy['oi_live'] -= 1

    async def heartbeat():
        while True:
            t = time.monotonic()
            await asyncio.sleep(.02)
            lag.append(max(0, time.monotonic()-t-.02)*1000)

    async def until(predicate):
        async with asyncio.timeout(50):
            while not predicate():
                await asyncio.sleep(.02)
        return round(time.monotonic()-started, 3)

    f._rest_call = rest
    f.fetch_open_interest = open_interest
    started = time.monotonic()
    tasks = [asyncio.create_task(coro) for coro in (f._history_recovery_loop(), f._oi_loop(), heartbeat())]
    try:
        candles, peers = await asyncio.gather(
            until(lambda: all(f.history_status(k)['ready'] for k in keys)),
            until(lambda: all(f.oi_poll_status.get(k, {}).get('last_success') for k in keys[1:])),
        )
        recovered = await until(lambda: all(f.confirmation_oi(k, int(time.time()*1000))['source'] == 'binance'
                                            for k in keys))
        assert calls[slow] == 5 and peers < recovered
        assert peak['candles'] <= 4 and peak['oi_live'] <= 8
        assert calls['candles'] == n*len(TF_MS)
        now = int(time.time()*1000)
        assert all(len(OiCache().read('binance', k, now)) >= 289 for k in keys)
        print(json.dumps({'symbols': n, 'candle_requests': calls['candles'],
                          'oi_history_requests': calls['oi_history'], 'max_concurrent': dict(peak),
                          'candle_ready_s': candles, 'other_symbols_polled_s': peers,
                          'all_oi_windows_ready_s': recovered, 'slow_symbol_attempts': calls[slow],
                          'loop_lag_p95_ms': round(sorted(lag)[int((len(lag)-1)*.95)], 1),
                          'loop_lag_max_ms': round(max(lag), 1),
                          'max_rss_kib': resource.getrusage(resource.RUSAGE_SELF).ru_maxrss}))
    finally:
        f._running = False
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='edgehunter-readiness-load-') as tmp:
        old = os.getcwd()
        os.chdir(tmp)
        try:
            asyncio.run(run())
        finally:
            os.chdir(old)
