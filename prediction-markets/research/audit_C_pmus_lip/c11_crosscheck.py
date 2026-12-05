"""(a) Snapshot-level cross-check of team-09 side_eval vs this audit's walk_side on identical inputs (same tick, our q at
best, mode A); (b) tick effect (book-inferred vs metadata tick); (c) persistence: first vs second half of the window."""
import json, random, sys
from pathlib import Path
import numpy as np, pandas as pd
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "research/09_pmus_lip")); sys.path.insert(0, str(Path(__file__).parent))
import evaluate_shadow as E
import c6_rescore as C
from lipscore_pmus import walk_side
b, pr, em, meta = C.load()
rnd = random.Random(0); idx = rnd.sample(range(len(b)), 3000)
diff = []; tickdiff = []
for i in idx:
    r = b.iloc[i]
    bids = sorted([tuple(x) for x in json.loads(r.bids)], key=lambda x: -x[0]); asks = sorted([tuple(x) for x in json.loads(r.offers)], key=lambda x: x[0])
    if not bids or not asks or r.slug not in meta.index: continue
    t_inf = E.tick_of(bids + asks); t_meta = float(meta.loc[r.slug].tick)
    for T, D in ((500, 0.3), (5000, 0.5), (20000, 0.3)):
        tb, mb, okb, _ = E.side_eval(bids, T, D, t_inf, bids[0][0], 200, True)
        w = walk_side(bids, True, T, D, t_inf, bids[0][0], 200)
        s1 = mb / tb if okb and tb else 0; s2 = w["ours"] / w["total"] if w["reached"] and w["total"] else 0
        diff.append(abs(s1 - s2))
        w2 = walk_side(bids, True, T, D, t_meta, bids[0][0], 200)
        s3 = w2["ours"] / w2["total"] if w2["reached"] and w2["total"] else 0
        tickdiff.append((t_inf != t_meta, s2, s3))
d = np.array(diff); td = pd.DataFrame(tickdiff, columns=["tick_mismatch", "share_inferred", "share_meta"])
print(f"(a) side shares compared: {len(d)}, max |diff|={d.max():.2e}, n>1e-9: {(d > 1e-9).sum()}")
print(f"(b) tick mismatch in {td.tick_mismatch.mean():.1%} of cases; mean share inferred={td.share_inferred.mean():.4f} meta={td.share_meta.mean():.4f}")
# (c) persistence
r = pd.read_csv(Path(__file__).parent / "out/rescore_markets.csv")
top = r[(r.q == 200) & (r["mode"] == "B") & (r.divisor == "n_event")].nlargest(12, "reward_per_day").slug
pr = C.add_event_divisor(pr, em)
rows = []
for s in top:
    g = b[b.slug == s]; h = len(g) // 2
    m = meta.loc[s].to_dict(); rr = pr[pr.slug == s]
    a1 = C.sim_market(g.iloc[:h], rr, m, 200, "B", "n_event"); a2 = C.sim_market(g.iloc[h:], rr, m, 200, "B", "n_event")
    rows.append((s, round(a1["reward_per_day"], 2), round(a2["reward_per_day"], 2)))
p = pd.DataFrame(rows, columns=["slug", "first_half", "second_half"]); print("(c)\n", p.to_string(index=False))
print("sum first/second:", p.first_half.sum().round(2), p.second_half.sum().round(2), "spearman", p.first_half.rank().corr(p.second_half.rank()).round(2))
