"""Backtest statistics helpers."""
from __future__ import annotations
import numpy as np
import pandas as pd


def bootstrap_ci(x, stat=np.mean, n=5000, alpha=0.05, block: int | None = None, seed=0):
    """Percentile bootstrap CI. block=k uses a moving-block bootstrap for
    autocorrelated series (e.g. daily PnL)."""
    x = np.asarray(x, dtype=float)
    rng = np.random.default_rng(seed)
    if len(x) == 0:
        return (np.nan, np.nan)
    stats = np.empty(n)
    if not block or block <= 1:
        for i in range(n):
            stats[i] = stat(x[rng.integers(0, len(x), len(x))])
    else:
        nb = int(np.ceil(len(x) / block))
        starts_max = max(1, len(x) - block + 1)
        for i in range(n):
            st = rng.integers(0, starts_max, nb)
            idx = (st[:, None] + np.arange(block)[None, :]).ravel()[:len(x)]
            stats[i] = stat(x[idx])
    return (float(np.quantile(stats, alpha / 2)), float(np.quantile(stats, 1 - alpha / 2)))


def max_drawdown(equity) -> float:
    e = np.asarray(equity, dtype=float)
    peak = np.maximum.accumulate(e)
    return float(np.max(peak - e)) if len(e) else 0.0


def summarize_trades(pnl: pd.Series, ts: pd.Series | None = None, capital: float | None = None) -> dict:
    """pnl: per-trade net PnL in dollars (after fees). ts: trade close timestamps."""
    pnl = pd.Series(pnl, dtype=float).reset_index(drop=True)
    wins, losses = pnl[pnl > 0], pnl[pnl <= 0]
    out = {
        "n_trades": int(len(pnl)), "total_net": float(pnl.sum()),
        "mean_per_trade": float(pnl.mean()) if len(pnl) else np.nan,
        "mean_ci95": bootstrap_ci(pnl.values),
        "win_rate": float((pnl > 0).mean()) if len(pnl) else np.nan,
        "avg_win": float(wins.mean()) if len(wins) else np.nan,
        "avg_loss": float(losses.mean()) if len(losses) else np.nan,
        "profit_factor": float(wins.sum() / -losses.sum()) if losses.sum() < 0 else np.inf,
        "max_drawdown": max_drawdown(pnl.cumsum().values),
    }
    if ts is not None and len(pnl):
        t = pd.to_datetime(pd.Series(ts).reset_index(drop=True), utc=True)
        m = pnl.groupby(t.dt.to_period("M")).sum()
        out.update({"monthly": {str(k): round(float(v), 2) for k, v in m.items()},
                    "worst_month": float(m.min()), "pct_months_profitable": float((m > 0).mean()),
                    "mean_month": float(m.mean())})
    if capital:
        out["return_on_capital"] = out["total_net"] / capital
    return out
