# Edgehunter

Edgehunter is a market analysis bot with a web dashboard, durable trade journal,
risk controls, and an optional BingX demo executor. The market data, scanner,
position lifecycle, journal, and UI remain in the live application.

The legacy strategy registry is empty; the bot currently has no admitted trade
strategy. Restored waiting cards from older logic are expired and journaled;
already-entered positions retain their saved exit management. Demo execution
remains disabled. Do not enable it without a separate review of reconciliation,
in-flight risk limits, order identity, and restart behavior.

Machine-learning inference, training, serialized ML models, and ML-only
dependencies have been removed. This checkout is intended to start with empty
runtime history: do not copy old candle caches, signal journals, demo-trade
databases, or scanner state into a fresh installation. The v2 runtime creates
new files under `data/` as it runs. Tracked market-analysis defaults in `models/`
are application inputs, not historical runtime databases.

## Development

The project targets Python 3.14. Install runtime dependencies from
`requirements.txt`; install development tools from `requirements-dev.txt`.

```bash
python -m pip install -r requirements.txt -c constraints.txt
python -m pip install -r requirements-dev.txt
python -m compileall -q .
pytest -q
```

Run the application with `python main.py` or `python main.py --no-web`. Keep
credentials in environment variables and local-only settings in the ignored
`config.local.toml` file.

## Data and demo safety

The journal and statistics describe newly collected observations; they do not
prove profitability. The demo executor is not a production exchange connector.
