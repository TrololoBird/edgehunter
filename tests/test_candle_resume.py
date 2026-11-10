import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from candle_cache import CandleCache
from fetcher import DataFetcher


class CandleResumeTest(unittest.IsolatedAsyncioTestCase):
    symbol = 'TEST/USDT:USDT'
    step = 60_000
    current = 60_000_000
    limit = 8

    async def asyncSetUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.f = DataFetcher.__new__(DataFetcher)
        market = {'id': 'TESTUSDT'}
        self.f.futures_exchange = SimpleNamespace(id='binance', markets={self.symbol: market},
                                                   market=lambda symbol: market)
        self.f._candle_cache = CandleCache(Path(tmp.name)/'candles.sqlite')
        self.calls = []

    def row(self, t):
        return [t, 1, 2, 1, 2, 10, t+self.step-1, 20, 1, 5, 10]

    def cache(self, latest):
        self.f._candle_cache.write('binance', 'futures', self.symbol, '1m',
                                   [self.row(t) for t in range(latest-7*self.step, latest+1, self.step)])

    async def fetch(self, truncate=False):
        async def rest(exchange, method, params, **kwargs):
            self.calls.append(dict(params, weight=kwargs["weight"], priority=kwargs["priority"]))
            start = params.get('startTime', self.current-7*self.step)
            if truncate and len(self.calls) == 1:
                return [self.row(start)]
            return [self.row(t) for t in range(start, min(start+params["limit"]*self.step, self.current+self.step), self.step)]
        self.f._rest_call = rest
        with patch('fetcher.time.time', return_value=(self.current+1000)/1000):
            return await self.f._fetch_klines('futures', self.symbol, '1m', self.limit)

    async def test_warm_cache_resumes_with_overlap(self):
        latest = self.current-2*self.step
        self.cache(latest)
        rows = await self.fetch()
        self.assertEqual(self.calls[0]['startTime'], latest)
        self.assertEqual(self.calls[0]['limit'], 4)
        self.assertEqual([r[0] for r in rows], list(range(self.current-7*self.step, self.current+self.step, self.step)))

    async def test_long_outage_requests_latest_window_directly(self):
        self.cache(self.current-100*self.step)
        rows = await self.fetch()
        self.assertNotIn('startTime', self.calls[0])
        self.assertEqual(rows[-1][0], self.current)

    async def test_incomplete_incremental_page_retries_latest(self):
        self.cache(self.current-6*self.step)
        rows = await self.fetch(truncate=True)
        self.assertIn('startTime', self.calls[0])
        self.assertNotIn('startTime', self.calls[1])
        self.assertEqual(self.calls[1]['limit'], self.limit)
        self.assertEqual(rows[-1][0], self.current)
