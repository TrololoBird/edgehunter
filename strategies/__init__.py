"""Source-gated strategy registry.

The registry is deliberately empty. Remaining modules under this package are
shared market-data and persisted-position helpers; removed playbooks are not
available as runtime fallbacks.

To admit a v2 strategy, add a reviewed ``SourceRecord`` with a primary URL and
the exact rule fragment used by the implementation, then register the new
implementation here. Configuration alone can never enable an unverified
strategy.
"""
from __future__ import annotations

from typing import Dict, Optional, Tuple

from core.source_manifest import SOURCE_MANIFEST_VERSION, VERIFIED_SOURCE_RECORDS, source_manifest_hash
from strategies.base import PlanInput, Strategy, finalize_card_levels


# Deliberately empty during the rebuild. Old strategy classes are not a
# fallback and are never made eligible by a configuration value.
STRATEGIES: Dict[str, Strategy] = {}
SETUPS: Dict[str, Tuple[str, int]] = {}
_OBJ: Dict[str, Strategy] = {}


def strategy_of(group_key: str) -> Optional[Strategy]:
    return _OBJ.get(group_key)


def entry_levels_for(plan: dict, entry: float, extreme, direction: int):
    """Dispatch only a source-verified strategy contract."""
    strategy = strategy_of(str(plan.get('setup') or plan.get('group_key') or ''))
    if strategy is None:
        strategy = STRATEGIES.get(str(plan.get('strategy') or ''))
    if strategy is None:
        raise ValueError(f"unregistered or unverified playbook: {plan.get('setup') or plan.get('strategy')}")
    levels = strategy.entry_levels(plan, entry, extreme, direction)
    return finalize_card_levels(plan, levels, direction)


__all__ = [
    "PlanInput", "Strategy", "STRATEGIES", "SETUPS", "strategy_of", "entry_levels_for",
    "SOURCE_MANIFEST_VERSION", "VERIFIED_SOURCE_RECORDS", "source_manifest_hash",
]
