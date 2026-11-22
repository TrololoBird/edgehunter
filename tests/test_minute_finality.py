import unittest
from unittest.mock import patch

from fetcher import DataFetcher, MarketData


class MinuteFinalityTest(unittest.TestCase):
    step = 60_000
    start = 60_000_000

    def setUp(self):
        self.md = MarketData('TEST/USDT:USDT')
        self.fetcher = DataFetcher.__new__(DataFetcher)
        self.fetcher.markets = {self.md.symbol: self.md}
        self.fetcher._history_status = {self.md.symbol: {'ready': True, 'state': 'READY'}}

    def tick(self, minute, final=True, close=10):
        self.md.apply_kline('futures', dict(i='1m', t=self.start+minute*self.step,
                                          o=10, h=20, l=1, c=close, q=100, Q=55, v=10, x=final))

    def status(self, minute):
        with patch('fetcher.time.time', return_value=(self.start+minute*self.step+1000)/1000):
            return self.fetcher.history_status(self.md.symbol)['state']

    def test_fully_skipped_minute_is_detected_before_next_assessment(self):
        self.tick(0)
        self.tick(2)
        self.assertEqual(self.status(3), 'DATA_GAP')
        self.tick(1, close=11)
        self.assertEqual(self.status(3), 'READY')
        self.assertEqual([c[4] for c in self.md.final_futures_minutes()], [10, 11, 10])

    def test_rest_repairs_partial_and_missing_without_replacing_final(self):
        self.tick(0)
        self.tick(1, final=False)
        self.tick(3)
        self.assertEqual(self.status(4), 'DATA_GAP')
        self.md.seed_minutes('futures', [[self.start+i*self.step, 10, 20, 1, 12, 100, 55, 10]
                                        for i in range(4)], self.start+4*self.step)
        self.tick(3, final=False, close=8)
        self.assertEqual(self.status(4), 'READY')
        self.assertEqual([c[4] for c in self.md.final_futures_minutes()], [10, 12, 12, 10])

    def test_rest_advances_frontier_and_clears_restored_minutes(self):
        self.tick(0)
        self.tick(1, final=False)
        self.md.seed_minutes('futures', [[self.start+i*self.step, 10, 20, 1, 12, 100, 55, 10]
                                        for i in range(1, 4)], self.start+4*self.step)
        self.assertEqual(self.status(4), 'READY')
        self.assertEqual([c[4] for c in self.md.final_futures_minutes()], [10, 12, 12, 12])

    def test_long_disconnect_keeps_tracking_bounded(self):
        self.tick(0)
        self.tick(5000)
        self.assertLess(len(self.md.unfinalized_minutes), self.md.minute_klines.maxlen)
        self.assertEqual(self.status(5001), 'DATA_GAP')
