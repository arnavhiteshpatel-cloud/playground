"""Cross-venue market matcher: Kalshi <-> Polymarket US (public data only).

Produces data/raw/03_cross_platform/pairs_<ts>.json and pairs_latest.json.
Each pair: one Kalshi market + one Polymarket-US market whose payoff is (claimed) identical,
with `pm_long_is_k_yes` orientation and an `equivalence` grade from rule-text checks:

  crypto_above   KX{BTC,ETH,SOL,XRP}D  <-> PM-US ABOVE_BELOW ladder   (same CF RTI 60-s avg, same instant)
  crypto_range   KX{BTC,ETH,SOLE,XRP}  <-> PM-US RANGE ladder          (same bounds)
  crypto_updown  KX{BTC,ETH,SOL,XRP}15M <-> PM-US UP_DOWN 15m          (same window, ties -> Up/Yes on both)
  sports_ml      KX{NBA,NFL,NHL,NCAAMB,NCAAWB,NCAAF}GAME, KXUFCFIGHT <-> PM-US moneyline
  fed            KXFEDDECISION <-> PM-US rdc-usfed-fomc-*
  cpi            KXCPI / KXCPIYOY / KXCPICORE / KXCPICOREYOY <-> PM-US cpic-*

Rule texts of both legs are stored in the pair so equivalence can be audited.
"""
from __future__ import annotations
import json, re, sys, time
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from xplib import *

TOL = 1e-6


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def q(m, k):
    v = (m.get(k) or {}).get("value")
    return float(v) if v not in (None, "") else None


def pm_amt(a):
    return float(a["value"]) if a and a.get("value") not in (None, "") else None


# ------------------------------------------------------------------ crypto
K_CRYPTO_ABOVE = {"btc": "KXBTCD", "eth": "KXETHD", "sol": "KXSOLD", "xrp": "KXXRPD"}
K_CRYPTO_RANGE = {"btc": "KXBTC", "eth": "KXETH", "sol": "KXSOLE", "xrp": "KXXRP"}
K_CRYPTO_15M = {"btc": "KXBTC15M", "eth": "KXETH15M", "sol": "KXSOL15M", "xrp": "KXXRP15M"}


def match_crypto(pm_crypto, kcache):
    pairs = []
    for m in pm_crypto:
        a = m.get("assetPriceTerms") or {}
        if not a or (a.get("asset") or {}).get("assetClass") != "ASSET_CLASS_CRYPTO":
            continue
        sym = a["asset"]["symbol"]
        mt = a.get("marketType")
        dec = a.get("priceDecimals") or 2
        tick = 10 ** (-dec)
        we = iso(a.get("windowEnd"))
        if mt == "ASSET_PRICE_MARKET_TYPE_ABOVE_BELOW" and sym in K_CRYPTO_ABOVE:
            strike = pm_amt(a.get("strike"))
            for k in kcache[K_CRYPTO_ABOVE[sym]]:
                if iso(k["close_time"]) != we or strike is None:
                    continue
                st, fl = k.get("strike_type"), k.get("floor_strike")
                if fl is None: continue
                ok = (st == "greater" and 0 < strike - fl <= tick + TOL) or (st == "greater_or_equal" and abs(strike - fl) < TOL)
                if ok:
                    pairs.append(_pair("crypto_above", k, m, True, "exact",
                                       f"K: avg > {fl} (unrounded avg); PM: round(avg,{dec}) >= {strike}. Differ only if avg in ({fl},{strike}-{tick/2}) ~ measure-zero. "
                                       "Data-gap tail: Kalshi XRP rules say incomplete data -> No; PM-US defers settlement."))
        elif mt == "ASSET_PRICE_MARKET_TYPE_RANGE" and sym in K_CRYPTO_RANGE:
            lo, hi = pm_amt(a.get("rangeLower")), pm_amt(a.get("rangeUpper"))
            for k in kcache[K_CRYPTO_RANGE[sym]]:
                if iso(k["close_time"]) != we: continue
                st, fl, cp = k.get("strike_type"), k.get("floor_strike"), k.get("cap_strike")
                ok = False
                if st == "between" and lo is not None and hi is not None and fl is not None and cp is not None:
                    ok = abs(fl - lo) < TOL and abs(cp - hi) < tick + TOL
                elif st == "greater" and hi is None and lo is not None and fl is not None:
                    ok = 0 < lo - fl <= tick + TOL
                elif st == "less" and lo is None and hi is not None and cp is not None:
                    ok = 0 < cp - hi <= tick + TOL
                if ok:
                    pairs.append(_pair("crypto_range", k, m, True, "near_exact",
                                       f"K {st} floor={fl} cap={cp}; PM [{lo},{hi}] inclusive at {dec}dp. Boundary rounding may differ by <1 tick."))
        elif mt == "ASSET_PRICE_MARKET_TYPE_UP_DOWN" and a.get("horizon") == "15m" and sym in K_CRYPTO_15M:
            ws = iso(a.get("windowStart"))
            for k in kcache[K_CRYPTO_15M[sym]]:
                if iso(k["close_time"]) == we and iso(k["open_time"]) == ws:
                    pairs.append(_pair("crypto_updown15", k, m, True, "exact",
                                       "Both: Yes/Up iff 60-s simple avg of CF RTI before close >= same avg before open (2dp). Ties -> Yes/Up on both."))
    return pairs


