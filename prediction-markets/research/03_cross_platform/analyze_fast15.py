"""Analyze fast15.py output (fresh Polymarket-US books only) for the 15-min crypto Up/Down pair.
'confirmed' = top-of-book net > 0 on BOTH Kalshi reads taken right after a fresh (<=2 s old) PM-US book.
Per opportunity (window x direction, first confirmed snapshot) we take the depth-walk $ profit, conservative
min over both Kalshi reads, and cap it by capital C via its return on cost.
"""
from __future__ import annotations
import glob, json
import numpy as np, pandas as pd
from xplib import *

RES = Path(__file__).parent / "results"; RES.mkdir(exist_ok=True)
REG = ["pm_api_promo", "pm_api_list", "pm_app_tier1"]


def main():
    fs = sorted(glob.glob(str(RAW / "fast15" / "fast15_*.parquet")))
    d = pd.concat([pd.read_parquet(f) for f in fs], ignore_index=True)
    hours = (d.ts.max() - d.ts.min()) / 3600
    f = d[d.fresh & (d.pm_age_at_k1 <= 3.0)].copy()   # PM book <= 3 s old at the first Kalshi read
    f["kmid_proxy"] = np.where(f.direction == "K_YES+PM_NO", f.k_ask, 1 - f.k_ask)
    f["band"] = pd.cut(f.kmid_proxy, [-0.01, 0.1, 0.9, 1.01], labels=["<0.10", "0.10-0.90", ">0.90"])
    out = {"hours": round(hours, 2), "rows_total": int(len(d)), "rows_fresh": int(len(f)),
           "fresh_snapshots_per_asset": f.groupby("asset").size().div(2).astype(int).to_dict(),
           "median_pm_age_fresh_s": float(f.pm_age_at_k1.median()), "median_pm_age_stale_s": float(d[~d.fresh].pm_age_at_k1.median()) if (~d.fresh).any() else None}
    for reg in REG:
        f[f"conf_{reg}"] = (f[f"nettop_{reg}"] > 0) & (f[f"nettop2_{reg}"] > 0) & (f[f"netusd_{reg}"] > 0)
        st = d[~d.fresh]
        r = {"frac_fresh_rows_confirmed": round(float(f[f"conf_{reg}"].mean()), 4),
             "frac_stale_rows_confirmed": round(float(((st[f"nettop_{reg}"] > 0) & (st[f"nettop2_{reg}"] > 0)).mean()), 4) if len(st) else None,
             "by_band": f.groupby("band", observed=True)[f"conf_{reg}"].agg(["size", "mean"]).round(4).to_dict(orient="index")}
        c = f[f[f"conf_{reg}"]].sort_values("ts")
        opp = c.groupby(["k", "direction"]).first().reset_index()
        opp["ret_on_cost"] = opp[f"netusd_{reg}"] / opp[f"cost_{reg}"]
        r.update({"opportunities": int(len(opp)), "opportunities_per_day": round(len(opp) / hours * 24, 1),
                  "windows_with_opp": int(opp.k.nunique()),
                  "median_net_usd": round(float(opp[f"netusd_{reg}"].median()), 3) if len(opp) else None,
                  "mean_net_usd": round(float(opp[f"netusd_{reg}"].mean()), 3) if len(opp) else None,
                  "median_contracts": round(float(opp[f"contracts_{reg}"].median()), 1) if len(opp) else None,
                  "median_ret_on_cost": round(float(opp.ret_on_cost.median()), 5) if len(opp) else None,
                  "median_secs_to_close": float(opp.secs_to_close.median()) if len(opp) else None})
        for C in (100, 500, 1000, 5000):
            capped = np.minimum(opp[f"netusd_{reg}"], opp.ret_on_cost * C / 2)  # capital split across 2 venues
            r[f"usd_per_day_cap{C}"] = round(float(capped.sum()) / hours * 24, 2) if len(opp) else 0.0
        # persistence: same window+direction confirmed on the next fresh snapshot (~30 s later)?
        if len(c):
            g = f.sort_values("ts").groupby(["k", "direction"])[f"conf_{reg}"]
            nxt = g.shift(-1)
            m = f[f"conf_{reg}"] & nxt.notna()
            r["p_still_confirmed_next_fresh_snapshot"] = round(float(nxt[m].astype(bool).mean()), 3) if m.any() else None
        out[reg] = r
        if reg == "pm_api_promo":
            opp.to_csv(RES / "fast15_opportunities_api_promo.csv", index=False)
    (RES / "fast15_summary.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps(out, indent=1, default=str))


if __name__ == "__main__":
    main()
