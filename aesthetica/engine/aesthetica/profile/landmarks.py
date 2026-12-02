"""Soft-tissue profile landmarks located on the anterior profile curve.

The same function is used (a) by the engine on the image silhouette and (b) by the ground-truth tool on the exact
midsagittal section of the validation head mesh, so detector and GT share one set of operational definitions.

Frame: x = anterior (the direction the face points), y = down. The caller rotates the curve into the head frame
(Frankfort-horizontal proxy, see ``pose.py``) before calling. Definitions (soft tissue; see research/profile/README.md
for sources):

* ``prn``  pronasale - most anterior point of the nasal tip (local maximum of x with the largest protrusion)
* ``n``    soft-tissue nasion - deepest point of the nasofrontal concavity, behind the chord g - prn (frame invariant)
* ``g``    soft-tissue glabella - most prominent point of the forehead above n, measured from the chord n - forehead
           point 45 mm (arc) above n (frame invariant)
* ``sn``   subnasale - columella-lip junction: point between prn and the first concavity below it with the largest
           distance behind the chord prn - ls
* ``c``    columella tangent point - tangent point of the line from sn to the lower nasal contour (upper arm of the
           nasolabial angle)
* ``ls``   labrale superius - most anterior point of the upper lip
* ``sto``  stomion - deepest point between the lips
* ``li``   labrale inferius - most anterior point of the lower lip
* ``sl``   soft-tissue B point / sublabiale - deepest point of the labiomental fold
* ``pg``   soft-tissue pogonion - most anterior point of the chin
* ``gn``   soft-tissue gnathion - chin-contour point farthest outside the chord pg - me
* ``me``   soft-tissue menton - strongest convex turn (curvature at 3 mm scale) of the chin outline into the
           submental outline, 3-40 mm below pg
* ``cer``  cervical point - innermost point between the submental area and the neck (Legan & Burstone: intersection
           of the submental and neck tangents, snapped to the contour)
* ``nk``   neck tangent point - tangent point of the anterior neck line from ``cer``
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from . import curve as C

LANDMARK_ORDER = ("g", "n", "prn", "c", "sn", "ls", "sto", "li", "sl", "pg", "gn", "me", "cer", "nk")
LANDMARK_NAMES = {
    "g": "Soft-tissue glabella", "n": "Soft-tissue nasion", "prn": "Pronasale", "c": "Columella tangent point",
    "sn": "Subnasale", "ls": "Labrale superius", "sto": "Stomion", "li": "Labrale inferius",
    "sl": "Soft-tissue B point / sublabiale (labiomental fold)", "pg": "Soft-tissue pogonion",
    "gn": "Soft-tissue gnathion", "me": "Soft-tissue menton", "cer": "Cervical point", "nk": "Anterior neck tangent point",
}
# which landmarks depend on the head frame (extremum along x/y) vs. frame-invariant constructions
FRAME_DEPENDENT = {"g", "n", "prn", "ls", "sto", "li", "sl", "pg"}


@dataclass
class Hit:
    name: str
    index: int
    xy: np.ndarray
    along_halfwidth: float          # half-width (curve units) of the arc interval within the flatness tolerance
    method: str
    note: str = ""


@dataclass
class ProfileLandmarks:
    curve: np.ndarray               # resampled, lightly smoothed curve used for detection (frame coords)
    s: np.ndarray                   # arc length
    unit: float                     # curve units per mm (scale hint)
    hits: dict = field(default_factory=dict)
    missing: dict = field(default_factory=dict)   # name -> reason
    extras: dict = field(default_factory=dict)    # dorsum hump, forehead points, neck length, ...

    def xy(self, name: str) -> Optional[np.ndarray]:
        h = self.hits.get(name)
        return None if h is None else h.xy


def _win(s: np.ndarray, s0: float, lo: float, hi: float) -> tuple[int, int]:
    """Index range [i0, i1) of samples with s0+lo <= s < s0+hi."""
    i0 = int(np.searchsorted(s, s0 + lo, "left"))
    i1 = int(np.searchsorted(s, s0 + hi, "right"))
    return max(0, i0), min(len(s), max(i1, i0))


def _flat(f, i, tol, i0, i1, s):
    a, b = C.flat_interval(f, i, tol, i0, i1)
    return 0.5 * (s[b] - s[a])


def locate(P: np.ndarray, unit: float, smooth_mm: float = 0.35, step_mm: float = 0.25,
           flat_tol_mm: float = 0.2, min_prom_mm: float = 0.4, coarse_mm: float = 1.2,
           prn_arc: Optional[tuple] = None) -> ProfileLandmarks:
    """Locate profile landmarks on the anterior profile polyline P (ordered top -> bottom, x anterior, y down).

    unit: curve units per millimetre (approximate is fine: used for window sizes / tolerances).
    coarse_mm: scale (Gaussian sigma along the curve) at which the alternating lip/chin and nasofrontal extrema are
      detected; positions are then refined on the fine curve within +-2.5 mm.
    prn_arc: optional (s_lo, s_hi) arc-length interval of P (curve units) that may contain the nasal tip (e.g. the
      face-skin part of the contour, so that a chest or shoulder bulge is never taken for the nose).
    """
    step = max(step_mm * unit, 1e-6)
    Q = C.resample(np.asarray(P, float), step)
    Q = C.smooth(Q, smooth_mm * unit / step)
    s = C.arclength(Q)
    x = Q[:, 0]
    y = Q[:, 1]
    xc = C.smooth(Q, coarse_mm * unit / step)[:, 0]
    mm = unit
    R = ProfileLandmarks(curve=Q, s=s, unit=unit)
    tol = flat_tol_mm * mm
    prom = min_prom_mm * mm

    def hit(name, i, method, half=0.0, note=""):
        R.hits[name] = Hit(name, int(i), Q[int(i)].copy(), float(half), method, note)

    def c2f(kind, i0, i1, prom_):
        """Extrema detected on the coarse curve, refined on the fine curve within +-2.5 mm arc."""
        out = []
        for i in C.local_extrema(xc, kind, prom_, i0, i1):
            a, b = _win(s, s[i], -2.5 * mm, 2.5 * mm)
            a = max(a, i0); b = min(b, i1)
            if b - a < 1:
                out.append(i); continue
            j = a + int(np.argmax(x[a:b]) if kind == "max" else np.argmin(x[a:b]))
            out.append(j)
        return out

    # ---------------------------------------------------------------- pronasale
    cands = C.local_extrema(x, "max", 2.0 * mm)
    if prn_arc is not None:
        cands = [i for i in cands if prn_arc[0] <= s[i] <= prn_arc[1]]
    if not cands:
        R.missing["prn"] = "no anterior protrusion found on the profile contour"
        return R
    best, best_score = None, -np.inf
    w = 25.0 * mm
    scored = []
    for i in cands:
        a0, a1 = _win(s, s[i], -w, 0.0)
        b0, b1 = _win(s, s[i], 0.0, w)
        if a1 - a0 < 3 or b1 - b0 < 3:
            continue
        score = x[i] - 0.5 * (x[a0:a1].min() + x[b0:b1].min())
        scored.append((i, score))
        # the nasal tip protrudes on both sides within a short arc (dorsum above, columella below)
        if score > best_score:
            best, best_score = i, score
    if best is not None:
        # competing protrusions ABOVE the nasal tip (brow/forehead); the chin below may legitimately protrude as
        # much as the nose in real profiles
        others = [sc for i, sc in scored if s[best] - s[i] > 20.0 * mm]
        R.extras["second_protrusion_mm"] = float(max(others) / mm) if others else 0.0
    if best is None:
        R.missing["prn"] = "nasal tip not identifiable (profile contour too short)"
        return R
    ip = best
    hit("prn", ip, "max_x_protrusion", _flat(x, ip, tol, 0, len(x), s))
    R.extras["prn_protrusion_mm"] = float(best_score / mm)

    # provisional nasion (frame invariant) for the chin-tangent fallback below
    jF0 = int(np.searchsorted(s, s[ip] - 60.0 * mm))
    if s[ip] - s[max(jF0, 0)] >= 35 * mm:
        segp = np.arange(max(jF0, 0) + 1, ip)
        segp = segp[s[ip] - s[segp] >= 8.0 * mm]
        if len(segp) >= 3:
            dp = C.point_line_signed(Q[segp], Q[max(jF0, 0)], Q[ip])
            R.extras["_n_provisional"] = int(segp[int(np.argmax(dp))])

    # ---------------------------------------------------------------- below the nose: alternating extrema of x
    i0, i1 = _win(s, s[ip], 1.0 * mm, 140.0 * mm)
    seq = []
    mins = c2f("min", i0, i1, prom)
    maxs = c2f("max", i0, i1, prom)
    ev = sorted([(i, "min") for i in mins] + [(i, "max") for i in maxs])
    # collapse consecutive same-type extrema (keep the more extreme one)
    for e in ev:
        if seq and seq[-1][1] == e[1]:
            j = seq[-1][0]
            better = x[e[0]] < x[j] if e[1] == "min" else x[e[0]] > x[j]
            if better:
                seq[-1] = e
        else:
            seq.append(e)
    if not seq or seq[0][1] != "min":
        R.missing.update({k: "no subnasal concavity below the nasal tip" for k in ("sn", "c", "ls", "sto", "li", "sl", "pg")})
    else:
        names = ["_a1", "ls", "sto", "li", "sl", "pg"]
        found = {}
        for (i, kind), nm in zip(seq, names):
            found[nm] = i
        for nm in ("ls", "sto", "li", "sl", "pg"):
            if nm in found:
                kind = "max" if nm in ("ls", "li", "pg") else "min"
                j = found[nm]
                hit(nm, j, f"local_{kind}_x", _flat(x, j, tol, i0, i1, s))
            else:
                R.missing[nm] = "expected alternating lip/chin extremum not found on the contour"
        # fallback for a flat labiomental region or a retruded chin (no separate fold/chin extremum in this frame):
        # pogonion = tangent point of the line from the soft-tissue nasion to the chin outline below the (shallow)
        # labiomental concavity, <= 50 mm (arc) below li (the "facial line" drawn tangent to the chin; frame
        # invariant); sl = deepest point behind li -> pg
        if "li" in R.hits and "pg" not in R.hits:
            il = R.hits["li"].index
            a, b = _win(s, s[il], 4.0 * mm, 50.0 * mm)
            # start the chin window at the (shallow) labiomental concavity if there is one
            e = min(len(Q) - 1, int(np.searchsorted(s, s[il] + 45.0 * mm)))
            segc = np.arange(il + 1, e)
            if len(segc) >= 3:
                dc = C.point_line_signed(Q[segc], Q[il], Q[e])
                kc = int(np.argmax(dc))
                if dc[kc] > 0.3 * mm and s[segc[kc]] - s[il] < 30 * mm:
                    a = max(a, int(segc[kc]) + int(2.0 * mm / step))
            j = None
            if b - a > 5:
                if "_n_provisional" in R.extras:
                    jn = R.extras["_n_provisional"]
                    jt = C.tangent_point(Q, Q[jn], np.arange(a, b), "min")
                    if a + 2 < jt < b - 3:
                        j, meth = jt, "tangent_from_n(fallback)"
                if j is None:
                    jm = a + int(np.argmax(x[a:b]))
                    if a + 2 < jm < b - 3:
                        j, meth = jm, "max_x_below_li(fallback)"
            if j is not None:
                hit("pg", j, meth, _flat(x, j, tol, a, b, s), note="no separate labiomental/chin extremum")
                R.missing.pop("pg", None)
                il = R.hits["li"].index
                seg = np.arange(il + 1, j)
                if len(seg) >= 3:
                    d = C.point_line_signed(Q[seg], Q[il], Q[j])
                    k = int(np.argmax(d))
                    hit("sl", int(seg[k]), "max_depth_behind_chord(li,pg)(fallback)",
                        _flat(d, k, tol, 0, len(d), s[seg]), note="flat labiomental fold")
                    R.missing.pop("sl", None)
        ia1 = found["_a1"]
        # subnasale: farthest point behind the chord prn -> ls (or prn -> a1 + 10 mm if ls missing)
        if "ls" in R.hits:
            end = R.hits["ls"].index
        else:
            end = min(len(x) - 1, int(np.searchsorted(s, s[ia1] + 10 * mm)))
        seg = np.arange(ip + 1, max(ip + 2, end))
        d = C.point_line_signed(Q[seg], Q[ip], Q[end])
        # posterior side: for a chord going down-back from prn, points behind it have d > 0 (right of a->b in y-down)
        j = int(seg[np.argmax(d)])
        if s[j] - s[ip] > 45 * mm:
            R.missing["sn"] = "subnasale implausibly far from the nasal tip"
        else:
            half = _flat(d, int(np.argmax(d)), tol, 0, len(d), s[seg])
            hit("sn", j, "max_depth_behind_chord(prn,ls)", half)
            # columella tangent point from sn (lower nasal border lies above the tangent line)
            k1 = int(np.searchsorted(s, s[j] - 2.0 * mm)) - 1
            idx = np.arange(ip, max(ip + 1, k1 + 1))
            if len(idx) >= 2:
                kc = C.tangent_point(Q, Q[j], idx, "max")
                hit("c", kc, "tangent_from_sn")
            else:
                R.missing["c"] = "columella too short to define a tangent"
            # Steiner S-line nasal point: inflection of the lower nasal outline between sn (concave) and prn
            # (convex); fallback: arc midpoint
            if j - ip >= 6:
                Qs = C.smooth(Q, 1.0 * mm / step)
                kap = C.curvature(Qs)[ip:j + 1]
                sgn = np.sign(kap)
                flips = [ip + q for q in range(1, len(sgn)) if sgn[q - 1] > 0 >= sgn[q]]
                if flips:
                    smid = 0.5 * (s[ip] + s[j])
                    ks = min(flips, key=lambda q: abs(s[q] - smid))
                    hit("s_pt", ks, "inflection_prn_sn")
                else:
                    ks = int(np.searchsorted(s, 0.5 * (s[ip] + s[j])))
                    hit("s_pt", ks, "arc_midpoint_prn_sn")

    # ---------------------------------------------------------------- chin / submental / neck
    if "pg" in R.hits:
        ipg = R.hits["pg"].index
        end = len(Q) - 1
        if s[end] - s[ipg] < 20 * mm:
            for k in ("me", "gn", "cer", "nk"):
                R.missing[k] = "contour ends below the chin (cropped image, collar or beard boundary)"
        else:
            jE = min(end, int(np.searchsorted(s, s[ipg] + 130 * mm)))
            seg = np.arange(ipg + 1, jE)
            d = C.point_line_signed(Q[seg], Q[ipg], Q[jE])
            ic0 = int(seg[np.argmax(d)])        # innermost concavity behind chord pg -> neck end
            ic = ic0
            neck_ok = True
            # menton: strongest convex turn of the chin contour into the submental outline (curvature at a 2 mm
            # scale) between 3 mm below pogonion and 40 mm (or 5 mm before the cervical concavity)
            k0 = int(np.searchsorted(s, s[ipg] + 3.0 * mm))
            k1 = int(np.searchsorted(s, min(s[ic0] - 5.0 * mm, s[ipg] + 40.0 * mm)))
            if k1 - k0 >= 3:
                Qs = C.smooth(Q, 3.0 * mm / step)
                kap = C.curvature(Qs) * mm               # 1/mm
                kk = k0 + int(np.argmax(kap[k0:k1]))
                ime = kk
                half = _flat(kap, kk, 0.25 * kap[kk] if kap[kk] > 0 else 0.0, k0, k1, s)
                R.extras["menton_curvature_per_mm"] = float(kap[kk])
            else:
                ime, half = ipg, 0.0
            ink = None
            for _ in range(4):
                # neck tangent: from cer down the neck (neck lies behind the line)
                n0, n1 = _win(s, s[ic], 8.0 * mm, 60.0 * mm)
                n1 = min(n1, len(Q))
                if n1 - n0 < 5 or s[n1 - 1] - s[ic] < 20 * mm:
                    neck_ok = False
                    break
                ink = C.tangent_point(Q, Q[ic], np.arange(n0, n1), "min")
                # cervical point = innermost contour point between the submental and neck tangent points
                seg2 = np.arange(ime + 1, ink)
                if len(seg2) < 3:
                    break
                d2 = C.point_line_signed(Q[seg2], Q[ime], Q[ink])
                ic_new = int(seg2[np.argmax(d2)])
                if ic_new == ic:
                    break
                ic = ic_new
            hit("me", ime, "max_convex_curvature_chin_to_submental", half,
                note="" if R.extras.get("menton_curvature_per_mm", 0) > 0.04 else "weak chin-submental transition")
            if neck_ok and ink is not None:
                hit("cer", ic, "innermost_between_tangent_points")
                hit("nk", ink, "neck_tangent_from_cer")
                R.extras["neck_length_below_cer_mm"] = float((s[min(len(s) - 1, jE)] - s[ic]) / mm)
            else:
                R.missing["cer"] = "anterior neck contour too short below the submental area (collar, crop or beard)"
                R.missing["nk"] = R.missing["cer"]
            # gnathion: chin point farthest outside the chord pg -> me
            if ime - ipg >= 3:
                seg = np.arange(ipg, ime + 1)
                d = -C.point_line_signed(Q[seg], Q[ipg], Q[ime])
                hit("gn", int(seg[np.argmax(d)]), "max_outside_chord(pg,me)")
            else:
                R.missing["gn"] = "chin contour between pogonion and menton too short"

    # ---------------------------------------------------------------- above the nose: nasion, glabella, forehead
    # Frame-invariant constructions (rotation of the head frame must not move n/g): (1) provisional nasion =
    # deepest point behind the chord from the forehead point 60 mm (arc) above prn to prn; (2) glabella = most
    # prominent point in front of the chord from n to the forehead point 45 mm above n; (3) nasion refined as the
    # deepest point behind the chord g -> prn (deepest point of the nasofrontal concavity).
    def deepest(a, b, lo_gap=3.0):
        seg_ = np.arange(a + 1, b)
        seg_ = seg_[(s[seg_] - s[a] >= lo_gap * mm) & (s[b] - s[seg_] >= 8.0 * mm)]
        if len(seg_) < 3:
            return None, None, None
        d_ = C.point_line_signed(Q[seg_], Q[a], Q[b])
        k_ = int(np.argmax(d_))
        return int(seg_[k_]), d_, k_
    jF = int(np.searchsorted(s, s[ip] - 60.0 * mm))
    inn = None
    if s[ip] - s[max(jF, 0)] < 35 * mm:
        R.missing["n"] = "forehead/nasal contour too short above the nasal tip"
        R.missing["g"] = R.missing["n"]
    else:
        inn, dd, kk = deepest(max(jF, 0), ip)
        if inn is None or dd[kk] < 0.5 * mm:
            R.missing["n"] = "no nasofrontal concavity found above the nasal tip"
            R.missing["g"] = R.missing["n"]
            inn = None
    if inn is not None:
        if True:
            f0, _ = _win(s, s[inn], -45.0 * mm, 0)
            seg = np.arange(f0, inn)
            ig = None
            if len(seg) >= 3 and s[inn] - s[f0] >= 20 * mm:
                d = -C.point_line_signed(Q[seg], Q[f0], Q[inn])
                kq = int(np.argmax(d))
                ig = int(seg[kq])
                half = _flat(d, kq, tol, 0, len(d), s[seg])
                has_max = bool(c2f("max", max(f0, inn - int(40 * mm / step)), inn, 0.3 * mm))
                hit("g", ig, "max_prominence_chord(n,forehead45)", half,
                    note="" if has_max else "no glabellar prominence (sloping/flat forehead)")
            else:
                R.missing["g"] = "forehead contour too short above nasion"
            if ig is not None:
                inn2, dd, kk = deepest(ig, ip, lo_gap=1.0)
                if inn2 is not None and dd[kk] > 0:
                    inn = inn2
                    seg_n = np.arange(ig + 1, ip)
                    dn = C.point_line_signed(Q[seg_n], Q[ig], Q[ip])
                    hit("n", inn, "max_depth_behind_chord(g,prn)", _flat(dn, inn - ig - 1, tol, 0, len(dn), s[seg_n]))
                else:
                    hit("n", inn, "max_depth_behind_chord(forehead60,prn)")
            else:
                hit("n", inn, "max_depth_behind_chord(forehead60,prn)")
            if s[ip] - s[inn] > 75 * mm:
                R.missing["n"] = "nasofrontal concavity implausibly far from the nasal tip"
                R.hits.pop("n", None)
            # nasal dorsum relative to the n - prn chord (+ = convex hump, - = concave/scooped)
            seg = np.arange(inn, ip + 1)
            d = -C.point_line_signed(Q[seg], Q[inn], Q[ip])
            # ignore the 15 % of the dorsum next to each end (radix and supratip curvature)
            m0 = int(0.15 * len(seg)); m1 = max(m0 + 1, int(0.85 * len(seg)))
            k = m0 + int(np.argmax(np.abs(d[m0:m1])))
            R.extras["dorsum_max_dev"] = float(d[k])
            R.extras["dorsum_max_dev_index"] = int(seg[k])
            hit("dorsum_pt", int(seg[k]), "max_abs_dev_from_chord(n,prn)")
            # mean signed deviation over the central 20-80 % of the chord (+ = hump), robust summary
            u = Q[ip] - Q[inn]
            tpar = ((Q[seg] - Q[inn]) @ u) / (u @ u + 1e-12)
            cen = (tpar >= 0.2) & (tpar <= 0.8)
            if cen.sum() >= 3:
                R.extras["dorsum_mean_dev"] = float(np.mean(d[cen]))
    if "g" in R.hits:
        ig = R.hits["g"].index
        f0, _ = _win(s, s[ig], -35.0 * mm, 0)
        R.extras["forehead_top_index"] = int(f0)
        R.extras["forehead_arc_mm"] = float((s[ig] - s[0]) / mm)
        if s[ig] - s[0] >= 20.0 * mm:
            hit("fh_pt", f0, "contour_35mm_above_g")
    plausibility(R)
    return R


PSEUDO = ("s_pt", "dorsum_pt", "fh_pt")

# Vertical-spacing plausibility bounds as fractions of the n-pg height (head frame). Wide anthropometric envelopes
# (typical adult values: n-sn ~0.55, sn-sto ~0.25, sto-pg ~0.25 of n-pg); they only catch gross extremum
# mis-assignments (e.g. an extra lip extremum at oblique views), not anatomical variation.
PLAUSIBLE = {("n", "sn"): (0.38, 0.72), ("sn", "sto"): (0.12, 0.38), ("sto", "pg"): (0.14, 0.42),
             ("sn", "ls"): (0.04, 0.26), ("sto", "li"): (0.02, 0.20), ("li", "sl"): (0.03, 0.24),
             ("sl", "pg"): (0.03, 0.25)}
ORDER_Y = ("n", "prn", "sn", "ls", "sto", "li", "sl", "pg", "me")


def plausibility(R: ProfileLandmarks) -> None:
    """Remove lip/chin landmarks whose vertical order/spacing is implausible (moved to R.missing with a reason)."""
    h = R.hits
    if "n" not in h or "pg" not in h:
        return
    H = h["pg"].xy[1] - h["n"].xy[1]
    if H <= 0:
        for k in ("ls", "sto", "li", "sl", "pg", "gn", "me", "cer", "nk"):
            if k in h:
                R.missing[k] = "implausible landmark order (pogonion above nasion)"
                del h[k]
        return
    bad = set()
    ys = [(k, h[k].xy[1]) for k in ORDER_Y if k in h]
    for (a, ya), (b, yb) in zip(ys, ys[1:]):
        if yb < ya - 0.01 * H:
            bad.add(b)
    for (a, b), (lo, hi) in PLAUSIBLE.items():
        if a in h and b in h:
            r = (h[b].xy[1] - h[a].xy[1]) / H
            if not (lo <= r <= hi):
                bad.add(b if b != "sn" else a)
                R.extras.setdefault("implausible", []).append(f"{a}-{b}: {r:.2f} of n-pg (allowed {lo}-{hi})")
    if bad:
        # a failed lip/chin extremum invalidates the rest of the alternating sequence below it
        chain = ["ls", "sto", "li", "sl", "pg", "gn", "me", "cer", "nk"]
        first = min((chain.index(k) for k in bad if k in chain), default=None)
        drop = set(chain[first:]) if first is not None else set()
        drop |= {k for k in bad if k not in chain}
        for k in drop:
            if k in h:
                R.missing[k] = "implausible vertical spacing of the lip/chin extrema (likely oblique view, open " \
                               "mouth or occlusion): " + "; ".join(R.extras.get("implausible", []))
                del h[k]


def _intersect(a1, b1, a2, b2):
    """Intersection of the infinite lines a1-b1 and a2-b2 (None if near-parallel)."""
    d1 = b1 - a1; d2 = b2 - a2
    M = np.array([d1, -d2]).T
    if abs(np.linalg.det(M)) < 1e-9 * (np.linalg.norm(d1) * np.linalg.norm(d2) + 1e-12):
        return None
    t = np.linalg.solve(M, a2 - a1)
    return a1 + t[0] * d1
