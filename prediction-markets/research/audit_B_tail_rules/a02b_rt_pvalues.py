"""Audit B: RT one-sided p-values (film-cluster bootstrap) and Bonferroni x38 (Team 07's variant count).
Optimistic: a bootstrap cannot generate losses that were never observed."""
import numpy as np, importlib, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
a = importlib.import_module("a02_rt_audit")


def p1(t, by="film", B=20000):
    g = t.groupby(by).agg(s=("pnl", "sum"), n=("pnl", "size")); r = np.random.default_rng(3)
    i = r.integers(0, len(g), (B, len(g))); bm = g.s.values[i].sum(1) / g.n.values[i].sum(1)
    return (bm <= 0).mean()


for nm, (mode, slip) in {"close": ("close", 0), "worse_next_open+1c": ("worse_next_open", 0.01)}.items():
    t = a.trades(24, mode=mode, slip=slip)
    for per, s in (("train(clean OOS)", t[t.ct < a.SPLIT]), ("test", t[t.ct >= a.SPLIT]), ("pooled", t)):
        p = p1(s)
        print(f"{nm:20s} {per:17s} mean={s.pnl.mean()*100:+.2f}c  one-sided p={p:.4f}  Bonferroni x38={min(1, 38*p):.3f}")