# ------------------------------------------------------------------ sports
K_SPORT = {"nba": "KXNBAGAME", "nfl": "KXNFLGAME", "nhl": "KXNHLGAME", "cbb": "KXNCAAMBGAME",
           "wcbb": "KXNCAAWBGAME", "cfb": "KXNCAAFGAME", "ufc": "KXUFCFIGHT"}
MONTHS = {m: i + 1 for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split())}


def norm(s):
    return re.sub(r"[^a-z0-9 ]", "", (s or "").lower().replace("(w)", "")).strip()


def k_event_date(evt):
    mm = re.search(r"-(\d\d)([A-Z]{3})(\d\d)", evt)
    if not mm: return None
    return f"20{mm.group(1)}-{MONTHS[mm.group(2)]:02d}-{mm.group(3)}"


def team_keys(side):
    t = side.get("team") or {}
    keys = {norm(t.get(x)) for x in ("name", "safeName", "alias", "abbreviation", "displayAbbreviation")}
    keys.add(norm(side.get("description")))
    return {k for k in keys if k}


def name_match(kname, keys):
    kn = norm(kname)
    if not kn: return False
    for k in keys:
        if kn == k or (len(kn) >= 4 and (k.startswith(kn + " ") or k.startswith(kn))) or (len(k) >= 5 and kn.startswith(k)):
            return True
    return False


def match_sports(pm_ml, kcache):
    pairs = []
    for lg, ser in K_SPORT.items():
        evs = defaultdict(list)
        for k in kcache[ser]:
            evs[k["event_ticker"]].append(k)
        kidx = defaultdict(list)
        for e, ks in evs.items():
            kidx[k_event_date(e)].append((e, ks))
        for m in pm_ml:
            if f"-{lg}-" not in m["slug"][:12]: continue
            sides = m.get("marketSides") or []
            if len(sides) != 2: continue
            mdate = re.search(r"(\d{4}-\d\d-\d\d)$", m["slug"])
            if not mdate: continue
            d0 = mdate.group(1)
            long_side = [s for s in sides if s.get("long")]
            short_side = [s for s in sides if not s.get("long")]
            if not long_side or not short_side: continue
            lk, sk = team_keys(long_side[0]), team_keys(short_side[0])
            labbr = norm((long_side[0].get("team") or {}).get("abbreviation")).upper()
            sabbr = norm((short_side[0].get("team") or {}).get("abbreviation")).upper()
            cands = []
            for dd in {d0, (datetime.fromisoformat(d0) + timedelta(days=1)).date().isoformat()}:
                for e, ks in kidx.get(dd, []):
                    if len(ks) != 2: continue
                    sufs = {k["ticker"].rsplit("-", 1)[1]: k for k in ks}
                    # 1) code match
                    if labbr in sufs and sabbr in sufs and labbr != sabbr:
                        cands.append((e, sufs[labbr], sufs[sabbr], "code")); continue
                    # 2) name match
                    a = [k for k in ks if name_match(k.get("yes_sub_title"), lk)]
                    b = [k for k in ks if name_match(k.get("yes_sub_title"), sk)]
                    if len(a) == 1 and len(b) == 1 and a[0] is not b[0]:
                        cands.append((e, a[0], b[0], "name"))
            if len(cands) != 1:
                continue
            e, ka, kb, how = cands[0]
            note = f"match_by={how}; PM long={long_side[0].get('description')}; K A={ka.get('yes_sub_title')} B={kb.get('yes_sub_title')}"
            grade = "near_exact"
            pairs.append(_pair("sports_ml", ka, m, True, grade, note))
            pairs.append(_pair("sports_ml", kb, m, False, grade, note))
    return pairs


# ------------------------------------------------------------------ macro
FED_MAP = {"H26": "hike50", "H25": "hike25", "H0": "nochng", "C25": "cut25", "C26": "cut50"}
CPI_MAP = {"KXCPI": "uscpi-{mon}-mom", "KXCPIYOY": "uscpi-{mon}-yoy", "KXCPICORE": "uscpicore-{mon}-mom",
           "KXCPICOREYOY": "uscpicore-{mon}-yoy"}


def pct_slug(x):
    s = f"{abs(x):.1f}".replace(".", "pt")
    return ("gtneg" if x < 0 else "gt") + s + "pct"


