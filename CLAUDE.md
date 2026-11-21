# Contributor notes

- Read `README.md` and inspect the current source and tests before changing the
  running bot.
- Keep the strategy registry empty and the demo executor disabled until a
  separate execution-safety review is complete.
- Do not remove or rewrite SQLite trade history, market data, recorder output,
  or user statistics as part of source cleanup.
- Keep market-data, scanner, journal, risk, executor, and web UI responsibilities
  intact. Avoid adding framework layers for future strategies.
- Do not treat generated analysis artifacts as current truth; verify behavior
  against code and tests.
- Run focused tests for a change and the full `pytest -q`, `compileall`, and
  deploy precheck before reporting a completed cleanup. Do not start the demo
  executor as a validation step.

The project targets Python 3.14. Keep credentials in environment variables and
local-only settings in the ignored `config.local.toml`.
