"""DEVELOPMENT-ONLY calibration of the same-subject check (fusion/identity.py) on the London face set (CC BY 4.0,
data/face_research_lab_london; cached SigLIP-B/16 loose-crop embeddings and landmark features produced by
research/methodology). Never shipped data: only thresholds and the summary numbers go into identity.py / README.

Pairs: same person = neutral vs smiling front (ff), front vs 3/4 left/right (fo), left vs right 3/4 (oo);
different people = all cross-identity pairs of the same condition combinations.
Reports in-sample FAR/FRR at the shipped thresholds, a 2-fold identity-split estimate (thresholds chosen on half the
identities, rates measured on the other half), set-level outcomes (2 same + 1 intruder; 2 different people; 3
photos of one person), and the geometric cue.
Run: python -m aesthetica.fusion._dev_identity_calib
"""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
DER = ROOT / "data" / "derived"
OUT = ROOT / "validation" / "out" / "multiview_dev" / "results"
SETS = {"nf": "london_nf", "sf": "london_sf", "nl3": "london_nl3", "nr3": "london_nr3"}
YAW = {"nf": 0.0, "sf": 0.0, "nl3": 45.0, "nr3": -45.0}
CLASS_PAIRS = {"ff": [("nf", "sf")], "fo": [("nf", "nl3"), ("nf", "nr3"), ("sf", "nl3"), ("sf", "nr3")],
               "oo": [("nl3", "nr3")]}


def load():
    z = np.load(DER / "embeddings_siglipb16_loose.npz", allow_pickle=True)
    emb = {}
    for k, e in zip(z["keys"], z["emb"]):
        s, i = str(k).split("__")
        for short, full in SETS.items():
            if s == full:
                emb.setdefault(short, {})[i] = np.asarray(e, float)
    shape = {}
    for short, full in SETS.items():
        for p in glob.glob(str(DER / "features" / f"{full}__*.npz")):
            i = os.path.basename(p)[len(full) + 2:-4]
            L = np.load(p)["norm_frontal"]
            if np.isfinite(L).all():
                shape.setdefault(short, {})[i] = L
    return emb, shape


def pair_scores(emb, cls, ids=None):
    from .identity import centred_cos
    same, diff = [], []
    for a, b in CLASS_PAIRS[cls]:
        A, B = emb[a], emb[b]
        ia = [i for i in A if ids is None or i in ids]
        ib = [i for i in B if ids is None or i in ids]
        for i in ia:
            for j in ib:
                s = centred_cos(A[i], B[j])
                (same if i == j else diff).append(s)
        if cls == "ff":                      # also different people within the same condition
            for c in (a, b):
                C = emb[c]
                ic = sorted(i for i in C if ids is None or i in ids)
                for x in range(len(ic)):
                    for y in range(x + 1, len(ic)):
                        diff.append(centred_cos(C[ic[x]], C[ic[y]]))
    return np.array(same), np.array(diff)


