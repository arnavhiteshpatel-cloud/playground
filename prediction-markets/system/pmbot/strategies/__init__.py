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
}


def load(name: str):
    if name not in REGISTRY:
        raise KeyError(f"unknown strategy {name}; known: {sorted(REGISTRY)}")
    mod, cls = REGISTRY[name].split(":")
    return getattr(importlib.import_module(mod), cls)
