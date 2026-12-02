"""Feature assembly for the methodology experiments (Team 9).

* per-image fixed features: registry measurements (value/sd/status), landmark-derived adiposity proxies, skin
  statistics, pose / expression / quality covariates (for gating and audits only);
* aligned shapes for fold-specific shape features (typicality, dimorphism, face-space PCs), computed with
  ``aesthetica.aesthetics.shape`` so that experiments and the shipped engine use identical code.
"""
from __future__ import annotations

import json
import sys

import numpy as np
import pandas as pd

from common import FEAT, ROOT, face_table, feature_key, load_feature

sys.path.insert(0, str(ROOT / "engine"))
from aesthetica.aesthetics import shape as S  # noqa: E402

SKIN_KEYS = ["L_fine_sd", "L_mid_sd", "L_coarse_sd", "a_mid_sd", "a_coarse_sd", "b_mid_sd", "b_coarse_sd",
             "L_hp_sd", "a_hp_sd", "b_hp_sd", "audit_mean_L", "audit_mean_a", "audit_mean_b"]


def image_record(key: str):
    js, arr = load_feature(key)
    if js is None or not js.get("usable") or "landmarks" not in arr:
        return None
    inp = js["input"]
    rec = {"key": key, "set": js["set"], "face_id": js["face_id"]}
    pose = inp.get("pose") or {}
    rec.update(yaw=pose.get("yaw"), pitch=pose.get("pitch"), roll=pose.get("roll"), view_class=pose.get("view_class"))
    cam = inp.get("camera") or {}
    rec["distance_m"] = (cam.get("distance_m") or {}).get("est")
    rec["expr_state"] = (inp.get("expression") or {}).get("state")
    bn, bv = arr.get("blend_names"), arr.get("blend_vals")
    if bn is not None:
        bs = dict(zip(bn.tolist(), bv.tolist()))
        rec["smile_bs"] = 0.5 * (bs.get("mouthSmileLeft", 0) + bs.get("mouthSmileRight", 0))
        rec["jaw_open_bs"] = bs.get("jawOpen", 0)
    rec["quality_label"] = (inp.get("quality") or {}).get("overall_label")
    rec["n_issues_major"] = sum(1 for i in (inp.get("quality") or {}).get("issues", []) if i.get("severity") in ("major", "critical"))
    for m in js["measurements"]:
        if m.get("status") != "not_measurable" and m.get("value") is not None:
            rec[f"m:{m['id']}"] = m["value"]
            rec[f"sd:{m['id']}"] = m.get("sd")
            rec[f"rel:{m['id']}"] = m.get("reliability")
    sk = js.get("skin") or {}
    if sk.get("ok"):
        for k in SKIN_KEYS:
            rec[f"skin:{k}"] = sk.get(k)
    lm = arr["landmarks"]
    rec["_lm"] = lm
    rec["_lm_sd"] = arr.get("landmark_sd")
    rec["_samples"] = arr.get("landmark_samples")
    rec["_norm"] = arr.get("norm_frontal")
    # landmark-derived adiposity proxies (Coetzee et al. 2010 family), unit-free
    for k, v in S.adiposity_proxies(lm).items():
        rec[f"adi:{k}"] = v
    return rec


def build(pose: str = "nf", strict: bool = True) -> pd.DataFrame:
    ft = face_table(strict)
    rows = []
    for _, r in ft.iterrows():
        key = feature_key(r["dataset"], r["face_id"], pose)
        if r["dataset"] == "3dsk" and pose != "nf":
            continue
        rec = image_record(key)
        if rec is None:
            continue
        rec.update({k: r[k] for k in ("dataset", "sex", "age", "eth", "mean", "sd", "n", "z", "uid")})
        rows.append(rec)
    return pd.DataFrame(rows)
