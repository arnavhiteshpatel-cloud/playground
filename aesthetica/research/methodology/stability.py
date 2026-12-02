"""Same-person stability across London expressions and poses (Task 3 metric) and the derived 'smiling' condition
term.  Writes research/methodology/results/stability.json.
Run after the embeddings of all London poses exist (embed.py).
"""
from __future__ import annotations

import numpy as np

import evaluate as E
import features as F
from common import save_json

MODELS = {"geometry (c_elig_geometry_3d)": ("c_elig_geometry_3d", "geometry"),
          "appearance (d_siglipn_loose_pooled)": ("d_siglipn_loose_pooled", None),
          "appearance plain (d_siglip_loose_pooled)": ("d_siglip_loose_pooled", None)}


def main():
    df = F.build("nf")
    out = {"note": "Models trained on neutral-front photos of the training folds, applied to held-out persons' other "
                   "London photos. 3/4 views are ~45 deg yaw (outside the scoring gate of 20 deg); reported to show why "
                   "the gate exists.", "models": {}}
    for label, (name, mode) in MODELS.items():
        fn, kw = E.CANDIDATES[name]
        res = E.run_stability(df, fn, name, poses=("sf", "nl3", "nr3"), **kw)
        out["models"][name] = res
        print(label, {p: (round(v["r_same_person_vs_neutral_front"], 2), round(v["mean_shift"], 2),
                          round(v["mean_abs_shift"], 2), round(v["r_vs_panel_z"], 2)) for p, v in res.items()}, flush=True)
        if mode:
            sf = res["sf"]
            # condition SD for a smiling photo: RMS of the same-person shift (neutral -> smiling) beyond what two
            # neutral photos would differ by (unknown here; conservative: whole RMS shift)
            rms = float(sf["rms_shift"])
            out.setdefault(f"smiling_extra_sd_{mode}", rms)
    out["smiling_extra_sd"] = max(out.get("smiling_extra_sd_hybrid", 0), out.get("smiling_extra_sd_geometry", 0))
    save_json("stability.json", out)


if __name__ == "__main__":
    main()
