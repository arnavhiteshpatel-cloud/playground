"""Independent implementation of the Kalshi LIP snapshot score (CFTC filing rules10142633813, App. B s.5;
help.kalshi.com article 13823851). Written from the rule text, not from Team 08's code."""
import math

def tick_size(pls, price):
    if pls == "deci_cent":
        return 0.001
    if pls == "tapered_deci_cent":
        return 0.001 if (price < 0.10 or price > 0.90) else 0.01
    return 0.01

def side(levels, target, df, pls, my_px=None, my_qty=0.0):
    """levels: iterable of (price_dollars, qty). Returns dict(valid, my_share, ref, best, n_qual_levels, qual_size)."""
    book = {}
    for p, q in levels:
        p = round(float(p), 4); book[p] = book.get(p, 0.0) + float(q)
    mine = 0.0
    if my_px is not None and my_qty > 0:
        p = round(float(my_px), 4); book[p] = book.get(p, 0.0) + my_qty; mine = my_qty
    if not book:
        return dict(valid=False, my_share=0.0, ref=None, best=None, qual=0.0)
    px = sorted(book, reverse=True)
    cum, ref, qual = 0.0, None, []
    for p in px:
        cum += book[p]; qual.append(p)
        if ref is None and cum >= target / 5:
            ref = p
        if cum >= target:
            break
    if cum < target:
        return dict(valid=False, my_share=0.0, ref=ref, best=px[0], qual=cum)
    tot = my = 0.0
    for p in qual:
        n = 0 if p >= ref else int(round((ref - p) / tick_size(pls, ref)))
        w = df ** n
        tot += book[p] * w
        if my_px is not None and abs(p - round(my_px, 4)) < 1e-9:
            my += mine * w
    return dict(valid=True, my_share=my / tot if tot else 0.0, ref=ref, best=px[0], qual=cum)

def ref_price(levels, target):
    """Reference price of the book WITHOUT our order (first level where cum >= target/5)."""
    book = {}
    for p, q in levels:
        p = round(float(p), 4); book[p] = book.get(p, 0.0) + float(q)
    cum = 0.0
    for p in sorted(book, reverse=True):
        cum += book[p]
        if cum >= target / 5:
            return p
    return min(book) if book else None
