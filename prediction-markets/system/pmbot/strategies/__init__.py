"""Strategy plugins. A strategy receives market snapshots and returns OrderIntents.
Register new strategies in REGISTRY."""
from __future__ import annotations
import importlib


class Strategy:
    name = "base"

    def __init__(self, api, params: dict, ledger):
        self.api, self.params, self.ledger = api, params, ledger

    def universe(self) -> list[dict]:
        """Return the list of markets to look at this cycle (dicts from GET /markets)."""
        return []

    def decide(self, market: dict, book: dict, positions: dict) -> list:
        """Return a list of risk.OrderIntent."""
        return []

    def maker_fees(self, market: dict) -> bool:
        return False


class Noop(Strategy):
    name = "noop"


REGISTRY = {
    "noop": "pmbot.strategies:Noop",
    "crypto15_fav": "pmbot.strategies.tail:Crypto15Favourite",
    "rt_tail": "pmbot.strategies.tail:RottenTomatoesTail",
}


def _cls(name: str):
    mod, cls = REGISTRY[name].split(":")
    return getattr(importlib.import_module(mod), cls)


def load(name: str):
    """Return a factory(api, params, ledger). "a+b" runs several strategies in one process."""
    names = [n.strip() for n in name.split("+") if n.strip()]
    for n in names:
        if n not in REGISTRY:
            raise KeyError(f"unknown strategy {n}; known: {sorted(REGISTRY)}")
    if len(names) == 1:
        return _cls(names[0])
    from .tail import Multi
    return lambda api, params, ledger: Multi(api, params, ledger, [_cls(n)(api, params, ledger) for n in names])

