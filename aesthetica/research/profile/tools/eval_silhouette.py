"""Silhouette accuracy of the three refinement modes against the exact (rasterised) mesh silhouette.

    python research/profile/tools/eval_silhouette.py      # -> research/profile/results/silhouette_refinement.json

Error = distance (px) from each extracted anterior-outline sample between GT glabella and GT cervical point to the
exact silhouette polygon; also reported in mm at the midsagittal plane.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "engine")); sys.path.insert(0, str(Path(__file__).parent))
import eval_renders as E  # noqa: E402
import profile_gt as G  # noqa: E402

NAMES = [f"yaw_{i}_{y}" for i in ("base", "id02") for y in (80, 90, 100)] + \
        [f"pitch_{i}_{p}" for i in ("base", "id03") for p in ("m15", "15")] + \
        [f"lighting_base_{k}" for k in ("front_soft", "side_hard_near", "from_behind_rim", "dim")] + \
        [f"background_base_{k}" for k in ("dark", "white", "skin_like", "clutter1", "clutter2", "clutter3")] + \
        [f"resolution_base_{f}" for f in (0.4, 0.25, 0.18)] + [f"distance_base_{d}" for d in (0.3, 3.0)]


def main():
    from aesthetica.profile import silhouette as S, curve as PC
    out = {"items": [], "summary": {}}
    for name in NAMES:
        p = E.REN / f"{name}.png"
        if not p.exists():
            continue
        side = json.loads(p.with_suffix(".json").read_text())
        ident = side["profile_condition"]["identity"]
        rgb = cv2.imread(str(p))[..., ::-1].copy()
        L, pxmm, _ = E.gt_for(side, ident)
        cnt, _ = G.exact_silhouette(side, ident)
        cnt = cnt * side.get("resize", 1.0)
        rec = {"name": name, "px_per_mm": pxmm}
        head = S.locate_head(rgb)
        for mode in ("none", "edge", "edge+grabcut"):
            sil = S.extract(rgb, refine=mode, head=head, with_hair=False)
            A = sil.anterior_px
            i0 = PC.nearest_index(A, L["g"]); i1 = PC.nearest_index(A, L["cer"])
            seg = A[min(i0, i1):max(i0, i1) + 1]
            d = PC.project_onto_polyline(seg, np.r_[cnt, cnt[:1]])
            j0 = PC.nearest_index(A, L["sn"]); j1 = PC.nearest_index(A, L["pg"])
            dl = PC.project_onto_polyline(A[min(j0, j1):max(j0, j1) + 1], np.r_[cnt, cnt[:1]])
            rec[mode] = {"median_px": float(np.median(d)), "p90_px": float(np.percentile(d, 90)), "max_px": float(d.max()),
                         "lips_max_px": float(dl.max()), "median_mm": float(np.median(d) / pxmm),
                         "p90_mm": float(np.percentile(d, 90) / pxmm)}
        out["items"].append(rec)
        print(name, {m: (round(rec[m]["median_px"], 2), round(rec[m]["p90_px"], 2), round(rec[m]["lips_max_px"], 1))
                     for m in ("none", "edge", "edge+grabcut")}, flush=True)
    for mode in ("none", "edge", "edge+grabcut"):
        it = out["items"]
        out["summary"][mode] = {k: float(np.median([r[mode][k] for r in it])) for k in
                                ("median_px", "p90_px", "max_px", "lips_max_px", "median_mm", "p90_mm")}
        out["summary"][mode]["worst_p90_px"] = float(np.max([r[mode]["p90_px"] for r in it]))
    (E.RES / "silhouette_refinement.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out["summary"], indent=1))


if __name__ == "__main__":
    main()
