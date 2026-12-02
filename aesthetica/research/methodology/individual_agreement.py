"""Model out-of-fold predictions vs INDIVIDUAL raters, compared with the ceiling (leave-one-rater-out panel mean).
Writes results/individual_agreement.json."""
import numpy as np
import pandas as pd

from common import DERIVED, london_info, london_ratings, save_json, tdsk_ratings

MODELS = ["d_siglipn_loose_pooled", "d_siglip_loose_pooled", "c_elig_geometry_3d", "e_hybrid_elig_siglip", "d_dinov2_loose_pooled"]


def main():
    o = pd.read_csv(DERIVED / "oof_predictions.csv").set_index("uid")
    out = {}
    M, ids, _ = london_ratings()
    info = london_info().set_index("face_id")
    panels = []
    for sex in ("female", "male"):
        cols = [k for k, f in enumerate(ids) if info.loc[f, "face_gender"] == sex]
        panels.append((f"london_{sex}", M[:, cols], [f"london:{ids[k]}" for k in cols]))
        M2, ids2, _ = tdsk_ratings(sex)
        panels.append((f"3dsk_{sex}", M2, [f"3dsk:{f}" for f in ids2]))
    for name, Y, uids in panels:
        Y = Y[np.isfinite(Y).all(1)]
        Y = Y[Y.std(1) > 0]
        tot = Y.sum(0)
        ceil = [np.corrcoef(Y[j], (tot - Y[j]) / (len(Y) - 1))[0, 1] for j in range(len(Y))]
        res = {"n_raters": int(len(Y)), "ceiling_mean_r": float(np.mean(ceil))}
        for m in MODELS:
            if m not in o:
                continue
            p = o.loc[uids, m].to_numpy()
            rs = [np.corrcoef(Y[j], p)[0, 1] for j in range(len(Y))]
            res[m] = {"mean_r_with_individual_raters": float(np.mean(rs)),
                      "share_of_ceiling": float(np.mean(rs) / np.mean(ceil)),
                      "r_with_panel_mean": float(np.corrcoef(Y.mean(0), p)[0, 1])}
        out[name] = res
        print(name, {k: (round(v, 3) if isinstance(v, float) else v if not isinstance(v, dict) else {kk: round(vv, 3) for kk, vv in v.items()}) for k, v in res.items()})
    save_json("individual_agreement.json", out)


if __name__ == "__main__":
    main()
