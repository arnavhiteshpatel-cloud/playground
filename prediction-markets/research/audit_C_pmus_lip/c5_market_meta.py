"""Fetch tick size / createdAt / status for every market in the team-09 shadow selections (public GET /v1/market/slug).
Output: data/raw/audit_C_pmus_lip/market_meta.parquet"""
import glob, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
RAW = ROOT / "data/raw/09_pmus_lip"; OUT = ROOT / "data/raw/audit_C_pmus_lip"
slugs = set()
for f in glob.glob(str(RAW / "books_*.parquet")) + glob.glob(str(RAW / "targeted/books_*.parquet")):
    slugs |= set(pd.read_parquet(f, columns=["slug"]).slug)
old = pd.read_parquet(OUT / "market_meta.parquet") if (OUT / "market_meta.parquet").exists() else pd.DataFrame(columns=["slug"])
rows = old.to_dict("records")
for s in sorted(slugs - set(old.slug)):
    try:
        m = get_json(f"https://gateway.polymarket.us/v1/market/slug/{s}", timeout=20).get("market", {})
    except Exception as e:
        print("fail", s, e); continue
    rows.append({"slug": s, "tick": m.get("orderPriceMinTickSize"), "createdAt": m.get("createdAt"), "status": m.get("status"),
                 "gameStartTime": m.get("gameStartTime"), "endDate": m.get("endDate"), "feeCoefficient": m.get("feeCoefficient"),
                 "minimumTradeQty": m.get("minimumTradeQty"), "sportsMarketType": m.get("sportsMarketType")})
pd.DataFrame(rows).to_parquet(OUT / "market_meta.parquet"); print(len(rows))
