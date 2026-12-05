"""Census of Kalshi series fee_type / fee_multiplier + scheduled fee changes (public API).
Writes data/raw/01_platforms/kalshi_series_fees.parquet and kalshi_fee_changes.json."""
import sys, json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
import pandas as pd
from pm.http import get_json
BASE = "https://api.elections.kalshi.com/trade-api/v2"
out = ROOT / "data/raw/01_platforms"; out.mkdir(parents=True, exist_ok=True)
d = get_json(f"{BASE}/series", {})
ser = d.get("series", [])
rows = [{k: s.get(k) for k in ("ticker", "title", "category", "frequency", "fee_type", "fee_multiplier", "volume_fp", "exchange_index")} for s in ser]
df = pd.DataFrame(rows)
df["volume"] = pd.to_numeric(df["volume_fp"], errors="coerce")
df.to_parquet(out / "kalshi_series_fees.parquet")
fc = get_json(f"{BASE}/series/fee_changes", {"show_historical": "true"})
(out / "kalshi_fee_changes.json").write_text(json.dumps(fc, indent=1))
print("n series", len(df))
print(df.groupby(["fee_type", "fee_multiplier"]).agg(n=("ticker", "size"), vol=("volume", "sum")).sort_values("vol", ascending=False).to_string())
print(df.groupby(["category", "fee_type"]).agg(n=("ticker", "size"), vol=("volume", "sum")).sort_values("vol", ascending=False).head(40).to_string())
print("fee changes:", len(fc.get("series_fee_change_arr", [])))
