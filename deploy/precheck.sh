#!/bin/sh
# Pre-start gate (systemd ExecStartPre and before a manual restart): undefined names / syntax errors and a broken
# import of the scan path stop the start instead of a bot that fails in its scan loop (the oi_signal outage, eng-128).
set -e
cd "$(dirname "$0")/.."
PY=${EDGEHUNTER_PYTHON:-.venv/bin/python}
# The running service must be reproducible from a commit.  Manual/local checks
# stay permissive unless the unit sets EDGEHUNTER_REQUIRE_CLEAN=1.
if [ "${EDGEHUNTER_REQUIRE_CLEAN:-0}" = 1 ]; then
  if ! git diff --quiet || ! git diff --cached --quiet || [ -n "$(git status --porcelain --untracked-files=all)" ]; then
    echo "refusing production start: working tree is dirty" >&2
    git status --short >&2
    exit 1
  fi
fi
# Runtime precheck covers executable application code; tests are checked by the
# development workflow, not the service-start gate.
[ -x .venv/bin/ruff ] && .venv/bin/ruff check --no-cache --select F,E9 \
  --exclude .claude,tests -q .
$PY -c "import scanner, executor, webui, briefing, strategies.structure" >/dev/null
$PY -m pip check
# Lettered releases are valid feature-gate versions, but live evidence must
# remain on one exact release (eng-169l and eng-169m are never interchangeable).
$PY - <<'PY'
from config import CONFIG
from core.versioning import version_key
def valid_version(value):
    if not isinstance(value, str) or not value:
        return False
    if value.startswith('v2-'):
        return len(value) > 3 and all(c.isalnum() or c in '._-' for c in value[3:])
    return version_key(value) != (0, '')

v = CONFIG.journal.logic_version
if not valid_version(v):
    raise SystemExit(f'invalid logic version: {v!r}')
if CONFIG.journal.verdict_since and not valid_version(CONFIG.journal.verdict_since):
    raise SystemExit(f'invalid verdict_since version: {CONFIG.journal.verdict_since!r}')
PY
# Strategy admission and demo execution stay closed during cleanup.
$PY - <<'PY'
from config import CONFIG
from strategies import STRATEGIES, SETUPS
if STRATEGIES or SETUPS or CONFIG.strategies.enabled:
    raise SystemExit('legacy strategy admission must remain empty during cleanup')
if CONFIG.executor.enabled:
    raise SystemExit('demo execution must remain disabled until execution blockers are fixed')
PY