def match_macro(pm_macro, kcache):
    pairs = []
    by_slug = {m["slug"]: m for m in pm_macro}
    for k in kcache["KXFEDDECISION"]:
        ev, suf = k["event_ticker"], k["ticker"].rsplit("-", 1)[1]
        if suf not in FED_MAP: continue
        cands = [m for s, m in by_slug.items() if s.startswith("rdc-usfed-fomc-") and s.endswith("-" + FED_MAP[suf])]
        # meeting date: K close_time date vs PM slug date
        kd = k["close_time"][:10]
        c = [m for m in cands if re.search(r"fomc-(\d{4}-\d\d-\d\d)", m["slug"]).group(1) == kd]
        if len(c) == 1:
            pairs.append(_pair("fed", k, c[0], True, "near_exact",
                               "Same FOMC meeting/bucket. K: meeting cancelled -> 'maintain'=Yes; PM: rounding rule for odd-size moves; cancellation per RDC.pdf terms."))
    mon_names = {i + 1: m for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}
    for ser, tmpl in CPI_MAP.items():
        for k in kcache[ser]:
            if k.get("strike_type") != "greater" or k.get("floor_strike") is None: continue
            mm = re.search(r"-(\d\d)([A-Z]{3})-", k["ticker"])
            mon = mon_names[MONTHS[mm.group(2)]]
            stem = "cpic-" + tmpl.format(mon=mon) + "-"
            c = [m for s, m in by_slug.items() if s.startswith(stem) and s.endswith("-" + pct_slug(k["floor_strike"]))]
            if len(c) == 1:
                pairs.append(_pair("cpi", k, c[0], True, "near_exact",
                                   "Both: BLS first-published 1-decimal value strictly above threshold; revisions ignored. "
                                   "Tail: data delay handling differs (K extends <=6 mo after shutdown; PM uses prior month after 3 mo)."))
    return pairs


# ------------------------------------------------------------------ common
def _pair(cat, k, m, orient, grade, note):
    return {
        "pair_id": f"{k['ticker']}|{m['slug']}",
        "category": cat,
        "kalshi_ticker": k["ticker"], "kalshi_event": k["event_ticker"],
        "kalshi_close_time": k["close_time"],
        "kalshi_title": f"{k.get('title')} / {k.get('yes_sub_title')}",
        "kalshi_rules": (k.get("rules_primary") or "") + " || " + (k.get("rules_secondary") or "")[:600],
        "kalshi_price_level_structure": k.get("price_level_structure"),
        "pmus_slug": m["slug"], "pmus_title": f"{m.get('question')} / {m.get('title')}",
        "pmus_end": (m.get("assetPriceTerms") or {}).get("windowEnd") or m.get("endDate"),
        "pmus_rules": (m.get("description") or "")[:1500],
        "pmus_tick": m.get("orderPriceMinTickSize"), "pmus_min_qty": m.get("minimumTradeQty"),
        "pm_long_is_k_yes": orient, "equivalence": grade, "note": note,
        "pm_game_start": m.get("gameStartTime") if cat == "sports_ml" else None,
    }


def load_kalshi(series_list):
    kc = {}
    for s in series_list:
        try:
            kc[s] = kalshi_open_markets(s)
        except Exception as e:
            print("kalshi err", s, e, file=sys.stderr); kc[s] = []
    return kc


def build_pairs(include=("crypto", "sports", "macro")):
    t0 = time.time()
    series = []
    if "crypto" in include:
        series += list(K_CRYPTO_ABOVE.values()) + list(K_CRYPTO_RANGE.values()) + list(K_CRYPTO_15M.values())
    if "sports" in include:
        series += list(K_SPORT.values())
    if "macro" in include:
        series += ["KXFEDDECISION"] + list(CPI_MAP)
    kc = load_kalshi(series)
    pairs, pm_all = [], {}
    if "crypto" in include:
        pmc = pmus_markets(categories="crypto", closed="false")
        pm_all.update({m["slug"]: m for m in pmc})
        pairs += match_crypto(pmc, kc)
    if "sports" in include:
        pms = pmus_markets(categories="sports", marketTypes="moneyline", closed="false")
        pm_all.update({m["slug"]: m for m in pms})
        pairs += match_sports(pms, kc)
    if "macro" in include:
        pmm = pmus_markets(categories="macro", closed="false")
        pm_all.update({m["slug"]: m for m in pmm})
        pairs += match_macro(pmm, kc)
    return pairs, kc, pm_all, time.time() - t0


if __name__ == "__main__":
    pairs, kc, pm_all, dt = build_pairs()
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = RAW / "pairs"
    out.mkdir(exist_ok=True)
    (out / f"pairs_{ts}.json").write_text(json.dumps(pairs, indent=1))
    (out / "pairs_latest.json").write_text(json.dumps(pairs, indent=1))
    from collections import Counter
    print(f"{len(pairs)} pairs in {dt:.0f}s", Counter(p["category"] for p in pairs))
    print("kalshi open per series:", {k: len(v) for k, v in kc.items()})
