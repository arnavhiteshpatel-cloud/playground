"""Measurement-uncertainty experiment: re-run detection + embedding on photometrically / geometrically perturbed
copies of rated photos (same person, same moment) to measure how much the model inputs move for reasons
unrelated to the face: exposure/gamma, white balance, JPEG compression, downscaling, slight blur, small in-plane
rotation and re-cropping.  Cached in data/derived/jitter.npz (landmarks + embeddings per variant).
Run: .venv/bin/python research/methodology/photo_jitter.py [--n 60]
"""
from __future__ import annotations

import argparse
import sys

import cv2
import numpy as np

from common import DERIVED, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))


def perturb(rgb: np.ndarray, rng) -> tuple[np.ndarray, dict]:
    H, W = rgb.shape[:2]
    p = {"gamma": float(rng.uniform(0.8, 1.25)), "gain": float(rng.uniform(0.85, 1.15)),
         "wb": rng.uniform(0.93, 1.07, 3).tolist(), "scale": float(rng.uniform(0.45, 1.0)),
         "rot": float(rng.uniform(-4, 4)), "shift": rng.uniform(-0.04, 0.04, 2).tolist(),
         "blur": float(rng.choice([0, 0, 0.8, 1.5])), "jpeg": int(rng.integers(55, 96))}
    x = rgb.astype(np.float32) / 255.0
    x = np.clip(p["gain"] * (x ** p["gamma"]) * np.array(p["wb"], np.float32), 0, 1)
    M = cv2.getRotationMatrix2D((W / 2, H / 2), p["rot"], 1.0)
    M[:, 2] += np.array(p["shift"]) * [W, H]
    x = cv2.warpAffine(x, M, (W, H), borderMode=cv2.BORDER_REFLECT)
    if p["blur"] > 0:
        x = cv2.GaussianBlur(x, (0, 0), p["blur"])
    x = cv2.resize(x, (int(W * p["scale"]), int(H * p["scale"])), interpolation=cv2.INTER_AREA)
    u8 = (x * 255 + 0.5).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(u8, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, p["jpeg"]])
    out = cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    return out, p


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", nargs="?", default="run")
    ap.add_argument("--n", type=int, default=60)
    ap.add_argument("--k", type=int, default=6)
    ap.add_argument("--model", default="siglip_b16_vision")
    a = ap.parse_args()
    from aesthetica.aesthetics import appearance as A
    from aesthetica.detect import detect_faces
    from aesthetica.io import load_image
    from aesthetica.types import ImageInput
    ft = face_table()
    rng = np.random.default_rng(5)
    import pandas as pd
    pick = pd.concat([ft[(ft.dataset == d) & (ft.sex == s)].sample(a.n // 4, random_state=3)
                      for d in ("london", "3dsk") for s in ("female", "male")])
    sess = A._session(threads=2, model_id=a.model)
    keys, var, lms, embs, params = [], [], [], [], []
    for _, r in pick.iterrows():
        key = feature_key(r["dataset"], r["face_id"])
        js, arr = load_feature(key)
        if js is None:
            continue
        img = load_image(str(ROOT / js["path"]))
        for k in range(a.k):
            rgb, p = perturb(img.rgb, rng)
            im2 = ImageInput(input_id="j", kind="image", source_path="", rgb=rgb, exif={})
            faces = detect_faces(im2, tta=4)
            if not faces:
                continue
            lm = faces[0].landmarks
            # map landmarks back to the original frame is unnecessary: all features are similarity invariant
            keys.append(key)
            var.append(k)
            lms.append(lm.astype(np.float32))
            embs.append(A.embed_face(rgb, lm, sess, model_id=a.model).astype(np.float32))
            params.append(p)
        print(key, flush=True)
    np.savez_compressed(DERIVED / f"jitter_{a.model}.npz", keys=np.array(keys), var=np.array(var), lms=np.stack(lms),
                        embs=np.stack(embs), params=np.array([str(p) for p in params]))




def analyse():
    """Prediction SD across perturbed copies of the same photo, for the appearance ridge and the geometry
    components (fitted on all neutral-front faces).  Writes results/jitter.json (used as measurement SD)."""
    import pandas as pd
    from sklearn.linear_model import Ridge

    import cv as C
    import evaluate as E
    import features as Fe
    from common import save_json
    from features import S
    model = sys.argv[2] if len(sys.argv) > 2 else "siglip_b16_vision"
    emb_name = {"siglip_b16_vision": "siglipb16_loose", "dinov2_small": "dinov2s_loose"}[model]
    jf = DERIVED / f"jitter_{model}.npz"
    z = np.load(jf if jf.exists() else DERIVED / "jitter.npz", allow_pickle=False)
    df = Fe.build("nf")
    Xe = E._emb_X(df, emb_name)
    mu, sd = Xe.mean(0), Xe.std(0) + 1e-6
    sx = (df.sex == "male").to_numpy()[:, None] * 10.0
    A = np.hstack([(Xe - mu) / sd, sx])
    a = C.ridge_cv_alpha(A, df.z.to_numpy(), df.uid.to_numpy(), (10, 30, 100, 300, 1000, 3000, 10000, 30000, 100000))
    rm = Ridge(alpha=a).fit(A, df.z.to_numpy())
    key2sex = dict(zip(df.key, df.sex))
    keys = z["keys"]
    Aj = np.hstack([(z["embs"] - mu) / sd, np.array([[10.0 if key2sex.get(k) == "male" else 0.0] for k in keys])])
    pj = rm.predict(Aj)
    base = dict(zip(df.key, rm.predict(A)))
    # geometry components from re-detected landmarks
    sm = C.ShapeModel("2d").fit(df)
    rows = []
    for k, lm, p in zip(keys, z["lms"], pj):
        sub = df[df.key == k].iloc[:1].copy()
        sub["_lm"] = [lm]
        for kk, v in S.adiposity_proxies(lm).items():
            sub[f"adi:{kk}"] = v
        comp = sm.transform(sub).iloc[0]
        rows.append({"key": k, "pred_app": p, "base_app": base.get(k), "typ": comp["typ"], "dimorph": comp["dimorph"],
                     **{f"adi:{kk}": sub[f"adi:{kk}"].iloc[0] for kk in ("whr", "cjwr", "par", "lfw")}})
    t = pd.DataFrame(rows)
    sds = t.groupby("key")["pred_app"].std()
    d2 = pd.concat([df, sm.transform(df)], axis=1)
    comp_sd_rel = {c: float(t.groupby("key")[c].std().median() / d2[c].std()) for c in ("typ", "dimorph", "adi:whr", "adi:cjwr", "adi:par", "adi:lfw")}
    out = {"model": model, "n_faces": int(t.key.nunique()), "n_variants": int(len(t)),
           "appearance_pred_sd": float(np.sqrt(np.mean(sds ** 2))),
           "appearance_pred_sd_median": float(sds.median()), "appearance_pred_sd_p90": float(sds.quantile(0.9)),
           "appearance_mean_shift_vs_original": float(np.mean(t.pred_app - t.base_app)),
           "component_sd_over_between_face_sd": comp_sd_rel,
           "note": "perturbations: gamma 0.8-1.25, gain 0.85-1.15, white balance +-7%, downscale 0.45-1, rotation +-4 deg, "
                   "shift +-4%, blur 0-1.5 px, JPEG 55-95; landmarks re-detected (TTA 4). Units: z (= score10 points)."}
    print(out)
    save_json("jitter.json" if model == "siglip_b16_vision" else f"jitter_{model}.json", out)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "analyse":
        analyse()
    else:
        main()
