"""Durable native OI samples, keyed by venue; never stored as USD price proxies."""
import math
import sqlite3
from contextlib import closing
from pathlib import Path


class OiCache:
    def __init__(self, path='data/oi.sqlite'):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE IF NOT EXISTS oi (venue TEXT, symbol TEXT, ts INTEGER, '
                     'value REAL NOT NULL, received_ms INTEGER NOT NULL, origin TEXT NOT NULL, '
                     'PRIMARY KEY(venue,symbol,ts))')
        return conn

    def read(self, venue, symbol, now_ms, lookback_ms=86_400_000):
        with closing(self._connect()) as conn:
            return conn.execute('SELECT ts,value FROM oi WHERE venue=? AND symbol=? AND ts>=? AND ts<=? '
                                'ORDER BY ts', (venue, symbol, now_ms-lookback_ms, now_ms)).fetchall()

    def restore_and_write_live(self, venue, samples, restore, now_ms):
        """Restore a recent window and persist one bulk ticker response in one transaction."""
        if not samples and not restore:
            return {}
        with closing(self._connect()) as conn, conn:
            restored = {
                symbol: conn.execute(
                    'SELECT ts,value FROM oi WHERE venue=? AND symbol=? AND ts>=? AND ts<=? ORDER BY ts',
                    (venue, symbol, now_ms-7_200_000, now_ms)).fetchall()
                for symbol in restore
            }
            conn.executemany('INSERT OR REPLACE INTO oi VALUES (?,?,?,?,?,?)', [
                (venue, symbol, int(ts), float(value), now_ms, 'live')
                for symbol, (ts, value) in samples.items()
                if 0 < int(ts) <= now_ms and math.isfinite(value) and value > 0
            ])
            conn.executemany('DELETE FROM oi WHERE venue=? AND symbol=? AND ts<?', [
                (venue, symbol, now_ms-3*86_400_000) for symbol in samples
            ])
        return restored

    def write(self, venue, symbol, points, received_ms, origin):
        rows = []
        for ts, value in points:
            if not math.isfinite(float(value)) or float(value) <= 0 or int(ts) > received_ms or int(ts) <= 0:
                raise ValueError('invalid OI sample')
            rows.append((venue, symbol, int(ts), float(value), received_ms, origin))
        with closing(self._connect()) as conn, conn:
            # Backfill must never replace a live sample at the same timestamp.
            conn.executemany('INSERT INTO oi VALUES (?,?,?,?,?,?) ON CONFLICT(venue,symbol,ts) DO UPDATE SET '
                             'value=excluded.value,received_ms=excluded.received_ms,origin=excluded.origin '
                             "WHERE oi.origin != 'live' OR excluded.origin = 'live'", rows)
            conn.execute('DELETE FROM oi WHERE venue=? AND symbol=? AND ts<?',
                         (venue, symbol, received_ms-3*86_400_000))
