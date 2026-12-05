"""Compare, for identical score states, when ESPN's public scoreboard JSON first showed the
score vs Kalshi's live-data endpoint (both polled from this machine; ESPN ~1/s, Kalshi ~1/5s).
Also Kalshi's provider timestamp score_last_updated_ts vs our detection. results/live_feed_compare.csv"""
import json, re
import numpy as np, pandas as pd
from common import RAW, RES
E = pd.read_parquet(RAW / "live_latency_espn.parquet"); K = pd.read_parquet(RAW / "live_latency_kalshi.parquet")
g = json.load(open(RAW / "live_latency_games.json"))
norm = lambda s: re.sub(r"[^a-z]", "", (s or "").lower())
rows = []
for mid, v in g.items():
    k = K[K.milestone_id == mid]
    if k.empty: continue
    subs = [norm(s) for s in v["markets"].values()]
    e = E[[any(x and (x in (norm(a), norm(b)) or norm(a).startswith(x)) for x in subs) and any(x and (x in (norm(c), norm(d)) or norm(c).startswith(x)) for x in subs)
           for a, b, c, d in zip(E.home_loc, E.home_name, E.away_loc, E.away_name)]]
    for r in k.itertuples():
        m = e[((e.home.astype(int) == r.home) & (e.away.astype(int) == r.away)) | ((e.home.astype(int) == r.away) & (e.away.astype(int) == r.home))]
        if m.empty: continue
        rows.append(dict(title=v["title"], league=v["league"], home=r.home, away=r.away, kalshi_detect=r.detect_ts,
                         espn_detect=m.detect_ts.min(), kalshi_provider_ts=r.score_last_updated_ts,
                         espn_minus_kalshi=m.detect_ts.min() - r.detect_ts,
                         kalshi_detect_minus_provider=r.detect_ts - (r.score_last_updated_ts or np.nan)))
d = pd.DataFrame(rows); d.to_csv(RES / "live_feed_compare.csv", index=False)
print("matched score states", len(d), d.league.value_counts().to_dict())
print("ESPN detect minus Kalshi detect (s):", d.espn_minus_kalshi.quantile([.1, .25, .5, .75, .9]).round(1).to_dict())
print("ESPN minus Kalshi PROVIDER ts (s):", (d.espn_detect - d.kalshi_provider_ts).quantile([.1, .5, .9]).round(1).to_dict())
print("Kalshi detect minus provider ts (s, incl. our 5s polling):", d.kalshi_detect_minus_provider.quantile([.1, .5, .9]).round(1).to_dict())