def main():
    from . import identity as I
    emb, shape = load()
    out = {"in_sample": {}, "split_half": {}, "sets": {}, "geometry": {}}
    lines = ["| view pair | n same / diff | T_diff (different below) | FRR at T_diff | FAR at T_diff | T_same | FRR at T_same "
             "| FAR at T_same | AUC |", "|---|---|---|---|---|---|---|---|---|"]
    from sklearn.metrics import roc_auc_score
    for cls in ("ff", "fo", "oo"):
        s, d = pair_scores(emb, cls)
        td, ts = I.T_DIFF[cls], I.T_SAME[cls]
        auc = roc_auc_score(np.r_[np.ones(len(s)), np.zeros(len(d))], np.r_[s, d])
        r = {"n_same": len(s), "n_diff": len(d), "frr_at_tdiff": float((s < td).mean()), "far_at_tdiff": float((d >= td).mean()),
             "frr_at_tsame": float((s < ts).mean()), "far_at_tsame": float((d >= ts).mean()), "auc": float(auc),
             "suggested_tdiff_p2_same": float(np.percentile(s, 2)), "suggested_tsame_p99_diff": float(np.percentile(d, 99))}
        out["in_sample"][cls] = r
        lines.append(f"| {cls} | {len(s)} / {len(d)} | {td:.2f} | {r['frr_at_tdiff']:.3f} | {r['far_at_tdiff']:.3f} | {ts:.2f} | "
                     f"{r['frr_at_tsame']:.3f} | {r['far_at_tsame']:.4f} | {auc:.4f} |")
        # 2-fold split by identity: thresholds from half A, rates on half B (and vice versa)
        ids = sorted(emb["nf"])
        rng = np.random.default_rng(0)
        perm = rng.permutation(ids)
        halves = [set(perm[: len(perm) // 2]), set(perm[len(perm) // 2:])]
        rs = []
        for h in (0, 1):
            sa, da = pair_scores(emb, cls, halves[h])
            sb, db = pair_scores(emb, cls, halves[1 - h])
            t_d, t_s = np.percentile(sa, 2), np.percentile(da, 99)
            rs.append([(sb < t_d).mean(), (db >= t_d).mean(), (sb < t_s).mean(), (db >= t_s).mean()])
        rs = np.mean(rs, 0)
        out["split_half"][cls] = {"frr_at_tdiff": float(rs[0]), "far_at_tdiff": float(rs[1]),
                                  "frr_at_tsame": float(rs[2]), "far_at_tsame": float(rs[3])}
    # ---- set-level outcomes with the shipped decision rule
    ids = sorted(set(emb["nf"]) & set(emb["sf"]) & set(emb["nl3"]))
    rng = np.random.default_rng(1)

    def item(c, i):
        return {"input_id": f"{c}_{i}", "yaw": YAW[c], "embedding": emb[c][i], "quality_key": (abs(YAW[c]),)}
    stats = {"one_person_3_photos (nf, sf, nl3)": [], "two_people_2_photos (nf_i, nf_j)": [],
             "two_people_2_photos_crosspose (nf_i, nl3_j)": [], "intruder: nf_i, sf_i + nf_j": [],
             "one_person_2_photos (nf, sf)": [], "one_person_2_photos_crosspose (nf, nl3)": []}
    for i in ids:
        j = ids[(ids.index(i) + 1 + int(rng.integers(len(ids) - 1))) % len(ids)]
        r = I.same_subject_check([item("nf", i), item("sf", i), item("nl3", i)])
        stats["one_person_3_photos (nf, sf, nl3)"].append(r["status"])
        stats["one_person_2_photos (nf, sf)"].append(I.same_subject_check([item("nf", i), item("sf", i)])["status"])
        stats["one_person_2_photos_crosspose (nf, nl3)"].append(I.same_subject_check([item("nf", i), item("nl3", i)])["status"])
        stats["two_people_2_photos (nf_i, nf_j)"].append(I.same_subject_check([item("nf", i), item("nf", j)])["status"])
        stats["two_people_2_photos_crosspose (nf_i, nl3_j)"].append(I.same_subject_check([item("nf", i), item("nl3", j)])["status"])
        r = I.same_subject_check([item("nf", i), item("sf", i), item("nf", j)])
        ok = r["status"] == "majority" and [e["input_id"] for e in r["excluded"]] == [f"nf_{j}"]
        stats["intruder: nf_i, sf_i + nf_j"].append("intruder excluded" if ok else r["status"])
    import collections
    out["sets"] = {k: dict(collections.Counter(v)) for k, v in stats.items()}
    # ---- geometry
    g_same, g_diff = [], []
    for i in shape["nf"]:
        if i in shape["sf"]:
            g_same.append(I.geo_distance(shape["nf"][i], shape["sf"][i]))
    ii = sorted(shape["nf"])
    for x in range(len(ii)):
        for y in range(x + 1, len(ii)):
            g_diff.append(I.geo_distance(shape["nf"][ii[x]], shape["nf"][ii[y]]))
    g_same, g_diff = np.array(g_same), np.array(g_diff)
    out["geometry"] = {"auc": float(roc_auc_score(np.r_[np.ones(len(g_same)), np.zeros(len(g_diff))], -np.r_[g_same, g_diff])),
                       "same_p99_5": float(np.percentile(g_same, 99.5)), "same_max": float(g_same.max()),
                       "frr_at_geo_t": float((g_same > I.GEO_DIFF_PCT_IOD).mean()),
                       "far_at_geo_t": float((g_diff <= I.GEO_DIFF_PCT_IOD).mean())}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "identity_calibration.json").write_text(json.dumps(out, indent=1))
    print("\n".join(lines))
    print(json.dumps({k: out[k] for k in ("split_half", "sets", "geometry")}, indent=1))


if __name__ == "__main__":
    main()
