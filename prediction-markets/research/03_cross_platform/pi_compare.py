"""One-shot PredictIt <-> Kalshi comparison for long-dated 2028 US presidential markets
(nominee R/D, winner person, winner party). Matches contracts by candidate surname.
Box = buy YES on one venue + buy NO on the other. PredictIt fee: 10% of profit on a winning
position (withdrawal fee status unverified, see REPORT). Kalshi taker 0.07*p*(1-p).
Writes data/raw/03_cross_platform/predictit/pi_kalshi_<ts>.parquet"""
from __future__ import annotations
import re, time
from datetime import datetime, timezone
import pandas as pd
from xplib import *

OUT = RAW / "predictit"; OUT.mkdir(exist_ok=True)
MAP = {8152: "KXPRESNOMR", 8153: "KXPRESNOMD", 8171: "KXPRESPERSON", 8181: "KXPRESPARTY"}


def main():
    d = http.get_json("https://www.predictit.org/api/marketdata/all/")
    pim = {m["id"]: m for m in d["markets"]}
    rows, ts = [], time.time()
    for mid, ser in MAP.items():
        if mid not in pim: continue
        ks = [k for k in kalshi_open_markets(ser) if ("2028" in k["event_ticker"] or "-28" in k["event_ticker"])]
        obs = kalshi_orderbooks([k["ticker"] for k in ks])
        for c in pim[mid]["contracts"]:
            nm = c["name"].split()[-1].lower() if mid != 8181 else c["name"][:3].lower()
            cand = [k for k in ks if (k.get("yes_sub_title") or "").lower().split()[-1].startswith(nm) or
                    (mid == 8181 and (k.get("yes_sub_title") or "").lower().startswith(nm))]
            if len(cand) != 1: continue
            k = cand[0]
            yb, ya = kalshi_levels(obs.get(k["ticker"], {}))
            py, pn = c.get("bestBuyYesCost"), c.get("bestBuyNoCost")
            close = datetime.fromisoformat(k["close_time"].replace("Z", "+00:00")).timestamp()
            yrs = (close - ts) / 3.156e7
            for dname, pi_p, k_p in (("PI_YES+K_NO", py, 1 - yb[0][0] if yb else None),
                                     ("PI_NO+K_YES", pn, ya[0][0] if ya else None)):
                if pi_p is None or k_p is None: continue
                gross = 1 - pi_p - k_p
                # worst case fee: PI leg wins -> 10% of its profit; K taker fee
                net = gross - 0.10 * (1 - pi_p) - 0.07 * k_p * (1 - k_p)
                rows.append({"ts": ts, "pi_market": pim[mid]["name"], "pi_contract": c["name"], "kalshi": k["ticker"],
                             "direction": dname, "pi_price": pi_p, "k_price": k_p, "gross": round(gross, 4),
                             "net_worst": round(net, 4), "years_to_close": round(yrs, 2),
                             "ann_ret_worst": round((1 + net / (pi_p + k_p)) ** (1 / max(yrs, 1e-3)) - 1, 4) if net > -1 else None})
    df = pd.DataFrame(rows)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    df.to_parquet(OUT / f"pi_kalshi_{stamp}.parquet", index=False)
    return df


if __name__ == "__main__":
    df = main()
    pd.set_option("display.width", 200)
    print(len(df), "rows; gross>0:", (df.gross > 0).sum(), "net_worst>0:", (df.net_worst > 0).sum())
    print(df.sort_values("gross", ascending=False).head(12).to_string(index=False))
