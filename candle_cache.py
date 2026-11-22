"""Durable raw exchange candles, isolated from journal evidence.

SQLite WAL writes occur only on worker threads; keys include venue and market
so spot/futures and exchange prices cannot be silently interchanged.
"""
import json
import sqlite3
from contextlib import closing
from pathlib import Path


class CandleCache:
    def __init__(self, path='data/candles.sqlite'):
        self.path = Path(path)

    def _connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, timeout=10)
        conn.execute('PRAGMA journal_mode=WAL')
        conn.execute('CREATE TABLE IF NOT EXISTS candles (venue TEXT, market TEXT, symbol TEXT, tf TEXT, '
                     'ts INTEGER, payload TEXT NOT NULL, PRIMARY KEY(venue,market,symbol,tf,ts))')
        return conn

    def read(self, venue, market, symbol, tf, limit, before=2**63-1):
        with closing(self._connect()) as conn, conn:
            rows = conn.execute('SELECT payload FROM candles WHERE venue=? AND market=? AND symbol=? AND tf=? '
                                'AND ts<? ORDER BY ts DESC LIMIT ?', (venue, market, symbol, tf, before, limit)).fetchall()
        return [json.loads(r[0]) for r in reversed(rows)]

    def write(self, venue, market, symbol, tf, rows):
        with closing(self._connect()) as conn, conn:
            conn.executemany('INSERT OR REPLACE INTO candles VALUES (?,?,?,?,?,?)',
                             [(venue, market, symbol, tf, int(row[0]), json.dumps(row)) for row in rows])
