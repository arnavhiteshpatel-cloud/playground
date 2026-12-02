"""DEVELOPMENT-ONLY calibration of the same-subject check (fusion/identity.py) on the London face set (CC BY 4.0,
data/face_research_lab_london; cached SigLIP-B/16 loose-crop embeddings and landmark features produced by
research/methodology). Never shipped data: only thresholds and the summary numbers go into identity.py / README.

Pairs: same person = neutral vs smiling front (ff), front vs 3/4 left/right (fo), left vs right 3/4 (oo);
different people = all cross-identity pairs of the same condition combinations.
Uses embeddings of the CURRENT pipeline (``identity.embedding_pipeline()`` = aesthetics.input_features; the research
cache is verified against fresh embeddings), writes ``fusion/identity_calibration.json`` (thresholds + pipeline id)
and ``fusion/_cohort_mean.py``. Reports in-sample FAR/FRR at the shipped thresholds, a 2-fold identity-split estimate (thresholds chosen on half the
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


CACHE_BY_PREPROC = {"plain": "embeddings_siglipb16_loose.npz", "expnorm_v1": "embeddings_siglipb16n_loose.npz"}


def load_embeddings(pipe: dict):
    """London + 3DSK embeddings for the CURRENT pipeline: the research cache matching its pre-processing, verified
    against fresh ``identity.embed_rgb`` embeddings (= aesthetics.input_features) on a sample of images."""
    import json as _json
    from types import SimpleNamespace  # noqa: F401
    from aesthetica.io import load_image
    from . import identity as I
    z = np.load(DER / CACHE_BY_PREPROC[pipe["preproc"]], allow_pickle=True)
    cache = {str(k): np.asarray(e, float) for k, e in zip(z["keys"], z["emb"])}
    check = ["london_nf__001", "london_sf__002", "london_nl3__005", "london_nr3__010", "3dsk__alex"]
    maxdiff = 0.0
    for k in check:
        js = _json.loads((DER / "features" / f"{k}.json").read_text())
        L = np.load(DER / "features" / f"{k}.npz")["landmarks"]
        e = I.embed_rgb(load_image(str(ROOT / js["path"])).rgb, L)
        maxdiff = max(maxdiff, float(np.abs(np.asarray(e) - cache[k]).max()))
    if maxdiff > 1e-4:
        raise SystemExit(f"cache {CACHE_BY_PREPROC[pipe['preproc']]} does not match the current pipeline (max |diff| {maxdiff})")
    emb = {}
    for k, e in cache.items():
        s, i = k.split("__")
        for short, full in SETS.items():
            if s == full:
                emb.setdefault(short, {})[i] = e
    tdsk = np.stack([e for k, e in cache.items() if k.startswith("3dsk__")])
    return emb, tdsk, {"verified_images": check, "max_abs_diff_vs_fresh": maxdiff,
                       "cache": CACHE_BY_PREPROC[pipe["preproc"]], "n_3dsk_for_cohort_mean": int(len(tdsk))}


def load_shapes():
    shape = {}
    for short, full in SETS.items():
        for p in glob.glob(str(DER / "features" / f"{full}__*.npz")):
            i = os.path.basename(p)[len(full) + 2:-4]
            L = np.load(p)["norm_frontal"]
            if np.isfinite(L).all():
                shape.setdefault(short, {})[i] = L
    return shape


def _cos(a, b, m):
    x, y = a - m, b - m
    return float(x @ y / (np.linalg.norm(x) * np.linalg.norm(y)))


def pair_scores(emb, cls, m, ids=None):
    same, diff = [], []
    for a, b in CLASS_PAIRS[cls]:
        A, B = emb[a], emb[b]
        ia = [i for i in A if ids is None or i in ids]
        ib = [i for i in B if ids is None or i in ids]
        for i in ia:
            for j in ib:
                (same if i == j else diff).append(_cos(A[i], B[j], m))
        if cls == "ff":                      # also different people within the same condition
            for c in (a, b):
                C = emb[c]
                ic = sorted(i for i in C if ids is None or i in ids)
                for x in range(len(ic)):
                    for y in range(x + 1, len(ic)):
                        diff.append(_cos(C[ic[x]], C[ic[y]], m))
    return np.array(same), np.array(diff)


def main():
    import collections
    from sklearn.metrics import roc_auc_score
    from . import identity as I
    pipe = I.embedding_pipeline()
    emb, tdsk, prov = load_embeddings(pipe)
    m = tdsk.mean(0)
    cal = {"embedding_pipeline": pipe, "cohort_mean": "mean of the 100 3DSK neutral portraits, same pipeline",
           "data": "London face set (CC BY 4.0): 102 people, neutral/smiling front, neutral 3/4 left/right",
           "rule": "t_diff = 2nd percentile of same-person pairs; t_same = 99th percentile of different-person pairs "
                   "(in sample, per view-pair class); rates below at the rounded thresholds",
           "provenance": prov, "t_diff": {}, "t_same": {}, "in_sample": {}, "split_half": {}, "sets": {}}
    lines = ["| view pair | n same / diff | AUC | T_diff | FRR at T_diff | FAR at T_diff | T_same | FRR at T_same | "
             "FAR at T_same |", "|---|---|---|---|---|---|---|---|---|"]
    for cls in ("ff", "fo", "oo"):
        s, d = pair_scores(emb, cls, m)
        td, ts = round(float(np.percentile(s, 2)), 3), round(float(np.percentile(d, 99)), 3)
        if ts <= td:
            ts = td
        cal["t_diff"][cls], cal["t_same"][cls] = td, ts
        auc = float(roc_auc_score(np.r_[np.ones(len(s)), np.zeros(len(d))], np.r_[s, d]))
        r = {"n_same": int(len(s)), "n_diff": int(len(d)), "auc": auc,
             "frr_at_tdiff": float((s < td).mean()), "far_at_tdiff": float((d >= td).mean()),
             "frr_at_tsame": float((s < ts).mean()), "far_at_tsame": float((d >= ts).mean()),
             "same_judged_different": float((s < td).mean()), "same_unconfirmed": float(((s >= td) & (s < ts)).mean()),
             "diff_judged_same": float((d >= ts).mean()), "diff_unconfirmed": float(((d >= td) & (d < ts)).mean())}
        cal["in_sample"][cls] = r
        lines.append(f"| {cls} | {len(s)} / {len(d)} | {auc:.4f} | {td:.3f} | {r['frr_at_tdiff']:.3f} | "
                     f"{r['far_at_tdiff']:.3f} | {ts:.3f} | {r['frr_at_tsame']:.3f} | {r['far_at_tsame']:.4f} |")
        ids = sorted(emb["nf"])
        perm = np.random.default_rng(0).permutation(ids)
        halves = [set(perm[: len(perm) // 2]), set(perm[len(perm) // 2:])]
        rs = []
        for h in (0, 1):
            sa, da = pair_scores(emb, cls, m, halves[h])
            sb, db = pair_scores(emb, cls, m, halves[1 - h])
            t_d, t_s = np.percentile(sa, 2), np.percentile(da, 99)
            rs.append([(sb < t_d).mean(), (db >= t_d).mean(), (sb < t_s).mean(), (db >= t_s).mean()])
        rs = np.mean(rs, 0)
        cal["split_half"][cls] = {"frr_at_tdiff": float(rs[0]), "far_at_tdiff": float(rs[1]),
                                  "frr_at_tsame": float(rs[2]), "far_at_tsame": float(rs[3])}
    # ---- write the shipped artefacts (thresholds + pipeline id, cohort mean) and use them for the set-level check
    (Path(__file__).with_name("identity_calibration.json")).write_text(json.dumps(
        {k: cal[k] for k in ("embedding_pipeline", "t_diff", "t_same", "rule", "data", "cohort_mean", "in_sample",
                             "split_half", "provenance")}, indent=1))
    vals = ", ".join(f"{v:.6g}" for v in m)
    (Path(__file__).with_name("_cohort_mean.py")).write_text(
        '"""Cohort mean of the appearance embeddings (pipeline ' + pipe["id"] + ', ' + pipe["preproc"] + '): mean over\n'
        'the 100 neutral frontal 3DSK portraits (research cache, verified equal to aesthetics.input_features). Subtracted\n'
        'before the cosine to remove the component shared by all face photos. An average over 100 people: it describes\n'
        'no individual. Written by fusion/_dev_identity_calib.py.\n"""\n'
        f'PIPELINE_ID = "{pipe["id"]}"\nCOHORT_MEAN = ({vals})\n')
    I.T_DIFF.update(cal["t_diff"])
    I.T_SAME.update(cal["t_same"])
    I._M = m
    ids = sorted(set(emb["nf"]) & set(emb["sf"]) & set(emb["nl3"]))
    rng = np.random.default_rng(1)

    def item(c, i):
        return {"input_id": f"{c}_{i}", "yaw": YAW[c], "embedding": emb[c][i], "quality_key": (abs(YAW[c]),)}
    stats = collections.defaultdict(list)
    for i in ids:
        j = ids[(ids.index(i) + 1 + int(rng.integers(len(ids) - 1))) % len(ids)]
        stats["one person, 2 frontal photos (nf, sf)"].append(I.same_subject_check([item("nf", i), item("sf", i)])["status"])
        stats["one person, frontal + 3/4 (nf, nl3)"].append(I.same_subject_check([item("nf", i), item("nl3", i)])["status"])
        stats["one person, 3 photos (nf, sf, nl3)"].append(I.same_subject_check([item("nf", i), item("sf", i), item("nl3", i)])["status"])
        stats["two people, 2 frontal photos (nf_i, nf_j)"].append(I.same_subject_check([item("nf", i), item("nf", j)])["status"])
        stats["two people, frontal + 3/4 (nf_i, nl3_j)"].append(I.same_subject_check([item("nf", i), item("nl3", j)])["status"])
        r = I.same_subject_check([item("nf", i), item("sf", i), item("nf", j)])
        ok = r["status"] == "majority" and [e["input_id"] for e in r["excluded"]] == [f"nf_{j}"]
        stats["intruder: nf_i, sf_i + nf_j"].append("intruder excluded" if ok else r["status"])
    cal["sets"] = {k: dict(collections.Counter(v)) for k, v in stats.items()}
    shape = load_shapes()
    g_same = np.array([I.geo_distance(shape["nf"][i], shape["sf"][i]) for i in shape["nf"] if i in shape["sf"]])
    ii = sorted(shape["nf"])
    g_diff = np.array([I.geo_distance(shape["nf"][ii[x]], shape["nf"][ii[y]]) for x in range(len(ii)) for y in range(x + 1, len(ii))])
    cal["geometry"] = {"auc": float(roc_auc_score(np.r_[np.ones(len(g_same)), np.zeros(len(g_diff))], -np.r_[g_same, g_diff])),
                       "frr_at_geo_t": float((g_same > I.GEO_DIFF_PCT_IOD).mean()),
                       "far_at_geo_t": float((g_diff <= I.GEO_DIFF_PCT_IOD).mean())}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "identity_calibration.json").write_text(json.dumps(cal, indent=1, default=float))
    print("\n".join(lines))
    print(json.dumps({k: cal[k] for k in ("t_diff", "t_same", "split_half", "sets", "geometry", "provenance")}, indent=1))


if __name__ == "__main__":
    main()
