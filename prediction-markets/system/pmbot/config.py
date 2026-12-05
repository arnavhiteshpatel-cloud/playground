"""Configuration loading (TOML) and secret retrieval."""
from __future__ import annotations
import os, subprocess, tomllib
from dataclasses import dataclass, field
from pathlib import Path

HOME = Path(os.environ.get("PMBOT_HOME", Path.home() / ".pmbot"))


@dataclass
class RiskConfig:
    max_order_usd: float = 10.0          # max cost of a single order
    max_market_exposure_usd: float = 25.0  # max cost basis in one market
    max_event_exposure_usd: float = 50.0
    max_total_exposure_usd: float = 100.0  # across all open positions
    max_daily_loss_usd: float = 20.0       # realized+unrealized; trips kill switch
    max_weekly_loss_usd: float = 50.0
    max_open_orders: int = 20
    max_orders_per_minute: int = 30
    stale_data_seconds: float = 10.0       # refuse to trade on older market data
    min_edge_usd_per_contract: float = 0.01


@dataclass
class LiveConfig:
    enabled: bool = False
    confirm_phrase: str = "I-ACCEPT-REAL-MONEY-RISK"
    environment: str = "demo"   # "demo" or "prod"


@dataclass
class Config:
    mode: str = "paper"                       # paper | live | collect
    strategy: str = "noop"
    strategy_params: dict = field(default_factory=dict)
    starting_paper_balance: float = 500.0
    loop_seconds: float = 5.0
    data_dir: Path = HOME / "data"
    db_path: Path = HOME / "pmbot.sqlite"
    kill_switch_file: Path = HOME / "KILL"
    notify: dict = field(default_factory=dict)   # {"ntfy_topic": "...", "macos": true}
    risk: RiskConfig = field(default_factory=RiskConfig)
    live: LiveConfig = field(default_factory=LiveConfig)


def load(path: str | Path | None) -> Config:
    cfg = Config()
    if path:
        raw = tomllib.loads(Path(path).read_text())
        for k, v in raw.items():
            if k == "risk":
                cfg.risk = RiskConfig(**v)
            elif k == "live":
                cfg.live = LiveConfig(**v)
            elif k in ("data_dir", "db_path", "kill_switch_file"):
                setattr(cfg, k, Path(os.path.expanduser(v)))
            elif hasattr(cfg, k):
                setattr(cfg, k, v)
            else:
                raise ValueError(f"unknown config key: {k}")
    cfg.data_dir.mkdir(parents=True, exist_ok=True)
    cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
    return cfg


def get_secret(name: str) -> str | None:
    """Look up a secret: env var first (PMBOT_<NAME>), then macOS Keychain
    (service 'pmbot', account <name>). Returns None if absent."""
    env = os.environ.get(f"PMBOT_{name.upper()}")
    if env:
        return env
    try:
        out = subprocess.run(["security", "find-generic-password", "-s", "pmbot", "-a", name, "-w"],
                             capture_output=True, text=True, timeout=5)
        if out.returncode == 0:
            return out.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return None
