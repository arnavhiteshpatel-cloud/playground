"""Task (validation v2 follow-up): do the shipped intervals cover the same-person spread across expression,
pose and input degradation?  Uses the engine's own assess() on cached London inputs (neutral-front vs smiling-front;
3/4 views) and the degradation-calibration rows (degraded copy vs original).

Two coverages are reported:
  * photo-specific: |shift| <= 1.2816 * sqrt(var_photo(A) + var_photo(B)), var_photo = measurement + input_quality +
    photo_conditions components (the part of the interval that is supposed to absorb photo differences);
  * full interval: the other photo's estimate lies inside this photo's displayed 80 % interval.
Writes results/coverage_check.json.  (The appearance model is applied in-sample to these reference faces; shifts are
within-person, so the in-sample fit does not inflate them.)
"""
from __future__ import annotations

import json
import math
import sys

import numpy as np

from common import DERIVED, RESULTS, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))
from aesthetica.aesthetics import assess, load_model  # noqa: E402
from aesthetica.aesthetics import quality_term as QT  # noqa: E402

Z80 = 1.2815515655446004
EMB = dict(zip(*(lambda z: (z["keys"].tolist(), z["emb"]))(np.load(DERIVED / "embeddings_siglipb16n_loose.npz"))))


def run_cached(key, sex):
    js, arr = load_feature(key)
    if js is None:
        return None
    inp = dict(js["input"])
    inp["selected"] = True
    sk = js.get("skin") or {}
    if key in EMB:
        inp["aesthetic_features"] = {"embedding": EMB[key].tolist(), "appearance_model": "siglip_b16_vision", "preproc": "expnorm_v1",
                                     "skin": {k: v for k, v in sk.items() if not k.startswith("audit_")} if sk.get("ok") else None}
    return assess(js["measurements"], [inp], {"sex_presentation": sex})


def photo_var(r):
    sd = r["overall"]["uncertainty"]["components_sd"]
    return sd["measurement"] ** 2 + sd.get("input_quality", 0) ** 2 + sd["photo_conditions"] ** 2


def main():
    ft = face_table()
    lon = ft[ft.dataset == "london"]
    out = {}
    # ---- expression and pose (London)
    for other in ("sf", "nl3", "nr3"):
        rows = []
        for _, f in lon.iterrows():
            a = run_cached(feature_key("london", f["face_id"], "nf"), f["sex"])
            b = run_cached(feature_key("london", f["face_id"], other), f["sex"])
            if a is None or b is None:
                continue
            rows.append((a, b))
        sa = [(a, b) for a, b in rows if a["overall"]["score"] is not None and b["overall"]["score"] is not None]
        res = {"n_pairs": len(rows), "other_withheld": float(np.mean([b["overall"]["score"] is None for _, b in rows])),
               "n_both_scored": len(sa)}
        if sa:
            d = np.array([b["overall"]["estimate_z"] - a["overall"]["estimate_z"] for a, b in sa])
            pv = np.array([math.sqrt(photo_var(a) + photo_var(b)) for a, b in sa])
            full = np.array([b["overall"]["interval"][0] <= round(5 + a["overall"]["estimate_z"], 1) <= b["overall"]["interval"][1]
                             for a, b in sa])
            same_tier = np.mean([a["frameworks"][0]["most_likely_tier"] == b["frameworks"][0]["most_likely_tier"] for a, b in sa])
            res.update({"median_abs_shift": float(np.median(np.abs(d))), "p90_abs_shift": float(np.percentile(np.abs(d), 90)),
                        "mean_shift": float(d.mean()), "coverage80_photo_specific": float(np.mean(np.abs(d) <= Z80 * pv)),
                        "coverage_full_interval": float(full.mean()), "same_most_likely_tier": float(same_tier),
                        "median_photo_sd": float(np.median(pv))})
        out[f"neutral_front_vs_{other}"] = res
        print(other, res, flush=True)
    # ---- degradation (own calibration copies)
    P = load_model()[1]
    qm = P.get("quality_model")
    rows = [json.loads(l) for l in (DERIVED / "degrade_calib.jsonl").read_text().splitlines()]
    rows = [r for r in rows if r.get("usable")]
    ZN = {}
    if (DERIVED / "degrade_calib_n.jsonl").exists():
        for l in (DERIVED / "degrade_calib_n.jsonl").read_text().splitlines():
            d = json.loads(l)
            ZN[(d["key"], d["cond"])] = d["z_app_n"]
        rows = [r for r in rows if (r["key"], r["cond"]) in ZN]
    orig = {r["key"]: r for r in rows if r["cond"] == "orig"}
    W = 0.35
    deg = {}
    for r in rows:
        if r["cond"] == "orig" or r["key"] not in orig:
            continue
        o = orig[r["key"]]
        qd, qo = QT.quality_sd(r["metrics"], qm, "appearance"), QT.quality_sd(o["metrics"], qm, "appearance")
        sex = r["sex"]
        m_sd = P["appearance_model"]["resid_sd"][sex]
        dom = P["conditions"]["photo_domain_sd"]["appearance"]
        full_sd = math.sqrt(m_sd ** 2 + dom ** 2 + qd["sd"] ** 2)
        d = ZN[(r["key"], r["cond"])] - ZN[(o["key"], "orig")] if ZN else r["z_app"] - o["z_app"]
        deg.setdefault(r["cond"], []).append({"d": d, "photo_sd": math.sqrt(qd["sd"] ** 2 + qo["sd"] ** 2),
                                              "full_sd": full_sd, "withheld": qd["sd_degradation"] >= W})
    res = {}
    for cond, L in sorted(deg.items()):
        d = np.array([x["d"] for x in L])
        ok = np.array([not x["withheld"] for x in L])
        ps = np.array([x["photo_sd"] for x in L])
        fs = np.array([x["full_sd"] for x in L])
        res[cond] = {"n": len(L), "withheld": float(1 - ok.mean()), "median_abs_shift": float(np.median(np.abs(d))),
                     "max_abs_shift": float(np.max(np.abs(d))),
                     "coverage80_photo_specific_scored": float(np.mean((np.abs(d) <= Z80 * ps)[ok])) if ok.any() else None,
                     "coverage_full_interval_scored": float(np.mean((np.abs(d) <= Z80 * fs)[ok])) if ok.any() else None,
                     "median_photo_sd": float(np.median(ps))}
        print(cond, {k: (round(v, 2) if isinstance(v, float) else v) for k, v in res[cond].items()}, flush=True)
    out["degradation_appearance_mode"] = res
    (RESULTS / "coverage_check.json").write_text(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
