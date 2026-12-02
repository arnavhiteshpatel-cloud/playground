"""Exposure dependence of the appearance model and the effect of exposure normalisation (adversarial audit v1:
darkening raised scores).

  embed  : exposure-normalised ('expnorm_v1') SigLIP embeddings of the reference photos -> embeddings_siglipb16n_loose.npz
           (sets: london_nf, 3dsk [+ london_sf, london_nl3, london_nr3])
  sweep  : for a subset of reference photos, scale the whole image in LINEAR light by gains 0.15 .. 2.5 (exposure
           change; landmarks of the original photo are reused to isolate the embedding effect), embed with and
           without normalisation, and record the score shift of the plain vs normalised appearance model (each fitted
           on all reference faces with its own embeddings).  -> results/exposure_test.json
Run: .venv/bin/python research/methodology/exposure_test.py embed [--sets ...] | sweep [--n 40]
"""
from __future__ import annotations

import argparse
import json
import sys

import numpy as np

from common import DERIVED, RESULTS, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))
GAINS = [0.15, 0.3, 0.5, 0.75, 1.0, 1.5, 2.5]


def embed(sets):
    from aesthetica.aesthetics import appearance as A
    from aesthetica.io import load_image
    outp = DERIVED / "embeddings_siglipb16n_loose.npz"
    have = {}
    if outp.exists():
        z = np.load(outp)
        have = dict(zip(z["keys"].tolist(), z["emb"]))
    sess = A._session(threads=2)
    from common import FEAT
    keys = sorted(p.stem for p in FEAT.glob("*.json") if p.stem.split("__")[0] in sets)
    for i, k in enumerate([k for k in keys if k not in have]):
        js, arr = load_feature(k)
        img = load_image(str(ROOT / js["path"]))
        have[k] = A.embed_face(img.rgb, arr["landmarks"], sess, preproc="expnorm_v1")
        if i % 50 == 0:
            print(i, k, flush=True)
            ks = sorted(have)
            np.savez_compressed(outp, keys=np.array(ks), emb=np.stack([have[x] for x in ks]))
    ks = sorted(have)
    np.savez_compressed(outp, keys=np.array(ks), emb=np.stack([have[x] for x in ks]))
    print("saved", len(ks))


def fit_app(emb_name):
    import cv as C
    import evaluate as E
    import features as Fe
    from sklearn.linear_model import Ridge
    df = Fe.build("nf")
    Xe = E._emb_X(df, emb_name)
    mu, sd = Xe.mean(0), Xe.std(0) + 1e-6
    sx = (df.sex == "male").to_numpy()[:, None] * 10.0
    A = np.hstack([(Xe - mu) / sd, sx])
    a = C.ridge_cv_alpha(A, df.z.to_numpy(), df.uid.to_numpy(), (10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000))
    rm = Ridge(alpha=a).fit(A, df.z.to_numpy())
    return lambda e, male: float(rm.predict(np.hstack([(np.atleast_2d(e) - mu) / sd, [[10.0 * male]]]))[0])


def sweep(n):
    from aesthetica.aesthetics import appearance as A
    from aesthetica.io import load_image
    pred_plain, pred_norm = fit_app("siglipb16_loose"), fit_app("siglipb16n_loose")
    sess = A._session(threads=2)
    ft = face_table()
    pick = ft.sample(n, random_state=5)
    rows = []
    for _, r in pick.iterrows():
        key = feature_key(r["dataset"], r["face_id"])
        js, arr = load_feature(key)
        img = load_image(str(ROOT / js["path"]))
        lin = A._srgb_to_lin(img.rgb.astype(np.float64) / 255.0)
        male = r["sex"] == "male"
        base = {}
        for g in GAINS:
            rgb = (np.round(A._lin_to_srgb(lin * g) * 255)).astype(np.uint8)
            cr = A.aligned_crop(rgb, arr["landmarks"])
            y = A.skin_luminance(cr, A.skin_mask_in_crop(arr["landmarks"]))
            zp = pred_plain(A.embed_face(rgb, arr["landmarks"], sess, preproc="plain"), male)
            zn = pred_norm(A.embed_face(rgb, arr["landmarks"], sess, preproc="expnorm_v1"), male)
            if g == 1.0:
                base = {"zp": zp, "zn": zn}
            rows.append({"key": key, "sex": r["sex"], "eth": r["eth"], "gain": g, "skin_Y": y, "zp": zp, "zn": zn})
        for x in rows[-len(GAINS):]:
            x["dp"], x["dn"] = x["zp"] - base["zp"], x["zn"] - base["zn"]
        print(key, [(x["gain"], round(x["dp"], 2), round(x["dn"], 2)) for x in rows[-len(GAINS):]], flush=True)
    out = {"gains": GAINS, "n_faces": n, "by_gain": {}}
    for g in GAINS:
        sel = [x for x in rows if x["gain"] == g]
        out["by_gain"][str(g)] = {k: float(np.median([x[k] for x in sel])) for k in ("dp", "dn")}
        out["by_gain"][str(g)].update({f"{k}_absmax": float(np.max(np.abs([x[k] for x in sel]))) for k in ("dp", "dn")})
        out["by_gain"][str(g)].update({f"{k}_rms": float(np.sqrt(np.mean(np.square([x[k] for x in sel])))) for k in ("dp", "dn")})
    gl = np.log2([x["gain"] for x in rows])
    for k in ("dp", "dn"):
        out[f"slope_per_stop_{k}"] = float(np.polyfit(gl, [x[k] for x in rows], 1)[0])
    (RESULTS / "exposure_test.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["embed", "sweep"])
    ap.add_argument("--sets", default="london_nf,3dsk")
    ap.add_argument("--n", type=int, default=40)
    a = ap.parse_args()
    if a.mode == "embed":
        embed(a.sets.split(","))
    else:
        sweep(a.n)
